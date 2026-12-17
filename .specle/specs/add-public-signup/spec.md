# Add public signup

## Problem and outcome

The current account-creation endpoint requires management authority. Provide public self-registration for the management UI with provider-owned account validation and verification.

## Scope and dependencies

Depends on `add-email-verification` for the email-confirmation flow. Public signup creates an account without grants, starts it unverified with `must_change_password` false, initiates verification and does not create a session. Grant assignment belongs to administrators. Login is a separate operation, not a prerequisite for implementing registration.

Required fields, response wording, duplicate handling and SMTP failure recovery need an explicit public contract. Avoid disclosing credentials or account existence inappropriately.

## Verification direction

Exercise successful and invalid signup, duplicate addresses, no-grant defaults, no session issuance and verification-delivery failure through the public API.
