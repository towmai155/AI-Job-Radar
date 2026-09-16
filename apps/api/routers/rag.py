"""Knowledge-base API composed from focused document and query routers."""

from fastapi import APIRouter

from apps.api.routers.rag_documents import router as documents_router
from apps.api.routers.rag_interview_prep import router as interview_prep_router
from apps.api.routers.rag_memory import router as memory_router
from apps.api.routers.rag_queries import router as queries_router

router = APIRouter(prefix="/rag", tags=["rag"])
router.include_router(documents_router)
router.include_router(interview_prep_router)
router.include_router(memory_router)
router.include_router(queries_router)
