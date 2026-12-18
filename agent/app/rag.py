import json
import math
import re
from collections import Counter
from pathlib import Path

import chromadb
import httpx
from chromadb.config import Settings as ChromaSettings

from .config import settings
from .embeddings import embed_query

AGENT_DIR = Path(__file__).resolve().parents[1]
CHROMA_DIR = AGENT_DIR / "data" / "chroma"
KB_JSON = AGENT_DIR.parent / "frontend" / "public" / "kb" / "howtolive.json"
COLLECTION_NAME = "lifewise_kb"

_client = None
_collection = None
_bm25 = None
_bm25_ids: list[str] = []


def _get_collection():
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(
            path=str(CHROMA_DIR),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        _collection = _client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
    return _collection


def _tokenize(text: str) -> list[str]:
    compact = re.sub(r"\s+", "", text)
    chinese = [char for char in compact if "一" <= char <= "鿿"]
    bigrams = [chinese[index] + chinese[index + 1] for index in range(len(chinese) - 1)]
    words = re.findall(r"[a-zA-Z0-9]+", text.lower())
    return bigrams + words


class BM25:
    def __init__(self, docs: list[list[str]]):
        self.docs = docs
        self.n = len(docs)
        self.avgdl = sum(len(doc) for doc in docs) / max(self.n, 1)
        self.tf = [Counter(doc) for doc in docs]
        self.df = Counter()
        for doc in docs:
            self.df.update(set(doc))
        self.idf = {
            term: math.log(1 + (self.n - freq + 0.5) / (freq + 0.5))
            for term, freq in self.df.items()
        }

    def scores(self, query: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
        result = []
        for index, counter in enumerate(self.tf):
            length = len(self.docs[index])
            score = 0.0
            for term in query:
                if term not in counter:
                    continue
                freq = counter[term]
                score += self.idf.get(term, 0.0) * (
                    freq * (k1 + 1)
                    / (freq + k1 * (1 - b + b * length / max(self.avgdl, 1)))
                )
            result.append(score)
        return result


def _load_chunks() -> list[dict]:
    data = json.loads(KB_JSON.read_text(encoding="utf-8"))
    chunks = []
    for chapter in data["chapters"]:
        for chunk in chapter["chunks"]:
            chunks.append(
                {
                    "id": chunk["id"],
                    "chapter_id": chapter["id"],
                    "chapter_title": chapter["title"],
                    "section_title": chunk["title"],
                    "page": chunk.get("page", 0),
                    "text": chunk.get("text", ""),
                }
            )
    return chunks


def _get_bm25():
    global _bm25, _bm25_ids
    if _bm25 is None:
        chunks = _load_chunks()
        _bm25_ids = [chunk["id"] for chunk in chunks]
        _bm25 = BM25(
            [_tokenize(chunk["chapter_title"] + " " + chunk["section_title"] + " " + chunk["text"]) for chunk in chunks]
        )
    return _bm25, _bm25_ids


def search_knowledge(query: str, top_k: int = 5) -> list[dict]:
    collection = _get_collection()
    if collection.count() == 0:
        raise RuntimeError("知识库索引为空，请先运行 scripts/build_index.py")

    query_vector = embed_query(query)
    vector_hits = collection.query(
        query_embeddings=[query_vector],
        n_results=max(top_k * 4, 20),
        include=["documents", "metadatas", "distances"],
    )

    vector_ids = vector_hits.get("ids", [[]])[0]
    vector_docs = vector_hits.get("documents", [[]])[0]
    vector_meta = vector_hits.get("metadatas", [[]])[0]

    bm25, bm25_ids = _get_bm25()
    scores = bm25.scores(_tokenize(query))
    ranked = sorted(
        zip(bm25_ids, scores),
        key=lambda item: item[1],
        reverse=True,
    )[: max(top_k * 4, 20)]
    bm25_order = [doc_id for doc_id, score in ranked if score > 0]

    # Reciprocal Rank Fusion
    fused: dict[str, float] = {}
    for rank, doc_id in enumerate(vector_ids):
        fused[doc_id] = fused.get(doc_id, 0.0) + 1.0 / (60 + rank + 1)
    for rank, doc_id in enumerate(bm25_order):
        fused[doc_id] = fused.get(doc_id, 0.0) + 1.0 / (60 + rank + 1)

    doc_by_id = {
        doc_id: {"document": document, "metadata": metadata}
        for doc_id, document, metadata in zip(vector_ids, vector_docs, vector_meta)
    }
    # BM25 命中但向量没召回的结果，从本地知识库补齐
    if any(doc_id not in doc_by_id for doc_id in fused):
        for chunk in _load_chunks():
            if chunk["id"] in fused and chunk["id"] not in doc_by_id:
                doc_by_id[chunk["id"]] = {
                    "document": chunk["text"],
                    "metadata": {
                        "chapter_title": chunk["chapter_title"],
                        "section_title": chunk["section_title"],
                        "page": chunk["page"],
                    },
                }

    ordered = sorted(fused.items(), key=lambda item: item[1], reverse=True)[
        : max(top_k * 4, 20)
    ]
    candidates = []
    for doc_id, score in ordered:
        item = doc_by_id.get(doc_id)
        if not item:
            continue
        metadata = item["metadata"] or {}
        candidates.append(
            {
                "id": doc_id,
                "chapter_title": metadata.get("chapter_title", ""),
                "section_title": metadata.get("section_title", ""),
                "page": metadata.get("page", 0),
                "score": round(score, 5),
                "text": item["document"] or "",
            }
        )

    return _rerank(query, candidates, top_k)


def _rerank(query: str, candidates: list[dict], top_k: int) -> list[dict]:
    if not settings.rerank_enabled or not candidates:
        return candidates[:top_k]

    documents = [
        f"{item['chapter_title']} / {item['section_title']}\n{item['text'][:1200]}"
        for item in candidates
    ]
    try:
        with httpx.Client(timeout=20) as client:
            response = client.post(
                settings.rerank_url,
                headers={
                    "Authorization": f"Bearer {settings.dashscope_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": settings.rerank_model,
                    "input": {"query": query, "documents": documents},
                    "parameters": {"return_documents": False, "top_n": top_k},
                },
            )
        if response.status_code != 200:
            return candidates[:top_k]

        results = response.json().get("output", {}).get("results", [])
        if not results:
            return candidates[:top_k]

        ranked = []
        for item in sorted(
            results,
            key=lambda entry: entry.get("relevance_score", 0.0),
            reverse=True,
        ):
            index = item.get("index")
            if isinstance(index, int) and 0 <= index < len(candidates):
                entry = dict(candidates[index])
                entry["rerank_score"] = round(item.get("relevance_score", 0.0), 5)
                ranked.append(entry)
        return ranked[:top_k] if ranked else candidates[:top_k]
    except Exception:
        # rerank 失败时退回混合检索顺序，不影响主链路
        return candidates[:top_k]
