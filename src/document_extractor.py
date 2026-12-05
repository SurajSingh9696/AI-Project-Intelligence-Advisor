import csv
import hashlib
import io
import re
import zipfile
from pathlib import Path
from typing import BinaryIO

from docx import Document as DocxDocument
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from src.config import SUPPORTED_FILE_EXTENSIONS
from src.exceptions import (
    DocumentExtractionError,
    InvalidFileError,
    UnsupportedFileTypeError,
)
from src.models import ExtractedDocument, ExtractedSection

CSV_SECTION_ROW_BATCH_SIZE = 20
READ_CHUNK_SIZE_BYTES = 1024 * 1024
UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._ -]+")
BINARY_MAGIC_PREFIXES = (
    b"%PDF-",
    b"PK\x03\x04",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"MZ",
    b"\x7fELF",
)
UTF32_BOM_PREFIXES = (
    b"\x00\x00\xfe\xff",
    b"\xff\xfe\x00\x00",
)
UTF16_BOM_PREFIXES = (
    b"\xff\xfe",
    b"\xfe\xff",
)
UTF_BOM_PREFIXES = UTF32_BOM_PREFIXES + UTF16_BOM_PREFIXES


def sanitize_filename(original_name: str) -> str:
    base_name = Path(original_name).name.strip()
    if not base_name:
        raise InvalidFileError("Uploaded file name is missing.")
    cleaned_name = UNSAFE_FILENAME_CHARS.sub("_", base_name)
    cleaned_name = re.sub(r"\s+", " ", cleaned_name).strip(" .")
    if not cleaned_name:
        raise InvalidFileError("Uploaded file name is invalid.")
    return cleaned_name


def detect_supported_extension(file_name: str) -> str:
    extension = Path(file_name).suffix.lower()
    if extension not in SUPPORTED_FILE_EXTENSIONS:
        supported_label = ", ".join(ext.lstrip(".").upper() for ext in SUPPORTED_FILE_EXTENSIONS)
        raise UnsupportedFileTypeError(
            f"Unsupported file type '{extension or 'none'}' for '{file_name}'. "
            f"Supported formats are: {supported_label}."
        )
    return extension


def validate_file_size(file_size_bytes: int, max_file_size_mb: int, file_name: str) -> None:
    if file_size_bytes <= 0:
        raise InvalidFileError(f"File '{file_name}' is empty (0 bytes).")
    max_allowed_bytes = max_file_size_mb * 1024 * 1024
    if file_size_bytes > max_allowed_bytes:
        raise InvalidFileError(
            f"File '{file_name}' exceeds the maximum allowed size of {max_file_size_mb} MB."
        )


def read_bounded_bytes(file_stream: BinaryIO, max_file_size_mb: int, file_name: str) -> bytes:
    max_allowed_bytes = max_file_size_mb * 1024 * 1024
    buffer = bytearray()
    while True:
        chunk = file_stream.read(READ_CHUNK_SIZE_BYTES)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > max_allowed_bytes:
            raise InvalidFileError(
                f"File '{file_name}' exceeds the maximum allowed size of {max_file_size_mb} MB."
            )

    file_bytes = bytes(buffer)
    validate_file_size(len(file_bytes), max_file_size_mb, file_name)
    return file_bytes


def _validate_pdf_signature(file_bytes: bytes, file_name: str) -> None:
    header_window = file_bytes[:1024]
    if b"%PDF-" not in header_window:
        raise DocumentExtractionError(
            f"File '{file_name}' has a .pdf extension, but its content is not a valid PDF document."
        )


def _validate_docx_archive(file_bytes: bytes, file_name: str, max_file_size_mb: int) -> None:
    if not file_bytes.startswith(b"PK\x03\x04"):
        raise DocumentExtractionError(
            f"File '{file_name}' has a .docx extension, but it is not a valid Word (.docx) archive."
        )
    max_uncompressed_bytes = max_file_size_mb * 1024 * 1024 * 20
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
            entry_names = set(archive.namelist())
            total_uncompressed = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as error:
        raise DocumentExtractionError(
            f"Could not open DOCX '{file_name}'. The file appears corrupted or invalid."
        ) from error

    if total_uncompressed > max_uncompressed_bytes:
        raise InvalidFileError(
            f"DOCX '{file_name}' expands beyond safe extraction limits."
        )

    if "[Content_Types].xml" not in entry_names or "word/document.xml" not in entry_names:
        raise DocumentExtractionError(
            f"File '{file_name}' is a ZIP archive, not a valid DOCX document."
        )


def _reject_binary_payload(file_bytes: bytes, file_name: str, expected_format: str) -> None:
    stripped_start = file_bytes.lstrip()
    for magic_prefix in BINARY_MAGIC_PREFIXES:
        if stripped_start.startswith(magic_prefix):
            raise DocumentExtractionError(
                f"File '{file_name}' has a .{expected_format.lower()} extension, "
                f"but contains binary data rather than {expected_format} text."
            )

    has_unicode_bom = any(file_bytes.startswith(prefix) for prefix in UTF_BOM_PREFIXES)
    if not has_unicode_bom and b"\x00" in file_bytes:
        raise DocumentExtractionError(
            f"File '{file_name}' contains binary null bytes and cannot be read as {expected_format}."
        )


def _is_readable_decoded_text(decoded_text: str) -> bool:
    if not decoded_text:
        return False
    sample = decoded_text[:4096]
    if "\ufffd" in sample:
        return False
    printable_count = sum(
        1 for char in sample if char.isprintable() or char in ("\n", "\r", "\t")
    )
    return (printable_count / len(sample)) >= 0.85


def _decode_text_bytes(file_bytes: bytes, file_name: str, expected_format: str) -> str:
    _reject_binary_payload(file_bytes, file_name, expected_format)

    candidate_encodings = ["utf-8-sig", "utf-8"]
    if any(file_bytes.startswith(prefix) for prefix in UTF32_BOM_PREFIXES):
        candidate_encodings.insert(0, "utf-32")
    elif any(file_bytes.startswith(prefix) for prefix in UTF16_BOM_PREFIXES):
        candidate_encodings.insert(0, "utf-16")
    candidate_encodings.extend(["cp1252", "latin-1"])

    for encoding in candidate_encodings:
        try:
            decoded_text = file_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
        if _is_readable_decoded_text(decoded_text):
            return decoded_text

    raise DocumentExtractionError(
        f"Could not decode '{file_name}' as readable {expected_format} text."
    )


def extract_pdf_sections(file_bytes: bytes, file_name: str) -> list[ExtractedSection]:
    _validate_pdf_signature(file_bytes, file_name)

    try:
        pdf_reader = PdfReader(io.BytesIO(file_bytes))
    except (PdfReadError, ValueError, EOFError, OSError) as error:
        raise DocumentExtractionError(
            f"Could not read PDF '{file_name}'. The file may be corrupted or malformed."
        ) from error

    if pdf_reader.is_encrypted:
        try:
            decrypt_status = pdf_reader.decrypt("")
        except Exception as error:
            raise DocumentExtractionError(
                f"PDF '{file_name}' is password-protected and cannot be extracted."
            ) from error
        if decrypt_status == 0:
            raise DocumentExtractionError(
                f"PDF '{file_name}' is password-protected and cannot be extracted."
            )

    if len(pdf_reader.pages) == 0:
        raise DocumentExtractionError(f"PDF '{file_name}' contains no pages.")

    sections: list[ExtractedSection] = []
    for page_number, page in enumerate(pdf_reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception as error:
            raise DocumentExtractionError(
                f"Failed to extract text from page {page_number} of '{file_name}'."
            ) from error

        if page_text.strip():
            sections.append(
                ExtractedSection(
                    text=page_text,
                    source_location=f"Page {page_number}",
                    page_number=page_number,
                )
            )

    if not sections:
        raise DocumentExtractionError(
            f"No extractable text was found in PDF '{file_name}'. "
            "It appears to be scanned or image-only, and OCR is not enabled in Milestone 1."
        )

    return sections


def _extract_docx_table_lines(table: DocxTable) -> list[str]:
    table_lines: list[str] = []
    for row in table.rows:
        seen_cells: list[str] = []
        previous_cell_id = None
        for cell in row.cells:
            cell_element = cell._tc
            if cell_element is previous_cell_id:
                continue
            previous_cell_id = cell_element
            cell_text = re.sub(r"\s+", " ", cell.text).strip()
            if cell_text:
                seen_cells.append(cell_text)
        if seen_cells:
            table_lines.append(" | ".join(seen_cells))
    return table_lines


def extract_docx_sections(
    file_bytes: bytes, file_name: str, max_file_size_mb: int
) -> list[ExtractedSection]:
    _validate_docx_archive(file_bytes, file_name, max_file_size_mb)

    try:
        document = DocxDocument(io.BytesIO(file_bytes))
    except (PackageNotFoundError, zipfile.BadZipFile, ValueError, KeyError) as error:
        raise DocumentExtractionError(
            f"Could not parse DOCX '{file_name}'. The file may be corrupted."
        ) from error

    sections: list[ExtractedSection] = []
    current_location = "Document Body"
    buffer_lines: list[str] = []
    table_counter = 0

    for child in document.element.body.iterchildren():
        tag_name = child.tag.rsplit("}", 1)[-1]
        if tag_name == "p":
            paragraph = DocxParagraph(child, document)
            paragraph_text = paragraph.text.strip()
            if not paragraph_text:
                continue
            style_name = paragraph.style.name if paragraph.style is not None else ""
            if style_name.startswith("Heading") and buffer_lines:
                sections.append(
                    ExtractedSection(
                        text="\n\n".join(buffer_lines),
                        source_location=current_location,
                        page_number=None,
                    )
                )
                buffer_lines = [paragraph_text]
                current_location = f"Section: {paragraph_text[:80]}"
            else:
                if style_name.startswith("Heading") and not buffer_lines:
                    current_location = f"Section: {paragraph_text[:80]}"
                buffer_lines.append(paragraph_text)
        elif tag_name == "tbl":
            table_counter += 1
            table = DocxTable(child, document)
            table_lines = _extract_docx_table_lines(table)
            if table_lines:
                table_block = f"Table {table_counter}:\n" + "\n".join(table_lines)
                buffer_lines.append(table_block)

    if buffer_lines:
        sections.append(
            ExtractedSection(
                text="\n\n".join(buffer_lines),
                source_location=current_location,
                page_number=None,
            )
        )

    if not sections:
        raise DocumentExtractionError(
            f"DOCX '{file_name}' contains no readable text in paragraphs or tables."
        )

    return sections


def extract_csv_sections(file_bytes: bytes, file_name: str) -> list[ExtractedSection]:
    decoded_text = _decode_text_bytes(file_bytes, file_name, "CSV")
    if not decoded_text.strip():
        raise DocumentExtractionError(f"CSV '{file_name}' contains no readable content.")

    try:
        rows = list(csv.reader(io.StringIO(decoded_text, newline=""), strict=True))
    except csv.Error as error:
        raise DocumentExtractionError(
            f"CSV '{file_name}' appears malformed and could not be parsed cleanly: {error}"
        ) from error

    non_empty_rows = [
        [cell.strip() for cell in row]
        for row in rows
        if any(cell.strip() for cell in row)
    ]

    if not non_empty_rows:
        raise DocumentExtractionError(f"CSV '{file_name}' contains no non-empty rows.")

    header_row = non_empty_rows[0]
    data_rows = non_empty_rows[1:]
    if not data_rows:
        raise DocumentExtractionError(
            f"CSV '{file_name}' only contains a header row and no data rows."
        )

    column_names = [
        header if header else f"Column {index + 1}"
        for index, header in enumerate(header_row)
    ]

    formatted_rows: list[tuple[int, str]] = []
    for row_number, row in enumerate(data_rows, start=1):
        cell_pairs: list[str] = []
        for col_index, cell_value in enumerate(row):
            if not cell_value:
                continue
            column_label = (
                column_names[col_index]
                if col_index < len(column_names)
                else f"Column {col_index + 1}"
            )
            cleaned_cell = re.sub(r"\s+", " ", cell_value).strip()
            cell_pairs.append(f"{column_label}: {cleaned_cell}")

        if cell_pairs:
            formatted_rows.append((row_number, f"Row {row_number}: " + " | ".join(cell_pairs)))

    if not formatted_rows:
        raise DocumentExtractionError(
            f"CSV '{file_name}' has no populated data values to index."
        )

    sections: list[ExtractedSection] = []
    for batch_start in range(0, len(formatted_rows), CSV_SECTION_ROW_BATCH_SIZE):
        batch = formatted_rows[batch_start : batch_start + CSV_SECTION_ROW_BATCH_SIZE]
        first_row_num = batch[0][0]
        last_row_num = batch[-1][0]
        location_label = (
            f"Row {first_row_num}"
            if first_row_num == last_row_num
            else f"Rows {first_row_num}-{last_row_num}"
        )
        sections.append(
            ExtractedSection(
                text="\n".join(row_text for _, row_text in batch),
                source_location=location_label,
                page_number=None,
            )
        )

    return sections


def extract_txt_sections(file_bytes: bytes, file_name: str) -> list[ExtractedSection]:
    decoded_text = _decode_text_bytes(file_bytes, file_name, "TXT")
    if not decoded_text.strip():
        raise DocumentExtractionError(f"TXT '{file_name}' contains only whitespace.")
    return [
        ExtractedSection(
            text=decoded_text,
            source_location="Full Text",
            page_number=None,
        )
    ]


def extract_document_from_bytes(
    file_name: str,
    file_bytes: bytes,
    max_file_size_mb: int = 25,
) -> ExtractedDocument:
    safe_name = sanitize_filename(file_name)
    extension = detect_supported_extension(safe_name)
    validate_file_size(len(file_bytes), max_file_size_mb, safe_name)

    file_hash = hashlib.sha256(file_bytes).hexdigest()
    file_type = extension.lstrip(".").upper()

    if extension == ".pdf":
        sections = extract_pdf_sections(file_bytes, safe_name)
    elif extension == ".docx":
        sections = extract_docx_sections(file_bytes, safe_name, max_file_size_mb)
    elif extension == ".csv":
        sections = extract_csv_sections(file_bytes, safe_name)
    elif extension == ".txt":
        sections = extract_txt_sections(file_bytes, safe_name)
    else:
        raise UnsupportedFileTypeError(f"Unsupported file type '{extension}'.")

    return ExtractedDocument(
        file_name=safe_name,
        file_type=file_type,
        file_hash=file_hash,
        file_size_bytes=len(file_bytes),
        sections=sections,
    )


def extract_document_from_path(
    file_path: Path,
    max_file_size_mb: int = 25,
) -> ExtractedDocument:
    if not file_path.is_file():
        raise InvalidFileError(f"File '{file_path.name}' does not exist.")

    safe_name = sanitize_filename(file_path.name)
    detect_supported_extension(safe_name)
    validate_file_size(file_path.stat().st_size, max_file_size_mb, safe_name)

    with file_path.open("rb") as file_handle:
        file_bytes = read_bounded_bytes(file_handle, max_file_size_mb, safe_name)

    return extract_document_from_bytes(
        file_name=safe_name,
        file_bytes=file_bytes,
        max_file_size_mb=max_file_size_mb,
    )
