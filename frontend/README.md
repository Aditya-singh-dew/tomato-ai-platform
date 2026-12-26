# Tomato AI Gateway — React frontend

A Vite + React conversion of the supplied Tomato AI dashboard. Existing gateway paths are preserved:

- `GET /health`
- `POST /v1/chat/completions`
- `GET /api/observability/dashboard`

## Run locally

Requirements: Node.js 18.18+ (Node 20 LTS recommended).

```bash
npm install
cp .env.example .env
npm run dev
```

Open the local URL printed by Vite (normally `http://localhost:5173`).

Set `VITE_API_BASE_URL` in `.env` if your API runs on another origin, e.g.:

```env
VITE_API_BASE_URL=http://localhost:8000
```

Restart Vite after changing `.env`.

## Backend contract expected

Chat request:

```json
{
  "model": "auto",
  "messages": [
    {"role": "user", "content": "Hello"}
  ]
}
```

Headers: `Authorization: Bearer <key>`, `Content-Type: application/json`, and optional `X-Tomato-Chaos`.

Expected OpenAI-compatible response fields:
`choices[0].message.content`, optional `model`, optional `usage.total_tokens`.

Dashboard response fields:
`total_requests`, `p95_latency_ms`, `cache_hit_rate_percent`, `total_spend_inr`.

Health endpoint should return a successful HTTP status. Its JSON body is not currently required.

## Important security notes

- The API key is held only in React component memory. It is not written to localStorage, sessionStorage, cookies, or logs. Reloading the page clears it.
- This is still a browser-to-gateway integration: the key is visible to the browser runtime and to the person using browser developer tools. Do not deploy a shared privileged key in a public frontend.
- For production, put a Backend-for-Frontend (BFF) or same-origin server proxy between the browser and gateway. Store the gateway credential as a server-side environment secret; authenticate users to the BFF; apply authorization, rate limits, CSRF protections where cookie auth is used, and audit logging.
- Use HTTPS in production. Configure strict CORS on the gateway. Never enable `Access-Control-Allow-Origin: *` together with credentialed cookies.
- Do not put secret keys in `VITE_*` variables. Vite exposes those variables to client bundles.
- The UI does not persist chat history. Do not send sensitive personal information unless your backend's data handling is understood.

## Fixes and improvements over the original

- React state replaces direct DOM mutation and global inline event handlers.
- API key is no longer persisted in localStorage.
- Chat requests include only role/content pairs; UI-only IDs are excluded.
- Errors from non-JSON responses and non-2xx statuses are handled.
- Authentication errors receive a useful message.
- Empty/malformed completion responses are detected.
- Loading state prevents duplicate submissions; Enter sends and Shift+Enter inserts a newline.
- Requests can be aborted when clearing the chat or unmounting.
- Health status refreshes every 30 seconds.
- Metrics can be refreshed manually and after successful chat requests.
- Metrics display gracefully when unavailable.
- Mobile layout and accessible control labels are included.

## Backend integration checklist

1. Confirm the actual gateway base URL and whether `/health`, `/v1/chat/completions`, and `/api/observability/dashboard` are mounted at the root.
2. Confirm CORS allows the frontend origin and the `Authorization`, `Content-Type`, and `X-Tomato-Chaos` headers.
3. Confirm the model identifiers are exactly `auto`, `gemini`, and `openai`.
4. Confirm the dashboard JSON field names and numeric units.
5. Prefer a BFF for production instead of sending a long-lived shared gateway key from a browser.

## Suggested next production steps

- Add user sign-in and server-side per-user gateway credentials.
- Add streaming (SSE) if the backend supports it; the current contract expects a complete JSON response.
- Add server-side pagination/export for observability.
- Add tests for auth failures, provider fallback, malformed responses, and network interruption.
- Add rate limits and request IDs at the gateway/BFF layer.
