# Requirements

1. A public HTTPS contract accepts an account identifier and password, verifies them through the provider and, for a valid active account with a verified email, issues the configured access and refresh session pair and mints an associated session-specific account access token. The response exposes the account token to the UI for auth-guide API calls; its scopes are limited by the account’s current grants.
2. Unknown, inactive, unverified or incorrectly authenticated accounts cannot receive a session. Authentication failures do not disclose whether an account exists or expose passwords or bearer credentials in logs or ordinary errors.
3. The contract documents identifier validation, token scope and lifetime, response and error behaviour, and treatment of accounts required to change their password. Existing `POST /v1/authenticate` behaviour remains compatible. User-generated account tokens are separate and retain their independent lifecycle.
4. Public-interface tests cover valid login, wrong password, absent or inactive account, unverified email, delivery of the associated account token and safe errors.
