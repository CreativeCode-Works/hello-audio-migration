import firebase_admin
from firebase_admin import credentials, firestore, storage
import os
from time import sleep

# === CONFIG ===
COLLECTION = "episodes"
FOLDER = "audio"
TEMP_AUDIO = "temp_audio"
CHUNK_SIZE = 25
os.makedirs(TEMP_AUDIO, exist_ok=True)

# === SOURCE: personal Firebase ===
source_cred = credentials.Certificate(os.getenv("SOURCE_KEY_PATH", "source-key.json"))
firebase_admin.initialize_app(source_cred, {
    'storageBucket': os.getenv("SOURCE_BUCKET")
}, name="source")
source_db = firestore.client(firebase_admin.get_app("source"))
source_bucket = storage.bucket(app=firebase_admin.get_app("source"))

# === DESTINATION: org Firebase ===
dest_cred = credentials.Certificate(os.getenv("DEST_KEY_PATH", "dest-key.json"))
firebase_admin.initialize_app(dest_cred, {
    'storageBucket': os.getenv("DEST_BUCKET")
}, name="dest")
dest_db = firestore.client(firebase_admin.get_app("dest"))
dest_bucket = storage.bucket(app=firebase_admin.get_app("dest"))

# === Copying Process ===
last_doc = None
total_count = 0

while True:
    query = source_db.collection(COLLECTION).order_by("published").limit(CHUNK_SIZE)
    if last_doc:
        query = query.start_after(last_doc)

    docs = list(query.stream())
    if not docs:
        break

    batch = dest_db.batch()

    for doc in docs:
        data = doc.to_dict()
        filename = data.get("filename")

        if filename:
            source_blob = source_bucket.blob(f"{FOLDER}/{filename}")
            dest_blob = dest_bucket.blob(f"{FOLDER}/{filename}")

            if not dest_blob.exists():
                print(f"Transferring {filename}...")
                local_path = os.path.join(TEMP_AUDIO, filename)
                source_blob.download_to_filename(local_path)
                dest_blob.upload_from_filename(local_path)
            else:
                print(f"Already in destination: {filename}")

            data["audio_url"] = f"https://storage.googleapis.com/{dest_bucket.name}/{FOLDER}/{filename}"

        # Write doc to destination Firestore
        dest_ref = dest_db.collection(COLLECTION).document(doc.id)
        batch.set(dest_ref, data)
        total_count += 1

    batch.commit()
    print(f"✅ Committed batch of {len(docs)} docs. Total so far: {total_count}")
    last_doc = docs[-1]
    sleep(1)  # optional throttle

print(f"🎉 Done! Migrated {total_count} docs and audio files.")
