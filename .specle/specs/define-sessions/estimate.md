# Estimate

## Size: L

- New files: approximately 3–5, including persistence migration, session logic and focused tests.
- Modified files: approximately 6–10, across account models, token resolution, management API, configuration, runtime lifecycle and tests.
- Tasks: approximately 8–12, subject to design.
- Confidence: medium; cleanup lifecycle and atomic replay handling still require design.

## Risks and recommendation

This crosses security-sensitive authentication, encrypted database migrations, session-bound account tokens and API authorisation. Atomic refresh and replay detection, expiration and cleanup, and preserving independent account-token behaviour require careful design and observable concurrency tests. Browser token exposure and accurate session and account-token revocation are important risks.

Session creation is an internal service operation, not a public endpoint. Proceed to design. Keep password login and password-change policy in their existing separate changes. Do not infer additional dependencies from those future changes.

## Similar past work

`add-encrypted-account-store` covers persisted account and token records; `add-https-management-api` covers bearer resolution and API authorisation. Their imported historical progress is source-reported.
