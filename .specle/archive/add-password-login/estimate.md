# Estimate

**Size:** L

**Breakdown:** Approximately 2–4 new files and 5–9 modified files across the management API, password-login orchestration, session and verification service integration, runtime wiring, documentation and tests. Approximately 7–10 implementation tasks.

**Confidence:** Medium. Account password verification, session issuance and email-verification services already exist, but their coordination introduces security-sensitive decisions about password-reset state, account changes during login, secret handling and delivery outcomes.

**Risks:** Issuing sessions before verification, consuming a code for the wrong account, exposing credentials or account existence, incorrect current-grant scopes, misleading SMTP outcomes, and mishandling mandatory password changes.

**Recommendation:** Design the authentication contract and failure handling before task planning. Password login is this change’s delivery; signup, UI presentation and broader password-change enhancements remain separate work. Sessions and email verification are already implemented prerequisites.

**Similar past work:** `define-sessions` established session credentials and session-bound account tokens; `add-email-verification` established account-bound one-time codes and password-login integration boundaries.
