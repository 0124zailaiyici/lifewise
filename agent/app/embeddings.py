import time

import httpx

from .config import settings


class EmbeddingError(RuntimeError):
    pass


def embed_texts(texts: list[str], batch_size: int = 10, max_retries: int = 3) -> list[list[float]]:
    if not settings.dashscope_api_key:
        raise EmbeddingError("DASHSCOPE_API_KEY 未配置")

    url = settings.embedding_base_url.rstrip("/") + "/embeddings"
    vectors: list[list[float]] = []

    with httpx.Client(timeout=90) as client:
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            for attempt in range(max_retries):
                response = client.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.dashscope_api_key}"},
                    json={
                        "model": settings.embedding_model,
                        "input": batch,
                        "dimensions": settings.embedding_dim,
                        "encoding_format": "float",
                    },
                )
                if response.status_code == 200:
                    data = sorted(
                        response.json().get("data", []),
                        key=lambda item: item.get("index", 0),
                    )
                    if len(data) != len(batch):
                        raise EmbeddingError(
                            f"embedding 返回数量不匹配：期望 {len(batch)}，实际 {len(data)}"
                        )
                    vectors.extend(item["embedding"] for item in data)
                    break

                retryable = response.status_code in (429, 500, 502, 503, 504)
                if retryable and attempt < max_retries - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise EmbeddingError(
                    f"embedding 失败 {response.status_code}: {response.text[:300]}"
                )

    return vectors


def embed_query(text: str) -> list[float]:
    return embed_texts([text])[0]
