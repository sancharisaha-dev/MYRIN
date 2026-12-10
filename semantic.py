from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

from config import Settings


class Embedder(Protocol):
    def encode(self, texts: list[str]) -> list[list[float]]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name, device="cpu", trust_remote_code=False)

    def encode(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(
            texts, normalize_embeddings=True, show_progress_bar=False
        ).tolist()


class ChromaIndex:
    def __init__(self, path: Path, collection: str, embedder: Embedder):
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        self.embedder = embedder
        self.client = chromadb.PersistentClient(
            path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
        )
        self.collection = self.client.get_or_create_collection(
            name=collection, embedding_function=None
        )

    def upsert(self, ids: list[str], texts: list[str]) -> None:
        self.collection.upsert(ids=ids, embeddings=self.embedder.encode(texts))

    def search(self, query: str, limit: int = 3) -> list[str]:
        if not query.strip() or limit < 1 or self.collection.count() == 0:
            return []

        results = self.collection.query(
            query_embeddings=self.embedder.encode([query]),
            n_results=limit,
            include=[],
        )
        return results["ids"][0]


if __name__ == "__main__":
    settings = Settings()

    print("Loading embedding model...")
    embedder = SentenceTransformerEmbedder(settings.twin_embedding_model)

    path = settings.twin_data_dir / "semantic-probe"
    path.mkdir(parents=True, exist_ok=True)

    print("Testing ChromaDB semantic search...")
    index = ChromaIndex(path, "connectivity_probe", embedder)
    index.upsert(
        ["cycling", "cooking"],
        [
            "A bicycle helmet protects a cyclist's head.",
            "To make soup, simmer vegetables.",
        ],
    )

    reopened = ChromaIndex(path, "connectivity_probe", embedder)
    matches = reopened.search("head protection for bicycle riders", limit=1)
    print(f"Search results: {matches}")

    if matches != ["cycling"]:
        raise SystemExit(f"Unexpected semantic match: {matches}")

    print("Local embedding and Chroma search passed.")