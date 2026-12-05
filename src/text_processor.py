import re

from src.exceptions import ChunkingError
from src.models import DocumentChunk, ExtractedDocument, ExtractedSection

CONTROL_CHARACTERS_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
HORIZONTAL_SPACE_PATTERN = re.compile(r"[ \t\u00a0\u2000-\u200b\ufeff]+")
EXCESS_NEWLINES_PATTERN = re.compile(r"\n{3,}")


def clean_text(raw_text: str) -> str:
    if not raw_text:
        return ""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = CONTROL_CHARACTERS_PATTERN.sub("", normalized)
    normalized = HORIZONTAL_SPACE_PATTERN.sub(" ", normalized)
    cleaned_lines = [line.strip() for line in normalized.split("\n")]
    joined_text = "\n".join(cleaned_lines)
    joined_text = EXCESS_NEWLINES_PATTERN.sub("\n\n", joined_text)
    return joined_text.strip()


def _find_split_position(text: str, start_index: int, target_end: int) -> int:
    minimum_split = start_index + max(1, (target_end - start_index) // 2)
    search_window = text[minimum_split:target_end]

    for separator in ("\n\n", "\n", ". ", "? ", "! ", " "):
        found_offset = search_window.rfind(separator)
        if found_offset != -1:
            candidate = minimum_split + found_offset + len(separator)
            if candidate > start_index:
                return candidate

    return target_end


def _align_overlap_start(text: str, start_index: int, candidate_start: int, split_end: int, chunk_size: int) -> int:
    if candidate_start <= start_index:
        return start_index + 1

    if candidate_start >= len(text):
        return candidate_start

    previous_char = text[candidate_start - 1]
    current_char = text[candidate_start]
    if previous_char.isspace() or current_char.isspace():
        return candidate_start

    lookback_limit = max(start_index + 1, candidate_start - 40)
    for position in range(candidate_start - 1, lookback_limit - 1, -1):
        if text[position].isspace():
            aligned = position + 1
            if aligned > start_index and (split_end - aligned) < chunk_size:
                return aligned
            break

    return candidate_start


def split_text_into_chunks(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    if chunk_size <= 0:
        raise ChunkingError("Chunk size must be greater than zero.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ChunkingError("Chunk overlap must be zero or greater and smaller than chunk size.")

    cleaned_text = clean_text(text)
    if not cleaned_text:
        return []

    text_length = len(cleaned_text)
    if text_length <= chunk_size:
        return [cleaned_text]

    chunks: list[str] = []
    start_index = 0

    while start_index < text_length:
        target_end = min(start_index + chunk_size, text_length)
        if target_end < text_length:
            split_end = _find_split_position(cleaned_text, start_index, target_end)
        else:
            split_end = text_length

        chunk_text = cleaned_text[start_index:split_end].strip()
        if chunk_text:
            chunks.append(chunk_text)

        if split_end >= text_length:
            break

        raw_next_start = max(split_end - chunk_overlap, start_index + 1)
        if chunk_overlap > 0:
            start_index = _align_overlap_start(
                cleaned_text,
                start_index,
                raw_next_start,
                split_end,
                chunk_size,
            )
        else:
            start_index = raw_next_start

    return chunks


def build_document_chunks(
    extracted_document: ExtractedDocument,
    document_id: str,
    uploaded_at: str,
    chunk_size: int,
    chunk_overlap: int,
) -> list[DocumentChunk]:
    pending_chunks: list[tuple[ExtractedSection, str]] = []

    for section in extracted_document.sections:
        section_chunks = split_text_into_chunks(
            section.text,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        for chunk_text in section_chunks:
            pending_chunks.append((section, chunk_text))

    total_chunks = len(pending_chunks)
    if total_chunks == 0:
        raise ChunkingError(
            f"No non-empty text chunks could be produced from '{extracted_document.file_name}'."
        )

    document_chunks: list[DocumentChunk] = []
    for chunk_index, (section, chunk_text) in enumerate(pending_chunks):
        document_chunks.append(
            DocumentChunk(
                chunk_id=f"{document_id}_chunk_{chunk_index}",
                document_id=document_id,
                file_name=extracted_document.file_name,
                file_type=extracted_document.file_type,
                file_hash=extracted_document.file_hash,
                file_size_bytes=extracted_document.file_size_bytes,
                uploaded_at=uploaded_at,
                chunk_index=chunk_index,
                total_chunks=total_chunks,
                source_location=section.source_location,
                page_number=section.page_number,
                text=chunk_text,
            )
        )

    return document_chunks
