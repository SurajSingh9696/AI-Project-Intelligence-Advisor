import pytest

from src.exceptions import ChunkingError
from src.models import ExtractedDocument, ExtractedSection
from src.text_processor import build_document_chunks, clean_text, split_text_into_chunks


def test_clean_text_normalizes_whitespace_and_control_chars() -> None:
    raw_text = "  Project   Scope\r\n\r\n\r\n\r\nRisk:\tHigh\x00   impact.  \n  Next line.  "

    cleaned = clean_text(raw_text)

    assert cleaned == "Project Scope\n\nRisk: High impact.\nNext line."


def test_short_text_produces_single_chunk() -> None:
    chunks = split_text_into_chunks(
        "Short project milestone summary.",
        chunk_size=200,
        chunk_overlap=40,
    )

    assert chunks == ["Short project milestone summary."]


def test_long_text_chunks_respect_size_and_contain_no_empty_chunks() -> None:
    sentences = [
        f"Milestone update {index}: Vendor integration deliverables must pass security review before rollout."
        for index in range(1, 16)
    ]
    long_text = "\n\n".join(sentences)

    chunks = split_text_into_chunks(long_text, chunk_size=220, chunk_overlap=50)

    assert len(chunks) > 2
    assert all(chunk.strip() for chunk in chunks)
    assert all(len(chunk) <= 220 for chunk in chunks)


def test_chunk_overlap_preserves_context_across_adjacent_chunks() -> None:
    paragraph = " ".join(f"word{i}" for i in range(1, 90))

    chunks = split_text_into_chunks(paragraph, chunk_size=150, chunk_overlap=45)

    assert len(chunks) >= 3
    for previous_chunk, next_chunk in zip(chunks, chunks[1:]):
        tail_words = set(previous_chunk.split()[-5:])
        head_words = set(next_chunk.split()[:10])
        assert tail_words & head_words


def test_invalid_chunking_configuration_raises_error() -> None:
    with pytest.raises(ChunkingError):
        split_text_into_chunks("Valid text.", chunk_size=0, chunk_overlap=0)

    with pytest.raises(ChunkingError):
        split_text_into_chunks("Valid text.", chunk_size=100, chunk_overlap=100)


def test_build_document_chunks_preserves_sequence_and_metadata() -> None:
    extracted = ExtractedDocument(
        file_name="status_report.pdf",
        file_type="PDF",
        file_hash="abc123def456",
        file_size_bytes=2048,
        sections=[
            ExtractedSection(
                text=" ".join(f"alpha{i}" for i in range(40)),
                source_location="Page 1",
                page_number=1,
            ),
            ExtractedSection(
                text=" ".join(f"beta{i}" for i in range(40)),
                source_location="Page 2",
                page_number=2,
            ),
        ],
    )

    document_chunks = build_document_chunks(
        extracted_document=extracted,
        document_id="doc_abc123",
        uploaded_at="2026-12-05T10:00:00+00:00",
        chunk_size=140,
        chunk_overlap=30,
    )

    assert len(document_chunks) >= 4
    assert [chunk.chunk_index for chunk in document_chunks] == list(range(len(document_chunks)))
    assert all(chunk.total_chunks == len(document_chunks) for chunk in document_chunks)
    assert document_chunks[0].page_number == 1
    assert document_chunks[0].source_location == "Page 1"
    assert document_chunks[-1].page_number == 2
    assert document_chunks[-1].source_location == "Page 2"
    assert all(chunk.document_id == "doc_abc123" for chunk in document_chunks)
    assert all(chunk.file_name == "status_report.pdf" for chunk in document_chunks)
