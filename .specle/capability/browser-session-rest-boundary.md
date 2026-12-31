# Capability: Browser session and REST boundary

## Purpose

Provide same-origin browser access to auth-guide without exposing the session's internal API bearer.

## Requirement: Browser session lifecycle

The provider SHALL issue an opaque session identifier in a Secure, HttpOnly, host-only cookie with SameSite=Lax. It SHALL retain the session-bound account API bearer in a separate protected server-side field and SHALL NOT return that bearer to the browser. Active requests SHALL atomically check and extend the session's inactivity expiry using database time; the configurable idle period defaults to 30 minutes. The browser has no refresh token. Logout or expiry SHALL invalidate the session and its linked account token. Independently issued account tokens retain their own lifecycle and may be returned to authorised users by token-management operations.

### Scenario: An active session is used
- **WHEN** an authenticated request arrives before the inactivity deadline
- **THEN** the server-side expiry and session cookie are renewed without rotating the internal account bearer

### Scenario: A session ends
- **WHEN** a session expires or is logged out
- **THEN** subsequent protected requests are denied and its account bearer no longer authorises requests

## Requirement: Browser session entry points

`GET /rest/v1/session` SHALL report whether the session is active. When active it returns account ID, current grants, pending notifications and access expiry without exposing the account bearer; inspection SHALL NOT consume notifications. `POST /rest/v1/session/login` SHALL authenticate a password and optional verification code, create a session after successful verification, and return the password-change flag. `POST /rest/v1/session/logout` SHALL revoke the session and its linked account token before returning 204. A CSRF-protected `POST /rest/v1/session/notifications/acknowledge` SHALL remove only the selected notification IDs belonging to that session.

### Scenario: Notifications are inspected
- **WHEN** a live session is inspected without acknowledgement
- **THEN** its pending notifications remain available and other sessions' notifications are unaffected

### Scenario: Revocation cannot be confirmed
- **WHEN** storage is unavailable during logout
- **THEN** the provider returns 503 without reporting success or clearing the session cookie

## Requirement: Browser CSRF protection

Immediately before login the UI SHALL obtain pre-login state using `GET /rest/v1/session`. For an unauthenticated caller the provider SHALL return no active session and set a Secure, HttpOnly binding cookie and a separate Secure, JavaScript-readable CSRF cookie, both host-only and SameSite=Lax. The CSRF value SHALL be signed, time-limited and bound to the binding cookie; login SHALL require a matching header and cookie before checking credentials. Successful login SHALL replace the pre-login state with the authenticated session and a session-bound readable CSRF cookie. Authenticated state-changing browser requests SHALL require its matching header. Invalid or missing CSRF headers on an otherwise valid session SHALL return 403 without renewing the session; invalid sessions SHALL return 401. Safe requests do not require the CSRF header.

### Scenario: Login is prepared
- **WHEN** an unauthenticated browser requests session status before submitting login
- **THEN** the response reports no active session and supplies the bound pre-login cookies without caching

### Scenario: CSRF validation fails
- **WHEN** an authenticated browser submits a mutation without a valid matching CSRF header
- **THEN** the provider rejects the request with 403 without renewing its idle expiry

## Requirement: Browser REST forwarding

The provider SHALL forward browser `/rest/v1/...` management requests to the corresponding `/api/v1/...` provider operations using the session's internal account bearer, replacing any caller-supplied authorisation. The provider SHALL retain its normal authentication, grants and operation-specific authorisation. Encoded path data and query bytes SHALL remain separate, including when the browser prefix is encoded. Provider-local redirects SHALL be translated to the public browser namespace; external destinations SHALL be preserved. Browser session and forwarded responses, including errors and token issuance, SHALL use `Cache-Control: no-store`. `/rest/openapi.json` SHALL describe the browser domain separately from the provider schema.

### Scenario: A browser request is forwarded
- **WHEN** a browser calls a management operation with a valid session
- **THEN** the provider applies its normal permissions and returns the operation's result with no-store caching semantics

### Scenario: Encoded delimiters occur in a path
- **WHEN** the browser path contains encoded URL delimiters and a separate query
- **THEN** the provider receives the path and query without their component boundaries changing

## Requirement: Browser application data

The browser boundary SHALL forward current and authorised managed account-data operations to the core API using the session's internal bearer. It SHALL serve `/rest/v1/session/data` directly for the current session and include its data in authenticated session inspection. A browser without a valid session-bound CSRF cookie SHALL be unauthenticated even if a session cookie remains; inspection starts the existing pre-login flow and protected requests are rejected without renewing the prior session. No authenticated CSRF recovery endpoint is provided.

### Scenario: The session-bound CSRF cookie is missing
- **WHEN** a browser presents a session cookie without a valid session-bound CSRF cookie
- **THEN** session inspection reports unauthenticated and protected requests are rejected without renewing the session
