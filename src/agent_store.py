from collections.abc import Iterator
from contextlib import contextmanager
import hashlib
import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.agent_models import AgentRunRecord, AgentType, ProcessingStatus
from src.exceptions import AgentStorageError

logger = logging.getLogger(__name__)


class AgentResultStore:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self._initialize_database()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(self.database_path))
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
        except sqlite3.Error as error:
            logger.exception("Failed connecting to agent results database.")
            raise AgentStorageError("Could not connect to agent results storage.") from error

        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize_database(self) -> None:
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS agent_runs (
                        run_id TEXT PRIMARY KEY,
                        agent_type TEXT NOT NULL,
                        project_id TEXT NOT NULL,
                        source_scope_hash TEXT NOT NULL,
                        source_document_ids_json TEXT NOT NULL,
                        source_document_names_json TEXT NOT NULL,
                        structured_output_json TEXT NOT NULL,
                        executed_at TEXT NOT NULL,
                        model_identifier TEXT NOT NULL,
                        processing_status TEXT NOT NULL,
                        error_message TEXT
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS agent_run_documents (
                        run_id TEXT NOT NULL,
                        document_id TEXT NOT NULL,
                        file_name TEXT NOT NULL,
                        PRIMARY KEY (run_id, document_id),
                        FOREIGN KEY (run_id) REFERENCES agent_runs(run_id) ON DELETE CASCADE
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_agent_runs_lookup
                    ON agent_runs (agent_type, project_id, executed_at DESC)
                    """
                )
        except sqlite3.Error as error:
            logger.exception("Failed initializing agent results schema.")
            raise AgentStorageError("Could not initialize agent results storage.") from error

    def _compute_scope_hash(
        self,
        agent_type: AgentType,
        project_id: str,
        document_ids: list[str],
        model_identifier: str,
    ) -> str:
        payload = json.dumps(
            {
                "agent_type": agent_type,
                "project_id": project_id,
                "document_ids": sorted(document_ids),
                "model_identifier": model_identifier,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]

    def save_run(
        self,
        agent_type: AgentType,
        project_id: str,
        source_document_ids: list[str],
        source_document_names: list[str],
        structured_output: dict[str, Any],
        model_identifier: str,
        processing_status: ProcessingStatus,
        error_message: str | None = None,
    ) -> AgentRunRecord:
        executed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        scope_hash = self._compute_scope_hash(
            agent_type=agent_type,
            project_id=project_id,
            document_ids=source_document_ids,
            model_identifier=model_identifier,
        )
        run_id = f"{agent_type}_{scope_hash}"
        record = AgentRunRecord(
            run_id=run_id,
            agent_type=agent_type,
            project_id=project_id,
            source_document_ids=sorted(set(source_document_ids)),
            source_document_names=sorted(set(source_document_names)),
            structured_output=structured_output,
            executed_at=executed_at,
            model_identifier=model_identifier,
            processing_status=processing_status,
            error_message=error_message,
        )

        document_pairs = list(
            dict.fromkeys(zip(source_document_ids, source_document_names))
        )

        try:
            with self._connect() as connection:
                connection.execute(
                    "DELETE FROM agent_runs WHERE agent_type = ? AND project_id = ? AND source_scope_hash = ?",
                    (agent_type, project_id, scope_hash),
                )
                connection.execute(
                    """
                    INSERT INTO agent_runs (
                        run_id,
                        agent_type,
                        project_id,
                        source_scope_hash,
                        source_document_ids_json,
                        source_document_names_json,
                        structured_output_json,
                        executed_at,
                        model_identifier,
                        processing_status,
                        error_message
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.run_id,
                        record.agent_type,
                        record.project_id,
                        scope_hash,
                        json.dumps(record.source_document_ids),
                        json.dumps(record.source_document_names),
                        json.dumps(record.structured_output),
                        record.executed_at,
                        record.model_identifier,
                        record.processing_status,
                        record.error_message,
                    ),
                )
                for doc_id, file_name in document_pairs:
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO agent_run_documents (run_id, document_id, file_name)
                        VALUES (?, ?, ?)
                        """,
                        (record.run_id, doc_id, file_name),
                    )
        except sqlite3.Error as error:
            logger.exception("Failed saving agent run '%s'.", run_id)
            raise AgentStorageError("Could not persist agent results to database.") from error

        return record

    def _row_to_record(self, row: sqlite3.Row) -> AgentRunRecord:
        try:
            return AgentRunRecord(
                run_id=str(row["run_id"]),
                agent_type=row["agent_type"],
                project_id=str(row["project_id"]),
                source_document_ids=json.loads(row["source_document_ids_json"]),
                source_document_names=json.loads(row["source_document_names_json"]),
                structured_output=json.loads(row["structured_output_json"]),
                executed_at=str(row["executed_at"]),
                model_identifier=str(row["model_identifier"]),
                processing_status=row["processing_status"],
                error_message=row["error_message"],
            )
        except Exception as error:
            logger.exception("Stored agent run record is malformed.")
            raise AgentStorageError("Stored agent run record could not be parsed.") from error

    def get_latest_run(
        self,
        agent_type: AgentType,
        project_id: str = "default_project",
    ) -> AgentRunRecord | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    """
                    SELECT * FROM agent_runs
                    WHERE agent_type = ? AND project_id = ?
                    ORDER BY executed_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (agent_type, project_id),
                ).fetchone()
        except sqlite3.Error as error:
            logger.exception("Failed reading latest agent run.")
            raise AgentStorageError("Could not read saved agent results.") from error

        if row is None:
            return None
        return self._row_to_record(row)

    def list_runs(
        self,
        agent_type: AgentType | None = None,
        project_id: str = "default_project",
        limit: int = 20,
    ) -> list[AgentRunRecord]:
        try:
            with self._connect() as connection:
                if agent_type is not None:
                    rows = connection.execute(
                        """
                        SELECT * FROM agent_runs
                        WHERE agent_type = ? AND project_id = ?
                        ORDER BY executed_at DESC, rowid DESC
                        LIMIT ?
                        """,
                        (agent_type, project_id, limit),
                    ).fetchall()
                else:
                    rows = connection.execute(
                        """
                        SELECT * FROM agent_runs
                        WHERE project_id = ?
                        ORDER BY executed_at DESC, rowid DESC
                        LIMIT ?
                        """,
                        (project_id, limit),
                    ).fetchall()
        except sqlite3.Error as error:
            logger.exception("Failed listing agent runs.")
            raise AgentStorageError("Could not list stored agent runs.") from error

        return [self._row_to_record(row) for row in rows]

    def get_runs_for_document(self, document_id: str) -> list[AgentRunRecord]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    """
                    SELECT ar.*
                    FROM agent_runs ar
                    INNER JOIN agent_run_documents ard ON ar.run_id = ard.run_id
                    WHERE ard.document_id = ?
                    ORDER BY ar.executed_at DESC, ar.rowid DESC
                    """,
                    (document_id,),
                ).fetchall()
        except sqlite3.Error as error:
            logger.exception("Failed querying runs by document '%s'.", document_id)
            raise AgentStorageError("Could not query agent runs for document.") from error

        return [self._row_to_record(row) for row in rows]
