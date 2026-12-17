# Template provider emails

## Problem and outcome

Provider-owned verification, password recovery and security emails are currently constructed as plain text in application code. Provide reusable, editable email templates and attractive multipart messages with plain-text and HTML alternatives.

## Scope and boundaries

Use Chevron (`chevron-ng`) and Mustache for editable local template files, with shared layouts using its inheritance and block support where useful. Supply the small, explicit template context from provider configuration and message data, including recipient details and action links. Document the available context for template authors. Load local template content and shared partials asynchronously into memory and render using Chevron's async API; do not enable filesystem partial lookup during rendering. Escape HTML substitutions and preserve correct unescaped plain-text values.

Package default templates and a stylesheet as application resources. Allow a TOML-configured local override directory, resolving relative paths from the configuration file; resolve each file independently so an operator can override only the layout or stylesheet. Load each asset asynchronously on first use and cache it internally. Starting or reloading the server invalidates the cache; the next use loads the current file.

Use a local editable stylesheet and `css-inline` to produce email-compatible inline styles without network access. Provide a responsive layout that handles narrow screens, with light and dark presentation for clients that support it and a readable fallback for other clients. Follow the management UI's current palette and system font stack while accounting for email-client CSS limitations, especially Outlook. Verification and recovery messages include an action button and a usable plain-text link.

Deliver generated multipart messages through the existing asynchronous SMTP boundary. Preserve SMTP transport, TLS, namespace and failure semantics. Keep secrets out of logs and ordinary errors; security links belong only in the intended message content. Localisation is not established.

## Design decisions

Use the agreed renderer-owned asynchronous worker for synchronous CSS inlining and determine how to present the UI-derived design in email clients. Cover all existing provider-owned verification, recovery and password-change notification messages. Treat editable templates as trusted operator configuration and avoid exposing rich objects or secrets beyond necessary message data.

## Verification direction

Exercise template inheritance, context and HTML escaping, plain-text and HTML MIME alternatives, shared local CSS inlining without network access, narrow screens and light/dark styling behaviour, and integration with existing delivery. Avoid tests that assert literal contents of production templates.
