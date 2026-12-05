import logging
import os
from collections.abc import Sequence
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from fastembed import TextEmbedding

from src.exceptions import EmbeddingError

logger = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(self, model_name: str, cache_dir: Path | None = None) -> None:
        if not model_name or not model_name.strip():
            raise EmbeddingError("Embedding model name cannot be empty.")
        self.model_name = model_name.strip()
        self.cache_dir = cache_dir
        self._embedding_model: TextEmbedding | None = None

    def _get_model(self) -> TextEmbedding:
        if self._embedding_model is not None:
            return self._embedding_model

        try:
            cache_path = str(self.cache_dir) if self.cache_dir is not None else None
            if self.cache_dir is not None:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
            self._embedding_model = TextEmbedding(
                model_name=self.model_name,
                cache_dir=cache_path,
            )
        except Exception as error:
            logger.exception("Failed to initialize embedding model '%s'.", self.model_name)
            raise EmbeddingError(
                f"Could not initialize embedding model '{self.model_name}'. "
                "Verify the model name and ensure the model weights can be loaded locally or downloaded."
            ) from error

        return self._embedding_model

    def embed_chunks(self, chunk_texts: Sequence[str], batch_size: int = 32) -> list[list[float]]:
        if not chunk_texts:
            raise EmbeddingError("Cannot generate embeddings for an empty chunk list.")

        cleaned_inputs: list[str] = []
        for index, text in enumerate(chunk_texts):
            stripped = text.strip()
            if not stripped:
                raise EmbeddingError(
                    f"Cannot generate an embedding for empty chunk at index {index}."
                )
            cleaned_inputs.append(stripped)

        embedding_model = self._get_model()
        try:
            raw_vectors = list(
                embedding_model.passage_embed(cleaned_inputs, batch_size=batch_size)
            )
        except Exception as error:
            logger.exception("Failed while generating chunk embeddings.")
            raise EmbeddingError(
                "Failed to generate embeddings for the document chunks."
            ) from error

        vectors = [vector.tolist() for vector in raw_vectors]
        if len(vectors) != len(cleaned_inputs):
            raise EmbeddingError(
                "Embedding count mismatch between input chunks and generated vectors."
            )
        if not vectors[0]:
            raise EmbeddingError("Generated embedding vectors are empty.")

        return vectors

    def embed_query(self, search_query: str) -> list[float]:
        cleaned_query = search_query.strip()
        if not cleaned_query:
            raise EmbeddingError("Cannot generate an embedding for an empty search query.")

        embedding_model = self._get_model()
        try:
            raw_vectors = list(embedding_model.query_embed([cleaned_query]))
        except Exception as error:
            logger.exception("Failed while generating query embedding.")
            raise EmbeddingError("Failed to generate an embedding for the search query.") from error

        if not raw_vectors:
            raise EmbeddingError("Embedding model returned no vector for the search query.")

        query_vector = raw_vectors[0].tolist()
        if not query_vector:
            raise EmbeddingError("Generated query embedding vector is empty.")
        return query_vector
