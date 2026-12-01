# IPC–BNS Legal Research

An AI-assisted legal research platform for Indian law, built as a final-year project.
It maps IPC sections to their BNS counterparts and retrieves related Indian judgments.
It provides citation-backed question answering with a citation verification safeguard.

## Requirements

- Python 3.13 (tested on 3.13.3; Python 3.15 currently fails because onnxruntime has no builds for it)
- Node.js and npm
- Tesseract OCR for image uploads (optional for PDF/TXT and other features)
- A Gemini API key and a long random JWT secret for the backend

## Setup

Create a Python virtual environment from the repository root.

**Windows (PowerShell):**

```powershell
py -m venv backend/venv
backend/venv/Scripts/Activate.ps1
pip install -r backend/requirements.txt
```

PowerShell may block `Activate.ps1` under its execution policy. Git Bash users can
activate the same environment with:

```sh
source backend/venv/Scripts/activate
```

**macOS:**

```sh
python3 -m venv backend/venv
source backend/venv/bin/activate
pip install -r backend/requirements.txt
```

Install Tesseract if you want image OCR. On Windows, install the Tesseract OCR
package and set `TESSERACT_CMD` if it is not available on `PATH`. On macOS,
install it with `brew install tesseract`. PDF and text upload do not require it.

Copy `.env.example` to `backend/.env` and set `GEMINI_API_KEY` and
`JWT_SECRET_KEY`. `HF_TOKEN` is only needed when regenerating the gated corpus.
Set `TESSERACT_CMD` only when Tesseract is not discoverable on `PATH` or at the
Windows default location.

Install frontend dependencies:

```sh
cd frontend
npm ci
```

## Regenerate local data

The judgment corpora and ChromaDB indexes are intentionally gitignored. From the
repository root, activate the Python virtual environment, then install the
corpus-build dependencies:

```sh
pip install -r backend/requirements-dev.txt
```

### Corpus v2 (the app's default)

The app runs on corpus v2 (`CORPUS_VERSION=v2`, `CORPUS_HEADNOTE=exclude`) and
refuses to start if its files are missing. Build the chunk files and the MiniLM
index from the repository root (the extracted judgment text is read from
`~/.cache/legal-research/sc_v2`; see `backend/corpus/build_v2.py`):

```sh
python backend/corpus/build_v2.py chunks
python backend/corpus/build_v2.py minilm --variant exclude
```

This writes only under `backend/data/corpora/v2/`. The BGE-M3 index is not
needed by the app (see `backend/scripts/colab_embed_bge_v2.py` and
`build_v2.py import-bge` for the evaluation).

### Corpus v1 (frozen ILDC baseline)

Accept the gated IL-TUR/ILDC dataset conditions on Hugging Face and provide your
own access token as `HF_TOKEN`. Then build the corpus first and the embeddings
second (the embedding script needs `--corpus v1` now that v2 is the default):

```sh
cd backend
python scripts/build_corpus.py
python scripts/build_embeddings.py --corpus v1
```

`build_corpus.py` writes `data/judgments.jsonl`; `build_embeddings.py` reads it
and creates `data/chroma_db/`. The retrieval evaluations require this built index. The first
model run downloads about 2.3 GB of models. The BGE-M3 comparison additionally
requires `python scripts/build_embeddings_bge.py --corpus v1` from `backend/`; on CPU this
takes about 40 minutes. Mapping data is sourced from
`data/ipc_bns_mapping.csv`; `mapping.db` is generated automatically by the
backend at startup.

## Run the app

Start the backend from `backend/` with the virtual environment active:

```sh
uvicorn main:app --reload
```

It serves corpus v2 (481 Supreme Court judgments) with BM25 + stopwords over the
judgment body by default, and stops at startup with build instructions if the v2
files are missing. Set `CORPUS_VERSION=v1` in `backend/.env` to serve the v1
ILDC baseline instead.

Start the frontend in another terminal:

```sh
cd frontend
npm run dev
```

## Evaluation

Run the backend tests from the repository root:

```sh
pytest backend/tests
```

Run the offline retrieval evaluations from `backend/`. They use the v1 query
set and labels, so run them on the v1 corpus:

```sh
CORPUS_VERSION=v1 python eval/evaluate_retrieval.py
CORPUS_VERSION=v1 python eval/evaluate_retrieval_comparison.py
CORPUS_VERSION=v1 python eval/evaluate_retrieval_hybrid.py
```

The corpus v2 gold evaluation is `eval/score_gold_v2.py` (see
`eval/gold_v2/gold_spec_v2.md`).

The QA evaluation calls Gemini and consumes API quota. Run it from `backend/`
only when you have quota available; it paces requests and records results in
`eval/qa_findings.md`:

```sh
python eval/evaluate_qa.py
```

## Retrieval settings

`RETRIEVER` selects the production retriever for `/search` and `/ask`; it
defaults to `bm25` and also accepts `dense` or `hybrid`. `BM25_MIN_SCORE` sets
the minimum BM25 score when BM25 is active and defaults to `0`.
`QUERY_TRANSLATION` (default `on`; set `off` to disable) rewrites explicit BNS
section references in a query to their IPC sections before retrieval, because
the corpus predates BNS and BNS numbers collide with unrelated IPC sections (for
example `Section 103(1) BNS` is searched as `Section 302 IPC`). The answer is
still generated from the user's own wording, and both /search (through
`GET /translate`) and /ask report the translations. See
[`CLAUDE.md`](CLAUDE.md) for the retrieval configuration and behavior details.

## Answer cache (demo safety)

`/ask` saves Gemini answers in `backend/cache/answers/` (gitignored) and serves
them again when exactly the same prompt comes back (same question, history,
role, retrieved sources and model), so questions asked before still answer when
Gemini is out of quota. `ANSWER_CACHE` is `read_write` (default), `read_only` or
`off`. Cached answers are marked "Answer from cache" in the UI. To pre-cache demo
questions (one per line) the day before a demo, from the repository root:

```sh
backend/venv/Scripts/python.exe backend/scripts/warm_demo_cache.py demo_questions.txt --dry-run
backend/venv/Scripts/python.exe backend/scripts/warm_demo_cache.py demo_questions.txt --from-eval-cache
backend/venv/Scripts/python.exe backend/scripts/warm_demo_cache.py demo_questions.txt
```

The default role is `lawyer` (`--persona` to change it); the report lists which
questions will hit the cache when asked on the website as that role.

## Data sources and attribution

- **Corpus v1 (frozen baseline):** 48 Supreme Court judgments filtered from the
  ILDC portion of [IL-TUR](https://huggingface.co/datasets/Exploration-Lab/IL-TUR)
  (Exploration-Lab). Gated, CC BY-NC-SA 4.0, research use only and
  not to be redistributed, so the text is never committed.
- **Corpus v2 (the app default):** 481 Supreme Court of India judgments and metadata
  from the [Indian Supreme Court Judgments](https://registry.opendata.aws/indian-supreme-court-judgments/)
  open dataset (`s3://indian-supreme-court-judgments`, region `ap-south-1`),
  collected from the eCourts website and maintained by
  [Dattam Labs](https://dattam.in), licensed
  [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/). The judgment text
  is not committed here; only an ID-and-metadata manifest (no text) will be.
