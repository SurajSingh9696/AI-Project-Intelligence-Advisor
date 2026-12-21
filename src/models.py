from dataclasses import dataclass


@dataclass(frozen=True)
class ExtractedSection:
    text: str
    source_location: str
    page_number: int | None = None


@dataclass(frozen=True)
class ExtractedDocument:
    file_name: str
    file_type: str
    file_hash: str
    file_size_bytes: int
    sections: list[ExtractedSection]


@dataclass(frozen=True)
class DocumentChunk:
    chunk_id: str
    document_id: str
    file_name: str
    file_type: str
    file_hash: str
    file_size_bytes: int
    uploaded_at: str
    chunk_index: int
    total_chunks: int
    source_location: str
    page_number: int | None
    text: str


@dataclass(frozen=True)
class IndexedDocumentSummary:
    document_id: str
    file_name: str
    file_type: str
    file_hash: str
    file_size_bytes: int
    uploaded_at: str
    chunk_count: int
    has_saved_file: bool


@dataclass(frozen=True)
class IngestionResult:
    status: str
    message: str
    document_id: str
    file_name: str
    file_type: str
    chunk_count: int
    extracted_characters: int
    is_incremental: bool = False
    replaced_document_id: str | None = None
    ingestion_timestamp: str = ""


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    document_id: str
    file_name: str
    file_type: str
    source_location: str
    page_number: int | None
    chunk_index: int
    total_chunks: int
    text: str
    cosine_distance: float
    similarity_score: float


@dataclass(frozen=True)
class SearchResponse:
    search_query: str
    retrieved_chunks: list[RetrievedChunk]
    total_candidates_checked: int
    message: str
