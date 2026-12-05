import pandas as pd
import streamlit as st

from src.config import AppConfig, configure_logging, load_config
from src.embedding_service import EmbeddingService
from src.exceptions import PipelineError
from src.ingestion_pipeline import DocumentIngestionPipeline
from src.models import IndexedDocumentSummary, IngestionResult, RetrievedChunk
from src.retrieval_service import RetrievalService
from src.vector_store import VectorStore

st.set_page_config(
    page_title="AI Project Intelligence & Risk Advisor",
    page_icon=":material/analytics:",
    layout="wide",
)


@st.cache_resource
def get_config() -> AppConfig:
    config = load_config()
    configure_logging(config)
    return config


@st.cache_resource
def get_embedding_service(model_name: str, cache_dir: str) -> EmbeddingService:
    from pathlib import Path

    return EmbeddingService(model_name=model_name, cache_dir=Path(cache_dir))


@st.cache_resource
def get_vector_store(vector_store_dir: str, collection_name: str) -> VectorStore:
    from pathlib import Path

    return VectorStore(
        vector_store_dir=Path(vector_store_dir),
        collection_name=collection_name,
    )


def build_services(
    config: AppConfig,
) -> tuple[DocumentIngestionPipeline, RetrievalService, VectorStore]:
    embedding_service = get_embedding_service(
        config.embedding_model_name,
        str(config.model_cache_dir),
    )
    vector_store = get_vector_store(
        str(config.vector_store_dir),
        config.collection_name,
    )
    ingestion_pipeline = DocumentIngestionPipeline(
        config=config,
        embedding_service=embedding_service,
        vector_store=vector_store,
    )
    retrieval_service = RetrievalService(
        config=config,
        embedding_service=embedding_service,
        vector_store=vector_store,
    )
    return ingestion_pipeline, retrieval_service, vector_store


def format_file_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def render_sidebar(config: AppConfig) -> tuple[int, float]:
    with st.sidebar:
        st.header("Retrieval settings", anchor=False)
        top_k = st.slider(
            "Top-K results",
            min_value=1,
            max_value=15,
            value=min(config.default_top_k, 15),
            help="Maximum number of matching document chunks returned per query.",
        )
        similarity_threshold = st.slider(
            "Minimum cosine similarity",
            min_value=0.0,
            max_value=0.95,
            value=max(0.0, min(config.min_similarity_threshold, 0.95)),
            step=0.05,
            help="Chunks below this similarity score are filtered out as irrelevant.",
        )

        st.space("small")
        st.subheader("Pipeline configuration", anchor=False)
        st.caption(f"Embedding model: `{config.embedding_model_name}`")
        st.caption(f"Chunk size: `{config.chunk_size}` chars")
        st.caption(f"Chunk overlap: `{config.chunk_overlap}` chars")
        st.caption(f"Max file size: `{config.max_file_size_mb}` MB")
        st.caption("Storage mode: Local persistent ChromaDB")
        st.caption("Milestone 1: Document ingestion and RAG retrieval")

    return top_k, similarity_threshold


def render_workflow_overview(
    indexed_documents: list[IndexedDocumentSummary],
    total_chunks: int,
    config: AppConfig,
) -> None:
    st.title(config.app_name, anchor=False)
    st.caption(
        "Milestone 1: Upload project documents, extract and clean text, split into overlapping chunks, "
        "generate local transformer embeddings, store vectors persistently, and search relevant evidence."
    )

    with st.container(border=True):
        st.markdown(
            ":blue-badge[1. Upload] -> :blue-badge[2. Extract] -> :blue-badge[3. Chunk] "
            "-> :blue-badge[4. Embed] -> :blue-badge[5. Store in ChromaDB] -> :green-badge[6. Search & Retrieve]"
        )

    with st.container(horizontal=True):
        st.metric(
            "Indexed documents",
            value=len(indexed_documents),
            border=True,
        )
        st.metric(
            "Stored vector chunks",
            value=total_chunks,
            border=True,
        )
        st.metric(
            "Supported formats",
            value="PDF, DOCX, CSV, TXT",
            border=True,
        )


def render_ingestion_outcomes(outcomes: list[tuple[str, str, IngestionResult | None, str | None]]) -> None:
    for file_name, state, result, error_message in outcomes:
        if state == "success" and result is not None:
            if result.status == "skipped_duplicate":
                st.info(result.message, icon=":material/info:")
            else:
                st.success(result.message, icon=":material/check_circle:")
        elif state == "error" and error_message is not None:
            st.error(f"{file_name}: {error_message}", icon=":material/error:")


def render_upload_section(
    ingestion_pipeline: DocumentIngestionPipeline,
    config: AppConfig,
) -> None:
    st.subheader("Upload and index project documents", anchor=False, icon=":material/upload_file:")
    st.caption(
        f"Supported formats: PDF, DOCX, CSV, TXT | Maximum file size: {config.max_file_size_mb} MB per file. "
        "Documents and embeddings remain stored locally."
    )

    uploader_key = f"document_uploader_{st.session_state.uploader_revision}"
    uploaded_files = st.file_uploader(
        "Select one or more project documents",
        type=["pdf", "docx", "csv", "txt"],
        accept_multiple_files=True,
        key=uploader_key,
    )

    reprocess_existing = st.checkbox(
        "Reprocess if document is already indexed",
        value=False,
        help="When enabled, an already indexed document is deleted and re-indexed with fresh chunks and embeddings.",
    )

    if uploaded_files:
        preview_rows = [
            {
                "File name": uploaded_file.name,
                "Size": format_file_size(uploaded_file.size),
            }
            for uploaded_file in uploaded_files
        ]
        st.dataframe(pd.DataFrame(preview_rows), hide_index=True)

    with st.container(horizontal=True):
        index_clicked = st.button(
            "Index uploaded documents",
            type="primary",
            icon=":material/bolt:",
            disabled=not uploaded_files,
        )
        clear_clicked = st.button(
            "Clear selection",
            icon=":material/close:",
            disabled=not uploaded_files,
        )

    if clear_clicked:
        st.session_state.uploader_revision += 1
        st.session_state.last_ingestion_outcomes = []
        st.rerun()

    if index_clicked and uploaded_files:
        outcomes: list[tuple[str, str, IngestionResult | None, str | None]] = []
        for uploaded_file in uploaded_files:
            with st.status(
                f"Processing '{uploaded_file.name}'...",
                expanded=True,
            ) as status_box:
                try:
                    uploaded_file.seek(0)
                    result = ingestion_pipeline.ingest_stream(
                        file_name=uploaded_file.name,
                        file_stream=uploaded_file,
                        declared_size_bytes=uploaded_file.size,
                        reprocess=reprocess_existing,
                        status_callback=lambda message, box=status_box: box.write(message),
                    )
                    if result.status == "skipped_duplicate":
                        status_box.update(
                            label=f"Skipped duplicate: {uploaded_file.name}",
                            state="complete",
                            expanded=False,
                        )
                    else:
                        status_box.update(
                            label=f"Indexed: {uploaded_file.name} ({result.chunk_count} chunks)",
                            state="complete",
                            expanded=False,
                        )
                    outcomes.append((uploaded_file.name, "success", result, None))
                except PipelineError as error:
                    status_box.update(
                        label=f"Failed: {uploaded_file.name}",
                        state="error",
                        expanded=True,
                    )
                    status_box.error(str(error))
                    outcomes.append((uploaded_file.name, "error", None, str(error)))
                except Exception:
                    status_box.update(
                        label=f"Unexpected error: {uploaded_file.name}",
                        state="error",
                        expanded=True,
                    )
                    unexpected_message = (
                        "An unexpected error occurred while processing this file. "
                        "Check data/pipeline.log for technical details."
                    )
                    status_box.error(unexpected_message)
                    outcomes.append((uploaded_file.name, "error", None, unexpected_message))

        st.session_state.last_ingestion_outcomes = outcomes
        st.session_state.last_management_notice = None
        st.session_state.last_search_response = None
        st.session_state.last_search_error = None
        st.rerun()

    if st.session_state.last_ingestion_outcomes:
        render_ingestion_outcomes(st.session_state.last_ingestion_outcomes)


def render_indexed_documents_section(
    ingestion_pipeline: DocumentIngestionPipeline,
    indexed_documents: list[IndexedDocumentSummary],
) -> None:
    st.subheader("Indexed documents", anchor=False, icon=":material/database:")
    if not indexed_documents:
        st.info(
            "No documents have been indexed yet. Upload PDF, DOCX, CSV, or TXT files to build the local vector store.",
            icon=":material/info:",
        )
        return

    table_rows = [
        {
            "File name": document.file_name,
            "Type": document.file_type,
            "Chunks": document.chunk_count,
            "Size": format_file_size(document.file_size_bytes),
            "Uploaded (UTC)": document.uploaded_at,
            "Document ID": document.document_id,
        }
        for document in indexed_documents
    ]
    st.dataframe(pd.DataFrame(table_rows), hide_index=True)

    document_options = {
        f"{doc.file_name} ({doc.file_type}, {doc.chunk_count} chunks) [{doc.document_id}]": doc
        for doc in indexed_documents
    }
    selected_label = st.selectbox(
        "Manage an indexed document",
        options=list(document_options.keys()),
        key="manage_document_select",
    )
    selected_document = document_options[selected_label]

    with st.container(horizontal=True):
        reprocess_clicked = st.button(
            "Reprocess selected document",
            icon=":material/refresh:",
            disabled=not selected_document.has_saved_file,
        )
        delete_clicked = st.button(
            "Remove from vector store",
            icon=":material/delete:",
        )

    if reprocess_clicked:
        try:
            with st.status(
                f"Reprocessing '{selected_document.file_name}'...",
                expanded=True,
            ) as status_box:
                result = ingestion_pipeline.reprocess_document(
                    document_id=selected_document.document_id,
                    status_callback=lambda message, box=status_box: box.write(message),
                )
                status_box.update(
                    label=f"Reprocessed '{selected_document.file_name}'",
                    state="complete",
                    expanded=False,
                )
            st.session_state.last_management_notice = ("success", result.message)
            st.session_state.last_search_response = None
            st.session_state.last_search_error = None
            st.rerun()
        except PipelineError as error:
            st.error(str(error), icon=":material/error:")

    if delete_clicked:
        try:
            deleted_count = ingestion_pipeline.delete_document(selected_document.document_id)
            st.session_state.last_management_notice = (
                "success",
                f"Removed '{selected_document.file_name}' ({deleted_count} chunk(s)) from the vector database.",
            )
            st.session_state.last_search_response = None
            st.session_state.last_search_error = None
            st.rerun()
        except PipelineError as error:
            st.error(str(error), icon=":material/error:")

    if st.session_state.last_management_notice:
        notice_kind, notice_text = st.session_state.last_management_notice
        if notice_kind == "success":
            st.success(notice_text, icon=":material/check_circle:")


def render_retrieved_chunk_card(rank: int, chunk: RetrievedChunk) -> None:
    with st.container(border=True):
        header_cols = st.columns([3, 1], vertical_alignment="center")
        with header_cols[0]:
            st.markdown(f"**#{rank} — {chunk.file_name}**")
            location_parts = [chunk.file_type, chunk.source_location]
            if chunk.page_number is not None and f"Page {chunk.page_number}" not in chunk.source_location:
                location_parts.append(f"Page {chunk.page_number}")
            location_parts.append(f"Chunk {chunk.chunk_index + 1} of {chunk.total_chunks}")
            st.caption(" | ".join(location_parts))
        with header_cols[1]:
            st.metric(
                "Cosine similarity",
                value=f"{chunk.similarity_score:.3f}",
                help="Computed from ChromaDB cosine distance (1 - distance). Higher indicates closer semantic match.",
            )

        st.caption(
            f"Cosine distance (lower is closer): `{chunk.cosine_distance:.4f}` | "
            f"Chunk ID: `{chunk.chunk_id}`"
        )
        st.write(chunk.text)


def render_search_section(
    retrieval_service: RetrievalService,
    indexed_documents: list[IndexedDocumentSummary],
    top_k: int,
    similarity_threshold: float,
) -> None:
    st.subheader("Search indexed project documents", anchor=False, icon=":material/search:")
    st.caption(
        "Enter a question or topic. Your query is embedded with the same model and compared against stored chunks using cosine similarity."
    )

    filter_options: dict[str, str | None] = {"All indexed documents": None}
    for document in indexed_documents:
        label = f"{document.file_name} ({document.file_type}) [{document.document_id}]"
        filter_options[label] = document.document_id

    with st.form("search_form"):
        search_query = st.text_input(
            "Search query",
            placeholder="e.g., What are the timeline delays, budget risks, or compliance gaps?",
        )
        selected_scope_label = st.selectbox(
            "Filter search scope",
            options=list(filter_options.keys()),
        )
        search_submitted = st.form_submit_button(
            "Search documents",
            type="primary",
            icon=":material/search:",
        )

    if search_submitted:
        selected_document_id = filter_options[selected_scope_label]
        try:
            response = retrieval_service.search(
                search_query=search_query,
                top_k=top_k,
                min_similarity_threshold=similarity_threshold,
                document_id=selected_document_id,
            )
            st.session_state.last_search_response = response
            st.session_state.last_search_error = None
        except PipelineError as error:
            st.session_state.last_search_response = None
            st.session_state.last_search_error = str(error)

    if st.session_state.last_search_error:
        st.error(st.session_state.last_search_error, icon=":material/error:")
        return

    response = st.session_state.last_search_response
    if response is None:
        return

    if not response.retrieved_chunks:
        st.warning(response.message, icon=":material/search_off:")
        return

    st.success(
        f"{response.message} (Checked top {response.total_candidates_checked} candidate(s) above similarity threshold {similarity_threshold:.2f}.)",
        icon=":material/check_circle:",
    )
    for rank, chunk in enumerate(response.retrieved_chunks, start=1):
        render_retrieved_chunk_card(rank, chunk)


st.session_state.setdefault("uploader_revision", 0)
st.session_state.setdefault("last_ingestion_outcomes", [])
st.session_state.setdefault("last_management_notice", None)
st.session_state.setdefault("last_search_response", None)
st.session_state.setdefault("last_search_error", None)

try:
    app_config = get_config()
    ingestion_pipeline, retrieval_service, vector_store = build_services(app_config)
except PipelineError as startup_error:
    st.error(f"Application initialization failed: {startup_error}", icon=":material/error:")
    st.stop()

top_k, similarity_threshold = render_sidebar(app_config)

try:
    indexed_documents = ingestion_pipeline.list_indexed_documents()
    total_chunks = vector_store.get_total_chunk_count()
except PipelineError as load_error:
    st.error(str(load_error), icon=":material/error:")
    st.stop()

render_workflow_overview(indexed_documents, total_chunks, app_config)

upload_col, search_col = st.columns([1, 1.2], gap="large")

with upload_col:
    with st.container(border=True):
        render_upload_section(ingestion_pipeline, app_config)
    with st.container(border=True):
        render_indexed_documents_section(ingestion_pipeline, indexed_documents)

with search_col:
    with st.container(border=True):
        render_search_section(
            retrieval_service,
            indexed_documents,
            top_k,
            similarity_threshold,
        )
