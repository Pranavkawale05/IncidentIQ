# Local hybrid RAG

`runbooks/catalog.json` contains ten original troubleshooting runbooks. Ingestion validates stable IDs, unique entries, title, source, version, allowlisted services, topic tags, body and manual review actions. The distributed tracing and Prometheus entries attribute their supporting documentation without copying passages. [OpenTelemetry traces](https://opentelemetry.io/docs/concepts/signals/traces/) · [Prometheus querying basics](https://prometheus.io/docs/prometheus/latest/querying/basics/)

Each document's body, manual action and recovery check are split into chunks of 72 words with a 12-word overlap by default. The backend accepts `INCIDENTIQ_CHUNK_WORDS` from 16 to 160 and `INCIDENTIQ_CHUNK_OVERLAP` less than the chunk size. Title and tags accompany each chunk for scoring. A service filter includes runbooks for that component and general runbooks. The optional tag filter matches the document metadata exactly.

| Retrieval mode | Ranking signal |
| --- | --- |
| Keyword | BM25 over normalized alphanumeric terms |
| Semantic | Cosine similarity through FAISS `IndexFlatIP` over L2-normalized MiniLM vectors |
| Hybrid | Reciprocal rank fusion, summing `1 / (60 + rank)` for appearances in available keyword and semantic lists |

The CPU encoder uses the pinned ARM64 INT8 ONNX export of `sentence-transformers/all-MiniLM-L6-v2`, attention-mask mean pooling, and 384-dimensional normalized embeddings. ONNX Runtime uses one intra-op and one inter-op thread and caps tokenizer input at 256 tokens. The code avoids the PyTorch runtime, and inference makes no network requests. [Checkpoint and license](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) · [ARM64 ONNX artifact](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/main/onnx)

Fetch the pinned tokenizer and encoder explicitly. The script checks their published revision's captured SHA-256 digests and stores them below the ignored `.incidentiq/ai/models/` directory. The assets occupy roughly 23 MiB.

```sh
python3.11 -m scripts.fetch_embeddings
docker compose restart backend
```

The backend rebuilds BM25 from the validated catalog. It stores a versioned FAISS index and validates its integrity before reuse. Index identity incorporates the corpus, chunk settings, algorithm version, and encoder identity. Top-k responses deduplicate documents and expose the selected chunk ID, version, excerpt and source. Missing encoder files or initialization failures return labelled keyword-only results. Requesting semantic or hybrid without usable embeddings includes a fallback reason.

Historical retrieval is separate from the runbook index. Place a JSON array of up to 25 reviewed, recovered Phase 3 investigation UUIDs in `.incidentiq/ai/history.json`. Search uses incident service overlap and excludes the current case and cases recovered after its creation. An empty allowlist produces no historical hits. Keep evaluation fixtures and held-out archives out of that file. The live demonstration used the earlier Phase 3 smoke investigation, separate from its held-out benchmark.

## Expanded evaluation

Phase 6 uses a separate 14-document catalog with 16 fixed labelled queries. Measurements include the real MiniLM encoder, graded relevance, no-answer queries and an untrusted-document test. The live catalog retains the ten original reviewed runbooks. [Scores and reproduction](FINAL_BENCHMARKS.md#6c-retrieval-and-investigation)
