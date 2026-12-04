"""Runbook corpus + hybrid retriever (BM25 lexical + NIM dense embeddings, RRF fusion).

Each runbook is split on '## ' sections; a chunk id is '<RB-id>#<section-no>'
and is the unit of citation. The retriever never decides *whether* to search
again; that decision belongs to the agentic loop in rag/agentic.py.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from opswarden.config import ROOT, get_settings
from opswarden.llm import embed

_TOKEN = re.compile(r"[a-z0-9_]+")
_STOP = set("the a an and or of to in on for with is are be by it this that as at from if not use".split())


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


@dataclass
class Chunk:
    id: str
    runbook_id: str
    title: str
    section: str
    text: str
    source_file: str
    meta: dict = field(default_factory=dict)

    def render(self) -> str:
        return f"[{self.id}] {self.title} — {self.section}\n{self.text}"


def load_corpus(dirs: list[str]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for d in dirs:
        for path in sorted(Path(d).glob("*.md")):
            raw = path.read_text()
            m = re.match(r"#\s*(RB-\d+):\s*(.+)", raw)
            if not m:
                continue
            rb_id, title = m.group(1), m.group(2).strip()
            meta = dict(re.findall(r"^(Services|Tags):\s*(.+)$", raw, re.M))
            for i, sec in enumerate(re.split(r"^## ", raw, flags=re.M)[1:], start=1):
                heading, _, body = sec.partition("\n")
                chunks.append(Chunk(f"{rb_id}#{i}", rb_id, title, heading.strip(), body.strip(),
                                    str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), meta))
    return chunks


class HybridRetriever:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self._docs = [f"{c.title} {c.section} {c.meta.get('Tags', '')} {c.text}" for c in chunks]
        self.bm25 = BM25Okapi([tokenize(d) for d in self._docs])
        self.emb = self._load_embeddings()

    def _load_embeddings(self) -> np.ndarray | None:
        s = get_settings()
        cache = Path(s.sqlite_path).parent / "embedding_cache.json"
        key = hashlib.sha256((s.nim_embed_model + "".join(self._docs)).encode()).hexdigest()
        try:
            if cache.exists():
                data = json.loads(cache.read_text())
                if data.get("key") == key:
                    return np.array(data["vectors"], dtype=np.float32)
        except Exception:
            pass
        vecs = embed(self._docs, input_type="passage")
        if vecs is None:
            return None
        arr = np.array(vecs, dtype=np.float32)
        arr /= np.linalg.norm(arr, axis=1, keepdims=True) + 1e-9
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({"key": key, "vectors": arr.tolist()}))
        except OSError:
            pass  # cache only; recomputed on next start
        return arr

    @property
    def mode(self) -> str:
        return "hybrid(bm25+dense)" if self.emb is not None else "bm25"

    def search(self, query: str, k: int = 5, exclude: set[str] | None = None) -> list[tuple[Chunk, float]]:
        exclude = exclude or set()
        lex = self.bm25.get_scores(tokenize(query))
        rankings = [np.argsort(-lex)]
        if self.emb is not None:
            q = embed([query], input_type="query")
            if q:
                qv = np.array(q[0], dtype=np.float32)
                qv /= np.linalg.norm(qv) + 1e-9
                rankings.append(np.argsort(-(self.emb @ qv)))
        # Reciprocal-rank fusion
        fused: dict[int, float] = {}
        for ranking in rankings:
            for rank, idx in enumerate(ranking):
                fused[int(idx)] = fused.get(int(idx), 0.0) + 1.0 / (60 + rank)
        order = sorted(fused, key=lambda i: -fused[i])
        out = [(self.chunks[i], round(fused[i], 5)) for i in order if self.chunks[i].id not in exclude]
        return out[:k]


_retriever: HybridRetriever | None = None
_lock = threading.Lock()


def get_retriever() -> HybridRetriever:
    global _retriever
    with _lock:
        if _retriever is None:
            s = get_settings()
            dirs = [s.runbook_dir] + ([s.runbook_extra_dir] if s.runbook_extra_dir else [])
            _retriever = HybridRetriever(load_corpus(dirs))
        return _retriever


def reset_retriever() -> None:
    global _retriever
    _retriever = None
