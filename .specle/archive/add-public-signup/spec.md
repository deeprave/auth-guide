# Add public signup

## Problem and outcome

Provide public self-registration for the management UI through the provider. Signup is configurable and disabled by default. When enabled, a valid request creates an unverified account with no grants and initiates email verification without creating a session.

## Scope and boundaries

- Require a well-formed email address and a password. An optional full name may be empty; a non-empty name accepts alphabetic Unicode characters, spaces, apostrophes, hyphens and periods, and rejects numbers and other characters.
- Public signup passwords require at least 12 characters, at least one uppercase letter, one lowercase letter, one digit and one character from `!@#$%^&*()_-+=;:’"<>,.?/\`. Reject a whole dictionary word after case-insensitive comparison with surrounding spaces trimmed and digits and punctuation removed. Use a bundled word list for consistent behaviour. A word embedded within a longer password is not itself sufficient for rejection.
- Signup complexity rules apply only to public signup. Administrators can create accounts and reset passwords through existing privileged paths without those extra rules.
- Public signup cannot set grants or provider-managed account state. The account starts unverified with `must_change_password` false, and no session is issued. Only administrators assign grants.
- Validate the request before account creation or email hand-off. Duplicate email addresses and all input-validation failures return the same generic rejection, without disclosing which condition failed. Disabled signup returns 403 Forbidden.
- After successful account creation, initiate verification immediately and hand email delivery off asynchronously. Return only `verification_requested`, without account details or session credentials, and do not claim email delivery. If delivery fails, a later login attempt with valid credentials requests a replacement verification link.
- Protect passwords and verification secrets from logs and ordinary API responses. User interface components are outside this provider API change.

## Planning questions

Determine the bundled word-list source, licensing and packaging, exact configuration integration, and API route and response status within the established contract. Reuse existing account validation, verification and email-delivery boundaries where suitable.

## Verification direction

Exercise enabled and disabled signup, email, password and full-name validation, generic duplicate and invalid-input rejections, no-grant and unverified defaults, no session issuance, asynchronous verification hand-off, and recovery after email-delivery failure.
