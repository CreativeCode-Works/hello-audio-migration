#!/usr/bin/env python3
import os, re, sys, time, json
from pathlib import Path
import feedparser, requests
from tqdm import tqdm
import whisper
import srt
from datetime import timedelta

# ---------- CONFIG ----------
RSS_URL = os.getenv("RSS_FEED_URL", "YOUR_RSS_FEED_URL")
OUT_ROOT = Path(os.getenv("OUTPUT_DIR", str(Path.home() / "Desktop" / "HelloAudio_Transcripts")))
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")  # tiny, base, small, medium, large
AUDIO_EXTS = (".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg")
TIMEOUT = 30
CHUNK = 1024 * 256
RETRY = 3
# ----------------------------

def slugify(text, fallback="episode"):
    text = re.sub(r"[^\w\s-]", "", text or "")
    text = re.sub(r"\s+", "-", text.strip()).strip("-").lower()
    return text or fallback

def safe_open(url, session, tries=RETRY):
    last_err = None
    for _ in range(tries):
        try:
            r = session.get(url, stream=True, timeout=TIMEOUT, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200:
                return r
            last_err = RuntimeError(f"HTTP {r.status_code}")
        except Exception as e:
            last_err = e
        time.sleep(1.0)
    raise last_err

def download_file(url, dest: Path, session):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    r = safe_open(url, session)
    total = int(r.headers.get("content-length", 0))
    tmp = dest.with_suffix(dest.suffix + ".part")
    with open(tmp, "wb") as f, tqdm(
        total=total if total > 0 else None,
        unit="B", unit_scale=True, unit_divisor=1024, desc=dest.name
    ) as bar:
        for chunk in r.iter_content(CHUNK):
            if chunk:
                f.write(chunk)
                if total > 0:
                    bar.update(len(chunk))
    tmp.rename(dest)
    return dest

def to_srt(segments):
    """Convert Whisper segments to SRT string."""
    subs = []
    for i, seg in enumerate(segments, 1):
        start = max(0, seg["start"])
        end = max(start, seg["end"])
        subs.append(
            srt.Subtitle(
                index=i,
                start=timedelta(seconds=start),
                end=timedelta(seconds=end),
                content=seg["text"].strip()
            )
        )
    return srt.compose(subs)

def main():
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    print(f"Output folder: {OUT_ROOT}")

    print("Parsing RSS…")
    feed = feedparser.parse(RSS_URL)
    if feed.bozo:
        print("Warning: RSS parsing reported an issue, attempting anyway…")
    if not feed.entries:
        sys.exit("No entries found in the feed.")

    # Load Whisper
    print(f"Loading Whisper model: {WHISPER_MODEL}")
    model = whisper.load_model(WHISPER_MODEL)

    session = requests.Session()
    for entry in feed.entries:
        title = entry.get("title", "")
        published = entry.get("published", "") or entry.get("updated", "")
        enclosure = None

        # Prefer enclosure URL
        if "links" in entry:
            for l in entry.links:
                if l.get("rel") == "enclosure":
                    enclosure = l.get("href")
                    break
        if not enclosure:
            # Fallback: look for any http(s) link that looks like audio
            for l in entry.get("links", []):
                href = l.get("href", "")
                if any(href.lower().endswith(ext) for ext in AUDIO_EXTS):
                    enclosure = href
                    break

        if not enclosure:
            print(f"Skipping '{title}': no audio enclosure found.")
            continue

        # Build per-episode folder + base name
        ep_slug = slugify(title) if title else slugify(published or "episode")
        ep_dir = OUT_ROOT / ep_slug
        ep_dir.mkdir(parents=True, exist_ok=True)

        # Guess extension
        ext = os.path.splitext(enclosure.split("?")[0])[1].lower()
        if ext not in AUDIO_EXTS:
            ext = ".mp3"
        audio_path = ep_dir / f"{ep_slug}{ext}"
        meta_path = ep_dir / f"{ep_slug}.json"
        txt_path  = ep_dir / f"{ep_slug}.txt"
        srt_path  = ep_dir / f"{ep_slug}.srt"

        # Download audio
        print(f"\n=== {title or ep_slug} ===")
        try:
            download_file(enclosure, audio_path, session)
        except Exception as e:
            print(f"Download failed: {e}")
            continue

        # Skip transcription if already done
        if txt_path.exists() and srt_path.exists():
            print("Transcripts already exist, skipping transcription.")
            continue

        # Transcribe
        print("Transcribing (this can take a while)…")
        # You can tweak: fp16 (Apple Silicon okay), language=None for auto-detect, temperature, etc.
        result = model.transcribe(str(audio_path), verbose=False)

        # Save outputs
        text = result.get("text", "").strip()
        segments = [
            {
                "id": s.get("id", i),
                "start": float(s.get("start", 0.0)),
                "end": float(s.get("end", 0.0)),
                "text": s.get("text", "").strip()
            }
            for i, s in enumerate(result.get("segments", []))
        ]

        # .txt
        txt_path.write_text(text or "", encoding="utf-8")

        # .srt
        srt_str = to_srt(segments) if segments else ""
        srt_path.write_text(srt_str, encoding="utf-8")

        # metadata
        meta = {
            "title": title,
            "published": published,
            "link": entry.get("link"),
            "audio_url": enclosure,
            "files": {
                "audio": str(audio_path),
                "transcript_txt": str(txt_path),
                "transcript_srt": str(srt_path)
            },
            "whisper": {
                "model": WHISPER_MODEL,
                "language": result.get("language"),
                "duration_sec": result.get("duration"),
            }
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved: {txt_path.name}, {srt_path.name}")

    print("\nDone.")

if __name__ == "__main__":
    main()
