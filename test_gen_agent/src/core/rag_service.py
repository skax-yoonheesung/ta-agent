"""
RAG Service for test_gen_agent.
Wraps the shared RAGService with module-specific configuration.
Maintains backward-compatible API (ingest_requirements, query_requirements).
"""

import logging
import sys
import os
from typing import List, Optional

# Ensure shared module is importable
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

from shared.rag_service import RAGService as SharedRAGService
from config.settings import settings

logger = logging.getLogger(__name__)


class RAGService:
    """
    test_gen_agent RAG service.
    Delegates to shared RAGService with jira_requirements collection.
    Maintains backward-compatible method signatures.
    """

    def __init__(self):
        self._service = SharedRAGService(
            persist_dir=settings.chroma_persist_dir,
            collection_name=settings.chroma_collection_name,
        )

    def ingest_requirements(
        self,
        documents: List[str],
        ids: List[str],
        metadatas: Optional[List[dict]] = None,
    ) -> int:
        """Ingest Jira requirements into the vector store."""
        return self._service.ingest_documents(documents, ids, metadatas)

    def query_requirements(
        self,
        jira_ticket: str,
        query_text: Optional[str] = None,
        n_results: int = 5,
    ) -> List[str]:
        """Query requirements related to a Jira ticket."""
        where_filter = {"jira_ticket": jira_ticket}
        search_text = query_text or f"Requirements for {jira_ticket}"
        return self._service.query(
            query_text=search_text,
            n_results=n_results,
            where_filter=where_filter,
        )

    def delete_collection(self) -> None:
        """Delete the entire collection."""
        self._service.delete_collection()

    def get_collection_count(self) -> int:
        """Get the number of documents in the collection."""
        return self._service.get_count()


# ── Singleton ────────────────────────────────────────────────────
rag_service = RAGService()
