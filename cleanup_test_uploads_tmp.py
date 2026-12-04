"""Remove ONLY the two test uploads created during live verification.

Deletes, for each recorded document id: its Chroma chunks (matched by the
unique source_id), its GridFS file and its metadata row. Curriculum PDF
records and chunks are never touched.
"""

from bson import ObjectId
import chromadb

from backend.database import documents_collection, fs

TEST_IDS = ["6ae31bcf41836c21c9d1f7ad", "6ae31c8241836c21c9d1f7b0"]

collection = chromadb.PersistentClient(
    path="student-helpdesk/knowledge_base/chroma_db"
).get_collection("college_curriculum")

print("before: chroma total =", collection.count())

for raw_id in TEST_IDS:
    document_id = ObjectId(raw_id)
    record = documents_collection.find_one({"_id": document_id})
    if record is None:
        print("already gone:", raw_id)
        continue

    source_id = record["source_id"]
    stored = collection.get(include=["metadatas"])
    chunk_ids = [
        chunk_id
        for chunk_id, meta in zip(stored["ids"], stored["metadatas"])
        if (meta or {}).get("source") == source_id
    ]
    if chunk_ids:
        collection.delete(ids=chunk_ids)
    if fs.exists(record["gridfs_id"]):
        fs.delete(record["gridfs_id"])
    documents_collection.delete_one({"_id": document_id})
    print(f"deleted {record['filename']}: {len(chunk_ids)} chunk(s), 1 gridfs file, 1 record")

print("after: chroma total =", collection.count())

remaining = collection.get(include=["metadatas"])
stray = [
    chunk_id
    for chunk_id, meta in zip(remaining["ids"], remaining["metadatas"])
    if str((meta or {}).get("source", "")).startswith("image_")
]
pdf_chunks = sum(
    1
    for meta in remaining["metadatas"]
    if str((meta or {}).get("source", "")).startswith("document_")
)
print("image chunks left:", stray)
print("curriculum pdf chunks left:", pdf_chunks)
print("documents: image rows =", documents_collection.count_documents({"source_type": "image"}),
      "| total rows =", documents_collection.count_documents({}))
print("gridfs files =", fs.find().count() if hasattr(fs.find(), "count") else "n/a")
print("collections =", sorted(documents_collection.database.list_collection_names()))
