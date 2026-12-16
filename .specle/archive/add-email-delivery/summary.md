# Summary: SMTP email delivery

## Summary

The provider supports asynchronous SMTP delivery over required STARTTLS or implicit TLS, using system certificate trust and namespace-scoped configuration.

## Outcome

Applications can send provider-owned messages and distinguish rejection, partial acceptance and uncertain acceptance without exposing credentials.

## What changed

Operators configure SMTP settings through literals or keyring references and manage SMTP-prefixed keyring entries using local CLI commands. Passwords are stored in the platform keyring.

## Key decisions and limits

Delivery does not retry or deduplicate messages. SMTP work shares the provider-owned certificate worker; its serialisation trade-off is deferred for later review.
