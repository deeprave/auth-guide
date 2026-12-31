# Implementation tasks

- [x] Prevent CSRF-rejected browser mutations from renewing the server-side session while preserving existing session and CSRF response semantics.

- [x] Return the appropriate identity, authorisation or missing-target error when a managed account-data write cannot complete.

- [x] Enforce a configurable API request-body size limit, defaulting to 100,000 bytes.

- [x] Classify malformed PATCH bodies as `invalid_patch` while retaining the PUT error classification.

- [x] Describe the complete authenticated and unauthenticated browser session responses in OpenAPI.

- [x] Reject declared oversized bodies before reading and close HTTP/1.1 connections with unread oversized request data.
