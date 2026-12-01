# Verity — KYC application verification

Verity is a local-first, full-stack prototype for reviewing synthetic banking KYC applications. It combines a React dashboard with a FastAPI service and a seven-stage verification pipeline: intake, extraction, validation, document indicators, regulatory retrieval, risk scoring, and human review.

> **Prototype notice:** This project is for education and workflow demonstration, not production onboarding or legal advice. Automated scores and image/metadata indicators are not proof of fraud. A qualified reviewer must make the final decision. Only use synthetic or explicitly authorized documents.

## Run locally

### Backend

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`; interactive API documentation is at `/docs`.

### Frontend

Requires Node.js 20.19 or later.

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL (usually `http://localhost:5173`). Demo sign-in: `reviewer@verity.demo` / `demo1234!`.

For VS Code **Live Server**, build the frontend first with `npm run build`, then click **Go Live**. The workspace setting opens the compiled app at `http://127.0.0.1:5500/`. Rebuild after frontend source changes before reopening Live Server.

## What works

- Separate routes for the overview dashboard, application list, new-application upload, individual review, and regulatory library.
- The new-application form has separate upload sections for Aadhaar, PAN, passport, driving licence, voter ID, utility bills, bank statements, and other identity/address documents. All sections are optional; upload multiple files per section, up to 8 total.
- Nine clearly marked synthetic PDFs are available in `backend/sample_documents/` for testing the upload sections. Regenerate them from the `backend` folder with `python -m scripts.generate_sample_documents`. Startup also adds one idempotent synthetic review case with eight document categories; all identifiers are placeholders.
- JWT sign-in, a seeded synthetic case queue, dashboard metrics, case detail, reviewer decisions, and PDF report downloads.
- Reviewer field corrections preserve original extractions and record the reason, reviewer, timestamp, and before/after values in an audit trail. Exact duplicate uploads are flagged, and reports include an exportable reviewer checklist.
- PDF text extraction with PyMuPDF and image OCR when Tesseract is installed and configured. The API reports when OCR is unavailable; it does not pretend empty OCR is a successful extraction.
- Structured field extraction with evidence references, cross-document name and date-of-birth consistency checks across identity documents, optional image metadata/ELA indicators, and RBI KYC reference retrieval with citations. Mismatches are reviewer flags, not proof of fraud or authenticity.
- Local SQLite storage for case findings, corrections, decisions, and audit events. Uploaded file bytes are processed in memory and are not persisted.
- LangGraph orchestration, optional OpenAI-compatible commentary (including local Ollama), and optional Sentence Transformers + ChromaDB semantic retrieval. LLM commentary receives only public RBI excerpts, never applicant data; the keyword-backed pipeline works without AI extras.

## Configuration

See `backend/.env.example`. SQLite is the local default; set `DATABASE_URL` to a PostgreSQL SQLAlchemy URL to use Postgres. Set `OPENAI_API_KEY` for OpenAI or point `OPENAI_BASE_URL` and `OPENAI_MODEL` at an OpenAI-compatible local Ollama endpoint. To enable vector search, install `backend/requirements-rag.txt` and set `RAG_BACKEND=semantic`; the embedding model downloads on first use. Configure `TESSERACT_CMD` if the Tesseract executable is not on PATH.

The regulations view is a small, source-linked retrieval demo, not a complete or automatically updated copy of RBI rules. Confirm current requirements against the linked official RBI material.
