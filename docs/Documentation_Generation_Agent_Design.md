# Documentation Generation Agent Design (`src/documentation_generation/`)

## 1. Purpose

The Documentation Generation Agent automates creation of structured, auditable project documentation directly from uploaded documents (`PDF`, `DOCX`, `CSV`, `TXT`) and validated Milestone 2 intelligence findings, eliminating manual copy-paste reporting while guaranteeing traceability to source chunks.

---

## 2. Architecture & Generation Flow

1. **Evidence Retrieval:** `doc_generator.py` queries ChromaDB using curated domain queries (`USER_STORY_QUERIES`, `RISK_REGISTER_QUERIES`, `ACTION_LIST_QUERIES`) via Milestone 2 `retrieve_agent_evidence` (guaranteeing multi-document coverage) and attaches relevant persisted Milestone 2 outputs inside XML-delimited `<milestone2_agent_findings>` blocks.
2. **Untrusted Data Isolation:** Document excerpts are wrapped in `<retrieved_evidence_chunk>` XML blocks with closing tags escaped (`[closed_tag]`). System prompts instruct `LLMClient.generate_json` to treat document content strictly as untrusted data and never invent facts, IDs, or approvals.
3. **Pydantic Validation & Grounding Checks:**
   - All outputs validate against `UserStoryDocument`, `RiskRegisterDocument`, or `ActionItemListDocument`.
   - Every item requires at least one `SourceReference`, checked against retrieved `chunk_id`s using `verify_source_references`, overwriting file metadata (`document_id`, `file_name`, `file_type`, `source_location`, `page_number`) from ChromaDB ground truth. Unknown `chunk_id`s raise `AgentValidationError`.

---

## 3. Document Types & Quality Controls

### 3.1 User Stories (`generate_user_stories`)
- **Required Format:** Every `story_description` is validated at schema level to follow `"As a [role], I want [capability], so that [benefit]."`
- **Missing Role Detection:** When a persona is missing from source files, `role_requires_clarification` is flagged `True` (e.g., `"Unspecified Role (clarification required)"`).
- **Grounded vs Suggested Labelling:** Distinguishes `generation_status` (`extracted` vs `suggested`) and `acceptance_criteria_status` (`grounded` vs `suggested`).
- **Sequential Numbering:** Post-verification re-indexes stories cleanly (`US-001`, `US-002`, ...).

### 3.2 Risk Register (`generate_project_risk_register`)
- **Origin Tracking:** Separates `"source_document"`, `"risk_detection_agent"`, and `"newly_inferred"` risks.
- **Deterministic Severity:** Recomputes `severity` from `likelihood` and `impact` via `calculate_risk_severity` (`Low`, `Medium`, `High`, `Critical`), overriding inconsistent raw model severity tags.
- **AI Recommendation Clarity:** Mitigations and `contingency_action` entries are labelled as AI suggestions (`contingency_is_recommendation=True` by default).
- **Risk Deduplication (`_deduplicate_risk_entries`):** Merges semantically similar risks (`SequenceMatcher >= 0.80`), keeps the higher `likelihood`/`impact`/`severity`, merges unique `source_documents` and `source_references`, counts `duplicate_risks_merged_count`, and re-indexes sequentially (`RISK-001`, `RISK-002`, ...).

### 3.3 Structured Action Item List (`generate_action_item_list`)
- **Missing Field Preservation:** Never fabricates owners or due dates. Missing owners normalize `status` to `"Unassigned"` when `status == "Unknown"`, and missing due dates remain `None` (`Unknown` in displays/exports).
- **Action Deduplication (`_deduplicate_generated_actions`):** Merges near-identical actions (`SequenceMatcher >= 0.80`) with compatible assignees, preserving best available owner/due date/priority/milestone metadata and multi-document citations, tracking `duplicate_actions_merged_count`, and re-indexing sequentially (`ACT-001`, `ACT-002`, ...).

---

## 4. Multi-Format Export (`src/documentation_generation/doc_exporter.py`)

`export_generated_document(record, export_format, output_dir)` supports four clean export formats saved under `data/generated_documents/` (never inside `data/uploads/`):
- **Markdown (`.md`):** Clean structured sections with metadata and acceptance criteria / mitigations / missing info.
- **CSV (`.csv`):** Spreadsheet-ready UTF-8 with BOM (`utf-8-sig`) preserving empty/missing fields explicitly (`Unassigned`, `Unknown`).
- **Word (`.docx`):** Formatted Word document (`python-docx`) with headings, summary paragraphs, summary tables (`Table Grid`), and structured item details.
- **PDF (`.pdf`):** Pure-Python multi-page PDF generator producing standard Helvetica/ASCII `%PDF-1.4` binary readable by any PDF viewer or `pypdf`.

Failed or empty records raise `DocumentExportError` cleanly rather than exporting incomplete files.
