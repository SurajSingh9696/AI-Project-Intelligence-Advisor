import logging
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from src.config import AppConfig, ensure_storage_directories
from src.document_extractor import (
    extract_document_from_bytes,
    read_bounded_bytes,
    sanitize_filename,
    validate_file_size,
)
from src.embedding_service import EmbeddingService
from src.exceptions import InvalidFileError
from src.models import ExtractedDocument, IndexedDocumentSummary, IngestionResult
from src.text_processor import build_document_chunks
from src.vector_store import VectorStore

logger = logging.getLogger(__name__)


class DocumentIngestionPipeline:
    def __init__(
        self,
        config: AppConfig,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
    ) -> None:
        self.config = config
        self.embedding_service = embedding_service
        self.vector_store = vector_store
        ensure_storage_directories(self.config)

    def _build_document_id(self, file_hash: str) -> str:
        return f"doc_{file_hash[:16]}"

    def _stored_file_path(self, document_id: str, safe_file_name: str) -> Path:
        return self.config.uploads_dir / f"{document_id}_{safe_file_name}"

    def _notify(self, status_callback: Callable[[str], None] | None, stage_message: str) -> None:
        if status_callback is not None:
            status_callback(stage_message)

    def _persist_uploaded_bytes(
        self, document_id: str, safe_file_name: str, file_bytes: bytes
    ) -> None:
        target_path = self._stored_file_path(document_id, safe_file_name)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(file_bytes)

    def _remove_saved_file(self, document_id: str) -> None:
        if not self.config.uploads_dir.is_dir():
            return
        for saved_path in self.config.uploads_dir.glob(f"{document_id}_*"):
            if saved_path.is_file():
                saved_path.unlink()

    def _ingest_extracted_document(
        self,
        extracted_document: ExtractedDocument,
        raw_bytes: bytes | None,
        reprocess: bool = False,
        replace_same_filename: bool = False,
        status_callback: Callable[[str], None] | None = None,
    ) -> IngestionResult:
        document_id = self._build_document_id(extracted_document.file_hash)
        is_already_indexed = self.vector_store.has_document_hash(extracted_document.file_hash)

        if is_already_indexed and not reprocess:
            existing_id = (
                self.vector_store.get_document_id_by_hash(extracted_document.file_hash)
                or document_id
            )
            return IngestionResult(
                status="skipped_duplicate",
                message=(
                    f"'{extracted_document.file_name}' is already indexed ({existing_id}). "
                    "Skipped duplicate indexing."
                ),
                document_id=existing_id,
                file_name=extracted_document.file_name,
                file_type=extracted_document.file_type,
                chunk_count=0,
                extracted_characters=sum(len(sec.text) for sec in extracted_document.sections),
            )

        existing_chunk_total = self.vector_store.get_total_chunk_count()
        is_incremental = not is_already_indexed and existing_chunk_total > 0

        same_name_ids_to_replace: list[str] = []
        if replace_same_filename and not is_already_indexed:
            same_name_ids_to_replace = [
                existing_id
                for existing_id in self.vector_store.get_document_ids_by_filename(
                    extracted_document.file_name
                )
                if existing_id != document_id
            ]

        self._notify(status_callback, "Cleaning and chunking extracted text...")
        uploaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        document_chunks = build_document_chunks(
            extracted_document=extracted_document,
            document_id=document_id,
            uploaded_at=uploaded_at,
            chunk_size=self.config.chunk_size,
            chunk_overlap=self.config.chunk_overlap,
        )

        self._notify(
            status_callback,
            f"Generating embeddings for {len(document_chunks)} chunk(s)...",
        )
        chunk_embeddings = self.embedding_service.embed_chunks(
            [chunk.text for chunk in document_chunks]
        )

        rollback_snapshots: list[tuple[str, dict]] = []
        if is_already_indexed and reprocess:
            self._notify(status_callback, "Preparing safe replacement for existing vectors...")
            rollback_snapshots.append(
                (document_id, self.vector_store.export_document_snapshot(document_id))
            )
            self.vector_store.delete_document(document_id)

        try:
            self._notify(status_callback, "Saving vectors and metadata to ChromaDB...")
            self.vector_store.add_chunks(document_chunks, chunk_embeddings)

            if raw_bytes is not None:
                self._persist_uploaded_bytes(document_id, extracted_document.file_name, raw_bytes)
        except Exception:
            try:
                self.vector_store.delete_document(document_id)
                for _, snapshot in rollback_snapshots:
                    self.vector_store.restore_document_snapshot(snapshot)
            except Exception:
                logger.exception("Failed restoring previous vector state for '%s'.", document_id)
            raise

        replaced_document_id: str | None = None
        if same_name_ids_to_replace:
            self._notify(
                status_callback,
                f"Removing prior revision(s) of '{extracted_document.file_name}'...",
            )
            for old_doc_id in same_name_ids_to_replace:
                self.vector_store.delete_document(old_doc_id)
                self._remove_saved_file(old_doc_id)
            replaced_document_id = same_name_ids_to_replace[0]

        extracted_characters = sum(len(section.text) for section in extracted_document.sections)
        if is_already_indexed:
            status_value = "reprocessed"
            action_verb = "Reprocessed and updated"
        elif replaced_document_id is not None:
            status_value = "indexed"
            action_verb = "Replaced prior version and indexed"
        elif is_incremental:
            status_value = "indexed"
            action_verb = "Incrementally indexed"
        else:
            status_value = "indexed"
            action_verb = "Indexed"

        return IngestionResult(
            status=status_value,
            message=(
                f"{action_verb} '{extracted_document.file_name}' into "
                f"{len(document_chunks)} chunk(s)."
            ),
            document_id=document_id,
            file_name=extracted_document.file_name,
            file_type=extracted_document.file_type,
            chunk_count=len(document_chunks),
            extracted_characters=extracted_characters,
            is_incremental=is_incremental,
            replaced_document_id=replaced_document_id,
            ingestion_timestamp=uploaded_at,
        )

    def ingest_bytes(
        self,
        file_name: str,
        file_bytes: bytes,
        reprocess: bool = False,
        replace_same_filename: bool = False,
        status_callback: Callable[[str], None] | None = None,
    ) -> IngestionResult:
        self._notify(status_callback, f"Validating and extracting text from '{file_name}'...")
        extracted_document = extract_document_from_bytes(
            file_name=file_name,
            file_bytes=file_bytes,
            max_file_size_mb=self.config.max_file_size_mb,
        )
        return self._ingest_extracted_document(
            extracted_document=extracted_document,
            raw_bytes=file_bytes,
            reprocess=reprocess,
            replace_same_filename=replace_same_filename,
            status_callback=status_callback,
        )

    def ingest_stream(
        self,
        file_name: str,
        file_stream: BinaryIO,
        declared_size_bytes: int | None = None,
        reprocess: bool = False,
        replace_same_filename: bool = False,
        status_callback: Callable[[str], None] | None = None,
    ) -> IngestionResult:
        safe_name = sanitize_filename(file_name)
        if declared_size_bytes is not None:
            validate_file_size(declared_size_bytes, self.config.max_file_size_mb, safe_name)

        self._notify(status_callback, f"Reading '{safe_name}' safely...")
        file_bytes = read_bounded_bytes(file_stream, self.config.max_file_size_mb, safe_name)
        return self.ingest_bytes(
            file_name=safe_name,
            file_bytes=file_bytes,
            reprocess=reprocess,
            replace_same_filename=replace_same_filename,
            status_callback=status_callback,
        )

    def ingest_file_path(
        self,
        file_path: Path,
        reprocess: bool = False,
        replace_same_filename: bool = False,
        status_callback: Callable[[str], None] | None = None,
    ) -> IngestionResult:
        if not file_path.is_file():
            raise InvalidFileError(f"File '{file_path.name}' does not exist.")

        safe_name = sanitize_filename(file_path.name)
        file_size_bytes = file_path.stat().st_size
        validate_file_size(file_size_bytes, self.config.max_file_size_mb, safe_name)

        with file_path.open("rb") as file_handle:
            return self.ingest_stream(
                file_name=safe_name,
                file_stream=file_handle,
                declared_size_bytes=file_size_bytes,
                reprocess=reprocess,
                replace_same_filename=replace_same_filename,
                status_callback=status_callback,
            )

    def reprocess_document(
        self,
        document_id: str,
        status_callback: Callable[[str], None] | None = None,
    ) -> IngestionResult:
        matching_files = [
            path
            for path in self.config.uploads_dir.glob(f"{document_id}_*")
            if path.is_file()
        ]
        if not matching_files:
            raise InvalidFileError(
                "Saved source file for this document is no longer available locally. "
                "Please upload the file again with 'Reprocess existing documents' enabled."
            )

        saved_path = matching_files[0]
        original_file_name = saved_path.name.removeprefix(f"{document_id}_")
        file_bytes = saved_path.read_bytes()

        self._notify(status_callback, f"Re-extracting '{original_file_name}'...")
        extracted_document = extract_document_from_bytes(
            file_name=original_file_name,
            file_bytes=file_bytes,
            max_file_size_mb=self.config.max_file_size_mb,
        )
        return self._ingest_extracted_document(
            extracted_document=extracted_document,
            raw_bytes=None,
            reprocess=True,
            status_callback=status_callback,
        )

    def delete_document(self, document_id: str) -> int:
        deleted_chunks = self.vector_store.delete_document(document_id)
        self._remove_saved_file(document_id)
        return deleted_chunks

    def list_indexed_documents(self) -> list[IndexedDocumentSummary]:
        return self.vector_store.list_documents(uploads_dir=self.config.uploads_dir)
