# Estimate

## T-shirt size: M

New files: approximately 3–5, including a bundled word list, its licence and validation tests. Modified files: approximately 6–10 across configuration, account creation, management API, provider wiring, documentation and tests. Estimated tasks: 8–10.

## Risks

Signup must keep all invalid and duplicate-input responses equivalent, preserve secret-safe errors, avoid privilege assignment and issue verification asynchronously. The dictionary must be consistently packaged and loaded without blocking the async application. Account persistence and verification hand-off failures require a clear public contract. Existing administrator password-setting behaviour must remain unchanged.

## Confidence

Medium: existing account, verification and email services provide most primitives, but dictionary policy and packaging, lifecycle integration and failure handling require design.

## Recommendation

Design before task planning; keep this cohesive as one change. Existing email verification and session work are implemented prerequisites, not pending dependencies.

## Similar past work

See archived `add-password-login`, `add-email-verification` and `secure-password-changes` for existing contracts and integration patterns.
