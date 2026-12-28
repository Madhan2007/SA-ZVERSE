# React + Vite

This template provides a minimal setup to get React working in Vite with HMR and some Oxlint rules.

## Evaluator portal integration

The evaluator workspace is available under `/evaluator`:

- `/evaluator/login`
- `/evaluator/dashboard`
- `/evaluator/level1` and `/evaluator/level1/:teamId`
- `/evaluator/level2`
- `/evaluator/history`

In Vite development mode, the evaluator portal defaults to clearly labelled simulated data and development-only login credentials. Production builds always use API mode; evaluator API endpoints remain unconfigured in `src/services/evaluatorService.js` until the official FastAPI contract is available. No backend URL or credentials are provided by this frontend.

To select a mode during local development, set `VITE_EVALUATOR_DATA_MODE=mock` or `VITE_EVALUATOR_DATA_MODE=api`. API mode can use `VITE_API_BASE_URL` and `VITE_API_TIMEOUT_MS` when the backend contract is ready.

## Entry, brochure, and acceptance flow

The website entry sequence is `/` (role-based sign-in), `/participant/signup` (participant account creation using local demo storage in development by default, or the API when opted in), `/brochure` (the supplied brochure, unchanged official rules, and acceptance on one scrollable page), then `/home` (the existing homepage). Participant team/project registration and the participant dashboard require a participant session. Evaluator and admin routes remain role-protected.

FastAPI authentication and acceptance use configurable full endpoint URLs; no API URLs or credentials are bundled:

- `VITE_ENTRY_LOGIN_ENDPOINT`: `POST` JSON `{ "username", "password", "role" }`; the response must include `access_token` and `user: { "id", "username", "role" }`. Roles are `participant`, `evaluator`, or `admin`.
- `VITE_PARTICIPANT_SIGNUP_ENDPOINT`: used in API mode for participant account creation `POST` JSON `{ "full_name", "email", "username", "password" }`. Any successful 2xx response confirms account creation; validation and account persistence remain the backend's responsibility.
- `VITE_PARTICIPANT_PASSWORD_RESET_ENDPOINT`: participant-only `POST` JSON `{ "username" }`.
- `VITE_ENTRY_ACCEPTANCE_ENDPOINT`: authenticated `POST` JSON containing `identity`, `brochure_version`, `rules_version`, and `accepted_at`.

The existing team/project registration flow uses `VITE_PARTICIPANT_DOMAINS_ENDPOINT` to load project domains, `VITE_PARTICIPANT_REGISTRATION_ENDPOINT` to submit the multipart registration, and `VITE_PARTICIPANT_DASHBOARD_ENDPOINT` to load the participant dashboard. The registration flow navigates to the dashboard only after the registration service returns a Team ID; the frontend does not generate one.

Admin and Evaluator have separate local demo credentials in `src/config/demoCredentials.js`. They are available only in Vite development mode; they are client-side demo values, not production authentication. Evaluator demo login also uses the evaluator module's development-only mock session. No participant demo account is preloaded or hardcoded; the participant creates one through the signup page.

Participant auth defaults to a separate local demo account store while running Vite in development. Those accounts are stored as plain text in browser `localStorage` and are not secure; use test credentials only. Set `VITE_PARTICIPANT_AUTH_MODE=api` during development to use the configured participant signup/login endpoints instead. Production builds never use the local participant account store and require the FastAPI endpoints.

For production, the backend must authenticate and authorize roles, validate and persist acceptance, and use its own trusted timestamp. The frontend keeps the returned session and acknowledgement in memory only. Sign-in is unavailable when neither the development demo mode nor a login endpoint is available; if acceptance persistence is not configured, the page warns that continuing will not securely or server-side record acceptance.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the Oxlint configuration

If you are developing a production application, we recommend using TypeScript with type-aware lint rules enabled. Check out the [TS template](https://github.com/vitejs/vite/tree/main/packages/create-vite/template-react-ts) for information on how to integrate TypeScript and Oxlint's TypeScript related rules in your project.
