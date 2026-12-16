# Requirements

1. The provider can send an application message using configurable SMTP server and sender settings and authentication where configured. TLS is required; delivery must not fall back to cleartext.
2. Delivery exposes a public asynchronous interface consistent with the project's async-first rules. No blocking operations are hidden in callers; an appropriate owned boundary is established if the chosen dependency lacks a suitable async API.
3. A reported success means the SMTP server accepted the message, not that the recipient received it. Failure is reported to the caller without claiming success.
4. SMTP credentials, verification secrets, passwords and bearer tokens are not exposed in logs or errors. Tests cover TLS enforcement and successful and unsuccessful outcomes.
