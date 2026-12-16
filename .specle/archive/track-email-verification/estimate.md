# Estimate

## Size: M

- New files: approximately 1–2, including an account migration and focused tests.
- Modified files: approximately 4–7 across account models, account creation, management API, documentation and tests.
- Tasks: approximately 5–7.
- Confidence: medium; existing administrator identification and email-change boundaries need design.

## Risks and recommendation

The migration must establish verification state without asserting mailbox ownership for non-administrators. Account creation, later grant changes and email changes need distinct rules, including consistent behaviour for normalised addresses. The account API and encrypted-store migration need behavioural tests. Proceed to design; keep message delivery and nonce redemption in their separately defined changes.

## Similar past work

`define-sessions` added account-store migration and management API behaviour; `add-encrypted-account-store` established account persistence and migration readiness.
