from collections.abc import Iterator
from contextlib import contextmanager
import hashlib
import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from src.exceptions import AgentStorageError
from src.milestone3_models import (
    ConversationTurn,
    GeneratedDocType,
    GeneratedDocumentRecord,
    HealthAssessment,
    IngestionEventRecord,
)

logger = logging.getLogger(__name__)


class Milestone3Store:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self._initialize_tables()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(self.database_path))
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
        except sqlite3.Error as error:
            logger.exception("Failed connecting to Milestone 3 database.")
            raise AgentStorageError("Could not connect to project intelligence database.") from error

        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize_tables(self) -> None:
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS generated_documents (
                        generation_id TEXT PRIMARY KEY,
                        doc_type TEXT NOT NULL,
                        project_id TEXT NOT NULL,
                        scope_hash TEXT NOT NULL,
                        source_document_ids_json TEXT NOT NULL,
                        source_document_names_json TEXT NOT NULL,
                        structured_output_json TEXT NOT NULL,
                        generated_at TEXT NOT NULL,
                        model_identifier TEXT NOT NULL,
                        status TEXT NOT NULL,
                        error_message TEXT
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS health_assessments (
                        assessment_id TEXT PRIMARY KEY,
                        project_id TEXT NOT NULL,
                        input_signature TEXT NOT NULL,
                        overall_health_score REAL,
                        health_category TEXT NOT NULL,
                        scope_clarity_score REAL,
                        timeline_risk_score REAL,
                        blocker_count INTEGER,
                        assessment_json TEXT NOT NULL,
                        calculated_at TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS conversation_messages (
                        turn_id TEXT PRIMARY KEY,
                        project_id TEXT NOT NULL,
                        sequence_number INTEGER NOT NULL,
                        role TEXT NOT NULL,
                        content TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_gen_docs_lookup
                    ON generated_documents (doc_type, project_id, generated_at DESC)
                    """
                )
                connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_health_lookup
                    ON health_assessments (project_id, calculated_at DESC)
                    """
                )
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS ingestion_events (
                        event_id TEXT PRIMARY KEY,
                        project_id TEXT NOT NULL,
                        document_id TEXT NOT NULL,
                        file_name TEXT NOT NULL,
                        file_type TEXT NOT NULL,
                        chunk_count INTEGER NOT NULL,
                        action TEXT NOT NULL,
                        detail_message TEXT NOT NULL,
                        recorded_at TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_ingestion_events_lookup
                    ON ingestion_events (project_id, recorded_at DESC)
                    """
                )
                connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_chat_lookup
                    ON conversation_messages (project_id, sequence_number ASC)
                    """
                )
        except sqlite3.Error as error:
            logger.exception("Failed initializing Milestone 3 database tables.")
            raise AgentStorageError("Could not initialize Milestone 3 storage tables.") from error

    def _compute_scope_hash(
        self,
        doc_type: GeneratedDocType,
        project_id: str,
        document_ids: list[str],
        model_identifier: str,
    ) -> str:
        payload = json.dumps(
            {
                "doc_type": doc_type,
                "project_id": project_id,
                "document_ids": sorted(document_ids),
                "model_identifier": model_identifier,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]

    def save_generated_document(
        self,
        doc_type: GeneratedDocType,
        project_id: str,
        source_document_ids: list[str],
        source_document_names: list[str],
        structured_output: dict[str, Any],
        model_identifier: str,
        status: Literal["completed", "insufficient_information", "failed"],
        error_message: str | None = None,
    ) -> GeneratedDocumentRecord:
        generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        scope_hash = self._compute_scope_hash(
            doc_type=doc_type,
            project_id=project_id,
            document_ids=source_document_ids,
            model_identifier=model_identifier,
        )
        generation_id = f"{doc_type}_{scope_hash}"
        record = GeneratedDocumentRecord(
            generation_id=generation_id,
            doc_type=doc_type,
            project_id=project_id,
            source_document_ids=sorted(set(source_document_ids)),
            source_document_names=sorted(set(source_document_names)),
            structured_output=structured_output,
            generated_at=generated_at,
            model_identifier=model_identifier,
            status=status,
            error_message=error_message,
        )

        try:
            with self._connect() as connection:
                connection.execute(
                    "DELETE FROM generated_documents WHERE doc_type = ? AND project_id = ? AND scope_hash = ?",
                    (doc_type, project_id, scope_hash),
                )
                connection.execute(
                    """
                    INSERT INTO generated_documents (
                        generation_id,
                        doc_type,
                        project_id,
                        scope_hash,
                        source_document_ids_json,
                        source_document_names_json,
                        structured_output_json,
                        generated_at,
                        model_identifier,
                        status,
                        error_message
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.generation_id,
                        record.doc_type,
                        record.project_id,
                        scope_hash,
                        json.dumps(record.source_document_ids),
                        json.dumps(record.source_document_names),
                        json.dumps(record.structured_output),
                        record.generated_at,
                        record.model_identifier,
                        record.status,
                        record.error_message,
                    ),
                )
        except sqlite3.Error as error:
            logger.exception("Failed saving generated document '%s'.", generation_id)
            raise AgentStorageError("Could not persist generated document.") from error

        return record

    def _row_to_generated_record(self, row: sqlite3.Row) -> GeneratedDocumentRecord:
        try:
            return GeneratedDocumentRecord(
                generation_id=str(row["generation_id"]),
                doc_type=row["doc_type"],
                project_id=str(row["project_id"]),
                source_document_ids=json.loads(row["source_document_ids_json"]),
                source_document_names=json.loads(row["source_document_names_json"]),
                structured_output=json.loads(row["structured_output_json"]),
                generated_at=str(row["generated_at"]),
                model_identifier=str(row["model_identifier"]),
                status=row["status"],
                error_message=row["error_message"],
            )
        except Exception as error:
            logger.exception("Failed parsing stored generated document row.")
            raise AgentStorageError("Stored generated document record is corrupted.") from error

    def get_latest_generated_document(
        self,
        doc_type: GeneratedDocType,
        project_id: str = "default_project",
    ) -> GeneratedDocumentRecord | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    """
                    SELECT * FROM generated_documents
                    WHERE doc_type = ? AND project_id = ?
                    ORDER BY generated_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (doc_type, project_id),
                ).fetchone()
        except sqlite3.Error as error:
            logger.exception("Failed reading latest generated document.")
            raise AgentStorageError("Could not read generated documents.") from error

        if row is None:
            return None
        return self._row_to_generated_record(row)

    def _parse_health_row(self, raw_json: str) -> HealthAssessment:
        try:
            return HealthAssessment.model_validate(json.loads(raw_json))
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as error:
            logger.exception("Stored health assessment payload is malformed.")
            raise AgentStorageError("Stored health assessment is malformed.") from error

    def _parse_turn_row(self, raw_json: str) -> ConversationTurn:
        try:
            return ConversationTurn.model_validate(json.loads(raw_json))
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as error:
            logger.exception("Stored conversation turn payload is malformed.")
            raise AgentStorageError("Stored conversation history record is corrupted.") from error

    def save_health_assessment(self, assessment: HealthAssessment) -> HealthAssessment:
        try:
            with self._connect() as connection:
                existing = connection.execute(
                    """
                    SELECT assessment_json FROM health_assessments
                    WHERE project_id = ? AND input_signature = ?
                    ORDER BY calculated_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (assessment.project_id, assessment.input_signature),
                ).fetchone()
                if existing is not None:
                    return self._parse_health_row(existing["assessment_json"])

                connection.execute(
                    """
                    INSERT INTO health_assessments (
                        assessment_id,
                        project_id,
                        input_signature,
                        overall_health_score,
                        health_category,
                        scope_clarity_score,
                        timeline_risk_score,
                        blocker_count,
                        assessment_json,
                        calculated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        assessment.assessment_id,
                        assessment.project_id,
                        assessment.input_signature,
                        assessment.overall_health_score,
                        assessment.health_category,
                        assessment.scope_clarity_score,
                        assessment.timeline_risk_score,
                        assessment.blocker_count,
                        json.dumps(assessment.model_dump()),
                        assessment.calculated_at,
                    ),
                )
        except sqlite3.Error as error:
            logger.exception("Failed saving project health assessment.")
            raise AgentStorageError("Could not save project health assessment.") from error

        return assessment

    def get_latest_health_assessment(
        self, project_id: str = "default_project"
    ) -> HealthAssessment | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    """
                    SELECT assessment_json FROM health_assessments
                    WHERE project_id = ?
                    ORDER BY rowid DESC
                    LIMIT 1
                    """,
                    (project_id,),
                ).fetchone()
        except sqlite3.Error as error:
            logger.exception("Failed reading latest health assessment.")
            raise AgentStorageError("Could not read project health assessment.") from error

        if row is None:
            return None
        return self._parse_health_row(row["assessment_json"])

    def list_health_history(
        self, project_id: str = "default_project", limit: int = 10
    ) -> list[HealthAssessment]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    """
                    SELECT assessment_json FROM health_assessments
                    WHERE project_id = ?
                    ORDER BY rowid DESC
                    LIMIT ?
                    """,
                    (project_id, limit),
                ).fetchall()
        except sqlite3.Error as error:
            logger.exception("Failed reading health history.")
            raise AgentStorageError("Could not read health history.") from error

        return [self._parse_health_row(row["assessment_json"]) for row in rows]

    def append_conversation_turn(self, turn: ConversationTurn) -> ConversationTurn:
        try:
            with self._connect() as connection:
                seq_row = connection.execute(
                    "SELECT COALESCE(MAX(sequence_number), 0) AS max_seq FROM conversation_messages WHERE project_id = ?",
                    (turn.project_id,),
                ).fetchone()
                next_seq = int(seq_row["max_seq"]) + 1 if seq_row else 1
                connection.execute(
                    """
                    INSERT INTO conversation_messages (
                        turn_id,
                        project_id,
                        sequence_number,
                        role,
                        content,
                        payload_json,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        turn.turn_id or f"turn_{uuid.uuid4().hex[:12]}",
                        turn.project_id,
                        next_seq,
                        turn.role,
                        turn.content,
                        json.dumps(turn.model_dump()),
                        turn.created_at,
                    ),
                )
        except sqlite3.Error as error:
            logger.exception("Failed storing conversation turn.")
            raise AgentStorageError("Could not persist conversation turn.") from error

        return turn

    def get_conversation_history(
        self, project_id: str = "default_project", limit: int = 50
    ) -> list[ConversationTurn]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    """
                    SELECT payload_json FROM conversation_messages
                    WHERE project_id = ?
                    ORDER BY sequence_number ASC
                    LIMIT ?
                    """,
                    (project_id, limit),
                ).fetchall()
        except sqlite3.Error as error:
            logger.exception("Failed reading conversation history.")
            raise AgentStorageError("Could not read conversation history.") from error

        return [self._parse_turn_row(row["payload_json"]) for row in rows]

    def clear_conversation(self, project_id: str = "default_project") -> int:
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "DELETE FROM conversation_messages WHERE project_id = ?",
                    (project_id,),
                )
                return int(cursor.rowcount)
        except sqlite3.Error as error:
            logger.exception("Failed clearing conversation history.")
            raise AgentStorageError("Could not clear conversation history.") from error

    def record_ingestion_event(
        self,
        event: IngestionEventRecord,
    ) -> IngestionEventRecord:
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO ingestion_events (
                        event_id,
                        project_id,
                        document_id,
                        file_name,
                        file_type,
                        chunk_count,
                        action,
                        detail_message,
                        recorded_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.event_id or f"evt_{uuid.uuid4().hex[:12]}",
                        event.project_id,
                        event.document_id,
                        event.file_name,
                        event.file_type,
                        event.chunk_count,
                        event.action,
                        event.detail_message,
                        event.recorded_at,
                    ),
                )
        except sqlite3.Error as error:
            logger.exception("Failed saving ingestion event.")
            raise AgentStorageError("Could not persist ingestion history.") from error

        return event

    def list_ingestion_events(
        self, project_id: str = "default_project", limit: int = 25
    ) -> list[IngestionEventRecord]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    """
                    SELECT * FROM ingestion_events
                    WHERE project_id = ?
                    ORDER BY recorded_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (project_id, limit),
                ).fetchall()
        except sqlite3.Error as error:
            logger.exception("Failed listing ingestion events.")
            raise AgentStorageError("Could not load ingestion history.") from error

        events: list[IngestionEventRecord] = []
        for row in rows:
            try:
                events.append(
                    IngestionEventRecord(
                        event_id=str(row["event_id"]),
                        project_id=str(row["project_id"]),
                        document_id=str(row["document_id"]),
                        file_name=str(row["file_name"]),
                        file_type=str(row["file_type"]),
                        chunk_count=int(row["chunk_count"]),
                        action=row["action"],
                        detail_message=str(row["detail_message"]),
                        recorded_at=str(row["recorded_at"]),
                    )
                )
            except (ValidationError, ValueError, TypeError) as error:
                logger.exception("Stored ingestion event record is malformed.")
                raise AgentStorageError("Stored ingestion history record is corrupted.") from error
        return events
