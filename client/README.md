# Support Agent frontend

React + Vite (JavaScript), Tailwind CSS and shadcn/ui with the existing light theme.

```sh
npm install
cp .env.example .env
npm run dev
```

Set `VITE_API_URL` in `client/.env` to the FastAPI base URL (default:
`http://127.0.0.1:8000`). Start the backend separately from `server/` using
`uv run uvicorn app.main:app --reload`.

- `/`: animated workflow illustration, actual backend test counts,
  components and historical dataset overview. Golden-set evaluation is pending.
- `/playground`: submits the customer message and optional prior turns to
  `POST /api/agent/run`, displays initial Jev judgments, retrieved results,
  final routing, Gemini draft and partial failures. Drafts are never sent.
  No messages are stored by the frontend or API.

The workflow illustration is simulated; playground results come from the API.
For static hosting, configure SPA routing fallback to `index.html`, set
`VITE_API_URL` at build time and configure backend CORS for the frontend origin.
This is a local-development app without authentication, so do not expose
historical excerpts or allow arbitrary public requests to paid model providers.

```sh
npm run lint
npm run build
```
