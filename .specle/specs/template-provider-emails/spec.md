# Template provider emails

## Problem and outcome

Provider-owned verification, password recovery and security emails are currently constructed as plain text in application code. Provide a reusable template-based email rendering approach that supports multipart messages with both plain-text and HTML alternatives and email-compatible inline CSS.

## Scope and boundaries

Render provider-owned message content from templates and supply the resulting MIME messages to the existing SMTP delivery boundary. Support HTML using inline CSS suitable for email clients and include a useful plain-text alternative. Keep secrets out of logs and diagnostics; security links are included only in the intended message. Preserve the existing SMTP transport, TLS, namespace and failure semantics. This is independent future work and does not block the currently active password-change work.

## Design decisions

Determine template storage and configuration, the rendering engine and escaping rules, which current provider messages to migrate, and how styles and reusable layouts are maintained. Define any customisation and localisation support only if explicitly agreed during design.

## Verification direction

Exercise rendering with representative message context, safe escaping, multipart MIME structure, plain-text and HTML content, inline styles and existing SMTP delivery behaviour. Avoid tests that assert literal contents of production templates.
