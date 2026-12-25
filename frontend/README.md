# OruDesk frontend

Plain HTML, CSS and JavaScript. No build step or framework dependencies.

Run `python3 -m http.server 5173` (or `python -m http.server 5173`) and open `http://localhost:5173`.

## Configuration

Runtime settings are read in `js/config.js` from `window.ORUDESK_RUNTIME_CONFIG` (for hosts such as Capacitor) or HTML meta tags:

- `apiBaseUrl` / `<meta name="orudesk-api-base" content="http://localhost:8000">` — FastAPI base URL (defaults to current origin).
- `neonAuthBaseUrl` / `<meta name="orudesk-neon-auth-base" content="https://.../auth">` — Neon Auth (Managed Better Auth) HTTPS base URL.

The frontend origin must be registered as a **Trusted Origin** in your Neon Auth project, and listed in FastAPI's `CORS_ORIGINS`.

No API host, Neon Auth URL, secret key, or credential is hardcoded.

## Vercel production configuration

Set the Vercel project root to `frontend/`. The checked-in `vercel.json` runs a small build script that writes the ignored `js/runtime-config.generated.js` file from the `ORUDESK_NEON_AUTH_BASE_URL` environment variable. Set that variable in the Vercel Production environment (and Preview if preview deployments should authenticate) to the Neon Auth HTTPS base URL from the Neon project settings. The value is public browser configuration; never put database credentials or signing secrets in it.

Production uses `https://orudesk.onrender.com` as its API base. Local development continues to use `js/runtime-config.local.js` when present, or the current origin by default. Register the deployed Vercel origin as a Neon Auth Trusted Origin and add it to the backend's `CORS_ORIGINS` setting.

## Authentication & demo data

- Authentication uses Neon Auth REST endpoints (`POST /sign-in/email`, `POST /sign-up/email`, `POST /sign-out`, `GET /get-session`, `GET /token`) with `credentials: 'include'`.
- Short-lived EdDSA JWTs are kept **only in memory** and sent as `Authorization: Bearer <token>` to FastAPI. Tokens and passwords are never stored in `localStorage` or logged.
- Businesses and membership roles are loaded from FastAPI (`GET /businesses`, `GET /businesses/{business_id}`, `POST /businesses`).
- Once signed in and a business is selected, the existing workspace screens (`Dashboard`, `Products`, `Inventory`, `Inbox`, `Orders`, `Customers`, `Integrations`, `Settings`) still use local browser demo data until module APIs are wired.

## Mocked frontend tests

Run with Node.js (built-in test runner, zero dependencies):

```bash
node --test tests/auth_api.test.mjs
```

Icons are bundled. DM Sans loads from Google Fonts when network access is available.
