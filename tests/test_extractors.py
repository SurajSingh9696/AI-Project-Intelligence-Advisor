import io
import zipfile
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from src.document_extractor import (
    extract_document_from_bytes,
    extract_document_from_path,
    read_bounded_bytes,
    sanitize_filename,
)
from src.exceptions import (
    DocumentExtractionError,
    InvalidFileError,
    UnsupportedFileTypeError,
)
from tests.conftest import (
    build_blank_pdf_bytes,
    build_sample_docx_bytes,
    build_sample_pdf_bytes,
)


def test_pdf_extraction_preserves_multipage_content() -> None:
    pdf_bytes = build_sample_pdf_bytes(
        [
            "Project Phoenix Charter: Cloud migration starts in Q1.",
            "Schedule Risk: Vendor API readiness could slip by three weeks.",
        ]
    )

    extracted = extract_document_from_bytes("project_charter.pdf", pdf_bytes)

    assert extracted.file_name == "project_charter.pdf"
    assert extracted.file_type == "PDF"
    assert len(extracted.sections) == 2
    assert extracted.sections[0].page_number == 1
    assert extracted.sections[0].source_location == "Page 1"
    assert "Project Phoenix Charter" in extracted.sections[0].text
    assert extracted.sections[1].page_number == 2
    assert extracted.sections[1].source_location == "Page 2"
    assert "Vendor API readiness" in extracted.sections[1].text


def test_pdf_without_extractable_text_raises_clear_error() -> None:
    blank_pdf = build_blank_pdf_bytes()

    with pytest.raises(DocumentExtractionError, match="scanned or image-only"):
        extract_document_from_bytes("scanned_notes.pdf", blank_pdf)


def test_corrupted_pdf_raises_extraction_error() -> None:
    corrupted_pdf = b"%PDF-1.4\ncorrupted-object-stream-without-eof"

    with pytest.raises(DocumentExtractionError, match="Could not read PDF"):
        extract_document_from_bytes("broken.pdf", corrupted_pdf)


def test_spoofed_pdf_extension_is_rejected() -> None:
    fake_pdf = b"This is plain text pretending to be a PDF file."

    with pytest.raises(DocumentExtractionError, match="not a valid PDF"):
        extract_document_from_bytes("fake.pdf", fake_pdf)


def test_docx_extraction_reads_paragraphs_headings_and_tables() -> None:
    docx_bytes = build_sample_docx_bytes(
        heading="Budget Overview",
        paragraphs=["Initial cloud infrastructure budget is 120000 USD."],
        table_rows=[
            ["Workstream", "Owner", "Risk"],
            ["Data Pipeline", "Aarav", "Medium"],
        ],
    )

    extracted = extract_document_from_bytes("budget_plan.docx", docx_bytes)
    combined_text = "\n".join(section.text for section in extracted.sections)

    assert extracted.file_type == "DOCX"
    assert "Budget Overview" in combined_text
    assert "120000 USD" in combined_text
    assert "Data Pipeline | Aarav | Medium" in combined_text
    assert extracted.sections[0].source_location == "Section: Budget Overview"


def test_invalid_docx_and_plain_zip_are_rejected() -> None:
    with pytest.raises(DocumentExtractionError, match="not a valid Word"):
        extract_document_from_bytes("not_word.docx", b"plain text content")

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w") as archive:
        archive.writestr("notes.txt", "hello")

    with pytest.raises(DocumentExtractionError, match="not a valid DOCX document"):
        extract_document_from_bytes("wrong_zip.docx", zip_buffer.getvalue())


def test_csv_extraction_preserves_columns_empty_cells_and_ragged_rows() -> None:
    csv_content = (
        "Risk ID,Category,Mitigation,Owner\n"
        "R-01,Schedule,Add two sprint buffers,Maya\n"
        'R-02,,Monitor 24" display latency,Karan,Escalated\n'
        ",,,\n"
    ).encode("utf-8")

    extracted = extract_document_from_bytes("risk_register.csv", csv_content)

    assert extracted.file_type == "CSV"
    assert len(extracted.sections) == 1
    text = extracted.sections[0].text
    assert extracted.sections[0].source_location == "Rows 1-2"
    assert "Row 1: Risk ID: R-01 | Category: Schedule | Mitigation: Add two sprint buffers | Owner: Maya" in text
    assert 'Row 2: Risk ID: R-02 | Mitigation: Monitor 24" display latency | Owner: Karan | Column 5: Escalated' in text


def test_malformed_and_header_only_csv_raise_errors() -> None:
    malformed_csv = b'Risk ID,Description\nR-01,"Unclosed quote text'
    with pytest.raises(DocumentExtractionError, match="malformed"):
        extract_document_from_bytes("bad_quotes.csv", malformed_csv)

    header_only_csv = b"Risk ID,Category,Owner\n"
    with pytest.raises(DocumentExtractionError, match="no data rows"):
        extract_document_from_bytes("only_headers.csv", header_only_csv)


def test_txt_extraction_handles_multiple_encodings_and_rejects_binary() -> None:
    cp1252_text = "Project budget note \u2013 phase 1 contingency.".encode("cp1252")
    extracted_cp1252 = extract_document_from_bytes("notes_cp1252.txt", cp1252_text)
    assert "phase 1 contingency" in extracted_cp1252.sections[0].text

    utf16_text = "Milestone 1 architecture decision record.".encode("utf-16")
    extracted_utf16 = extract_document_from_bytes("notes_utf16.txt", utf16_text)
    assert "architecture decision record" in extracted_utf16.sections[0].text

    utf32_text = "UTF-32 encoded deployment checklist.".encode("utf-32")
    extracted_utf32 = extract_document_from_bytes("notes_utf32.txt", utf32_text)
    assert "deployment checklist" in extracted_utf32.sections[0].text

    binary_payload = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    with pytest.raises(DocumentExtractionError, match="binary"):
        extract_document_from_bytes("image_as_text.txt", binary_payload)


def test_encrypted_pdf_raises_clear_error() -> None:
    sample_pdf = build_sample_pdf_bytes(["Confidential project timeline."])
    reader = PdfReader(io.BytesIO(sample_pdf))
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)
    writer.encrypt("secret_pass")
    encrypted_stream = io.BytesIO()
    writer.write(encrypted_stream)

    with pytest.raises(DocumentExtractionError, match="password-protected"):
        extract_document_from_bytes("locked.pdf", encrypted_stream.getvalue())


def test_extract_document_from_path_reads_disk_file_and_rejects_missing(
    tmp_path: Path,
) -> None:
    sample_path = tmp_path / "kickoff_notes.txt"
    sample_path.write_text("Kickoff confirmed for Monday morning.", encoding="utf-8")

    extracted = extract_document_from_path(sample_path)
    assert extracted.file_name == "kickoff_notes.txt"
    assert "Kickoff confirmed" in extracted.sections[0].text

    with pytest.raises(InvalidFileError, match="does not exist"):
        extract_document_from_path(tmp_path / "missing.txt")


def test_unsupported_extension_is_rejected() -> None:
    with pytest.raises(UnsupportedFileTypeError, match="Unsupported file type"):
        extract_document_from_bytes("architecture.json", b'{"key": "value"}')


def test_empty_and_oversized_files_are_rejected() -> None:
    with pytest.raises(InvalidFileError, match="empty"):
        extract_document_from_bytes("empty.txt", b"")

    with pytest.raises(DocumentExtractionError, match="whitespace"):
        extract_document_from_bytes("blank.txt", b"   \n\t  ")

    oversized_stream = io.BytesIO(b"a" * (2 * 1024 * 1024))
    with pytest.raises(InvalidFileError, match="exceeds the maximum allowed size"):
        read_bounded_bytes(oversized_stream, max_file_size_mb=1, file_name="huge.txt")


def test_sanitize_filename_strips_directory_components() -> None:
    assert sanitize_filename("../../secret/project_notes.txt") == "project_notes.txt"
