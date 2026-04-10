# Hello Audio Migration

Python scripts for migrating audio content from a Hello Audio private podcast feed into a Firebase-backed application.

## What it does

1. **exchange.py** — Migrates episodes and audio files between two Firebase projects (source → destination), transferring Firestore documents and Cloud Storage audio files in batches
2. **ha_transcribe.py** — Parses an RSS feed, downloads audio episodes, and generates transcripts using OpenAI Whisper (outputs `.txt` and `.srt` files)
3. **backfill.py** — Backfills timestamp fields on existing Firestore episode documents, parsing various date string formats into proper Firestore timestamps
4. **bulky_update.py** — Batch updates episode documents in Firestore (e.g., updating feed assignments)

## Tech stack

- Python 3.9+
- Firebase Admin SDK
- OpenAI Whisper (local transcription)
- feedparser (RSS parsing)

## Setup

```bash
cp .env.example .env
# Edit .env with your credentials

pip install firebase-admin feedparser openai-whisper tqdm srt requests
```

Place your Firebase service account JSON files as specified in `.env`.

## Usage

```bash
# Migrate episodes between Firebase projects
python exchange.py

# Transcribe episodes from RSS feed
python ha_transcribe.py

# Backfill timestamps (dry run first)
python backfill.py --service-account ./dest-key.json --dry-run
```
