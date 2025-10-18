Frontend (Next.js + Tailwind)

Overview
- Minimal UI for Login/Register and Dashboard
- Upload invoice (PDF/Image) and view extraction history

Config
- NEXT_PUBLIC_API_BASE=http://localhost:8000 (set in docker-compose)

Scripts
- npm run dev   # dev server on 3000
- npm run build
- npm run start # production server on 3000

Pages
- /login: basic auth
- /dashboard: upload + history

Troubleshooting
- If you see CORS errors, confirm backend CORS_ALLOWED_ORIGINS includes http://localhost:3000
- Ensure backend is reachable at the configured API base
