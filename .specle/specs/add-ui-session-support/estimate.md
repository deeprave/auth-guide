# Estimate

**Size:** L

**Breakdown:** Approximately 3–6 new files and 8–14 modified files across browser session routing, credential persistence, provider configuration, runtime, documentation and tests; approximately 8 implementation tasks, subject to verification.

**Confidence:** Medium. The provider already has session, account-token, secret-provider and SQLCipher services, and provider routes use `/api/v1/...`. Integrating browser cookies, CSRF, server-held bearer credentials and inactivity expiry with the existing HTTP domains still crosses several security-sensitive boundaries. Application-owned session and account data belongs to a separate independent change and is not assumed here.

**Risks:** Session expiry and logout coordination, safe CSRF issuance and secret lifecycle, token and cookie confidentiality, pass-through authorisation, fresh initialisation and browser/provider routing.

**Recommendation:** Retain an L estimate and implementation design for the browser session boundary. Do not introduce dependencies on queued application-data work. Fresh provider initialisation is sufficient; provider endpoint reorganisation is outside scope.

**Similar past work:** Archived `define-sessions` established provider sessions and `add-password-login` established token-returning password login. Both were estimated L.
