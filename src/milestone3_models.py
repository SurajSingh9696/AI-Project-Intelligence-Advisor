from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.agent_models import (
    RiskLevel,
    RiskSeverity,
    SourceReference,
    validate_non_empty_text,
    validate_optional_date_text,
)

GeneratedDocType = Literal["user_stories", "risk_register", "action_items"]
HealthCategory = Literal[
    "Healthy",
    "Needs Attention",
    "At Risk",
    "Critical",
    "Insufficient Data",
]
DimensionName = Literal["scope_clarity", "timeline_risk", "blocker_count"]


class GeneratedUserStory(BaseModel):
    model_config = ConfigDict(extra="ignore")

    story_id: str
    user_role: str
    role_requires_clarification: bool = False
    story_description: str
    business_value: str
    related_objective: str
    related_deliverable: str
    acceptance_criteria: list[str] = Field(min_length=1)
    acceptance_criteria_status: Literal["grounded", "suggested"] = "grounded"
    priority: Literal["Low", "Medium", "High", "Critical", "Unspecified"] = "Unspecified"
    source_document: str
    source_references: list[SourceReference] = Field(min_length=1)
    generation_status: Literal["extracted", "suggested"] = "extracted"

    @field_validator(
        "story_id",
        "user_role",
        "story_description",
        "business_value",
        "related_objective",
        "related_deliverable",
        "source_document",
    )
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)

    @field_validator("story_description")
    @classmethod
    def check_user_story_format(cls, value: str) -> str:
        lowered = value.lower()
        pos_as = lowered.find("as a")
        pos_want = lowered.find("i want")
        pos_so = lowered.find("so that")
        if pos_as == -1 or pos_want == -1 or pos_so == -1 or not (pos_as < pos_want < pos_so):
            raise ValueError(
                "story_description must follow 'As a [role], I want [capability], so that [benefit].'"
            )
        return value


class UserStoryDocument(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = "Generated Project User Stories"
    summary: str
    generated_user_stories: list[GeneratedUserStory] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)
    status: Literal["completed", "insufficient_information"] = "completed"

    @field_validator("title", "summary")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class RiskRegisterEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    risk_id: str
    risk_title: str
    risk_description: str
    category: str
    likelihood: RiskLevel
    impact: RiskLevel
    severity: RiskSeverity = "Medium"
    source_origin: Literal[
        "source_document",
        "risk_detection_agent",
        "newly_inferred",
    ] = "source_document"
    potential_consequence: str
    recommended_mitigation: str
    contingency_action: str
    contingency_is_recommendation: bool = True
    risk_status: Literal["Open", "Mitigating", "Monitoring", "Closed", "Unknown"] = "Unknown"
    source_documents: list[str] = Field(min_length=1)
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator(
        "risk_id",
        "risk_title",
        "risk_description",
        "category",
        "potential_consequence",
        "recommended_mitigation",
        "contingency_action",
    )
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class RiskRegisterDocument(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = "Generated Project Risk Register"
    summary: str
    project_risk_register: list[RiskRegisterEntry] = Field(default_factory=list)
    duplicate_risks_merged_count: int = 0
    missing_information: list[str] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)
    status: Literal["completed", "insufficient_information"] = "completed"

    @field_validator("title", "summary")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class GeneratedActionItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    action_id: str
    action_description: str
    related_milestone: str | None = None
    related_deliverable: str | None = None
    assigned_person: str | None = None
    due_date: str | None = None
    priority: Literal["Low", "Medium", "High", "Critical", "Unknown"] = "Unknown"
    status: Literal[
        "Pending",
        "In Progress",
        "Completed",
        "Blocked",
        "Unassigned",
        "Unknown",
    ] = "Unknown"
    related_blocker: str | None = None
    source_documents: list[str] = Field(min_length=1)
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator("action_id", "action_description")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)

    @field_validator("due_date")
    @classmethod
    def check_due_date(cls, value: str | None) -> str | None:
        return validate_optional_date_text(value)

    @model_validator(mode="after")
    def normalize_unassigned(self) -> "GeneratedActionItem":
        if self.assigned_person is not None and not self.assigned_person.strip():
            self.assigned_person = None
        if self.assigned_person is None and self.status == "Unknown":
            self.status = "Unassigned"
        return self


class ActionItemListDocument(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = "Generated Structured Action Item List"
    summary: str
    action_item_list: list[GeneratedActionItem] = Field(default_factory=list)
    duplicate_actions_merged_count: int = 0
    missing_information: list[str] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)
    status: Literal["completed", "insufficient_information"] = "completed"

    @field_validator("title", "summary")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class GeneratedDocumentRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    generation_id: str
    doc_type: GeneratedDocType
    project_id: str
    source_document_ids: list[str]
    source_document_names: list[str]
    structured_output: dict[str, Any]
    generated_at: str
    model_identifier: str
    status: Literal["completed", "insufficient_information", "failed"]
    error_message: str | None = None

    @field_validator("generated_at")
    @classmethod
    def check_timestamp(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value


class DimensionScore(BaseModel):
    model_config = ConfigDict(extra="ignore")

    dimension_name: DimensionName
    score: float | None = None
    raw_count: int | None = None
    normalized_health_contribution: float | None = None
    weight: float
    status: Literal["calculated", "insufficient_data"]
    explanation: str
    factors: list[str] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)

    @field_validator("score", "normalized_health_contribution")
    @classmethod
    def check_score_bounds(cls, value: float | None) -> float | None:
        if value is not None and (value < 0.0 or value > 100.0):
            raise ValueError("Score values must be between 0.0 and 100.0.")
        return value


class HealthAssessment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    assessment_id: str
    project_id: str
    overall_health_score: float | None = None
    health_category: HealthCategory
    is_partial_assessment: bool = False
    scope_clarity_score: float | None = None
    timeline_risk_score: float | None = None
    blocker_count: int | None = None
    open_blocker_count: int = 0
    resolved_blocker_count: int = 0
    blocked_task_count: int = 0
    pending_decision_count: int = 0
    dimensions: list[DimensionScore]
    formula_description: str
    main_reasons: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    source_document_ids: list[str] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)
    input_signature: str
    calculated_at: str

    @field_validator("overall_health_score", "scope_clarity_score", "timeline_risk_score")
    @classmethod
    def check_bounds(cls, value: float | None) -> float | None:
        if value is not None and (value < 0.0 or value > 100.0):
            raise ValueError("Health scores must be between 0.0 and 100.0.")
        return value

    @field_validator("calculated_at")
    @classmethod
    def check_timestamp(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value


class AssistantResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    answer: str
    intent: str = "general_project_query"
    facts_from_documents: list[str] = Field(default_factory=list)
    agent_findings_used: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    source_references: list[SourceReference] = Field(default_factory=list)
    insufficient_evidence: bool = False
    needs_clarification: bool = False

    @field_validator("answer")
    @classmethod
    def check_answer(cls, value: str) -> str:
        return validate_non_empty_text(value)


class ConversationTurn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    turn_id: str
    project_id: str
    role: Literal["user", "assistant"]
    content: str
    intent: str | None = None
    facts_from_documents: list[str] = Field(default_factory=list)
    agent_findings_used: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    source_references: list[SourceReference] = Field(default_factory=list)
    insufficient_evidence: bool = False
    created_at: str

    @field_validator("created_at")
    @classmethod
    def check_timestamp(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value


IngestionAction = Literal[
    "indexed",
    "incremental_added",
    "reprocessed",
    "replaced_version",
    "skipped_duplicate",
    "deleted",
    "failed",
]


class IngestionEventRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    event_id: str
    project_id: str = "default_project"
    document_id: str
    file_name: str
    file_type: str
    chunk_count: int = 0
    action: IngestionAction
    detail_message: str
    recorded_at: str

    @field_validator("recorded_at")
    @classmethod
    def check_event_timestamp(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value
