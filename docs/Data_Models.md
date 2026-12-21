# Data Models Documentation — Milestones 1, 2 & 3

Milestone 2 schemas are defined in `src/agent_models.py` (`AgentResultStore` in `src/agent_store.py`), and Milestone 3 schemas are defined in `src/milestone3_models.py` (`Milestone3Store` in `src/milestone3_store.py`).

---

## 1. Source Reference (`SourceReference`)

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `document_id` | `str` | Required | Unique SHA-256-derived document identifier (`doc_...`). |
| `file_name` | `str` | Required | Original sanitized document filename. |
| `file_type` | `str` | Required | File format (`PDF`, `DOCX`, `CSV`, `TXT`). |
| `chunk_id` | `str` | Required | Grounded chunk identifier retrieved from ChromaDB. |
| `source_location` | `str` | Required | Location tag (`Page 2`, `Rows 1-4`, `Section: ...`, `Full Text`). |
| `page_number` | `int \| None` | Optional | 1-based page number for PDFs; `None` otherwise. |
| `source_date` | `str \| None` | Optional | Source date if documented (`YYYY-MM-DD` validated when ISO). |
| `evidence_excerpt` | `str` | Required | Verbatim or concise quote supporting the finding. |

---

## 2. Milestone 2 Scope Extraction Models (`src/agent_models.py`)

### `GoalItem`
`title`, `description`, `goal_type` (`"primary_goal" | "secondary_objective" | "business_purpose" | "problem_statement" | "intended_outcome"`), `origin` (`"documented" | "inferred"`), `source_references: list[SourceReference]`.

### `DeliverableItem`
`name`, `category` (`"main_deliverable" | "supporting_deliverable" | "software_module" | "expected_output" | "document_or_report" | "expected_feature"`), `description`, `source_document`, `source_references`.

### `MilestoneItem`
`milestone_name`, `objective`, `planned_activities`, `start_date`, `end_date`, `estimated_duration`, `dependencies`, `completion_status` (`"planned" | "in_progress" | "completed" | "delayed" | "not_stated"`), `is_explicitly_completed` (must only be `True` when `completion_status == "completed"`), `source_references`.

### `TimelineItem`
`event_or_deadline`, `timeline_type` (`"project_deadline" | "milestone_deadline" | "task_deadline" | "important_date" | "duration_estimate" | "schedule_constraint"`), `date_or_duration_text`, `is_ambiguous`, `clarification_note`, `source_references`.

### `ResponsibilityItem`
`owner` (defaults to `"Unknown"`), `assigned_team`, `assigned_item`, `role_or_responsibility`, `ownership_status` (`"explicitly_assigned" | "unassigned" | "unknown"`), `source_references`.

### `ScopeExtractionResult`
`project_overview`, `project_goals`, `objectives`, `deliverables`, `milestones`, `timelines`, `responsibilities`, `missing_information`, `source_documents`, `supporting_evidence`, `status` (`"completed" | "insufficient_information"`).

---

## 3. Milestone 2 Risk & Delivery Forecast Models (`src/agent_models.py`)

- **`IdentifiedRisk`:** `risk_title`, `description`, `category`, `origin` (`"documented" | "inferred"`), `likelihood` (`Low|Medium|High`), `impact` (`Low|Medium|High`), `severity` (`Low|Medium|High|Critical` recomputed deterministically), `potential_consequences`, `recommended_mitigation`, `source_document`, `source_references`.
- **`DependencyGap`:** `related_task_or_deliverable`, `dependency_description`, `gap_type`, `origin`, `potential_impact`, `responsible_person`, `recommended_next_action`, `source_references`.
- **`DeliveryChallenge`:** `challenge_title`, `challenge_category`, `description`, `origin`, `source_references`.
- **`DeliveryForecast`:** `outlook` (`"On Track" | "At Risk" | "Delayed" | "Insufficient Information"`), `rationale`, `forecast_basis_signals`, `explicit_missed_or_slipped_deadlines`, `documented_progress_signals`, `missing_forecast_inputs`, `predicted_delivery_date`.
- **`RiskForecastResult`:** `summary`, `schedule_risks`, `dependency_gaps`, `delivery_challenges`, `delivery_forecast`, `missing_information`, `source_documents`, `status`.

---

## 4. Milestone 2 Blocker & Action Models (`src/agent_models.py`)

- **`PendingDecision` & `ResolvedDecisionReference`:** Pending vs resolved executive/technical decisions with `source_references`.
- **`UnresolvedBlocker`:** `blocker_title`, `description`, `category`, `related_task_or_milestone`, `impact`, `responsible_person`, `current_status` (`"open" | "in_progress" | "escalated" | "unknown"`), `source_document`, `source_references`.
- **`ActionItem` & `BlockerActionResult`:** `action_description`, `assigned_person`, `related_task`, `related_milestone`, `due_date`, `priority`, `status` (auto-normalizes empty owner with `Unknown` status -> `Unassigned`), `source_date`, `source_documents`, `source_references`.

---

## 5. Milestone 3 Documentation Generation Models (`src/milestone3_models.py`)

### `GeneratedUserStory` & `UserStoryDocument`
| Field | Type | Constraints / Behavior |
| :--- | :--- | :--- |
| `story_id` | `str` | Re-indexed sequentially (`US-001`, `US-002`, ...) |
| `user_role` | `str` | Documented persona or `"Unspecified Role (clarification required)"` |
| `role_requires_clarification` | `bool` | Flagged `True` if user persona is ambiguous/missing |
| `story_description` | `str` | Validated to include `"As a ... I want ... so that ..."` |
| `business_value` | `str` | Grounded benefit statement |
| `related_objective` / `related_deliverable` | `str` | Traceable link to Milestone 2 scope elements |
| `acceptance_criteria` | `list[str]` | Minimum 1 verifiable acceptance criterion (`acceptance_criteria_status`: `"grounded" \| "suggested"`) |
| `priority` | `Literal["Low", "Medium", "High", "Critical", "Unspecified"]` | Defaults `"Unspecified"` |
| `generation_status` | `Literal["extracted", "suggested"]` | Distinguishes direct extraction from AI synthesis |
| `source_document` / `source_references` | `str` / `list[SourceReference]` | Verified against retrieved ChromaDB chunks |

### `RiskRegisterEntry` & `RiskRegisterDocument`
- `RiskRegisterEntry`: `risk_id` (`RISK-001...`), `risk_title`, `risk_description`, `category`, `likelihood`, `impact`, `severity` (recomputed via 3x3 matrix), `source_origin` (`"source_document" | "risk_detection_agent" | "newly_inferred"`), `potential_consequence`, `recommended_mitigation`, `contingency_action`, `contingency_is_recommendation` (`bool`), `risk_status` (`"Open" | "Mitigating" | "Monitoring" | "Closed" | "Unknown"`), `source_documents`, `source_references`.
- `RiskRegisterDocument`: `title`, `summary`, `project_risk_register`, `duplicate_risks_merged_count: int`, `missing_information`, `source_documents`, `status`.

### `GeneratedActionItem` & `ActionItemListDocument`
- `GeneratedActionItem`: `action_id` (`ACT-001...`), `action_description`, `related_milestone`, `related_deliverable`, `assigned_person` (`None` if missing), `due_date` (`YYYY-MM-DD` validated when ISO), `priority`, `status` (normalizes missing owner -> `"Unassigned"`), `related_blocker`, `source_documents`, `source_references`.
- `ActionItemListDocument`: `title`, `summary`, `action_item_list`, `duplicate_actions_merged_count: int`, `missing_information`, `source_documents`, `status`.

### `GeneratedDocumentRecord`
`generation_id`, `doc_type` (`"user_stories" | "risk_register" | "action_items"`), `project_id`, `source_document_ids`, `source_document_names`, `structured_output`, `generated_at` (ISO-8601), `model_identifier`, `status` (`"completed" | "insufficient_information" | "failed"`), `error_message`.

---

## 6. Milestone 3 Project Health Models (`src/milestone3_models.py`)

### `DimensionScore`
`dimension_name` (`"scope_clarity" | "timeline_risk" | "blocker_count"`), `score` (`0.0-100.0 | None`), `raw_count` (`int | None`), `normalized_health_contribution` (`0.0-100.0 | None`), `weight` (`float`), `status` (`"calculated" | "insufficient_data"`), `explanation`, `factors: list[str]`, `source_documents: list[str]`.

### `HealthAssessment`
`assessment_id`, `project_id`, `overall_health_score` (`0.0-100.0 | None`), `health_category` (`"Healthy" | "Needs Attention" | "At Risk" | "Critical" | "Insufficient Data"`), `is_partial_assessment: bool`, `scope_clarity_score`, `timeline_risk_score`, `blocker_count`, `open_blocker_count`, `resolved_blocker_count`, `blocked_task_count`, `pending_decision_count`, `dimensions: list[DimensionScore]`, `formula_description`, `main_reasons`, `missing_information`, `source_document_ids`, `source_documents`, `input_signature`, `calculated_at` (ISO-8601).

---

## 7. Milestone 3 Conversational Assistant Models (`src/milestone3_models.py`)

- **`AssistantResponse`:** `answer`, `intent`, `facts_from_documents`, `agent_findings_used`, `recommendations`, `missing_information`, `source_references: list[SourceReference]`, `insufficient_evidence: bool`, `needs_clarification: bool`.
- **`ConversationTurn`:** `turn_id`, `project_id`, `role` (`"user" | "assistant"`), `content`, `intent`, `facts_from_documents`, `agent_findings_used`, `recommendations`, `missing_information`, `source_references`, `insufficient_evidence`, `created_at` (ISO-8601).

---

## 8. Persistent SQLite Schema (`data/agent_results.db`)

Managed across `AgentResultStore` (`src/agent_store.py`) and `Milestone3Store` (`src/milestone3_store.py`):

- **`agent_runs`:** `run_id` (`TEXT PRIMARY KEY`), `agent_type`, `project_id`, `source_scope_hash`, `source_document_ids_json`, `source_document_names_json`, `structured_output_json`, `executed_at`, `model_identifier`, `processing_status`, `error_message`.
- **`agent_run_documents`:** `run_id`, `document_id`, `file_name` (`PRIMARY KEY (run_id, document_id)` with `ON DELETE CASCADE`).
- **`generated_documents`:** `generation_id` (`TEXT PRIMARY KEY`), `doc_type`, `project_id`, `scope_hash`, `source_document_ids_json`, `source_document_names_json`, `structured_output_json`, `generated_at`, `model_identifier`, `status`, `error_message`.
- **`health_assessments`:** `assessment_id` (`TEXT PRIMARY KEY`), `project_id`, `input_signature`, `overall_health_score` (`REAL`), `health_category`, `scope_clarity_score` (`REAL`), `timeline_risk_score` (`REAL`), `blocker_count` (`INTEGER`), `assessment_json`, `calculated_at`.
- **`conversation_messages`:** `turn_id` (`TEXT PRIMARY KEY`), `project_id`, `sequence_number` (`INTEGER`), `role`, `content`, `payload_json`, `created_at`.
- **`ingestion_events`:** `event_id` (`TEXT PRIMARY KEY`), `project_id`, `document_id`, `file_name`, `file_type`, `chunk_count` (`INTEGER`), `action` (`"indexed" | "incremental_added" | "reprocessed" | "replaced_version" | "skipped_duplicate" | "deleted" | "failed"`), `detail_message`, `recorded_at`.

---

## 9. Milestone 4 Incremental Upload Models (`src/models.py`, `src/milestone3_models.py`)

- **`IngestionResult`:** `status`, `message`, `document_id`, `file_name`, `file_type`, `chunk_count`, `extracted_characters`, `is_incremental: bool = False`, `replaced_document_id: str | None = None`, `ingestion_timestamp: str = ""`.
- **`IngestionEventRecord`:** `event_id`, `project_id`, `document_id`, `file_name`, `file_type`, `chunk_count`, `action: IngestionAction`, `detail_message`, `recorded_at` (ISO-8601 validated).
