## Invoice AI (Django + MongoDB + Ollama + Next.js)

End-to-end demo that extracts key fields from uploaded invoices using OCR and local LLMs, packaged with Docker Compose.

Stack
- Backend: Django REST Framework with JWT auth
- Storage: MongoDB
- LLM: Ollama (default model llama3.1) with optional Gemini fallback
- OCR: PyMuPDF + Tesseract
- Frontend: Next.js (React + Tailwind)

Features
- Upload PDF/Image invoices; OCR text; extract fields via LLM (LLM-first with robust JSON prompts)
- JWT auth (register/login) and history of uploads per user
- MongoDB persistence for extracted results

Prereqs
- Docker Desktop running
- Ollama installed and running on the host, with model pulled: `ollama pull llama3.1`

Quick start
```powershell
# from repo root
docker compose up --build
```

Open
- API: http://localhost:8000
- Frontend: http://localhost:3000

Environment
- See `backend/.env` for overridable defaults (OLLAMA_BASE_URL, OLLAMA_MODEL, MONGO_URI/DB, CORS)

API (summary)
- POST /api/auth/register/ { username, password }
- POST /api/auth/token/ { username, password }
- GET /api/invoices/
- GET /api/invoices/{id}/
- POST /api/invoices/upload/ (multipart, field `file`)

Notes
- Django’s own DB is used only for auth; invoice results are stored in MongoDB
- OCR: direct text via PyMuPDF if available, otherwise Tesseract
- If Ollama is unavailable, responses may fall back to legacy heuristics for resilience

Troubleshooting
- Ensure Ollama has the model pulled and is reachable at `http://host.docker.internal:11434`
- If CORS errors occur, check `CORS_ALLOWED_ORIGINS` in `backend/.env`
