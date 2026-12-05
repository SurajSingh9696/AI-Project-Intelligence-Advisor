from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.config import AppConfig
from src.embedding_service import EmbeddingService
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.vector_store import VectorStore
from tests.conftest import build_sample_pdf_bytes


def test_streamlit_app_renders_and_validates_empty_search(
    isolated_config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    st.cache_resource.clear()
    monkeypatch.setattr("src.config.load_config", lambda: isolated_config)

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app_test = AppTest.from_file(str(app_path), default_timeout=20).run()

    assert not app_test.exception
    assert [title.value for title in app_test.title] == [
        "AI Project Intelligence & Risk Advisor"
    ]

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
    app_test = AppTest.from_file(str(app_path), default_timeout=25).run()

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
