# Estimate

**Size:** XL

**Breakdown:** Approximately 3–6 new files and 8–14 modified files across recovery persistence and migration, asynchronous delivery, account credentials, session revocation, management API, CLI, configuration, documentation and tests. Approximately 10–15 implementation tasks.

**Confidence:** Medium. Existing account, session, email verification and SMTP services are reusable, but recovery introduces a separate public authentication path and several decisions about code and session lifecycles.

**Risks:** Leaking account existence or submitted secrets, accepting the wrong code purpose, consuming codes incorrectly, leaving sessions active after a password change, disrupting independently issued tokens, and reporting notification or recovery delivery inaccurately. Password and revocation changes need a consistent transaction boundary.

**Recommendation:** Complete a technical design and settle recovery, notification and reset semantics before task planning. Keep provider API support together; UI implementation is outside scope. Existing sessions and SMTP delivery are implemented prerequisites.

**Similar past work:** `define-sessions` established session lifecycle; `add-email-verification` established one-time email codes, delivery and safe browser hand-off; `add-password-login` integrated account authentication and secret-safe API validation.
