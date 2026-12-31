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

## Requirement: Browser session management

The browser-facing HTTPS API SHALL provide session inspection, password login, notification acknowledgement and logout under `/rest/v1/session`. It SHALL use an opaque HttpOnly session cookie and keep the associated account bearer server-side. Browser sessions use sliding idle expiry and no refresh endpoint. Session inspection SHALL NOT consume notifications; acknowledgement SHALL be a CSRF-protected mutation. The former provider session login, refresh, inspection and logout operations SHALL NOT be exposed.

### Scenario: Browser session status is inspected
- **WHEN** a browser inspects an active session
- **THEN** the response describes its identity, grants, expiry and pending notifications without exposing the internal bearer or consuming notifications

### Scenario: Browser logout succeeds
- **WHEN** an authenticated browser submits a valid CSRF-protected logout
- **THEN** the session and linked account token are revoked before the response clears the cookie

## Requirement: Browser API forwarding

The browser-facing REST boundary SHALL forward management operations using the session's server-held account bearer and preserve provider authorisation and application responses. It SHALL preserve encoded path and query boundaries and translate provider-local redirects to browser-facing locations. Browser session and forwarded responses, including errors and issued independent account tokens, SHALL use no-store.

### Scenario: A browser creates an independent token
- **WHEN** the provider authorises a browser token-creation request
- **THEN** its normal one-time token issuance response reaches the browser with no-store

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

The browser-facing HTTPS API SHALL accept account email and password at `POST /rest/v1/session/login`, protected by pre-login CSRF state. It SHALL authenticate an active account and verify its current email before internally creating a session. Successful login sets the opaque HttpOnly session cookie and returns the advisory `must_change_password` Boolean without exposing the internal account token. Responses use no-store, and errors and logs do not expose passwords, verification codes or bearer credentials. Existing Guide authentication remains unchanged.

### Scenario: Password login succeeds
- **WHEN** an active account supplies valid credentials and its email is verified or a supplied account-bound verification code is valid
- **THEN** the browser receives the session cookie and password-change flag while the associated account token remains server-side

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

The provider SHALL publish `/api/openapi.json` for provider operations, including the fixed `POST /v1/authenticate` compatibility operation, and `/rest/openapi.json` for browser hand-offs, session operations and forwarded management operations. Each description SHALL reflect its domain's registered operations and security requirements. The browser session response description SHALL include both authenticated and unauthenticated shapes and all returned fields. Interactive documentation and the old `/openapi.json` endpoint remain unavailable. Routes, schema locations and path-sensitive handling SHALL be derived from supplied namespace prefixes and API version, except for the fixed compatibility operation.

### Scenario: An old operation is requested
- **WHEN** a caller requests a legacy `/v1/...` operation other than `POST /v1/authenticate`
- **THEN** no compatibility alias serves it

### Scenario: An API description is requested
- **WHEN** a caller requests either domain's OpenAPI document
- **THEN** its paths and security describe the operations available in that domain

## Requirement: Account and session application data

The provider SHALL expose account-data GET, PUT and PATCH at `/api/v1/accounts/me/data`, with no scope required for the account holder. It SHALL expose GET, PUT and PATCH at `/api/v1/accounts/{account_id}/data`; accessing another account requires the same `guide:admin` or `accounts:manage` grant on the caller account and token. The provider SHALL authorise before resolving another account and recheck authority atomically during writes. Session data SHALL be accessible only through the browser session boundary, not a provider `/api` session-data route. Authenticated session inspection SHALL include the current session data object.

### Scenario: Managed account data is accessed
- **WHEN** a caller with an authorised cross-account grant accesses another account's data
- **THEN** the provider applies the account-data operation; unauthorised callers receive 403 before target lookup

## Requirement: Request body limit

The provider SHALL limit HTTP request bodies to a configurable number of bytes, defaulting to 100,000, and return 413 for oversized requests without executing the operation. A valid Content-Length above the limit SHALL be rejected before reading the body; received bytes SHALL also be counted. An HTTP/1.1 connection SHALL be closed when rejected request data remains unread. The limit does not impose a stored-document size or patch-expansion limit.

### Scenario: A request exceeds the body limit
- **WHEN** a request exceeds the configured limit
- **THEN** the provider returns 413 without executing the operation
