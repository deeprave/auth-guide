# Estimate

**Size:** L

**Breakdown:** Approximately 3–5 new files and 8–12 modified files across encrypted persistence, migration, verification service, API, SMTP integration, runtime cleanup and tests. Approximately 8–10 implementation tasks.

**Confidence:** Medium. The existing account verification flag, SMTP delivery interface and session cleanup provide useful precedents, but provider-to-login redirects, the browser-readable cookie contract and the unconditional replacement-link rule add cross-component coordination; UI rendering remains separate.

**Risks:** Verifying a changed address, duplicate or concurrent nonce use, leaking verification secrets through URLs or diagnostics, issuing or invalidating nonces incorrectly when email delivery is uncertain, and unauthenticated access to confirmation and resend operations.

**Recommendation:** Produce a technical design before tasks. Keep the verification ceremony together; password login and public signup are separate changes and do not constrain this implementation unless explicitly agreed. The account verification state and SMTP delivery capabilities are already implemented.

**Similar past work:** `track-email-verification` established account email state; `add-email-delivery` established SMTP outcomes; `define-sessions` established token verifiers, transactional lifecycle and async cleanup.
