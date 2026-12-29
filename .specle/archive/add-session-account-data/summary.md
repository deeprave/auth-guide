# Summary: Account and session application data

## Summary

Applications can store independent JSON objects with an account and with its browser sessions, protected by the provider's encrypted database.

## Outcome

Account data persists across sessions, while session data is limited to its own session and ends with it.

## What changed

Authenticated clients can read whole objects or selected fields, replace objects, and apply atomic JSON Patch updates. Authorised administrators can access another account's data. Browser session data remains bound to the current session.

## Key decisions and limits

A browser without a valid session-bound CSRF cookie must log in again. Application data is separate from provider credentials and settings.
