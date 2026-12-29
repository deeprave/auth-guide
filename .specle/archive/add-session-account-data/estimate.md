# Estimate

**T-shirt size:** L

**Breakdown:** Approximately 2–4 new files and 8–12 modified files across account/session models, shared data services, provider account authentication, browser session-cookie authentication, provider and browser routes, CSRF recovery, OpenAPI documentation and tests; approximately 12 implementation tasks, subject to design and verification.

**Confidence:** Medium. The account/session models, encrypted store, account-token authorisation, browser-session boundary and transactional patterns already exist. The change still introduces generic JSON selection and patch semantics shared across two models, current-session cookie authentication, concurrent atomic updates and recovery of session-bound CSRF state. Route composition and same-origin handling must match the implemented browser boundary rather than the earlier proposed contract.

**Key risks:**
- Applying RFC 6902 patches atomically against the latest stored value without losing concurrent updates to different fields.
- Preserving nested field shape, explicit nulls and missing-field nulls without accepting ambiguous dotted or comma-bearing keys.
- Keeping provider-managed credentials and application data separate in persistence, APIs, logs and errors.
- Enforcing session/account validity and operation-appropriate authorisation consistently across provider and browser entry points.
- Recovering authenticated CSRF state without exposing session credentials or weakening same-origin and CSRF protections.
- Covering session expiry, logout, account deletion and concurrent lifecycle changes alongside data operations.

**Recommendation:** Retain as one L-sized change because both targets share one behavioural contract and most implementation logic, while CSRF recovery is a small, explicitly deferred extension of the now-implemented browser-session boundary. Do not split or defer either data target in a way that creates incompatible APIs. Resolve shared storage/update primitives, core account-data versus Svelte-facing session-data routes, cookie-session integration, JSON Patch handling and CSRF recovery in design before task planning. Fresh provider initialisation remains sufficient; no migration or separate prerequisite change is required.

**Similar past work:** Archived `add-ui-session-support` was estimated L because browser cookie, CSRF, credential and lifecycle handling crossed several security-sensitive interfaces; this change builds on that completed boundary. Archived `add-encrypted-account-store` supplies the account model and encrypted-persistence conventions, while archived `define-sessions` supplies the lifecycle foundations. The 151 relevant existing tests passing during prerequisite assessment provide a verified baseline, but do not reduce the new data and CSRF behaviours still to be designed and tested.
