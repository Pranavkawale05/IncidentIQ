"""Local BM25 and Sentence Transformer/FAISS retrieval."""

import hashlib
import json
import logging
import os
import re
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, TypeAdapter
from rank_bm25 import BM25Okapi

Mode = Literal["keyword", "semantic", "hybrid"]
ServiceName = Literal["gateway", "orders", "inventory", "postgres"]
log = logging.getLogger(__name__)


class Document(BaseModel):
    id: str = Field(pattern=r"^rb-[a-z0-9-]+$")
    title: str = Field(min_length=1, max_length=120)
    source: str = Field(min_length=1, max_length=260)
    version: str = Field(pattern=r"^\d+(\.\d+)*$")
    services: list[ServiceName]
    tags: list[str]
    body: str = Field(min_length=10, max_length=6000)
    action: str = Field(min_length=5, max_length=500)
    recovery: str = Field(min_length=5, max_length=500)
    model_config = {"extra": "forbid"}


class Search(BaseModel):
    query: str = Field(min_length=2, max_length=360, pattern=r"\S")
    k: int = Field(4, ge=1, le=8)
    mode: Mode = "hybrid"
    service: ServiceName | None = None
    tag: str | None = Field(None, max_length=32)
    model_config = {"extra": "forbid"}


class Hit(BaseModel):
    document: Document
    chunk_id: str
    excerpt: str
    score: float


class SearchResult(BaseModel):
    requested: Mode
    mode: Mode
    index_version: str
    embedding: str | None = None
    fallback: str | None = None
    hits: list[Hit]


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def chunks(document: Document, size: int, overlap: int) -> list[str]:
    words = f"{document.body} {document.action} {document.recovery}".split()
    return [" ".join(words[start:start + size]) for start in range(0, max(1, len(words) - overlap), size - overlap)]


class Encoder:
    def __init__(self, assets: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        metadata = json.loads((assets / "model.json").read_text())
        for name in ("tokenizer.json", "model.onnx"):
            actual = hashlib.sha256((assets / name).read_bytes()).hexdigest()
            if actual != metadata["hashes"][name]:
                raise ValueError("Encoder asset checksum mismatch")
        self.identity = f'{metadata["model"]}@{metadata["revision"]}:arm64-int8'
        self.tokenizer = Tokenizer.from_file(str(assets / "tokenizer.json"))
        self.tokenizer.enable_truncation(256)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(assets / "model.onnx"), sess_options=options,
                                            providers=["CPUExecutionProvider"])
        self.inputs = {item.name for item in self.session.get_inputs()}

    def encode(self, texts: list[str]) -> np.ndarray:
        batch = self.tokenizer.encode_batch(texts)
        attention = np.asarray([entry.attention_mask for entry in batch], dtype=np.int64)
        params = {
            "input_ids": np.asarray([entry.ids for entry in batch], dtype=np.int64),
            "attention_mask": attention,
            "token_type_ids": np.asarray([entry.type_ids for entry in batch], dtype=np.int64),
        }
        hidden = self.session.run(None, {name: params[name] for name in self.inputs})[0]
        pooled = (hidden * attention[:, :, None]).sum(axis=1) / attention.sum(axis=1)[:, None]
        return np.ascontiguousarray(pooled / np.maximum(np.linalg.norm(pooled, axis=1)[:, None], 1e-9),
                                    dtype=np.float32)


class Knowledge:
    def __init__(self, catalog: Path, models: Path, storage: Path, size: int = 72, overlap: int = 12):
        if not 16 <= size <= 160 or not 0 <= overlap < size:
            raise ValueError("Invalid chunk size or overlap")
        raw = catalog.read_bytes()
        documents = TypeAdapter(list[Document]).validate_json(raw)
        if not 1 <= len(documents) <= 200 or len({item.id for item in documents}) != len(documents):
            raise ValueError("Knowledge catalog must have unique document IDs and at most 200 entries")
        self.entries = [(doc, f"{doc.id}:{doc.version}:{i}", excerpt)
                        for doc in documents for i, excerpt in enumerate(chunks(doc, size, overlap))]
        self.texts = [f"{doc.title} {' '.join(doc.tags)} {excerpt}" for doc, _, excerpt in self.entries]
        self.bm25 = BM25Okapi([tokens(text) for text in self.texts])
        self.version = hashlib.sha256(raw + f":retrieval-v1:{size}:{overlap}".encode()).hexdigest()[:16]
        self.encoder = None
        self.index = None
        self.fallback = "Local embedding assets unavailable"
        if (models / "model.json").is_file():
            try:
                self.enable_semantic(models, storage)
            except Exception as exc:
                self.encoder = self.index = None
                self.fallback = "Semantic initialization failed"
                log.warning("Local semantic retrieval unavailable (%s)", type(exc).__name__)

    def enable_semantic(self, models: Path, storage: Path) -> None:
        import faiss

        faiss.omp_set_num_threads(1)
        encoder = Encoder(models)
        version = hashlib.sha256(f"{self.version}:{encoder.identity}".encode()).hexdigest()[:16]
        storage.mkdir(parents=True, exist_ok=True)
        file = storage / f"{version}.faiss"
        integrity = file.with_suffix(".sha256")
        if file.is_file() and integrity.is_file() and file.stat().st_size < 5_000_000:
            data = file.read_bytes()
            if hashlib.sha256(data).hexdigest() == integrity.read_text():
                index = faiss.deserialize_index(np.frombuffer(data, dtype=np.uint8))
                if index.ntotal == len(self.entries) and index.d == 384:
                    self.index, self.encoder, self.version, self.fallback = index, encoder, version, None
                    return
        index = faiss.IndexFlatIP(384)
        for start in range(0, len(self.texts), 16):
            index.add(encoder.encode(self.texts[start:start + 16]))
        data = faiss.serialize_index(index).tobytes()
        pending = file.with_suffix(".tmp")
        pending.write_bytes(data)
        os.replace(pending, file)
        integrity.write_text(hashlib.sha256(data).hexdigest())
        self.index, self.encoder, self.version, self.fallback = index, encoder, version, None

    def search(self, request: Search) -> SearchResult:
        mode = request.mode if self.encoder else "keyword"
        allowed = {i for i, (doc, _, _) in enumerate(self.entries)
                   if (not request.service or not doc.services or request.service in doc.services)
                   and (not request.tag or request.tag in doc.tags)}
        keyword = self.bm25.get_scores(tokens(request.query))
        lexical = sorted((i for i in allowed if keyword[i] > 0), key=lambda i: (-keyword[i], i))
        semantic = []
        scores = {}
        if mode != "keyword":
            try:
                distances, indices = self.index.search(self.encoder.encode([request.query]), len(self.entries))
                semantic = [int(i) for i in indices[0] if int(i) in allowed]
                scores = {int(i): float(value) for i, value in zip(indices[0], distances[0], strict=True)}
            except (RuntimeError, ValueError):
                mode = "keyword"
        if mode == "hybrid":
            scores = {}
            for ordering in (lexical, semantic):
                for rank, i in enumerate(ordering, 1):
                    scores[i] = scores.get(i, 0) + 1 / (60 + rank)
            ranking = sorted(scores, key=lambda i: (-scores[i], i))
        elif mode == "semantic":
            ranking = semantic
        else:
            ranking = lexical
            scores = {i: float(keyword[i]) for i in lexical}
        hits, seen = [], set()
        for i in ranking:
            doc, key, excerpt = self.entries[i]
            if doc.id not in seen:
                hits.append(Hit(document=doc, chunk_id=key, excerpt=excerpt, score=scores[i]))
                seen.add(doc.id)
            if len(hits) == request.k:
                break
        return SearchResult(requested=request.mode, mode=mode, index_version=self.version,
                            embedding=self.encoder.identity if self.encoder and mode != "keyword" else None,
                            fallback=(self.fallback or "Semantic query failed") if mode != request.mode else None,
                            hits=hits)
