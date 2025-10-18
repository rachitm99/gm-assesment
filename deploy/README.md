Deployment notes

- This project is designed to run via docker-compose in development.
- For production, consider:
  - Reverse proxy (NGINX) in front of backend and frontend
  - Proper TLS termination
  - External MongoDB (managed or self-hosted)
  - Environment variables set via secrets manager
  - Scaled workers for gunicorn

Compose services
- mongodb: stores extracted invoice records
- backend: Django API (Gunicorn on 8000)
- frontend: Next.js (Node on 3000)

Ollama
- Runs on the host machine; backend connects via `http://host.docker.internal:11434`.
- Ensure the model in `OLLAMA_MODEL` is pulled on the host.
