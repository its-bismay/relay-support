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
  components and historical dataset overview. Completed golden-set results are displayed from the aggregate evaluation report.
- `/playground`: submits customer messages and session-only conversation
  history to `POST /api/agent/run`. Select a past customer message to inspect
  its Jev JSON, five retrieval matches, final route and Gemini draft. Loading
  placeholders and notifications reflect the single API request. Successful
  auto-handle drafts are reused only as simulated support context; escalated
  drafts and failed runs are not reused. The conversation is not persisted
  across page reloads, and no messages are sent to customers.

The workflow illustration is simulated; playground results come from the API.
For static hosting, configure SPA routing fallback to `index.html`, set
`VITE_API_URL` at build time and configure backend CORS for the frontend origin.
This is a local-development app without authentication, so do not expose
historical excerpts or allow arbitrary public requests to paid model providers.

```sh
npm run lint
node --test tests/conversation.test.js
npm run build
```
