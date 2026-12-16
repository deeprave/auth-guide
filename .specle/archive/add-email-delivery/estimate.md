# Estimate

**Size:** L

**Breakdown:** Approximately 3–5 new files and 8–12 modified files, including tests and documentation; approximately 7–9 implementation tasks. This spans asynchronous SMTP delivery, configuration, namespace-scoped keyring management, CLI integration and security-focused verification.

**Confidence:** Medium. SMTP service integration, safe error handling and reliable TLS test fixtures add uncertainty; the existing `PlatformSecretProvider` already owns the synchronous keyring boundary.

**Risks:** Accidentally permitting opportunistic STARTTLS, disclosing SMTP credentials or message contents, misreporting partial recipient rejection, and making local keyring management appear to require an API connection. Preserve compatibility when SMTP is not configured.

**Recommendation:** Produce a technical design and behavioural task plan. Keep the SMTP functionality together: configuration, keyring management and transport form one operator-facing capability. No dependency on a future verification or notification change is assumed.

**Similar past work:** `add-platform-secret-provider` established namespace-scoped asynchronous secret access; `add-admin-cli` and `add-cli-server` established local configuration and CLI conventions.
