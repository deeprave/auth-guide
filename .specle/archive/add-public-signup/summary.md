# Summary: Public signup

## Summary

The provider supports configurable public account signup, disabled by default.

## Outcome

Valid signup creates an unverified account without grants or a session and hands verification email off asynchronously. Invalid input and duplicate addresses receive the same generic rejection.

## Key decisions and limits

Signup uses a bundled dictionary and signup-specific password complexity. Privileged administrator password operations retain their existing policy. UI components remain separate.
