import logging

from src.config import AppConfig
from src.embedding_service import EmbeddingService
from src.exceptions import EmbeddingError, RetrievalError, VectorStoreError
from src.models import RetrievedChunk, SearchResponse
from src.vector_store import VectorStore

logger = logging.getLogger(__name__)


class RetrievalService:
    def __init__(
        self,
        config: AppConfig,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
    ) -> None:
        self.config = config
        self.embedding_service = embedding_service
        self.vector_store = vector_store

    def search(
        self,
        search_query: str,
        top_k: int | None = None,
        min_similarity_threshold: float | None = None,
        document_id: str | None = None,
    ) -> SearchResponse:
        cleaned_query = search_query.strip()
        if not cleaned_query:
            raise RetrievalError("Please enter a search query before searching.")

        effective_top_k = top_k if top_k is not None else self.config.default_top_k
        if effective_top_k <= 0:
            raise RetrievalError("Top-K result count must be greater than zero.")

        effective_threshold = (
            min_similarity_threshold
            if min_similarity_threshold is not None
            else self.config.min_similarity_threshold
        )
        if effective_threshold < -1.0 or effective_threshold > 1.0:
            raise RetrievalError("Minimum similarity threshold must be between -1.0 and 1.0.")

        total_stored_chunks = self.vector_store.get_total_chunk_count()
        if total_stored_chunks == 0:
            return SearchResponse(
                search_query=cleaned_query,
                retrieved_chunks=[],
                total_candidates_checked=0,
                message="No documents are indexed yet. Upload and index documents first.",
            )

        try:
            query_embedding = self.embedding_service.embed_query(cleaned_query)
            raw_matches = self.vector_store.query_similar(
                query_embedding=query_embedding,
                top_k=effective_top_k,
                document_id=document_id,
            )
        except (EmbeddingError, VectorStoreError) as error:
            logger.exception("Retrieval failed for query.")
            raise RetrievalError(str(error)) from error

        if not raw_matches:
            return SearchResponse(
                search_query=cleaned_query,
                retrieved_chunks=[],
                total_candidates_checked=0,
                message="No matching chunks were found in the selected document scope.",
            )

        retrieved_chunks: list[RetrievedChunk] = []
        for match in raw_matches:
            cosine_distance = float(match["distance"])
            similarity_score = 1.0 - cosine_distance
            if similarity_score < effective_threshold:
                continue

            metadata = match["metadata"]
            raw_page = metadata.get("page_number")
            page_number = int(raw_page) if raw_page is not None else None

            retrieved_chunks.append(
                RetrievedChunk(
                    chunk_id=str(match["chunk_id"]),
                    document_id=str(metadata.get("document_id", "")),
                    file_name=str(metadata.get("file_name", "Unknown")),
                    file_type=str(metadata.get("file_type", "UNKNOWN")),
                    source_location=str(metadata.get("source_location", "Document")),
                    page_number=page_number,
                    chunk_index=int(metadata.get("chunk_index", 0)),
                    total_chunks=int(metadata.get("total_chunks", 0)),
                    text=str(match["text"]),
                    cosine_distance=cosine_distance,
                    similarity_score=similarity_score,
                )
            )

        retrieved_chunks.sort(key=lambda item: item.cosine_distance)

        if not retrieved_chunks:
            return SearchResponse(
                search_query=cleaned_query,
                retrieved_chunks=[],
                total_candidates_checked=len(raw_matches),
                message=(
                    f"No relevant chunks met the minimum similarity threshold ({effective_threshold:.2f}). "
                    "Try rephrasing your query or lowering the similarity threshold."
                ),
            )

        return SearchResponse(
            search_query=cleaned_query,
            retrieved_chunks=retrieved_chunks,
            total_candidates_checked=len(raw_matches),
            message=f"Found {len(retrieved_chunks)} relevant chunk(s).",
        )
