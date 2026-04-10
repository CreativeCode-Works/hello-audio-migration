import os
from firebase_admin import credentials, firestore, initialize_app

cred = credentials.Certificate(os.getenv("SERVICE_ACCOUNT_KEY", "serviceAccountKey.json"))
initialize_app(cred)
db = firestore.client()

COLLECTION = "episodes"
FEED_ID = "Course Content"

# Query all course content docs
docs = db.collection(COLLECTION).where("feed_id", "==", FEED_ID).stream()
batch = db.batch()

count = 0
for doc in docs:
    batch.delete(doc.reference)
    count += 1
    if count % 450 == 0:
        batch.commit()
        batch = db.batch()

# Final commit
batch.commit()
print(f"🧹 Deleted {count} Course Content episodes.")
