"""把 howtolive.json 向量化并写入 Chroma。

用法：
  python scripts/build_index.py --limit 5
  python scripts/build_index.py --reset
"""

import argparse
import json
import sys
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings

AGENT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT_DIR))

from app.embeddings import embed_texts  # noqa: E402

KB_JSON = AGENT_DIR.parent / "frontend" / "public" / "kb" / "howtolive.json"
CHROMA_DIR = AGENT_DIR / "data" / "chroma"
COLLECTION_NAME = "lifewise_kb"
EMBED_HEAD_CHARS = 500
BATCH_SIZE = 10


def load_chunks(limit: int | None = None) -> list[dict]:
    data = json.loads(KB_JSON.read_text(encoding="utf-8"))
    chunks = []
    for chapter in data["chapters"]:
        for chunk in chapter["chunks"]:
            text = chunk.get("text", "")
            chunks.append(
                {
                    "id": chunk["id"],
                    "chapter_title": chapter["title"],
                    "section_title": chunk["title"],
                    "page": chunk.get("page", 0),
                    "text": text,
                    "embed_text": (
                        f"{chapter['title']} / {chunk['title']}\n"
                        f"{text[:EMBED_HEAD_CHARS]}"
                    ),
                }
            )
    if limit:
        chunks = chunks[:limit]
    return chunks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()

    client = chromadb.PersistentClient(
        path=str(CHROMA_DIR),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    if args.reset:
        try:
            client.delete_collection(COLLECTION_NAME)
            print("deleted collection", COLLECTION_NAME)
        except Exception:
            print("collection not found, skip delete")

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    chunks = load_chunks(args.limit)
    print(f"chunks to index: {len(chunks)}")

    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start : start + BATCH_SIZE]
        vectors = embed_texts([item["embed_text"] for item in batch], batch_size=BATCH_SIZE)
        collection.upsert(
            ids=[item["id"] for item in batch],
            embeddings=vectors,
            documents=[item["text"] for item in batch],
            metadatas=[
                {
                    "chapter_title": item["chapter_title"],
                    "section_title": item["section_title"],
                    "page": item["page"],
                }
                for item in batch
            ],
        )
        print(f"indexed {min(start + BATCH_SIZE, len(chunks))}/{len(chunks)}", flush=True)

    print("collection count:", collection.count())


if __name__ == "__main__":
    main()
