# Proposed capability changes

These are proposed outcomes, not current capability records. Completion applies the final proposal after implementation and review.

## Added: Browser session and REST boundary

The provider SHALL expose browser session functions under `/rest/v1/`, use an opaque Secure, HttpOnly, host-only, SameSite=Lax session cookie, and retain its session-bound API bearer server-side. It SHALL atomically check and extend the session's inactivity expiry using database time on authenticated requests, defaulting to a configurable 30 minutes; expired or revoked sessions SHALL NOT be revived. The browser has no refresh token. The browser boundary SHALL forward management requests and responses to the provider, supplying the session bearer and leaving authorisation to the provider. It SHALL expose the browser schema at `/rest/openapi.json`.

- **WHEN** a browser session is used before its inactivity deadline, **THEN** its server-side expiry and cookie are renewed without rotating its API bearer.
- **WHEN** a browser session expires or logout revokes it, **THEN** further protected requests are denied and its account token no longer authorises requests.
- **WHEN** an unauthenticated browser prepares login, **THEN** `GET /rest/v1/session` reports unauthenticated state and issues the agreed bound pre-login CSRF cookies.
- **WHEN** an authorised caller creates an independent account token through the forwarded API, **THEN** the API's issuance response is returned unchanged.

## Updated: Provider sessions

Sources: `provider-sessions`, `account-access-tokens`.

Add browser session issuance, server-side bearer retention and sliding expiry without a browser refresh token. A browser session's linked account token SHALL remain unchanged for its lifetime and be revoked on logout, expiry or other invalidation. Remove obsolete provider login, refresh, session inspection and logout endpoints; browser session entry points and inactivity renewal replace them. The browser session SHALL directly reference its account; user-generated tokens remain independent. Session inspection SHALL return session-scoped notification UUIDs without consuming them. Only explicit acknowledgement of a live session's returned UUIDs or session revocation SHALL delete those notifications.

Replace the provider-session requirements and scenarios that describe issuing or refreshing access/refresh pairs through password login with the browser-session lifecycle. Replace deletion-on-hand-off notification semantics with explicit session-scoped acknowledgement. Preserve password-change revocation and independent-token behaviour.

- **WHEN** a browser session is renewed on use, **THEN** its session-bound account token is unchanged.
- **WHEN** logout completes, **THEN** subsequent checks reject the session; an operation already past provider authorisation may finish.
- **WHEN** a live session is inspected without acknowledging notifications, **THEN** its pending notifications remain available and notifications owned by another session are unaffected.

## Updated: Management API

Source: `management-api`.

Extend the existing browser-facing REST domain and schema with the session boundary and forwarded operations while preserving its public verification and recovery hand-offs and their existing security and redirect behaviour. Remove obsolete provider session operations; retain the other provider API paths. Browser requests SHALL be forwarded with the session account bearer, and the provider SHALL retain its operation-specific authorisation and token-management behaviour. Translate provider-local redirects to the browser namespace and public origin; preserve external destinations. Preserve route and schema composition from supplied namespace prefixes and version. Forward encoded path data and the original query as separate URL components without reinterpreting path characters as delimiters. Every browser session and forwarded response, including errors and independently issued tokens, SHALL use no-store caching semantics. Session inspection SHALL be read-only; notification acknowledgement SHALL use a CSRF-protected mutation.

Replace the existing session-management and password-login requirements and refresh scenarios with the browser session contract. Preserve the verification-required, recovery, account, token and Guide-authentication requirements.

- **WHEN** an authorised browser request is forwarded, **THEN** the existing provider operation applies its normal permissions and returns its response with no-store.
- **WHEN** a forwarded path contains encoded URL delimiters and a separate query, **THEN** the provider receives the path data and query without their component boundaries changing.
- **WHEN** the browser namespace contains percent-encoded characters, **THEN** forwarding preserves the equivalent provider route and the encoded path suffix.
- **WHEN** the provider redirects to a path on its own API origin, **THEN** the browser receives the corresponding public browser-facing location.

## Updated: Provider initialisation and secret storage

Sources: `provider-administration-cli`, `platform-secret-provider`, `encrypted-account-store`, `async-sqlcipher-persistence`.

Provider `init` SHALL create a dedicated CSRF signing secret in the selected namespace using the existing platform secret provider and SHALL clean up only state created by a failed initialisation. Fresh initialisation is the supported starting point. The encrypted store SHALL hold the session bearer in a dedicated protected field. No upgrade or migration of prior installations is required.

- **WHEN** a fresh provider is initialised, **THEN** its namespaced CSRF signing secret is available to its runtime without being exposed to clients or logs.
- **WHEN** the signing secret is unavailable at startup, **THEN** readiness fails safely without silently replacing it.
