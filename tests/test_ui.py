from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.agent_store import AgentResultStore
from src.config import AppConfig
from src.embedding_service import EmbeddingService
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.milestone3_store import Milestone3Store
from src.vector_store import VectorStore
from tests.conftest import build_sample_pdf_bytes
from tests.test_milestone2_integration import CrossFormatEvidenceLLM
from tests.test_milestone3_integration import UnifiedMilestone3LLM
from tests.test_milestone4_incremental_and_dashboard import IncrementalAwareStubLLM


def test_streamlit_app_renders_and_validates_empty_search(
    isolated_config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    st.cache_resource.clear()
    monkeypatch.setattr("src.config.load_config", lambda: isolated_config)

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app_test = AppTest.from_file(str(app_path), default_timeout=45).run()

    assert not app_test.exception
    assert [title.value for title in app_test.title] == [
        "AI Project Intelligence & Risk Advisor"
    ]
    assert any("Project Intelligence Agents" in header.value for header in app_test.header)

    search_input = app_test.text_input[0]
    search_input.set_value("   ")
    submit_buttons = [
        button for button in app_test.button if "Search documents" in button.label
    ]
    assert len(submit_buttons) == 1
    submit_buttons[0].click().run()

    assert not app_test.exception
    assert any("enter a search query" in err.value for err in app_test.error)
    st.cache_resource.clear()


def test_streamlit_app_displays_retrieved_results_with_clean_metadata(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )
    pipeline.ingest_bytes(
        "delivery_risks.pdf",
        build_sample_pdf_bytes(
            [
                "Project Charter Overview: Scope covers automated invoice reconciliation.",
                "Vendor API delay pushes integration testing back by three weeks.",
            ]
        ),
    )

    st.cache_resource.clear()
    monkeypatch.setattr("src.config.load_config", lambda: isolated_config)

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app_test = AppTest.from_file(str(app_path), default_timeout=45).run()

    assert not app_test.exception
    assert any(metric.label == "Indexed documents" and metric.value == "1" for metric in app_test.metric)

    search_input = app_test.text_input[0]
    search_input.set_value("Why is integration testing delayed?")
    submit_buttons = [
        button for button in app_test.button if "Search documents" in button.label
    ]
    submit_buttons[0].click().run()

    assert not app_test.exception
    captions = [caption.value for caption in app_test.caption]
    assert any("PDF | Page 2 | Chunk" in text and "Page 2 | Page 2" not in text for text in captions)
    assert any("delivery_risks.pdf" in md.value for md in app_test.markdown)
    st.cache_resource.clear()


def test_streamlit_app_runs_milestone2_agents_and_displays_persisted_findings(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )
    for sample_file in sorted(Path("data/sample_documents").iterdir()):
        pipeline.ingest_file_path(sample_file)

    st.cache_resource.clear()
    monkeypatch.setattr("src.config.load_config", lambda: isolated_config)
    monkeypatch.setattr("src.llm_client.LLMClient", lambda config: CrossFormatEvidenceLLM())
    monkeypatch.setenv("LLM_API_KEY", "test-only-key")

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app_test = AppTest.from_file(str(app_path), default_timeout=45).run()

    assert not app_test.exception
    run_scope_buttons = [
        button for button in app_test.button if "Run scope extraction" in button.label
    ]
    assert len(run_scope_buttons) == 1
    run_scope_buttons[0].click().run()

    assert not app_test.exception
    assert any("Atlas Portal Modernization" in md.value for md in app_test.markdown)

    run_risk_buttons = [
        button for button in app_test.button if "Run risk & forecast analysis" in button.label
    ]
    assert len(run_risk_buttons) == 1
    run_risk_buttons[0].click().run()
    assert not app_test.exception
    assert any("Vendor SSO sandbox delay" in md.value for md in app_test.markdown)

    run_blocker_buttons = [
        button for button in app_test.button if "Run blocker & action extraction" in button.label
    ]
    assert len(run_blocker_buttons) == 1
    run_blocker_buttons[0].click().run()
    assert not app_test.exception
    assert any("CI pipeline OOM error" in md.value for md in app_test.markdown)

    reloaded_store = AgentResultStore(isolated_config.agent_results_db_path)
    assert reloaded_store.get_latest_run("scope_extraction") is not None
    assert reloaded_store.get_latest_run("risk_forecasting") is not None
    assert reloaded_store.get_latest_run("blocker_action") is not None
    st.cache_resource.clear()


def test_streamlit_app_displays_insufficient_health_state_before_agent_runs(
    isolated_config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    st.cache_resource.clear()
    monkeypatch.setattr("src.config.load_config", lambda: isolated_config)

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app_test = AppTest.from_file(str(app_path), default_timeout=45).run()

    assert not app_test.exception
    assert any(
        metric.label == "Health category" and metric.value == "Insufficient Data"
        for metric in app_test.metric
    )
    assert any("Insufficient data to compute an overall project health score" in w.value for w in app_test.warning)
    st.cache_resource.clear()


def test_streamlit_app_runs_milestone3_doc_gen_health_assistant_and_dashboard(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )
    for sample_file in sorted(Path("data/sample_documents").iterdir()):
        pipeline.ingest_file_path(sample_file)

    st.cache_resource.clear()
    monkeypatch.setattr("src.config.load_config", lambda: isolated_config)
    monkeypatch.setattr("src.llm_client.LLMClient", lambda config: UnifiedMilestone3LLM())
    monkeypatch.setenv("LLM_API_KEY", "test-only-key")

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app_test = AppTest.from_file(str(app_path), default_timeout=45).run()
    assert not app_test.exception

    for label in (
        "Run scope extraction",
        "Run risk & forecast analysis",
        "Run blocker & action extraction",
        "Generate user stories",
        "Generate risk register",
        "Generate action item list",
    ):
        matching_buttons = [button for button in app_test.button if label in button.label]
        assert len(matching_buttons) == 1
        matching_buttons[0].click().run()
        assert not app_test.exception

    assert any("US-001" in md.value for md in app_test.markdown)
    assert any("RISK-001" in md.value for md in app_test.markdown)

    download_buttons = list(app_test.get("download_button"))
    assert len(download_buttons) == 12
    assert any("Export PDF" in btn.label for btn in download_buttons)

    assert any(
        metric.label == "Overall health score" and metric.value == "46.0 / 100"
        for metric in app_test.metric
    )
    assert any(
        metric.label == "Health category" and metric.value == "At Risk"
        for metric in app_test.metric
    )
    assert any(metric.label == "Overdue actions" for metric in app_test.metric)
    assert any(metric.label == "Unassigned actions" for metric in app_test.metric)

    recalc_buttons = [b for b in app_test.button if "Recalculate project health" in b.label]
    assert len(recalc_buttons) == 1
    recalc_buttons[0].click().run()
    assert not app_test.exception

    assert len(app_test.chat_input) == 1
    app_test.chat_input[0].set_value("Are we on track?").run()
    assert not app_test.exception
    assert len(app_test.chat_message) >= 2
    assert any("M2 SSO Auth" in md.value for md in app_test.markdown)

    pills = list(app_test.get("pills"))
    assert len(pills) == 1
    pills[0].set_value("What are our biggest risks?").run()
    assert not app_test.exception

    reloaded_m3_store = Milestone3Store(isolated_config.agent_results_db_path)
    assert len(reloaded_m3_store.get_conversation_history()) == 4
    assert reloaded_m3_store.get_latest_health_assessment() is not None
    assert reloaded_m3_store.get_latest_generated_document("user_stories") is not None
    assert reloaded_m3_store.get_latest_generated_document("risk_register") is not None
    assert reloaded_m3_store.get_latest_generated_document("action_items") is not None

    clear_buttons = [b for b in app_test.button if "Clear conversation" in b.label]
    assert len(clear_buttons) == 1
    clear_buttons[0].click().run()
    assert not app_test.exception
    assert len(reloaded_m3_store.get_conversation_history()) == 0
    st.cache_resource.clear()


def test_streamlit_app_incremental_upload_stale_alert_and_dashboard_refresh(
    isolated_config: AppConfig,
    shared_embedding_service: EmbeddingService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_store = VectorStore(
        vector_store_dir=isolated_config.vector_store_dir,
        collection_name=isolated_config.collection_name,
    )
    pipeline = DocumentIngestionPipeline(
        config=isolated_config,
        embedding_service=shared_embedding_service,
        vector_store=vector_store,
    )
    pipeline.ingest_file_path(Path("data/sample_documents/sample_project_charter.pdf"))

    st.cache_resource.clear()
    monkeypatch.setattr("src.config.load_config", lambda: isolated_config)
    monkeypatch.setattr("src.llm_client.LLMClient", lambda config: IncrementalAwareStubLLM())
    monkeypatch.setenv("LLM_API_KEY", "test-only-key")

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app_test = AppTest.from_file(str(app_path), default_timeout=45).run()
    assert not app_test.exception

    refresh_btns = [b for b in app_test.button if "Refresh dashboard intelligence" in b.label]
    assert len(refresh_btns) == 1
    refresh_btns[0].click().run()
    assert not app_test.exception
    assert any(
        metric.label == "Open blockers" and metric.value == "0"
        for metric in app_test.metric
    )

    pipeline.ingest_file_path(Path("data/sample_documents/sample_meeting_notes.txt"))
    st.cache_resource.clear()
    app_test_after = AppTest.from_file(str(app_path), default_timeout=45).run()
    assert not app_test_after.exception
    assert any(
        metric.label == "Indexed documents" and metric.value == "2"
        for metric in app_test_after.metric
    )
    assert any(
        "Knowledge base updated: sample_meeting_notes.txt" in w.value
        for w in app_test_after.warning
    )

    refresh_after_btns = [
        b for b in app_test_after.button if "Refresh dashboard intelligence" in b.label
    ]
    assert len(refresh_after_btns) == 1
    refresh_after_btns[0].click().run()
    assert not app_test_after.exception
    assert not any(
        "Knowledge base updated:" in w.value for w in app_test_after.warning
    )
    assert any(
        metric.label == "Open blockers" and metric.value == "1"
        for metric in app_test_after.metric
    )
    st.cache_resource.clear()
