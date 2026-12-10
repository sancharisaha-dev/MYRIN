from contextlib import contextmanager
from functools import cached_property
from hashlib import sha256
from pathlib import Path

from semantic import Embedder, SentenceTransformerEmbedder


class IndexUnavailable(RuntimeError):
    pass


@contextmanager
def index_operation(message: str):
    try:
        yield
    except Exception as exc:
        raise IndexUnavailable(message) from exc


class MemoryIndex:
    def __init__(self, path: Path, model: str, embedder: Embedder | None = None):
        self.path = path
        self.model = model
        self.embedder = embedder
        self.name = "memories_" + sha256(model.encode()).hexdigest()[:20]

    @cached_property
    def client(self):
        import chromadb
        from chromadb.config import Settings

        return chromadb.PersistentClient(
            path=str(self.path), settings=Settings(anonymized_telemetry=False)
        )

    @cached_property
    def encoder(self) -> Embedder:
        if self.embedder is not None:
            return self.embedder
        return SentenceTransformerEmbedder(self.model)

    def invalidate(self, ids: list[str]) -> None:
        if not ids or not (self.path / "chroma.sqlite3").is_file():
            return

        with index_operation(
            "Could not update the local vector index. Your changes were not saved."
        ):
            for collection in self.client.list_collections():
                if collection.name.startswith("memories_"):
                    collection.delete(ids=ids)

    def rank(self, query: str, candidates: dict[str, str]) -> list[str]:
        if not candidates:
            return []

        with index_operation(
            "Semantic recall is unavailable. Check the local model and Chroma installation, "
            "or use keyword search."
        ):
            collection = self.client.get_or_create_collection(
                self.name, embedding_function=None
            )
            indexed = set(collection.get(include=[])["ids"])
            missing = [key for key in candidates if key not in indexed]

            for offset in range(0, len(missing), 128):
                batch = missing[offset:offset + 128]
                collection.upsert(
                    ids=batch,
                    embeddings=self.encoder.encode([candidates[key] for key in batch]),
                )

            result = collection.query(
                query_embeddings=self.encoder.encode([query]),
                ids=list(candidates),
                n_results=min(10, len(candidates)),
                include=["distances"],
            )
            return [
                key for key, distance in zip(result["ids"][0], result["distances"][0])
                if distance <= 1.4
            ]