from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .models import KnowledgeItem

TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "for", "to", "and", "or", "is", "are", "was",
    "were", "be", "been", "it", "its", "this", "that", "with", "as", "at", "by", "from",
    "what", "which", "who", "how", "why", "when", "where", "do", "does", "did", "you",
    "your", "i", "we", "they", "he", "she", "them", "their", "our", "should", "must",
    "can", "will", "would", "could", "about", "into", "than", "then", "there", "here",
}

SYNONYMS = {
    "banking": {"bank", "kpr", "mortgage", "credit", "loan"},
    "bank": {"kpr", "mortgage", "credit"},
    "mortgage": {"kpr", "bank"},
    "loan": {"kpr", "credit"},
    "kpr": {"mortgage", "loan"},
    "house": {"property", "home", "residential", "housing"},
    "home": {"property", "house", "residential"},
    "apartment": {"property", "residential", "strata"},
    "tax": {"bphtb", "pbb", "ppn", "fees"},
    "certificate": {"shm", "hgb", "ppjb", "legal", "title"},
    "title": {"certificate", "shm", "hgb", "legal"},
    "broker": {"agent", "marketing"},
    "agency": {"agent", "marketing"},
    "buyer": {"buyer", "purchase", "acquisition"},
    "investment": {"rental", "yield", "investor"},
    "rental": {"rent", "tenant", "lease"},
    "rent": {"rental", "tenant", "lease"},
    "legal": {"certificate", "contract", "notary", "compliance"},
    "fees": {"tax", "costs"},
}


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


def expand(tokens: list[str]) -> list[str]:
    """Add domain synonyms so a free-text topic does not starve on vocabulary."""
    expanded: list[str] = []
    for token in tokens:
        if token not in expanded:
            expanded.append(token)
        for synonym in sorted(SYNONYMS.get(token, set())):
            if synonym not in expanded:
                expanded.append(synonym)
    return expanded


def expanded_tokens(text: str) -> list[str]:
    return expand(tokenize(text))


def load_kb(path: str | Path) -> list[KnowledgeItem]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [KnowledgeItem(**item) for item in data["items"]]


@dataclass(frozen=True)
class Scored:
    item: KnowledgeItem
    score: float


class Retriever:
    def __init__(self, items: list[KnowledgeItem]) -> None:
        self.items = items
        self._docs = [self._document_tokens(item) for item in items]
        self._idf = self._build_idf(self._docs)

    @staticmethod
    def _document_tokens(item: KnowledgeItem) -> list[str]:
        parts = [item.question, item.answer, item.explanation, item.claim or "", " ".join(item.topics)]
        return tokenize(" ".join(parts))

    @staticmethod
    def _build_idf(docs: list[list[str]]) -> dict[str, float]:
        n = len(docs)
        df: Counter[str] = Counter()
        for doc in docs:
            df.update(set(doc))
        return {term: math.log((n + 1) / (count + 1)) + 1 for term, count in df.items()}

    def _score(self, query_tokens: list[str], doc_tokens: list[str]) -> float:
        if not query_tokens or not doc_tokens:
            return 0.0
        doc_tf = Counter(doc_tokens)
        length = math.sqrt(sum(v * v for v in doc_tf.values())) or 1.0
        score = 0.0
        for token in set(query_tokens):
            if token in doc_tf:
                score += self._idf.get(token, 1.0) * (doc_tf[token] / length)
        query_norm = math.sqrt(len(set(query_tokens))) or 1.0
        return score / query_norm

    def search(self, query: str, limit: int | None = None) -> list[Scored]:
        query_tokens = expanded_tokens(query)
        base_tokens = tokenize(query)
        topic_hits = [t for t in base_tokens if any(t in item.topics for item in self.items)]
        scored: list[Scored] = []
        for item, doc in zip(self.items, self._docs):
            score = self._score(query_tokens, doc)
            if item.topics and any(t in item.topics for t in query_tokens):
                score += 0.35
            if item.difficulty and item.difficulty.lower() in query.lower():
                score += 0.2
            scored.append(Scored(item=item, score=round(score, 6)))
        scored.sort(key=lambda s: (-s.score, s.item.id))
        top = scored[:limit] if limit is not None else scored
        if topic_hits:
            return [s for s in top if s.score > 0] or top[: limit or 10]
        return [s for s in top if s.score > 0] or top[: limit or 10]

    def topics(self) -> list[str]:
        seen: list[str] = []
        for item in self.items:
            for topic in item.topics:
                if topic not in seen:
                    seen.append(topic)
        return sorted(seen)
