# Internal Service & Interface Documentation — AI Project Intelligence & Risk Advisor

> **Architecture Note:** This application is a unified local Python/Streamlit web application (`app.py`) rather than an HTTP microservice server. Therefore, it does not expose public REST API endpoints. Below are the implemented internal Python service interfaces spanning **Milestone 1** through **Milestone 4**.

---

## 1. Milestone 1 & Incremental Upload Interfaces

### `DocumentIngestionPipeline.ingest_stream(...)` & `.ingest_file_path(...)` & `.ingest_bytes(...)`
- **Module:** `src/ingestion_pipeline.py`
- **Parameters (`ingest_stream`):** `file_name: str`, `file_stream: BinaryIO`, `declared_size_bytes: int | None = None`, `reprocess: bool = False`, `replace_same_filename: bool = False`, `status_callback: Callable[[str], None] | None = None`
- **Returns:** `IngestionResult` (`status`, `message`, `document_id`, `file_name`, `file_type`, `chunk_count`, `extracted_characters`, `is_incremental`, `replaced_document_id`, `ingestion_timestamp`)
- **Raises:** `UnsupportedFileTypeError`, `InvalidFileError`, `DocumentExtractionError`, `ChunkingError`, `EmbeddingError`, `VectorStoreError`

### `VectorStore` Rollback & Filename Lookup (`src/vector_store.py`)
- **`get_document_ids_by_filename(file_name: str) -> list[str]`**
- **`export_document_snapshot(document_id: str) -> dict[str, Any]`**
- **`restore_document_snapshot(snapshot: dict[str, Any]) -> None`**

### `RetrievalService.search(...)`
- **Module:** `src/retrieval_service.py`
- **Parameters:** `search_query: str`, `top_k: int | None = None`, `min_similarity_threshold: float | None = None`, `document_id: str | None = None`
- **Returns:** `SearchResponse` (`search_query`, `retrieved_chunks: list[RetrievedChunk]`, `total_candidates_checked`, `message`)
- **Raises:** `RetrievalError`

---

## 2. Milestone 2 Project Intelligence Agent Interfaces

### Scope & Deliverable Extraction (`src/agents/scope_extraction_agent.py`)
- **`extract_project_scope(retrieval_service, llm_client, agent_store, config, project_id="default_project", document_id=None) -> tuple[ScopeExtractionResult, AgentRunRecord]`**

### Risk Detection & Delivery Forecasting (`src/agents/risk_detection_agent.py`)
- **`identify_project_risks(retrieval_service, llm_client, agent_store, config, project_id="default_project", document_id=None) -> tuple[RiskForecastResult, AgentRunRecord]`**
- **`calculate_risk_severity(likelihood, impact) -> Literal["Low", "Medium", "High", "Critical"]`**
- **`forecast_delivery_challenges(schedule_risks, dependency_gaps, delivery_challenges, delivery_forecast) -> DeliveryForecast`**

### Blocker & Action Item Identification (`src/agents/blocker_action_agent.py`)
- **`analyze_blockers_and_actions(retrieval_service, llm_client, agent_store, config, project_id="default_project", document_id=None) -> tuple[BlockerActionResult, AgentRunRecord]`**
- **`identify_project_blockers(...) -> list[UnresolvedBlocker]`**
- **`extract_assigned_action_items(...) -> list[ActionItem]`**
- **`deduplicate_action_items(action_items: list[ActionItem]) -> tuple[list[ActionItem], int]`**

---

## 3. Milestone 3 Documentation Generation & Export Interfaces

### Documentation Generator (`src/documentation_generation/doc_generator.py`)
- **`generate_user_stories(retrieval_service, llm_client, agent_store, milestone3_store, config, project_id="default_project", document_id=None) -> tuple[UserStoryDocument, GeneratedDocumentRecord]`**
- **`generate_project_risk_register(retrieval_service, llm_client, agent_store, milestone3_store, config, project_id="default_project", document_id=None) -> tuple[RiskRegisterDocument, GeneratedDocumentRecord]`**
- **`generate_action_item_list(retrieval_service, llm_client, agent_store, milestone3_store, config, project_id="default_project", document_id=None) -> tuple[ActionItemListDocument, GeneratedDocumentRecord]`**
- **Raises:** `RetrievalError`, `AgentValidationError`, `DocumentationGenerationError`, `AgentStorageError`

### Multi-Format Exporter (`src/documentation_generation/doc_exporter.py`)
- **`export_generated_document(record: GeneratedDocumentRecord, export_format: Literal["markdown", "csv", "docx", "pdf"], output_dir: Path | None = None) -> tuple[bytes, str, str]`**
- **Returns:** `(file_bytes, file_name, mime_type)` and optionally saves to `output_dir` (defaults to `data/generated_documents/` in UI).
- **Raises:** `DocumentExportError`

---

## 4. Milestone 3 Project Health Scoring Interfaces (`src/health_scoring/health_calculator.py`)

- **`calculate_scope_clarity(scope_result: ScopeExtractionResult | None, weight: float = 0.40) -> DimensionScore`**
- **`calculate_timeline_risk(risk_result: RiskForecastResult | None, scope_result: ScopeExtractionResult | None = None, weight: float = 0.40) -> DimensionScore`**
- **`count_project_blockers(blocker_result: BlockerActionResult | None, penalty_per_blocker: float = 15.0, weight: float = 0.20) -> tuple[DimensionScore, int, int, int, int]`**
  - Returns `(dimension_score, open_blocker_count, resolved_blocker_count, blocked_task_count, pending_decision_count)`.
- **`calculate_project_health(scope_result, risk_result, blocker_result, config, project_id="default_project", source_document_ids=None, source_documents=None, input_signature="") -> HealthAssessment`**
- **`refresh_project_health(vector_store, agent_store, milestone3_store, config, project_id="default_project", force_recalculate=False) -> HealthAssessment`**
- **`find_stale_agent_documents(indexed_documents: list[IndexedDocumentSummary], agent_store: AgentResultStore, project_id: str = "default_project") -> dict[str, list[str]]`**
- **Raises:** `HealthScoringError`, `AgentStorageError`

---

## 5. Milestone 3 Conversational Assistant Interfaces (`src/conversational_assistant/assistant.py`)

- **`classify_question_intent(user_question: str) -> str`**
- **`retrieve_conversation_context(user_question, retrieval_service, agent_store, health_assessment, config, project_id="default_project", document_id=None, conversation_history=None) -> tuple[str, list[RetrievedChunk], str, bool]`**
- **`answer_project_question(user_question, retrieval_service, llm_client, agent_store, milestone3_store, config, project_id="default_project", document_id=None) -> tuple[AssistantResponse, ConversationTurn]`**
- **Raises:** `AssistantError`, `RetrievalError`, `AgentValidationError`, `AgentStorageError`

---

## 6. Persistent Storage & LLM Client Interfaces

### `AgentResultStore` (`src/agent_store.py`)
- `save_run(...) -> AgentRunRecord`
- `get_latest_run(agent_type, project_id="default_project") -> AgentRunRecord | None`
- `list_runs(agent_type=None, project_id="default_project", limit=20) -> list[AgentRunRecord]`
- `get_runs_for_document(document_id: str) -> list[AgentRunRecord]`

### `Milestone3Store` (`src/milestone3_store.py`)
- `save_generated_document(...) -> GeneratedDocumentRecord`
- `get_latest_generated_document(doc_type, project_id="default_project") -> GeneratedDocumentRecord | None`
- `save_health_assessment(assessment: HealthAssessment) -> HealthAssessment`
- `get_latest_health_assessment(project_id="default_project") -> HealthAssessment | None`
- `list_health_history(project_id="default_project", limit=10) -> list[HealthAssessment]`
- `append_conversation_turn(turn: ConversationTurn) -> ConversationTurn`
- `get_conversation_history(project_id="default_project", limit=50) -> list[ConversationTurn]`
- `clear_conversation(project_id="default_project") -> int`
- `record_ingestion_event(event: IngestionEventRecord) -> IngestionEventRecord`
- `list_ingestion_events(project_id="default_project", limit=25) -> list[IngestionEventRecord]`

### `LLMClient` (`src/llm_client.py`)
- `generate_json(system_prompt: str, user_prompt: str) -> dict[str, Any]`
- **Raises:** `LLMConfigurationError`, `LLMAuthenticationError`, `LLMRateLimitError`, `LLMTimeoutError`, `LLMProviderError`, `LLMResponseError`
