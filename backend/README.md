Backend (Django + DRF)

Overview
- Django REST API for invoice extraction via OCR + LLM
- Auth: JWT (SimpleJWT)
- Persistence: MongoDB (invoice records)
- LLM: Ollama via /api/generate (default model from OLLAMA_MODEL)

Key endpoints
- POST /api/auth/register/ { username, password }
- POST /api/auth/token/ { username, password }
- GET /api/invoices/
- GET /api/invoices/{id}/
- POST /api/invoices/upload/ multipart form-data with field `file`

Environment (backend/.env)
- OLLAMA_BASE_URL=http://host.docker.internal:11434
- OLLAMA_MODEL=llama3.1
- MONGO_URI=mongodb://root:example@mongodb:27017/?authSource=admin
- MONGO_DB=invoice_ai
- DJANGO_DEBUG=True
- DJANGO_SECRET_KEY=dev-secret
- CORS_ALLOWED_ORIGINS=http://localhost:3000

Local dev via Docker Compose
The service is intended to run inside Docker. Ensure your host has Ollama running with the model pulled:
- ollama pull llama3.1

Gunicorn serves Django on port 8000. The API is exposed on http://localhost:8000.

Notes
- OCR: PyMuPDF text extraction, then Tesseract fallback per-page if needed.
- Extraction: LLM first pass, optional second-pass fill, targeted single-field fallback.
- Mongo stores: file name, text snapshot, extracted fields, timestamps.
