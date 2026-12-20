# Proposed capability changes

These describe intended outcomes; current capability records remain unchanged until completion.

## Updated: Management API

Source: `management-api`.

Update the **HTTPS-only management surface**, **session management operations**, **password login**, **password recovery and change**, **public account signup** and related path-bearing requirements to locate provider API operations under `/api/v1/...`. Existing methods, operation suffixes, authentication, grants, validation, payloads, status codes and security behaviour remain unchanged. Exactly one legacy Guide authentication compatibility endpoint remains: `POST /v1/authenticate`.

Update **email verification link hand-off** and the recovery hand-off to use `/rest/v1/email-verification/confirm` and `/rest/v1/password-recovery/confirm` respectively; retain secure browser-readable cookies, redirects and no-store/no-referrer protections.

The provider SHALL expose separate `/api/openapi.json` and `/rest/openapi.json` documents that describe operations and security in their respective domains, including the fixed Guide compatibility operation in the provider schema, without interactive documentation or an old `/openapi.json` alias. Endpoint paths and schema locations SHALL be composed from supplied namespace prefixes and API version, except for the intentionally fixed compatibility operation.

- **WHEN** an authorised management request targets its new `/api/v1/...` path, **THEN** the existing operation applies the same permissions and returns the same result.
- **WHEN** a verification or recovery link reaches its new `/rest/v1/...` hand-off, **THEN** it preserves its existing cookie and redirect behaviour.
- **WHEN** an old `/v1/...` operation other than `POST /v1/authenticate` is requested, **THEN** no compatibility alias serves it.
- **WHEN** either OpenAPI document is requested, **THEN** its paths and security describe the actual operations in that domain.

## Updated: Provider email verification and account credentials

Sources: `provider-email-verification`, `account-credentials`.

Where public confirmation locations are described, use the appropriate `/rest/v1/...` hand-off. Preserve nonce binding, expiration and consumption, password recovery and change, email hand-off and account-state behaviour.

- **WHEN** a verification or recovery message is issued, **THEN** its configured link targets the relevant new browser hand-off without changing the established verification or recovery semantics.

## Updated: Provider administration CLI

Source: `provider-administration-cli`.

Provider-owned CLI requests SHALL use the appropriate `/api/v1/...` paths. Configuration for verification and recovery public URLs SHALL validate the new `/rest/v1/...` paths, retaining the existing HTTPS, same-host and URL safety rules. Preserve all other CLI contracts and initialisation behaviour.

- **WHEN** an operator performs an account or token operation, **THEN** the CLI sends the corresponding authorised request to the new provider API path.
- **WHEN** a configured browser hand-off URL has the correct new path and otherwise meets the existing URL rules, **THEN** it is accepted.

## Updated: Guide token authentication

Source: `guide-token-authentication`.

The existing Guide authentication decision is exposed under the supplied provider prefix and version, with `POST /v1/authenticate` as the sole fixed legacy compatibility endpoint. Token validation and returned Guide scopes remain unchanged.

- **WHEN** a valid account bearer is submitted at the canonical or legacy endpoint, **THEN** the provider returns the same Guide decision as before without redirecting.
