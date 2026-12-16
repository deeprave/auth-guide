# Summary: Account-bound sessions

## Summary

The provider supports revocable account-bound sessions for management clients, with rotating access and refresh credentials and session-specific account tokens.

## Outcome

A verified login can create an internal session; management clients can inspect, refresh and log out of it. Session-issued account tokens follow the session lifecycle and the account’s current grants.

## What changed

The provider stores credential verifiers in its encrypted account database, revokes a session on refresh reuse and cleans up expired sessions. Access and refresh lifetimes are configurable. Existing user-generated account tokens remain independent.

## Key decisions and limits

Session creation is an internal operation for credential-verified login; it has no standalone public endpoint.
