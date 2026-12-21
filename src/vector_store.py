import logging
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings

from src.exceptions import VectorStoreError
from src.models import DocumentChunk, IndexedDocumentSummary

logger = logging.getLogger(__name__)
UPSERT_BATCH_SIZE = 100


class VectorStore:
    def __init__(self, vector_store_dir: Path, collection_name: str) -> None:
        if not collection_name or not collection_name.strip():
            raise VectorStoreError("Vector store collection name cannot be empty.")
        self.vector_store_dir = vector_store_dir
        self.collection_name = collection_name.strip()
        self._client = self._create_client()
        self._collection = self._get_or_create_collection()

    def _create_client(self) -> chromadb.ClientAPI:
        try:
            self.vector_store_dir.mkdir(parents=True, exist_ok=True)
            return chromadb.PersistentClient(
                path=str(self.vector_store_dir),
                settings=Settings(anonymized_telemetry=False),
            )
        except Exception as error:
            logger.exception("Failed to initialize persistent ChromaDB client.")
            raise VectorStoreError(
                "Could not open the persistent local vector database."
            ) from error

    def _get_or_create_collection(self) -> chromadb.Collection:
        try:
            return self._client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
        except Exception as error:
            logger.exception("Failed to access ChromaDB collection '%s'.", self.collection_name)
            raise VectorStoreError(
                f"Could not open vector collection '{self.collection_name}'."
            ) from error

    def has_document_hash(self, file_hash: str) -> bool:
        try:
            result = self._collection.get(
                where={"file_hash": file_hash},
                limit=1,
                include=[],
            )
            return len(result.get("ids", [])) > 0
        except Exception as error:
            logger.exception("Failed checking duplicate document hash.")
            raise VectorStoreError("Could not check existing documents in the vector store.") from error

    def get_document_id_by_hash(self, file_hash: str) -> str | None:
        try:
            result = self._collection.get(
                where={"file_hash": file_hash},
                limit=1,
                include=["metadatas"],
            )
            metadatas = result.get("metadatas") or []
            if metadatas and metadatas[0] is not None:
                return str(metadatas[0].get("document_id", ""))
            return None
        except Exception as error:
            logger.exception("Failed looking up document ID by hash.")
            raise VectorStoreError("Could not look up existing document metadata.") from error

    def get_document_ids_by_filename(self, file_name: str) -> list[str]:
        try:
            result = self._collection.get(
                where={"file_name": file_name},
                include=["metadatas"],
            )
            metadatas = result.get("metadatas") or []
            doc_ids = {
                str(meta.get("document_id", "")).strip()
                for meta in metadatas
                if meta and str(meta.get("document_id", "")).strip()
            }
            return sorted(doc_ids)
        except Exception as error:
            logger.exception("Failed looking up document IDs for '%s'.", file_name)
            raise VectorStoreError("Could not look up existing document metadata.") from error

    def export_document_snapshot(self, document_id: str) -> dict[str, Any]:
        try:
            result = self._collection.get(
                where={"document_id": document_id},
                include=["documents", "embeddings", "metadatas"],
            )
            raw_ids = result.get("ids")
            raw_docs = result.get("documents")
            raw_embeddings = result.get("embeddings")
            raw_metas = result.get("metadatas")
            return {
                "ids": list(raw_ids) if raw_ids is not None else [],
                "documents": list(raw_docs) if raw_docs is not None else [],
                "embeddings": (
                    [[float(value) for value in emb] for emb in raw_embeddings]
                    if raw_embeddings is not None
                    else []
                ),
                "metadatas": list(raw_metas) if raw_metas is not None else [],
            }
        except Exception as error:
            logger.exception("Failed snapshotting document '%s'.", document_id)
            raise VectorStoreError("Could not prepare rollback snapshot from vector store.") from error

    def restore_document_snapshot(self, snapshot: dict[str, Any]) -> None:
        ids = snapshot.get("ids") or []
        if not ids:
            return
        try:
            for start in range(0, len(ids), UPSERT_BATCH_SIZE):
                end = start + UPSERT_BATCH_SIZE
                self._collection.upsert(
                    ids=ids[start:end],
                    documents=(snapshot.get("documents") or [])[start:end],
                    embeddings=(snapshot.get("embeddings") or [])[start:end],
                    metadatas=(snapshot.get("metadatas") or [])[start:end],
                )
        except Exception as error:
            logger.exception("Failed restoring vector snapshot during rollback.")
            raise VectorStoreError("Could not restore previous vectors after failure.") from error

    def add_chunks(
        self,
        document_chunks: list[DocumentChunk],
        chunk_embeddings: list[list[float]],
    ) -> None:
        if not document_chunks:
            raise VectorStoreError("Cannot store an empty list of document chunks.")
        if len(document_chunks) != len(chunk_embeddings):
            raise VectorStoreError("Chunk count does not match embedding count.")

        ids: list[str] = []
        documents: list[str] = []
        embeddings: list[list[float]] = []
        metadatas: list[dict[str, Any]] = []

        for chunk, embedding in zip(document_chunks, chunk_embeddings):
            metadata: dict[str, Any] = {
                "document_id": chunk.document_id,
                "file_name": chunk.file_name,
                "file_type": chunk.file_type,
                "file_hash": chunk.file_hash,
                "file_size_bytes": int(chunk.file_size_bytes),
                "uploaded_at": chunk.uploaded_at,
                "chunk_index": int(chunk.chunk_index),
                "total_chunks": int(chunk.total_chunks),
                "source_location": chunk.source_location,
            }
            if chunk.page_number is not None:
                metadata["page_number"] = int(chunk.page_number)

            ids.append(chunk.chunk_id)
            documents.append(chunk.text)
            embeddings.append(embedding)
            metadatas.append(metadata)

        upserted_ids: list[str] = []
        try:
            for start in range(0, len(ids), UPSERT_BATCH_SIZE):
                end = start + UPSERT_BATCH_SIZE
                batch_ids = ids[start:end]
                self._collection.upsert(
                    ids=batch_ids,
                    documents=documents[start:end],
                    embeddings=embeddings[start:end],
                    metadatas=metadatas[start:end],
                )
                upserted_ids.extend(batch_ids)
        except Exception as error:
            if upserted_ids:
                try:
                    self._collection.delete(ids=upserted_ids)
                except Exception:
                    logger.exception("Failed rolling back partial vector batch upsert.")
            logger.exception("Failed storing chunks in ChromaDB.")
            raise VectorStoreError(
                "Could not save document embeddings to the vector database."
            ) from error

    def delete_document(self, document_id: str) -> int:
        try:
            existing = self._collection.get(
                where={"document_id": document_id},
                include=[],
            )
            existing_ids = existing.get("ids") or []
            if not existing_ids:
                return 0
            self._collection.delete(where={"document_id": document_id})
            return len(existing_ids)
        except Exception as error:
            logger.exception("Failed deleting document '%s' from ChromaDB.", document_id)
            raise VectorStoreError(
                f"Could not delete document '{document_id}' from the vector database."
            ) from error

    def get_total_chunk_count(self) -> int:
        try:
            return int(self._collection.count())
        except Exception as error:
            logger.exception("Failed counting chunks in ChromaDB.")
            raise VectorStoreError("Could not query vector store chunk count.") from error

    def list_documents(self, uploads_dir: Path | None = None) -> list[IndexedDocumentSummary]:
        try:
            records = self._collection.get(include=["metadatas"])
        except Exception as error:
            logger.exception("Failed listing indexed documents from ChromaDB.")
            raise VectorStoreError("Could not read indexed documents from the vector store.") from error

        metadatas = records.get("metadatas") or []
        grouped: dict[str, dict[str, Any]] = {}

        for metadata in metadatas:
            if not metadata:
                continue
            document_id = str(metadata.get("document_id", ""))
            if not document_id:
                continue
            if document_id not in grouped:
                grouped[document_id] = {
                    "document_id": document_id,
                    "file_name": str(metadata.get("file_name", "Unknown")),
                    "file_type": str(metadata.get("file_type", "UNKNOWN")),
                    "file_hash": str(metadata.get("file_hash", "")),
                    "file_size_bytes": int(metadata.get("file_size_bytes", 0)),
                    "uploaded_at": str(metadata.get("uploaded_at", "")),
                    "chunk_count": 0,
                }
            grouped[document_id]["chunk_count"] += 1

        summaries: list[IndexedDocumentSummary] = []
        for entry in grouped.values():
            has_saved_file = False
            if uploads_dir is not None and uploads_dir.is_dir():
                matching_files = list(uploads_dir.glob(f"{entry['document_id']}_*"))
                has_saved_file = any(path.is_file() for path in matching_files)

            summaries.append(
                IndexedDocumentSummary(
                    document_id=entry["document_id"],
                    file_name=entry["file_name"],
                    file_type=entry["file_type"],
                    file_hash=entry["file_hash"],
                    file_size_bytes=entry["file_size_bytes"],
                    uploaded_at=entry["uploaded_at"],
                    chunk_count=entry["chunk_count"],
                    has_saved_file=has_saved_file,
                )
            )

        summaries.sort(key=lambda item: item.uploaded_at, reverse=True)
        return summaries

    def query_similar(
        self,
        query_embedding: list[float],
        top_k: int,
        document_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if top_k <= 0:
            raise VectorStoreError("top_k must be greater than zero.")
        if not query_embedding:
            raise VectorStoreError("Query embedding cannot be empty.")

        try:
            if document_id:
                matching = self._collection.get(
                    where={"document_id": document_id},
                    include=[],
                )
                available_count = len(matching.get("ids") or [])
                where_filter: dict[str, Any] | None = {"document_id": document_id}
            else:
                available_count = self._collection.count()
                where_filter = None

            if available_count == 0:
                return []

            n_results = min(top_k, available_count)
            query_result = self._collection.query(
                query_embeddings=[query_embedding],
                n_results=n_results,
                where=where_filter,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as error:
            logger.exception("Failed running similarity search in ChromaDB.")
            raise VectorStoreError("Similarity search failed in the vector database.") from error

        result_ids = (query_result.get("ids") or [[]])[0]
        result_docs = (query_result.get("documents") or [[]])[0]
        result_metas = (query_result.get("metadatas") or [[]])[0]
        result_distances = (query_result.get("distances") or [[]])[0]

        matches: list[dict[str, Any]] = []
        for chunk_id, chunk_text, metadata, distance in zip(
            result_ids, result_docs, result_metas, result_distances
        ):
            matches.append(
                {
                    "chunk_id": chunk_id,
                    "text": chunk_text or "",
                    "metadata": metadata or {},
                    "distance": float(distance),
                }
            )

        return matches
