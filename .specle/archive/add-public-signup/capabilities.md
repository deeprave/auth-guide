# Proposed capability changes

## Updated: management-api

Add a configurable HTTPS public signup endpoint, disabled by default and returning 403 while disabled. It accepts a valid email, password and optional full name; unexpected fields, invalid input and duplicate addresses produce one generic rejection. An accepted request creates an unverified no-grant account, returns only `verification_requested` and creates no session.

### Scenario: Public signup is rejected
- **WHEN** signup input is invalid or the email is already registered
- **THEN** the provider returns the same generic rejection without changing an existing account

## Updated: account-credentials

Add signup-only password complexity requiring 12 characters, uppercase and lowercase letters, a digit and an agreed special character. Reject whole dictionary words after case-folding and removing digits and punctuation using a bundled list. Preserve the existing privileged administrator creation and reset policy.

### Scenario: A dictionary word is decorated
- **WHEN** a public signup password becomes a dictionary word after digits and punctuation are removed
- **THEN** signup is rejected

## Updated: provider-email-verification

Public signup immediately initiates verification using asynchronous email hand-off. A subsequent valid login for an unverified account can replace the link if needed; the API does not claim delivery.

### Scenario: Verification delivery fails
- **WHEN** a signup verification email is not delivered and the user later submits valid login credentials
- **THEN** the account remains unverified and the provider requests a replacement verification email

## Updated: provider-administration-cli

Add provider configuration for public signup, disabled by default; preserve existing configuration and privileged operations.

### Scenario: Signup has not been enabled
- **WHEN** an operator runs the provider with default signup configuration
- **THEN** the public signup operation rejects requests as disabled

Sources: `requirements.md`, `design.md`, `tasks.md`.
