# Estimate

**Size:** L

**Breakdown:** Approximately 0–2 new files and 12–18 modified files covering provider routing and OpenAPI, browser link hand-offs, CLI requests, URL configuration, documentation and behavioural tests. Approximately 7–9 implementation tasks.

**Confidence:** Medium. The current handlers and contracts exist, but the prefix is repeated across route-sensitive validation, configuration, CLI calls and tests. Two independently accurate schemas and a complete inventory require care.

**Risks:** Missing a route, misclassifying browser hand-offs, leaking credentials through path-sensitive validation, breaking generated verification or recovery links, incorrect schema security, or leaving unintended old routes reachable, breaking the fixed Guide compatibility endpoint, or hard-coding namespace prefixes and versions. The path change retains `POST /v1/authenticate` and requires no existing-installation migration.

**Recommendation:** Design the split as a single sweep over the implemented route inventory, retain the handlers' existing behaviour, and verify both domains through the public interfaces. The change is independently deliverable and does not require other queued work.

**Similar past work:** Archived `add-password-login` and `add-email-verification` introduced the current session and browser hand-off contracts. Their capabilities and existing behavioural tests establish the baseline to preserve.
