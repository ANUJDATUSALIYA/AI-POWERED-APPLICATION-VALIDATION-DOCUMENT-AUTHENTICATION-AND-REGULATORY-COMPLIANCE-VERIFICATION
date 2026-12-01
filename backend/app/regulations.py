import re
from functools import lru_cache

from app.config import settings

SOURCE_TITLE = "RBI Master Direction – Know Your Customer (KYC) Direction, 2016"
SOURCE_URL = "https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=11566"

CHUNKS = [
    {
        "id": "rbi-kyc-cdd",
        "title": "Customer due diligence",
        "text": "Regulated entities apply customer due diligence when establishing an account-based relationship and verify identity using permitted documents and processes. Review the current RBI direction and applicable amendments for the exact requirements.",
        "reference": "Customer due diligence (high-level summary)",
    },
    {
        "id": "rbi-kyc-records",
        "title": "Customer identification records",
        "text": "Regulated entities maintain records and customer information in accordance with applicable KYC and record-retention requirements. Verify the current direction for retention periods, access, and reporting obligations.",
        "reference": "Customer identification and record management (high-level summary)",
    },
    {
        "id": "rbi-kyc-ongoing",
        "title": "Ongoing due diligence",
        "text": "Customer due diligence and risk categorisation require ongoing attention. A document check alone does not establish that a customer's profile, relationship, or regulatory obligations are fully compliant.",
        "reference": "Ongoing due diligence (high-level summary)",
    },
]


@lru_cache(maxsize=1)
def _semantic_backend():
    try:
        import chromadb
        from chromadb.config import Settings as ChromaSettings
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RuntimeError(
            "Semantic RAG is enabled but optional dependencies are missing; install backend/requirements-rag.txt."
        ) from exc

    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
    client = chromadb.PersistentClient(
        path=settings.chroma_path,
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    collection = client.get_or_create_collection(
        name="rbi-kyc-reference",
        metadata={"hnsw:space": "cosine"},
    )
    collection.upsert(
        ids=[chunk["id"] for chunk in CHUNKS],
        documents=[chunk["text"] for chunk in CHUNKS],
        embeddings=model.encode([chunk["text"] for chunk in CHUNKS], normalize_embeddings=True).tolist(),
        metadatas=[{"title": chunk["title"], "reference": chunk["reference"]} for chunk in CHUNKS],
    )
    return model, collection


def _tokens(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 2}


def retrieve(query: str, limit: int = 3) -> list[dict[str, str | float]]:
    if settings.rag_backend == "semantic":
        model, collection = _semantic_backend()
        matches = collection.query(
            query_embeddings=[model.encode(query, normalize_embeddings=True).tolist()],
            n_results=min(limit, len(CHUNKS)),
            include=["distances", "metadatas"],
        )
        retrieved = []
        for doc_id, distance, metadata in zip(
            matches["ids"][0], matches["distances"][0], matches["metadatas"][0]
        ):
            chunk = next(item for item in CHUNKS if item["id"] == doc_id)
            retrieved.append({**chunk, "score": round(max(0.0, 1.0 - distance), 2)})
        return retrieved

    query_tokens = _tokens(query)
    ranked = []
    for chunk in CHUNKS:
        words = _tokens(f"{chunk['title']} {chunk['text']}")
        score = len(query_tokens & words) / max(len(query_tokens), 1)
        if score:
            ranked.append({**chunk, "score": round(score, 2)})
    ranked.sort(key=lambda item: float(item["score"]), reverse=True)
    return ranked[:limit]


def retrieval_mode() -> str:
    return settings.rag_backend


def source_catalog() -> list[dict[str, str]]:
    return [
        {
            "title": SOURCE_TITLE,
            "publisher": "Reserve Bank of India",
            "url": SOURCE_URL,
            "updated": "Check the official RBI page for the latest amendments",
            "status": "Reference source",
        }
    ]
