"""
Context Collector - core pipeline orchestrator for Module A.
Implements Steps 2-3 of the spec:
  - Jira context extraction
  - Git diff fetching
  - ChromaDB knowledge embedding
"""

import logging
from typing import List, Optional

from shared.rag_service import RAGService
from config.settings import settings
from src.core.jira_client import BaseJiraClient, create_jira_client, extract_jira_tickets
from src.core.git_client import BaseGitClient, create_git_client
from src.models.schemas import (
    DeployWebhookPayload,
    GitDiffContext,
    JiraContext,
    KnowledgeDocument,
)

logger = logging.getLogger(__name__)


class ContextCollector:
    """
    Collects context from Jira and Git, then embeds it into ChromaDB.

    Pipeline:
    1. Extract Jira ticket keys from commit message
    2. Fetch Jira ticket context (title, description, acceptance criteria)
    3. Fetch Git diff for the commit
    4. Merge context into a knowledge document
    5. Embed into ChromaDB (sdlc_knowledge_base)
    """

    def __init__(
        self,
        jira_client: Optional[BaseJiraClient] = None,
        git_client: Optional[BaseGitClient] = None,
        rag_service: Optional[RAGService] = None,
    ):
        self.jira_client = jira_client or create_jira_client()
        self.git_client = git_client or create_git_client()
        self.rag_service = rag_service or RAGService(
            persist_dir=settings.chroma_persist_dir,
            collection_name=settings.chroma_collection_name,
        )

    async def collect_and_embed(
        self, payload: DeployWebhookPayload
    ) -> tuple[Optional[str], List[KnowledgeDocument]]:
        """
        Execute the full context collection and embedding pipeline.

        Args:
            payload: The webhook payload to process

        Returns:
            Tuple of (jira_ticket_key or None, list of embedded documents)
        """
        # ── Step 2a: Extract Jira tickets from commit message ────
        jira_tickets = extract_jira_tickets(payload.message)
        primary_ticket = jira_tickets[0] if jira_tickets else None

        logger.info(
            f"Extracted Jira tickets from message: {jira_tickets}"
            if jira_tickets else "No Jira tickets found in commit message"
        )

        # ── Step 2b: Fetch Jira context ──────────────────────────
        jira_context: Optional[JiraContext] = None
        if primary_ticket:
            try:
                jira_context = await self.jira_client.fetch_ticket(primary_ticket)
                if jira_context:
                    logger.info(
                        f"Fetched Jira context for {primary_ticket}: {jira_context.title}"
                    )
            except Exception as e:
                # Spec requirement: don't fail pipeline on Jira errors
                logger.warning(
                    f"Failed to fetch Jira ticket {primary_ticket}: {e}. "
                    "Continuing with Context Missing."
                )

        # ── Step 2c: Fetch Git diff ──────────────────────────────
        git_diffs: List[GitDiffContext] = []
        try:
            git_diffs = await self.git_client.fetch_diff(
                repository=payload.repository,
                commit_hash=payload.commit_hash,
            )
            logger.info(f"Fetched {len(git_diffs)} diff(s) for commit {payload.commit_hash}")
        except Exception as e:
            logger.warning(f"Failed to fetch Git diff: {e}. Continuing without diff.")

        # ── Step 3: Merge and embed into ChromaDB ────────────────
        documents = self._build_knowledge_documents(
            payload=payload,
            jira_context=jira_context,
            git_diffs=git_diffs,
            ticket_key=primary_ticket,
        )

        if documents:
            self._embed_documents(documents)
            logger.info(f"Embedded {len(documents)} document(s) into ChromaDB")

        return primary_ticket, documents

    def _build_knowledge_documents(
        self,
        payload: DeployWebhookPayload,
        jira_context: Optional[JiraContext],
        git_diffs: List[GitDiffContext],
        ticket_key: Optional[str],
    ) -> List[KnowledgeDocument]:
        """
        Build knowledge documents by merging Jira context and Git diffs.
        Creates one document per changed file with combined context.
        """
        documents = []

        # Build Jira section
        jira_section = ""
        if jira_context:
            jira_section = (
                f"[Jira Title]: {jira_context.title}\n"
                f"[Description]: {jira_context.description}\n"
                f"[Acceptance Criteria]: {jira_context.acceptance_criteria}"
            )
        else:
            jira_section = "[Context Missing]: Jira 요구사항 정보 없음"

        # Build diff map keyed by file path
        diff_map = {d.file_path: d for d in git_diffs}

        # Create a merged document
        diff_section = ""
        for diff in git_diffs:
            diff_section += f"\n[Code Diff - {diff.file_path}]:\n{diff.diff_content}\n"

        if not diff_section:
            diff_section = "[Code Diff]: Git Diff 정보 없음"

        content = f"{jira_section}\n\n{diff_section}"

        doc_id_base = ticket_key or payload.commit_hash
        doc_id = f"{doc_id_base}_{payload.commit_hash}"

        doc = KnowledgeDocument(
            doc_id=doc_id,
            doc_type="REQUIREMENT_AND_CODE",
            content=content,
            metadata={
                "repository": payload.repository,
                "author": payload.author,
                "commit_hash": payload.commit_hash,
                "jira_ticket": ticket_key or "",
                "created_at": payload.timestamp.isoformat() if payload.timestamp else "",
            },
        )
        documents.append(doc)

        return documents

    def _embed_documents(self, documents: List[KnowledgeDocument]) -> None:
        """Embed knowledge documents into ChromaDB."""
        doc_texts = [doc.content for doc in documents]
        doc_ids = [doc.doc_id for doc in documents]
        doc_metadatas = [doc.metadata for doc in documents]

        self.rag_service.ingest_documents(
            documents=doc_texts,
            ids=doc_ids,
            metadatas=doc_metadatas,
        )
