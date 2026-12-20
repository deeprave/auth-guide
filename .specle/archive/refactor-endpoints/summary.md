# Summary: Separate provider and browser endpoint namespaces

## Summary

Auth-guide separates provider API operations and browser hand-offs into distinct URL namespaces, with an OpenAPI description for each.

## Outcome

Provider clients use `/api/v1/...`; verification and recovery links use `/rest/v1/...`. Guide can continue to authenticate at `POST /v1/authenticate`.

## What changed

Routes, CLI requests, public-link configuration and documentation use the new namespaces. The provider and browser descriptions expose their respective operations and security requirements.

## Key decisions and limits

The Guide authentication endpoint is the only retained legacy `/v1/...` operation. Browser session functionality remains separate work.
