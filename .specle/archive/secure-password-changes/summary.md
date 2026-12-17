# Summary: Secure password changes and recovery

## Summary

The provider supports authenticated password changes, administrator resets and email-based recovery.

## Outcome

Password changes revoke affected sessions while preserving an identified current session where applicable. Recovery verifies the current email and revokes all sessions. Security emails are handed off asynchronously, and preserved sessions can receive a notification.

## Key decisions and limits

Verification and recovery share one purpose-bound code per account with a 60-minute lifetime. The provider exposes API support; user interface components are separate work.
