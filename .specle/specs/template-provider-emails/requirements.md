# Requirements

1. Provider-owned emails are generated from reusable templates instead of embedding message bodies in business logic. Template rendering accepts the data needed for each message and handles untrusted values safely.
2. Rendered messages support MIME multipart alternatives containing a useful plain-text body and an HTML body. HTML uses email-compatible inline CSS; the plain-text alternative conveys the same essential information and links.
3. Rendered messages remain compatible with the existing asynchronous SMTP delivery interface and its TLS, configuration and failure semantics. Credentials, verification codes and recovery links are not exposed through logs or ordinary errors; links are included only in intended message content.
4. Behavioural tests cover rendering and escaping, MIME alternatives, inline styles, message meaning and links, and integration with the existing delivery interface. Tests do not assert literal contents of production templates.
5. Template location, rendering engine, scope of existing messages, customisation and localisation remain design decisions; this change has no dependency on unimplemented future work.
