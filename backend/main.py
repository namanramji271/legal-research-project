import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
import llm

# Fail at startup, with build instructions, if the active corpus is not built locally.
config.check_corpus_built()
# Fail at startup, with a readable message, if LLM_PROVIDER's key or model is missing (llm.py).
llm.check_config()

from documents import router as documents_router
from mapping import router as mapping_router
from mapping_detail import router as mapping_detail_router
from section_check import router as section_check_router
from landing import router as landing_router
from evidence import router as evidence_router
from search import router as search_router
from qa import router as qa_router
from llm_health import router as llm_health_router
from judgment_export import router as judgment_export_router
from judgment_reader import router as judgment_reader_router
from precedent_links import router as precedent_links_router, warm_in_background as warm_precedent_links
from research import router as research_router, init_research_db
from auth import router as auth_router, init_users_db
from request_limits import BodySizeLimit


# S7: LEXBRIDGE_ENV=production turns off the interactive docs and the OpenAPI schema.
PRODUCTION = os.environ.get("LEXBRIDGE_ENV", "").strip().lower() == "production"
# S7: browsers may call the API only from these origins (comma-separated); default the local frontend.
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]

@asynccontextmanager
async def lifespan(_app):
    # Builds the cites / cited-by index (about 0.6 s for 481 judgments) in a thread, off the first request.
    warm_precedent_links()
    yield


app = FastAPI(lifespan=lifespan, **({"docs_url": None, "redoc_url": None, "openapi_url": None} if PRODUCTION else {}))
init_users_db()
init_research_db()  # My research tables in the same users DB (idempotent)
app.include_router(auth_router)

# S3: 413 for bodies over the limit, before they are read (request_limits.py).
# Added before CORS, so CORS wraps it and a 413 still carries the CORS headers the browser needs.
app.add_middleware(BodySizeLimit)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    # Every method a route uses: a method missing here makes the browser's preflight a 400
    # ("Disallowed CORS method") and the real request is never sent (My research DELETEs).
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Retry-After"],
)
app.include_router(mapping_router)
app.include_router(mapping_detail_router)
app.include_router(section_check_router)
app.include_router(landing_router)
app.include_router(evidence_router)
app.include_router(search_router)
app.include_router(qa_router)
app.include_router(llm_health_router)
app.include_router(documents_router)
app.include_router(judgment_reader_router)
app.include_router(judgment_export_router)
app.include_router(precedent_links_router)
app.include_router(research_router)

@app.get("/")
def root():
    return {"status": "ok"}
