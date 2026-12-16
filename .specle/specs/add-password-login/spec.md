# Add password login

## Problem and outcome

The provider verifies passwords internally, but `POST /v1/authenticate` requires an existing bearer and is a Guide-facing decision endpoint. Provide a public password-to-session contract for the management UI.

## Scope and dependencies

Depends on `define-sessions` for the session pair and on `add-email-verification` for the verified-email prerequisite. Login is denied while the account email is unverified. The identifier, response shape, handling of mandatory password changes, and exact failure semantics need a contract; preserve existing Guide authentication.

## Verification direction

Exercise successful login and generic rejection for wrong credentials, unknown, inactive and unverified accounts; verify session issuance and secret-safe logging.
