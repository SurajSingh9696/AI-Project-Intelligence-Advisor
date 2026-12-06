from collections.abc import Sequence

from src.agent_models import SourceReference
from src.exceptions import AgentValidationError, RetrievalError
from src.models import RetrievedChunk
from src.retrieval_service import RetrievalService


def retrieve_agent_evidence(
    retrieval_service: RetrievalService,
    queries: Sequence[str],
    top_k_per_query: int,
    min_similarity_threshold: float,
    document_id: str | None = None,
) -> list[RetrievedChunk]:
    total_chunks = retrieval_service.vector_store.get_total_chunk_count()
    if total_chunks == 0:
        raise RetrievalError(
            "No indexed documents are available yet. Upload and index documents before running agents."
        )

    chunks_by_id: dict[str, RetrievedChunk] = {}
    for query in queries:
        response = retrieval_service.search(
            search_query=query,
            top_k=top_k_per_query,
            min_similarity_threshold=min_similarity_threshold,
            document_id=document_id,
        )
        for chunk in response.retrieved_chunks:
            existing = chunks_by_id.get(chunk.chunk_id)
            if existing is None or chunk.similarity_score > existing.similarity_score:
                chunks_by_id[chunk.chunk_id] = chunk

    if document_id is None and queries:
        represented_doc_ids = {chunk.document_id for chunk in chunks_by_id.values()}
        indexed_documents = retrieval_service.vector_store.list_documents()
        for doc_summary in indexed_documents:
            if doc_summary.document_id in represented_doc_ids:
                continue
            for query in queries:
                scoped_response = retrieval_service.search(
                    search_query=query,
                    top_k=2,
                    min_similarity_threshold=min_similarity_threshold,
                    document_id=doc_summary.document_id,
                )
                for chunk in scoped_response.retrieved_chunks:
                    existing = chunks_by_id.get(chunk.chunk_id)
                    if existing is None or chunk.similarity_score > existing.similarity_score:
                        chunks_by_id[chunk.chunk_id] = chunk

    ordered_chunks = sorted(
        chunks_by_id.values(),
        key=lambda item: (item.file_name.lower(), item.chunk_index),
    )
    return ordered_chunks


def build_evidence_prompt_block(retrieved_chunks: list[RetrievedChunk]) -> str:
    blocks: list[str] = []
    for chunk in retrieved_chunks:
        safe_text = chunk.text.replace("</retrieved_evidence_chunk>", "[closed_tag]")
        page_attr = str(chunk.page_number) if chunk.page_number is not None else "none"
        blocks.append(
            f'<retrieved_evidence_chunk chunk_id="{chunk.chunk_id}" '
            f'document_id="{chunk.document_id}" '
            f'file_name="{chunk.file_name}" '
            f'file_type="{chunk.file_type}" '
            f'source_location="{chunk.source_location}" '
            f'page_number="{page_attr}">\n'
            f"{safe_text}\n"
            "</retrieved_evidence_chunk>"
        )
    return "\n\n".join(blocks)


def collect_source_metadata(
    retrieved_chunks: list[RetrievedChunk],
) -> tuple[list[str], list[str]]:
    document_ids = sorted({chunk.document_id for chunk in retrieved_chunks})
    file_names = sorted({chunk.file_name for chunk in retrieved_chunks})
    return document_ids, file_names


def verify_source_references(
    references: list[SourceReference],
    retrieved_by_chunk_id: dict[str, RetrievedChunk],
) -> list[SourceReference]:
    verified: list[SourceReference] = []
    for reference in references:
        matched_chunk = retrieved_by_chunk_id.get(reference.chunk_id)
        if matched_chunk is None:
            raise AgentValidationError(
                f"Agent cited unknown chunk_id '{reference.chunk_id}' that was not retrieved from the knowledge base."
            )

        verified.append(
            SourceReference(
                document_id=matched_chunk.document_id,
                file_name=matched_chunk.file_name,
                file_type=matched_chunk.file_type,
                chunk_id=matched_chunk.chunk_id,
                source_location=matched_chunk.source_location,
                page_number=matched_chunk.page_number,
                source_date=reference.source_date,
                evidence_excerpt=reference.evidence_excerpt,
            )
        )
    return verified


def extract_verified_document_names(
    references: list[SourceReference],
    fallback_names: list[str],
) -> list[str]:
    cited = sorted({ref.file_name for ref in references})
    return cited if cited else fallback_names
