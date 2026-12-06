import csv
import io
import re
import textwrap
from pathlib import Path
from typing import Literal

from docx import Document as DocxDocument

from src.exceptions import DocumentExportError
from src.milestone3_models import (
    ActionItemListDocument,
    GeneratedDocumentRecord,
    RiskRegisterDocument,
    UserStoryDocument,
)

ExportFormat = Literal["markdown", "csv", "docx", "pdf"]


def _format_markdown(record: GeneratedDocumentRecord) -> str:
    lines: list[str] = []
    if record.doc_type == "user_stories":
        doc = UserStoryDocument.model_validate(record.structured_output)
        lines.extend([f"# {doc.title}", "", doc.summary, ""])
        for story in doc.generated_user_stories:
            lines.append(f"## {story.story_id}: {story.related_deliverable}")
            lines.append(f"- **User Role:** {story.user_role}")
            lines.append(f"- **Story:** {story.story_description}")
            lines.append(f"- **Business Value:** {story.business_value}")
            lines.append(f"- **Related Objective:** {story.related_objective}")
            lines.append(f"- **Priority:** {story.priority}")
            lines.append(f"- **Status:** {story.generation_status} | Acceptance Criteria: {story.acceptance_criteria_status}")
            lines.append(f"- **Source Document:** {story.source_document}")
            lines.append("- **Acceptance Criteria:**")
            for criterion in story.acceptance_criteria:
                lines.append(f"  - {criterion}")
            lines.append("")
        if doc.missing_information:
            lines.append("## Missing Information")
            lines.extend(f"- {item}" for item in doc.missing_information)
        return "\n".join(lines).strip() + "\n"

    if record.doc_type == "risk_register":
        doc = RiskRegisterDocument.model_validate(record.structured_output)
        lines.extend([f"# {doc.title}", "", doc.summary, ""])
        for risk in doc.project_risk_register:
            lines.append(f"## {risk.risk_id}: {risk.risk_title}")
            lines.append(f"- **Category:** {risk.category} | **Origin:** {risk.source_origin}")
            lines.append(f"- **Likelihood:** {risk.likelihood} | **Impact:** {risk.impact} | **Severity:** {risk.severity}")
            lines.append(f"- **Status:** {risk.risk_status}")
            lines.append(f"- **Description:** {risk.risk_description}")
            lines.append(f"- **Potential Consequence:** {risk.potential_consequence}")
            lines.append(f"- **AI Recommended Mitigation:** {risk.recommended_mitigation}")
            lines.append(f"- **Contingency Action:** {risk.contingency_action}")
            lines.append(f"- **Source Documents:** {', '.join(risk.source_documents)}")
            lines.append("")
        if doc.missing_information:
            lines.append("## Missing Information")
            lines.extend(f"- {item}" for item in doc.missing_information)
        return "\n".join(lines).strip() + "\n"

    doc = ActionItemListDocument.model_validate(record.structured_output)
    lines.extend([f"# {doc.title}", "", doc.summary, ""])
    for item in doc.action_item_list:
        lines.append(f"## {item.action_id}: {item.action_description}")
        lines.append(f"- **Assigned Person:** {item.assigned_person or 'Unassigned'}")
        lines.append(f"- **Due Date:** {item.due_date or 'Unknown'}")
        lines.append(f"- **Milestone:** {item.related_milestone or 'Not stated'}")
        lines.append(f"- **Deliverable:** {item.related_deliverable or 'Not stated'}")
        lines.append(f"- **Related Blocker:** {item.related_blocker or 'None'}")
        lines.append(f"- **Priority:** {item.priority} | **Status:** {item.status}")
        lines.append(f"- **Source Documents:** {', '.join(item.source_documents)}")
        lines.append("")
    if doc.missing_information:
        lines.append("## Missing Information")
        lines.extend(f"- {item}" for item in doc.missing_information)
    return "\n".join(lines).strip() + "\n"


def _format_csv_bytes(record: GeneratedDocumentRecord) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)

    if record.doc_type == "user_stories":
        doc = UserStoryDocument.model_validate(record.structured_output)
        writer.writerow(
            [
                "Story ID",
                "User Role",
                "Role Clarification Required",
                "Story Description",
                "Business Value",
                "Related Objective",
                "Related Deliverable",
                "Acceptance Criteria",
                "Acceptance Criteria Status",
                "Priority",
                "Generation Status",
                "Source Document",
            ]
        )
        for story in doc.generated_user_stories:
            writer.writerow(
                [
                    story.story_id,
                    story.user_role,
                    str(story.role_requires_clarification),
                    story.story_description,
                    story.business_value,
                    story.related_objective,
                    story.related_deliverable,
                    " | ".join(story.acceptance_criteria),
                    story.acceptance_criteria_status,
                    story.priority,
                    story.generation_status,
                    story.source_document,
                ]
            )
    elif record.doc_type == "risk_register":
        doc = RiskRegisterDocument.model_validate(record.structured_output)
        writer.writerow(
            [
                "Risk ID",
                "Risk Title",
                "Description",
                "Category",
                "Likelihood",
                "Impact",
                "Severity",
                "Origin",
                "Potential Consequence",
                "Recommended Mitigation",
                "Contingency Action",
                "Status",
                "Source Documents",
            ]
        )
        for risk in doc.project_risk_register:
            writer.writerow(
                [
                    risk.risk_id,
                    risk.risk_title,
                    risk.risk_description,
                    risk.category,
                    risk.likelihood,
                    risk.impact,
                    risk.severity,
                    risk.source_origin,
                    risk.potential_consequence,
                    risk.recommended_mitigation,
                    risk.contingency_action,
                    risk.risk_status,
                    ", ".join(risk.source_documents),
                ]
            )
    else:
        doc = ActionItemListDocument.model_validate(record.structured_output)
        writer.writerow(
            [
                "Action ID",
                "Action Description",
                "Assigned Person",
                "Due Date",
                "Priority",
                "Status",
                "Related Milestone",
                "Related Deliverable",
                "Related Blocker",
                "Source Documents",
            ]
        )
        for item in doc.action_item_list:
            writer.writerow(
                [
                    item.action_id,
                    item.action_description,
                    item.assigned_person or "Unassigned",
                    item.due_date or "Unknown",
                    item.priority,
                    item.status,
                    item.related_milestone or "",
                    item.related_deliverable or "",
                    item.related_blocker or "",
                    ", ".join(item.source_documents),
                ]
            )

    return buffer.getvalue().encode("utf-8-sig")


def _format_docx_bytes(record: GeneratedDocumentRecord) -> bytes:
    markdown_text = _format_markdown(record)
    document = DocxDocument()

    for raw_line in markdown_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# "):
            document.add_heading(line[2:].strip(), level=1)
        elif line.startswith("## "):
            document.add_heading(line[3:].strip(), level=2)
        elif line.startswith("- "):
            document.add_paragraph(line[2:].replace("**", ""), style="List Bullet")
        else:
            document.add_paragraph(line.replace("**", ""))

    output_stream = io.BytesIO()
    document.save(output_stream)
    return output_stream.getvalue()


UNICODE_ASCII_MAP = str.maketrans(
    {
        "\u2014": "-",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u2192": "->",
        "\u2026": "...",
    }
)


def _escape_pdf_literal(text: str) -> str:
    normalized = text.translate(UNICODE_ASCII_MAP)
    safe_latin = normalized.encode("latin-1", errors="replace").decode("latin-1")
    return safe_latin.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _format_pdf_bytes(record: GeneratedDocumentRecord) -> bytes:
    plain_text = _format_markdown(record).replace("**", "").replace("## ", "").replace("# ", "")
    wrapped_lines: list[str] = []
    for raw_line in plain_text.splitlines():
        if not raw_line.strip():
            wrapped_lines.append("")
            continue
        wrapped_lines.extend(textwrap.wrap(raw_line, width=88))

    if not wrapped_lines:
        wrapped_lines = [record.doc_type]

    lines_per_page = 42
    page_batches = [
        wrapped_lines[start : start + lines_per_page]
        for start in range(0, len(wrapped_lines), lines_per_page)
    ]

    objects: list[bytes] = []
    page_object_ids: list[int] = []
    font_object_id = 3

    for page_index, page_lines in enumerate(page_batches):
        page_object_id = 4 + page_index * 2
        content_object_id = page_object_id + 1
        page_object_ids.append(page_object_id)

        stream_commands = ["BT", "/F1 10 Tf", "45 750 Td", "15 TL"]
        for line_index, line in enumerate(page_lines):
            escaped = _escape_pdf_literal(line)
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


def export_generated_document(
    record: GeneratedDocumentRecord,
    export_format: ExportFormat,
    output_dir: Path | None = None,
) -> tuple[bytes, str, str]:
    if record.status == "failed" or not record.structured_output:
        raise DocumentExportError("Cannot export a failed or empty generated document.")

    try:
        if export_format == "markdown":
            file_bytes = _format_markdown(record).encode("utf-8")
            extension = "md"
            mime_type = "text/markdown"
        elif export_format == "csv":
            file_bytes = _format_csv_bytes(record)
            extension = "csv"
            mime_type = "text/csv"
        elif export_format == "docx":
            file_bytes = _format_docx_bytes(record)
            extension = "docx"
            mime_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif export_format == "pdf":
            file_bytes = _format_pdf_bytes(record)
            extension = "pdf"
            mime_type = "application/pdf"
        else:
            raise DocumentExportError(f"Unsupported export format '{export_format}'.")
    except DocumentExportError:
        raise
    except Exception as error:
        raise DocumentExportError(f"Failed exporting document as {export_format}.") from error

    safe_project_id = re.sub(r"[^a-zA-Z0-9_-]", "_", record.project_id).strip("_") or "default_project"
    file_name = f"{record.doc_type}_{safe_project_id}.{extension}"
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / file_name).write_bytes(file_bytes)

    return file_bytes, file_name, mime_type
