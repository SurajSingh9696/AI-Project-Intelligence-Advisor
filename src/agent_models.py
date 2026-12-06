import re
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ISO_DATE_LIKE_PATTERN = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$")
FindingOrigin = Literal["documented", "inferred"]
RiskLevel = Literal["Low", "Medium", "High"]
RiskSeverity = Literal["Low", "Medium", "High", "Critical"]
DeliveryOutlookCategory = Literal[
    "On Track",
    "At Risk",
    "Delayed",
    "Insufficient Information",
]
AgentType = Literal["scope_extraction", "risk_forecasting", "blocker_action"]
ProcessingStatus = Literal["completed", "insufficient_information", "failed"]


def validate_optional_date_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if ISO_DATE_LIKE_PATTERN.match(cleaned):
        try:
            parsed = date.fromisoformat(cleaned)
        except ValueError as error:
            raise ValueError(f"Invalid calendar date '{cleaned}'.") from error
        return parsed.isoformat()
    return cleaned


def validate_non_empty_text(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Field must not be empty.")
    return cleaned


class SourceReference(BaseModel):
    model_config = ConfigDict(extra="ignore")

    document_id: str
    file_name: str
    file_type: str
    chunk_id: str
    source_location: str
    page_number: int | None = None
    source_date: str | None = None
    evidence_excerpt: str

    @field_validator("document_id", "file_name", "file_type", "chunk_id", "source_location", "evidence_excerpt")
    @classmethod
    def check_required_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)

    @field_validator("page_number")
    @classmethod
    def check_positive_page(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("page_number must be greater than zero.")
        return value

    @field_validator("source_date")
    @classmethod
    def check_source_date(cls, value: str | None) -> str | None:
        return validate_optional_date_text(value)


class GoalItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    description: str
    goal_type: Literal[
        "primary_goal",
        "secondary_objective",
        "business_purpose",
        "problem_statement",
        "intended_outcome",
    ]
    origin: FindingOrigin = "documented"
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator("title", "description")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class DeliverableItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    category: Literal[
        "main_deliverable",
        "supporting_deliverable",
        "software_module",
        "expected_output",
        "document_or_report",
        "expected_feature",
    ]
    description: str
    source_document: str
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator("name", "description", "source_document")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class MilestoneItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    milestone_name: str
    objective: str
    planned_activities: list[str] = Field(default_factory=list)
    start_date: str | None = None
    end_date: str | None = None
    estimated_duration: str | None = None
    dependencies: list[str] = Field(default_factory=list)
    completion_status: Literal[
        "planned",
        "in_progress",
        "completed",
        "delayed",
        "not_stated",
    ] = "not_stated"
    is_explicitly_completed: bool = False
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator("milestone_name", "objective")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)

    @field_validator("start_date", "end_date")
    @classmethod
    def check_dates(cls, value: str | None) -> str | None:
        return validate_optional_date_text(value)

    @model_validator(mode="after")
    def sync_completion_flag(self) -> "MilestoneItem":
        if self.is_explicitly_completed and self.completion_status != "completed":
            raise ValueError(
                "is_explicitly_completed can only be True when completion_status is 'completed'."
            )
        return self


class TimelineItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    event_or_deadline: str
    timeline_type: Literal[
        "project_deadline",
        "milestone_deadline",
        "task_deadline",
        "important_date",
        "duration_estimate",
        "schedule_constraint",
    ]
    date_or_duration_text: str
    is_ambiguous: bool = False
    clarification_note: str | None = None
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator("event_or_deadline", "date_or_duration_text")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)

    @field_validator("date_or_duration_text")
    @classmethod
    def check_iso_if_numeric_date(cls, value: str) -> str:
        validated = validate_optional_date_text(value)
        return validated or value


class ResponsibilityItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    owner: str = "Unknown"
    assigned_team: str | None = None
    assigned_item: str
    role_or_responsibility: str
    ownership_status: Literal["explicitly_assigned", "unassigned", "unknown"]
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator("owner", "assigned_item", "role_or_responsibility")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class ScopeExtractionResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project_overview: str
    project_goals: list[GoalItem] = Field(default_factory=list)
    objectives: list[GoalItem] = Field(default_factory=list)
    deliverables: list[DeliverableItem] = Field(default_factory=list)
    milestones: list[MilestoneItem] = Field(default_factory=list)
    timelines: list[TimelineItem] = Field(default_factory=list)
    responsibilities: list[ResponsibilityItem] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)
    supporting_evidence: list[SourceReference] = Field(default_factory=list)
    status: Literal["completed", "insufficient_information"] = "completed"

    @field_validator("project_overview")
    @classmethod
    def check_overview(cls, value: str) -> str:
        return validate_non_empty_text(value)


class IdentifiedRisk(BaseModel):
    model_config = ConfigDict(extra="ignore")

    risk_title: str
    description: str
    category: Literal[
        "Schedule",
        "Dependency",
        "Resource",
        "Scope",
        "Technical",
        "Testing",
        "Documentation",
        "External",
        "Compliance",
        "Other",
    ]
    origin: FindingOrigin
    likelihood: RiskLevel
    impact: RiskLevel
    severity: RiskSeverity = "Medium"
    potential_consequences: str
    recommended_mitigation: str
    source_document: str
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator(
        "risk_title",
        "description",
        "potential_consequences",
        "recommended_mitigation",
        "source_document",
    )
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class DependencyGap(BaseModel):
    model_config = ConfigDict(extra="ignore")

    related_task_or_deliverable: str
    dependency_description: str
    gap_type: Literal[
        "missing_prerequisite",
        "unavailable_resource",
        "external_dependency",
        "unassigned_dependency",
        "incomplete_upstream",
        "unclear_ownership",
        "schedule_blocking",
    ]
    origin: FindingOrigin
    potential_impact: str
    responsible_person: str | None = None
    recommended_next_action: str
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator(
        "related_task_or_deliverable",
        "dependency_description",
        "potential_impact",
        "recommended_next_action",
    )
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class DeliveryChallenge(BaseModel):
    model_config = ConfigDict(extra="ignore")

    challenge_title: str
    challenge_category: Literal[
        "delayed_activity",
        "missing_deliverable",
        "unclear_responsibility",
        "incomplete_documentation",
        "technical_dependency",
        "resource_limitation",
        "schedule_conflict",
        "unresolved_issue",
    ]
    description: str
    origin: FindingOrigin
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator("challenge_title", "description")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class DeliveryForecast(BaseModel):
    model_config = ConfigDict(extra="ignore")

    outlook: DeliveryOutlookCategory
    rationale: str
    forecast_basis_signals: list[str] = Field(default_factory=list)
    explicit_missed_or_slipped_deadlines: list[str] = Field(default_factory=list)
    documented_progress_signals: list[str] = Field(default_factory=list)
    missing_forecast_inputs: list[str] = Field(default_factory=list)
    predicted_delivery_date: str | None = None

    @field_validator("rationale")
    @classmethod
    def check_rationale(cls, value: str) -> str:
        return validate_non_empty_text(value)

    @field_validator("predicted_delivery_date")
    @classmethod
    def check_predicted_date(cls, value: str | None) -> str | None:
        return validate_optional_date_text(value)


class RiskForecastResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str
    schedule_risks: list[IdentifiedRisk] = Field(default_factory=list)
    dependency_gaps: list[DependencyGap] = Field(default_factory=list)
    delivery_challenges: list[DeliveryChallenge] = Field(default_factory=list)
    delivery_forecast: DeliveryForecast
    missing_information: list[str] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)
    status: Literal["completed", "insufficient_information"] = "completed"

    @field_validator("summary")
    @classmethod
    def check_summary(cls, value: str) -> str:
        return validate_non_empty_text(value)


class PendingDecision(BaseModel):
    model_config = ConfigDict(extra="ignore")

    decision_description: str
    context: str
    pending_reason: str
    related_project_area: str
    decision_status: Literal["pending", "unclear"] = "pending"
    responsible_person: str | None = None
    source_document: str
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator(
        "decision_description",
        "context",
        "pending_reason",
        "related_project_area",
        "source_document",
    )
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class ResolvedDecisionReference(BaseModel):
    model_config = ConfigDict(extra="ignore")

    decision_description: str
    source_document: str
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator("decision_description", "source_document")
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class UnresolvedBlocker(BaseModel):
    model_config = ConfigDict(extra="ignore")

    blocker_title: str
    description: str
    category: Literal[
        "Technical",
        "Missing Information",
        "Resource Constraint",
        "External Dependency",
        "Delayed Approval",
        "Incomplete Task",
        "Team Issue",
        "Missing Input",
        "Other",
    ]
    related_task_or_milestone: str
    impact: str
    responsible_person: str | None = None
    current_status: Literal["open", "in_progress", "escalated", "unknown"] = "unknown"
    source_document: str
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator(
        "blocker_title",
        "description",
        "related_task_or_milestone",
        "impact",
        "source_document",
    )
    @classmethod
    def check_strings(cls, value: str) -> str:
        return validate_non_empty_text(value)


class ActionItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    action_description: str
    assigned_person: str | None = None
    related_task: str | None = None
    related_milestone: str | None = None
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
    source_date: str | None = None
    source_documents: list[str] = Field(min_length=1)
    source_references: list[SourceReference] = Field(min_length=1)

    @field_validator("action_description")
    @classmethod
    def check_description(cls, value: str) -> str:
        return validate_non_empty_text(value)

    @field_validator("due_date", "source_date")
    @classmethod
    def check_dates(cls, value: str | None) -> str | None:
        return validate_optional_date_text(value)

    @model_validator(mode="after")
    def normalize_unassigned_owner(self) -> "ActionItem":
        if self.assigned_person is not None and not self.assigned_person.strip():
            self.assigned_person = None
        if self.assigned_person is None and self.status == "Unknown":
            self.status = "Unassigned"
        return self


class BlockerActionResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str
    pending_decisions: list[PendingDecision] = Field(default_factory=list)
    resolved_decisions: list[ResolvedDecisionReference] = Field(default_factory=list)
    unresolved_blockers: list[UnresolvedBlocker] = Field(default_factory=list)
    assigned_action_items: list[ActionItem] = Field(default_factory=list)
    duplicate_actions_merged_count: int = 0
    missing_information: list[str] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)
    status: Literal["completed", "insufficient_information"] = "completed"

    @field_validator("summary")
    @classmethod
    def check_summary(cls, value: str) -> str:
        return validate_non_empty_text(value)


class AgentRunRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    run_id: str
    agent_type: AgentType
    project_id: str
    source_document_ids: list[str]
    source_document_names: list[str]
    structured_output: dict[str, Any]
    executed_at: str
    model_identifier: str
    processing_status: ProcessingStatus
    error_message: str | None = None

    @field_validator("executed_at")
    @classmethod
    def check_iso_timestamp(cls, value: str) -> str:
        try:
            datetime.fromisoformat(value)
        except ValueError as error:
            raise ValueError("executed_at must be a valid ISO-8601 timestamp.") from error
        return value
