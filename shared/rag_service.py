"""
Shared RAG Service using ChromaDB.
Parameterized so both modules can use different collections
on the same or separate ChromaDB instances.
"""

import logging
from typing import List, Optional

import chromadb
from chromadb.config import Settings as ChromaSettings

logger = logging.getLogger(__name__)


class RAGService:
    """
    Retrieval-Augmented Generation service using ChromaDB.
    Generic implementation that can be used by any module
    by specifying different persist_dir and collection_name.

    Usage:
        # Module A (cont_orch_agent)
        rag = RAGService(persist_dir="./data/chromadb", collection_name="sdlc_knowledge_base")

        # Module B (test_gen_agent)
        rag = RAGService(persist_dir="./data/chromadb", collection_name="jira_requirements")
    """

    def __init__(self, persist_dir: str, collection_name: str):
        self._persist_dir = persist_dir
        self._collection_name = collection_name
        self._client: Optional[chromadb.ClientAPI] = None
        self._collection = None

    def _ensure_initialized(self):
        """Lazily initialize ChromaDB client and collection."""
        if self._client is None:
            self._client = chromadb.PersistentClient(
                path=self._persist_dir,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
            self._collection = self._client.get_or_create_collection(
                name=self._collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            logger.info(
                f"ChromaDB initialized at {self._persist_dir}, "
                f"collection: {self._collection_name}"
            )

    def ingest_documents(
        self,
        documents: List[str],
        ids: List[str],
        metadatas: Optional[List[dict]] = None,
    ) -> int:
        """
        Ingest documents into the vector store via upsert.

        Args:
            documents: List of text documents
            ids: Unique IDs for each document
            metadatas: Optional metadata for each document

        Returns:
            Number of documents ingested
        """
        self._ensure_initialized()

        if not documents:
            return 0

        self._collection.upsert(
            documents=documents,
            ids=ids,
            metadatas=metadatas,
        )

        logger.info(f"Ingested {len(documents)} documents into {self._collection_name}")
        return len(documents)

    def query(
        self,
        query_text: str,
        n_results: int = 5,
        where_filter: Optional[dict] = None,
    ) -> List[str]:
        """
        Query the vector store for relevant documents.

        Args:
            query_text: Search query text
            n_results: Max number of results
            where_filter: Optional metadata filter

        Returns:
            List of relevant document texts
        """
        self._ensure_initialized()

        results = []

        # Strategy 1: Metadata-based filtering if provided
        if where_filter:
            try:
                metadata_results = self._collection.get(
                    where=where_filter,
                    limit=n_results,
                )
                if metadata_results and metadata_results["documents"]:
                    results.extend(metadata_results["documents"])
            except Exception as e:
                logger.debug(f"Metadata query failed: {e}")

        # Strategy 2: Semantic search
        if len(results) < n_results:
            try:
                semantic_results = self._collection.query(
                    query_texts=[query_text],
                    n_results=n_results - len(results),
                )
                if semantic_results and semantic_results["documents"]:
                    for doc_list in semantic_results["documents"]:
                        results.extend(doc_list)
            except Exception as e:
                logger.debug(f"Semantic query failed: {e}")

        # Deduplicate while preserving order
        seen = set()
        unique_results = []
        for doc in results:
            if doc not in seen:
                seen.add(doc)
                unique_results.append(doc)

        logger.info(f"Query returned {len(unique_results)} results from {self._collection_name}")
        return unique_results

    def delete_collection(self) -> None:
        """Delete the entire collection (for testing/reset)."""
        self._ensure_initialized()
        self._client.delete_collection(self._collection_name)
        self._collection = None
        logger.info(f"Deleted collection {self._collection_name}")

    def get_count(self) -> int:
        """Get the number of documents in the collection."""
        self._ensure_initialized()
        return self._collection.count()
