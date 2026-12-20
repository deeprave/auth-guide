# Proposed capability changes

These are proposed outcomes, not current capability records. Completion applies the final proposal after implementation and review.

## Added: Browser session and REST boundary

The provider SHALL expose browser session functions under `/rest/v1/`, use an opaque Secure, HttpOnly, host-only, SameSite=Lax session cookie, and retain its session-bound API bearer server-side. It SHALL extend the session's inactivity expiry on authenticated requests, defaulting to a configurable 30 minutes; expired or revoked sessions SHALL NOT be revived. The browser has no refresh token. The browser boundary SHALL forward management requests and responses to the provider, supplying the session bearer and leaving authorisation to the provider. It SHALL expose the browser schema at `/rest/openapi.json`.

- **WHEN** a browser session is used before its inactivity deadline, **THEN** its server-side expiry and cookie are renewed without rotating its API bearer.
- **WHEN** a browser session expires or logout revokes it, **THEN** further protected requests are denied and its account token no longer authorises requests.
- **WHEN** an unauthenticated browser prepares login, **THEN** `GET /rest/v1/session` reports unauthenticated state and issues the agreed bound pre-login CSRF cookies.
- **WHEN** an authorised caller creates an independent account token through the forwarded API, **THEN** the API's issuance response is returned unchanged.

## Updated: Provider sessions

Sources: `provider-sessions`, `account-access-tokens`.

Add browser session issuance, server-side bearer retention and sliding expiry without a browser refresh token. A browser session's linked account token SHALL remain unchanged for its lifetime and be revoked on logout, expiry or other invalidation. Adjust the existing rotation scenario to distinguish non-browser refresh from browser inactivity renewal, and retain existing replay protection where refresh credentials are used. The browser session SHALL directly reference its account; user-generated tokens remain independent.

- **WHEN** a browser session is renewed on use, **THEN** its session-bound account token is unchanged.
- **WHEN** logout completes, **THEN** subsequent checks reject the session; an operation already past provider authorisation may finish.

## Updated: Management API

Source: `management-api`.

Add a separate browser-facing REST boundary and schema while leaving the provider API operations and paths as implemented. Browser requests SHALL be forwarded with the session account bearer, and the provider SHALL retain its operation-specific authorisation and token-management behaviour.

- **WHEN** an authorised browser request is forwarded, **THEN** the existing provider operation applies its normal permissions and returns its response.

## Updated: Provider initialisation and secret storage

Sources: `provider-administration-cli`, `platform-secret-provider`, `encrypted-account-store`, `async-sqlcipher-persistence`.

Provider `init` SHALL create a dedicated CSRF signing secret in the selected namespace using the existing platform secret provider and SHALL clean up only state created by a failed initialisation. Fresh initialisation is the supported starting point. The encrypted store SHALL hold the session bearer in a dedicated protected field. No upgrade or migration of prior installations is required.

- **WHEN** a fresh provider is initialised, **THEN** its namespaced CSRF signing secret is available to its runtime without being exposed to clients or logs.
- **WHEN** the signing secret is unavailable at startup, **THEN** readiness fails safely without silently replacing it.
