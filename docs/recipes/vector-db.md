# Recipe: vector search

Default: **pgvector inside the existing PostgreSQL**. One database, no extra service.
Switch to Qdrant or Pinecone only if the scope names it or the scale needs it, and record the reason in
`poc/poc_brief.md`.

## Default: pgvector
- docker-compose: use the image `pgvector/pgvector:pg16` instead of `postgres:16` (same user, password, db, volume).
- Enable once per database: `CREATE EXTENSION IF NOT EXISTS vector;` (run it at startup in `app/main.py` or in a
  migration).
- Python: add `pgvector` to `requirements.txt`; use `pgvector.sqlalchemy.Vector(dim)` columns.
- Query with cosine distance (`Model.embedding.cosine_distance(query_vec)`), and add an HNSW or IVFFlat index
  only if the data set is large enough to need one.
- SQLite tests do not support vectors: use the Postgres container for tests that touch embeddings.

## Alternative: Qdrant (local container)
docker-compose service:
```yaml
  qdrant:
    image: qdrant/qdrant
    ports:
      - "6333:6333"
    volumes:
      - qdrantdata:/qdrant/storage
```
Add `qdrantdata:` under `volumes:`. Env vars in `.env.example`:
```
QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=
QDRANT_COLLECTION=poc
```
Add `qdrant-client` to `requirements.txt`, and keep the embedding and retrieval code behind one small module so
the store can be swapped.

## Alternative: Pinecone
Hosted service: add `PINECONE_API_KEY` and `PINECONE_INDEX` to `.env.example`, add the `pinecone` client, and
use the same retrieval module interface. Real client data goes there only after the security blocker is closed.
