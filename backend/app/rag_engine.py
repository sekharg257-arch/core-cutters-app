"""Local BM25/TF-IDF RAG retriever over CMR 2017, DGMS circulars, and safety SOPs."""

from functools import lru_cache
import json
import math
from pathlib import Path
import re
from typing import Any


DATA_FILE = Path(__file__).resolve().parent / "data" / "mining_sops.json"
_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


@lru_cache(maxsize=1)
def load_sop_corpus() -> list[dict[str, Any]]:
    if not DATA_FILE.is_file():
        return []
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def retrieve_sops(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    """Retrieve top_k relevant mining safety SOPs using lightweight BM25 scoring."""
    docs = load_sop_corpus()
    if not docs:
        return []

    q_tokens = _tokenize(query)
    if not q_tokens:
        return [
            {
                "id": d["id"],
                "source": d["source"],
                "category": d["category"],
                "title": d["title"],
                "content": d["content"],
                "score": 0.0,
            }
            for d in docs[:top_k]
        ]

    doc_tokens_list: list[list[str]] = []
    df: dict[str, int] = {}
    for d in docs:
        combined = f"{d['title']} {d['category']} {' '.join(d.get('keywords', []))} {d['content']}"
        tokens = _tokenize(combined)
        doc_tokens_list.append(tokens)
        for tok in set(tokens):
            df[tok] = df.get(tok, 0) + 1

    n_docs = len(docs)
    avgdl = sum(len(t) for t in doc_tokens_list) / max(1, n_docs)
    k1 = 1.5
    b = 0.75

    scored: list[tuple[float, dict[str, Any]]] = []
    for doc, tokens in zip(docs, doc_tokens_list):
        tf: dict[str, int] = {}
        for tok in tokens:
            tf[tok] = tf.get(tok, 0) + 1
        dl = len(tokens)
        score = 0.0
        for qt in q_tokens:
            if qt not in tf:
                continue
            n_q = df.get(qt, 0)
            idf = math.log((n_docs - n_q + 0.5) / (n_q + 0.5) + 1.0)
            freq = tf[qt]
            denom = freq + k1 * (1.0 - b + b * (dl / max(1.0, avgdl)))
            score += idf * ((freq * (k1 + 1.0)) / max(1e-9, denom))
        # Slight boost for exact keyword match
        kw_set = {k.lower() for k in doc.get("keywords", [])}
        score += 0.35 * sum(1 for qt in set(q_tokens) if qt in kw_set)
        scored.append((score, doc))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        {
            "id": d["id"],
            "source": d["source"],
            "category": d["category"],
            "title": d["title"],
            "content": d["content"],
            "score": round(float(sc), 3),
        }
        for sc, d in scored[:top_k]
    ]
