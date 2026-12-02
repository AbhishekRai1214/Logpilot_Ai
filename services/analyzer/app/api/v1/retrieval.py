import logging
from fastapi import APIRouter

from app.retrieval.models import RetrievalRequest, RetrievedContext
from app.retrieval.retriever import retrieve_finding_context

logger = logging.getLogger("logpilot.api.retrieval")
router = APIRouter(prefix="/retrieval", tags=["Context Retrieval"])


@router.post("/context", response_model=RetrievedContext)
async def get_retrieval_context(request: RetrievalRequest) -> RetrievedContext:
    """
    Index the enclosing Python project safely via AST and return bounded,
    secret-redacted context: surrounding source lines, enclosing symbol signature,
    logging conventions, cross-file callers, and candidate test files.
    """
    logger.info(
        "Retrieving codebase context for %s:%d",
        request.file_path,
        request.line_start,
    )
    return retrieve_finding_context(request)
