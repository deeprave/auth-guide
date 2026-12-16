# Secure password changes

## Problem and outcome

The existing authenticated self-service endpoint accepts a replacement password without requiring the current password and does not send a notification. Strengthen the UI journey while preserving the separate administrator reset operation.

## Scope and dependencies

Depends on `define-sessions` for session and refresh-token revocation and `add-email-delivery` for SMTP notifications. Current-password verification is required for user-initiated changes. A successful change is not rolled back solely because subsequent notification delivery fails.

## Verification direction

Exercise current-password validation, replacement policy, session revocation, administrator reset compatibility and both mail outcomes through public interfaces.
