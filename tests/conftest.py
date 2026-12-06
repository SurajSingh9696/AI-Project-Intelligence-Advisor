import io
from pathlib import Path

import pytest
from docx import Document as DocxDocument
from pypdf import PdfWriter

from src.config import AppConfig
from src.embedding_service import EmbeddingService


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_sample_pdf_bytes(page_texts: list[str]) -> bytes:
    objects: list[bytes] = []
    page_object_ids: list[int] = []
    font_object_id = 3

    for page_index, page_text in enumerate(page_texts):
        page_object_id = 4 + page_index * 2
        content_object_id = page_object_id + 1
        page_object_ids.append(page_object_id)

        lines = [line for line in page_text.splitlines() if line.strip()] or [""]
        stream_commands = ["BT", "/F1 12 Tf", "50 750 Td", "16 TL"]
        for line_index, line in enumerate(lines):
            escaped = _escape_pdf_text(line)
            if line_index == 0:
                stream_commands.append(f"({escaped}) Tj")
            else:
                stream_commands.append(f"T* ({escaped}) Tj")
        stream_commands.append("ET")
        stream_bytes = "\n".join(stream_commands).encode("latin-1")

        page_dict = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_object_id} 0 R >> >> "
            f"/Contents {content_object_id} 0 R >>"
        ).encode("ascii")
        content_dict = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        objects.append(page_dict)
        objects.append(content_dict)

    kids_refs = " ".join(f"{obj_id} 0 R" for obj_id in page_object_ids)
    catalog_obj = b"<< /Type /Catalog /Pages 2 0 R >>"
    pages_obj = f"<< /Type /Pages /Kids [{kids_refs}] /Count {len(page_object_ids)} >>".encode(
        "ascii"
    )
    font_obj = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    all_objects = [catalog_obj, pages_obj, font_obj, *objects]

    pdf_buffer = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj_number, obj_body in enumerate(all_objects, start=1):
        offsets.append(len(pdf_buffer))
        pdf_buffer.extend(f"{obj_number} 0 obj\n".encode("ascii"))
        pdf_buffer.extend(obj_body)
        pdf_buffer.extend(b"\nendobj\n")

    xref_offset = len(pdf_buffer)
    pdf_buffer.extend(f"xref\n0 {len(all_objects) + 1}\n".encode("ascii"))
    pdf_buffer.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf_buffer.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    pdf_buffer.extend(
        (
            f"trailer\n<< /Size {len(all_objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(pdf_buffer)


def build_blank_pdf_bytes() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    output_stream = io.BytesIO()
    writer.write(output_stream)
    return output_stream.getvalue()


def build_sample_docx_bytes(
    heading: str,
    paragraphs: list[str],
    table_rows: list[list[str]],
) -> bytes:
    document = DocxDocument()
    document.add_heading(heading, level=1)
    for paragraph_text in paragraphs:
        document.add_paragraph(paragraph_text)

    if table_rows:
        table = document.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for row_index, row_values in enumerate(table_rows):
            for col_index, cell_value in enumerate(row_values):
                table.cell(row_index, col_index).text = cell_value

    output_stream = io.BytesIO()
    document.save(output_stream)
    return output_stream.getvalue()


@pytest.fixture(scope="session")
def shared_embedding_service() -> EmbeddingService:
    project_root = Path(__file__).resolve().parent.parent
    return EmbeddingService(
        model_name="BAAI/bge-small-en-v1.5",
        cache_dir=project_root / "data" / "model_cache",
    )


@pytest.fixture
def isolated_config(tmp_path: Path) -> AppConfig:
    project_root = Path(__file__).resolve().parent.parent
    return AppConfig(
        app_name="AI Project Intelligence & Risk Advisor",
        project_root=tmp_path,
        uploads_dir=tmp_path / "data" / "uploads",
        vector_store_dir=tmp_path / "data" / "vector_store",
        model_cache_dir=project_root / "data" / "model_cache",
        agent_results_db_path=tmp_path / "data" / "agent_results.db",
        generated_docs_dir=tmp_path / "data" / "generated_documents",
        collection_name="test_project_documents",
        embedding_model_name="BAAI/bge-small-en-v1.5",
        chunk_size=260,
        chunk_overlap=60,
        default_top_k=5,
        min_similarity_threshold=0.35,
        max_file_size_mb=5,
        log_level="INFO",
    )
