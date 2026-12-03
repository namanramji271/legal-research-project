from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config

# Fail at startup, with build instructions, if the active corpus is not built locally.
config.check_corpus_built()

from documents import router as documents_router
from mapping import router as mapping_router
from mapping_detail import router as mapping_detail_router
from landing import router as landing_router
from evidence import router as evidence_router
from search import router as search_router
from qa import router as qa_router
from auth import router as auth_router, init_users_db
from request_limits import BodySizeLimit


app = FastAPI()
init_users_db()
app.include_router(auth_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
# S3: 413 for bodies over the limit, before they are read (request_limits.py).
app.add_middleware(BodySizeLimit)
app.include_router(mapping_router)
app.include_router(mapping_detail_router)
app.include_router(landing_router)
app.include_router(evidence_router)
app.include_router(search_router)
app.include_router(qa_router)
app.include_router(documents_router)

@app.get("/")
def root():
    return {"status": "ok"}
