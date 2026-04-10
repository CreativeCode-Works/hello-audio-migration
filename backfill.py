#!/usr/bin/env python3
"""
backfill.py

Backfill episodes.published_at_ts from episodes.published_at.
- Accepts Firestore Timestamp or string like:
    "September 25, 2025 at 12:00:00 PM UTC-4"
    "May 22, 2025 at 06:52:56 PM UTC-04:00"
    "May 22, 2025 at 06:52:56 PM"  (assumes --assume-tz)

Usage examples:
  python3 backfill.py --service-account ./dest-key.json --dry-run
  python3 backfill.py --service-account ./dest-key.json --assume-tz "America/New_York"
  python3 backfill.py --service-account ./dest-key.json --assume-tz "America/New_York" --fix-sort-index
"""

import argparse
import os
import re
from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple

from google.cloud import firestore

# --- Timezone helpers ---
try:
    from zoneinfo import ZoneInfo  # Py3.9+
except Exception:
    ZoneInfo = None

def tz_of(name: str):
    if not name or name.upper() == "UTC" or ZoneInfo is None:
        return timezone.utc
    try:
        return ZoneInfo(name)
    except Exception:
        return timezone.utc

# --- Parsing helpers ---

# Normalize " ... UTC-4", " ... UTC-04", " ... UTC-04:00" to " -0400" for %z
RE_UTC_SUFFIX = re.compile(
    r"\sUTC(?P<sign>[+-])(?P<h>\d{1,2})(?::?(?P<m>\d{2}))?\s*$",
    re.IGNORECASE,
)

# Try these patterns in order (month name form)
STRPTIME_PATTERNS = [
    "%B %d, %Y at %I:%M:%S %p %z",  # with numeric zone (after normalization)
    "%B %d, %Y at %I:%M:%S %p",     # no zone -> assume tz
]

def normalize_utc_suffix(s: str) -> Tuple[str, Optional[timezone]]:
    m = RE_UTC_SUFFIX.search(s)
    if not m:
        return s, None
    sign = -1 if m.group("sign") == "-" else 1
    hh = int(m.group("h"))
    mm = int(m.group("m") or "0")
    offset_token = f"{'-' if sign == -1 else '+'}{hh:02d}{mm:02d}"
    s2 = RE_UTC_SUFFIX.sub(f" {offset_token}", s)
    return s2, timezone(timedelta(hours=sign * hh, minutes=sign * mm))

def to_epoch_seconds(value, assume_tz) -> Optional[int]:
    """Return epoch seconds from Firestore Timestamp or supported string; None on failure."""
    # Firestore Timestamp (or datetime) path first
    if not isinstance(value, str) and hasattr(value, "timestamp"):
        try:
            return int(value.timestamp())
        except Exception:
            pass

    if not isinstance(value, str):
        return None

    raw = value.strip()
    if not raw:
        return None

    # Handle trailing 'UTC-4' / 'UTC-04:00'
    s, tz_from_suffix = normalize_utc_suffix(raw)

    for pat in STRPTIME_PATTERNS:
        try:
            if "%z" in pat:
                dt = datetime.strptime(s, pat)
                if dt.tzinfo is None and tz_from_suffix:
                    dt = dt.replace(tzinfo=tz_from_suffix)
            else:
                dt = datetime.strptime(s, pat).replace(tzinfo=assume_tz)
            return int(dt.astimezone(timezone.utc).timestamp())
        except Exception:
            continue

    return None

# --- Main ---

def main():
    ap = argparse.ArgumentParser(description="Backfill episodes.published_at_ts from published_at")
    ap.add_argument("--service-account", default="./dest-key.json", help="Path to service account JSON")
    ap.add_argument("--assume-tz", default="UTC",
                    help='Timezone to assume when published_at string has no explicit offset (e.g. "America/New_York")')
    ap.add_argument("--dry-run", action="store_true", help="Log changes without writing")
    ap.add_argument("--fix-sort-index", dest="fix_sort_index", action="store_true",
                    help="Also set sort_index = published_at_ts when different")
    args = ap.parse_args()

    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = args.service_account
    db = firestore.Client()
    assume_tz = tz_of(args.assume_tz)

    scanned = updated = skipped = failed = 0

    for snap in db.collection("episodes").stream():
        scanned += 1
        doc = snap.to_dict() or {}

        pub = doc.get("published_at")
        new_ts = to_epoch_seconds(pub, assume_tz)

        if new_ts is None:
            failed += 1
            print(f"[SKIP] {snap.id}: cannot parse published_at={repr(pub)}")
            continue

        old_ts = doc.get("published_at_ts")
        needs_ts = (old_ts != new_ts)

        if not needs_ts and not args.fix_sort_index:
            skipped += 1
            continue

        patch = {}
        if needs_ts:
            patch["published_at_ts"] = new_ts

        if args.fix_sort_index:
            if doc.get("sort_index") != new_ts:
                patch["sort_index"] = new_ts

        if not patch:
            skipped += 1
            continue

        print(f"[PATCH] episodes/{snap.id} -> {patch}")
        if not args.dry_run:
            snap.reference.set(patch, merge=True)
        updated += 1

    print(f"\nDone. scanned={scanned} updated={updated} skipped={skipped} failed={failed}"
          f"{' (dry-run)' if args.dry_run else ''}")

if __name__ == "__main__":
    main()
