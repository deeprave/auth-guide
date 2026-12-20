# Refactor endpoints

## Problem and outcome

The provider currently exposes all existing operations under `/v1/...` and publishes one OpenAPI document at `/openapi.json`. Reorganise **every existing `/v1/...` endpoint** in one independently deliverable sweep: provider API operations use `/api/v1/...`, and browser-specific hand-offs use `/rest/v1/...`. Retain `POST /v1/authenticate` unchanged as the sole legacy Guide authentication endpoint, preserving its bearer request and response without a redirect. No other old `/v1/...` endpoint remains.

## Scope and boundaries

Inventory the current routes and move them to their appropriate domains, retaining their operation suffixes, methods, payloads, authentication and permission checks, validation, responses and business behaviour. Existing verification and recovery confirmation GETs are browser-specific cookie-and-redirect hand-offs; the existing token-returning session operations are provider API endpoints. The change moves those existing interfaces; it does not implement the separately defined cookie-based browser session.

Publish separate `/api/openapi.json` and `/rest/openapi.json` documents for operations actually present in each domain. Update provider-owned callers and references, including the CLI, path-dependent validation and redaction, verification and recovery link configuration, generated links, documentation and behavioural tests. Do not add other legacy `/v1/...` aliases or an existing-installation upgrade path: this is a pre-1.0 reference implementation and the path change is intentionally breaking.

This is explicitly `kind: change`, because clients see different URLs. New browser login or logout behaviour, CSRF, browser-session cookies, application-owned session/account data and UI implementation are outside scope. The change has no dependency on either `add-ui-session-support` or `add-session-account-data`; it operates against endpoints actually implemented at the time. If independently delivered work has already added endpoints, include those existing endpoints in the appropriate domain sweep without making future work a prerequisite.

The namespace prefix and API version are supplied to route composition rather than embedded in individual endpoint definitions. Derive routing, schemas and path-sensitive handling from those inputs, and verify alternate supplied values. The single legacy compatibility endpoint is intentionally fixed.

## Evidence and verification direction

`src/auth_guide/management_api.py` registers existing `/v1/...` routes and publishes `/openapi.json`. Its verification and recovery confirmation handlers set browser cookies and redirect; session login and refresh return credentials. The current CLI, tests and `README.md` use provider paths. The `management-api`, `provider-email-verification`, `account-credentials` and `provider-administration-cli` capabilities describe behaviour that must survive the move. `add-ui-session-support` previously bundled endpoint reorganisation; its new browser-session behaviour remains separate.

Verify the complete route inventory in both domains and both schemas, representative success and denial cases, malformed-input handling and secret redaction, browser hand-off cookies and redirects, CLI requests, link configuration and generated verification/recovery URLs. Confirm only `POST /v1/authenticate` remains as a `/v1/...` compatibility endpoint and test supplied prefix/version variations. Validate observable behaviour rather than testing literal documentation or production file contents.
