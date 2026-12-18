from app.rag import BM25, _load_chunks, _tokenize


def test_tokenize_chinese_bigram():
    tokens = _tokenize("系安全带")
    assert "安全" in tokens
    assert "全带" in tokens


def test_bm25_prefers_relevant_document():
    docs = [
        _tokenize("系安全带可以降低死亡风险"),
        _tokenize("租房押金被房东扣了怎么办"),
    ]
    bm25 = BM25(docs)
    scores = bm25.scores(_tokenize("安全带"))
    assert scores[0] > scores[1]


def test_knowledge_base_chunks_loaded():
    assert len(_load_chunks()) == 838
