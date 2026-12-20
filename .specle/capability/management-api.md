# Capability: Management api

## Purpose

Expose the reference provider's sole administrative control plane through a
versioned HTTPS API rather than direct database access.

## Requirement: HTTPS-only management surface

The provider SHALL expose account, self-service, password, token, and Guide-validation operations only over HTTPS under `/api/v1/...`, including `/api/v1/accounts`, `/api/v1/accounts/me`, `/api/v1/tokens` and `POST /api/v1/authenticate`. It SHALL retain `POST /v1/authenticate` as the sole legacy `/v1/...` compatibility operation.

### Scenario: Cleartext access is attempted
- **WHEN** management traffic is sent without HTTPS
- **THEN** no management operation is available

## Requirement: Authorised account selectors

Every operation targeting an account other than the authenticated caller SHALL accept exactly one selector: immutable account UUID or validated account email. The provider SHALL authorise the requested operation before resolving and mutating another account selector. Token listing and issuance SHALL require `tokens:manage` before resolving any explicit UUID or email selector, including one that identifies the authenticated caller.

### Scenario: Email identifies a target account
- **WHEN** a management request supplies a valid email selector for another
  account
- **THEN** the provider resolves the same account that its validated email
  identity identifies

### Scenario: Email identifies the authenticated account
- **WHEN** an authenticated caller supplies its own validated account email to
  the account-read endpoint
- **THEN** the provider returns that account without requiring `accounts:read`

## Requirement: Account selector routes

Existing UUID-targeted paths SHALL remain supported. Email-targeted account read, update, and deletion SHALL use the account collection's `email` query parameter; password reset SHALL use the equivalent email selector convention. Token creation and listing SHALL accept exactly one `account_id` or `account_email` selector.

### Scenario: An existing UUID path is used
- **WHEN** a management request supplies an account UUID in an existing account
  path
- **THEN** it continues to target that account without an email query parameter

## Requirement: Actionable account-expiry validation

The provider SHALL reject an account-creation expiry timestamp that omits a
timezone with a 422 response identifying the timezone requirement.

### Scenario: A naive account expiry is supplied
- **WHEN** account creation receives an ISO-8601 timestamp without a timezone
- **THEN** the provider responds with 422 and identifies the missing timezone

## Requirement: Session management operations

The HTTPS management API SHALL provide session inspection, refresh and logout.
It SHALL return generic credential errors, avoid exposing credentials in URLs or
errors, and set no-store on responses containing newly issued credentials. It
SHALL NOT expose a public session-creation operation.

### Scenario: A malformed refresh credential is supplied
- **WHEN** a refresh credential has a non-string JSON type, even with other validation errors
- **THEN** the API returns generic 401 without echoing the credential

### Scenario: A refresh credential is used concurrently
- **WHEN** the same refresh credential is presented concurrently
- **THEN** at most one rotation succeeds and reuse revokes the session

## Requirement: Account email verification state

Account responses SHALL include the verification state of the current email.
Account request models SHALL NOT allow clients to set verification directly.
Existing email validation and normalisation rules remain in force.

### Scenario: Account state is read
- **WHEN** an authorised caller reads an account
- **THEN** the response includes whether the current email is verified

## Requirement: Email verification link hand-off

The provider SHALL expose a safe unauthenticated HTTPS GET at `/rest/v1/email-verification/confirm` that transfers the verification code in a short-lived, browser-readable secure cookie and redirects to the configured HTTPS login page on the same hostname without consuming the code or changing account state. HTTP login URLs, including localhost, SHALL be rejected. The redirect SHALL omit the code and account details and use no-store and no-referrer protections. Administrator account creation SHALL NOT automatically send verification mail.

### Scenario: An automated client follows the verification link
- **WHEN** a client follows the verification GET without submitting a password login
- **THEN** the account remains unverified and the code remains usable

## Requirement: Password login

The HTTPS management API SHALL accept account email and password at `POST /api/v1/sessions/login`. It SHALL authenticate an active account and verify its current email before internally creating a session. Successful login returns the session credentials, associated account token and advisory `must_change_password` Boolean without redirecting. Credential-bearing responses use no-store, and errors and logs do not expose passwords, verification codes or bearer credentials. Existing Guide authentication remains unchanged.

### Scenario: Password login succeeds
- **WHEN** an active account supplies valid credentials and its email is verified or a supplied account-bound verification code is valid
- **THEN** the API returns session credentials, the associated account token and the password-change flag

### Scenario: Verification email is needed
- **WHEN** a correctly authenticated account remains active, has an unverified email and supplies no code
- **THEN** no session is created and the API reports that verification was requested without claiming email delivery

### Scenario: A verification code is rejected
- **WHEN** a submitted code is invalid, expired, already used or belongs to another account or address
- **THEN** login is denied even if the email is already verified

## Requirement: Password recovery and change

The management API SHALL require the current password for self-service changes, retain authorised administrator resets without the current password, and expose a public recovery request and completion operation. A recovery-link HTTPS GET at `/rest/v1/password-recovery/confirm` SHALL transfer the code in a short-lived browser-readable secure cookie and redirect to the configured HTTPS reset location on the same hostname without consuming the code or changing the password. Recovery requests SHALL return a neutral outcome independent of account eligibility or SMTP delivery. Password-change responses SHALL omit SMTP outcomes, and validation errors SHALL protect secrets.

### Scenario: Recovery is requested
- **WHEN** any caller requests recovery for an email address
- **THEN** the response is the same regardless of eligibility or SMTP delivery, and does not claim that an email was sent

### Scenario: Administrator resets own password
- **WHEN** an authorised administrator targets their own account through an administrator reset route
- **THEN** the reset does not require the current password

## Requirement: Public account signup

The HTTPS management API SHALL offer public signup when enabled in provider configuration, and SHALL reject signup with 403 when disabled. It SHALL accept a well-formed email, signup-compliant password and optional full name. A non-empty name SHALL contain alphabetic characters, spaces, apostrophes, hyphens and periods. Unexpected fields, invalid input and duplicate email addresses SHALL produce the same generic rejection. An accepted request SHALL create an unverified account without grants, return only `verification_requested` and create no session.

### Scenario: Public signup is rejected
- **WHEN** signup input is invalid or the email is already registered
- **THEN** the provider returns the same generic rejection without changing an existing account

## Requirement: Separate API descriptions and composed routes

The provider SHALL publish `/api/openapi.json` for provider operations, including the fixed `POST /v1/authenticate` compatibility operation, and `/rest/openapi.json` for browser hand-offs. Each description SHALL reflect its domain's registered operations and security requirements. Interactive documentation and the old `/openapi.json` endpoint remain unavailable. Routes, schema locations and path-sensitive handling SHALL be derived from supplied namespace prefixes and API version, except for the fixed compatibility operation.

### Scenario: An old operation is requested
- **WHEN** a caller requests a legacy `/v1/...` operation other than `POST /v1/authenticate`
- **THEN** no compatibility alias serves it

### Scenario: An API description is requested
- **WHEN** a caller requests either domain's OpenAPI document
- **THEN** its paths and security describe the operations available in that domain
