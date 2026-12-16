# Requirements

1. A user-initiated password change requires the current password and a replacement satisfying the provider password policy. Invalid current credentials or replacement input leave the password unchanged.
2. A successful user-initiated change revokes all active sessions, refresh tokens and session-specific account access tokens for that account, without revoking independently user-generated account tokens. Administrator-managed reset remains a distinct operation.
3. After a successful change, the provider sends a notification via SMTP. The message and logs contain no password or bearer token.
4. If SMTP delivery fails after the password changes, the password change remains successful and the outcome reports the notification failure without claiming the message was sent.
5. Public-interface tests cover reauthentication failures, policy errors, successful change, session revocation and successful and failed notification.
