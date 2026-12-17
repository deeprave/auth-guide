# Proposed capability changes

## Updated: provider-email-delivery

Add a provider-owned email renderer using editable Mustache templates, Chevron's asynchronous rendering and shared parent layouts. Package default templates and local stylesheet; allow per-file overrides via a configuration directory. Load assets asynchronously on first use, cache them and invalidate the cache on startup/reload, inline local CSS without network access through an owned asynchronous boundary, and generate multipart plain-text and HTML alternatives. Preserve existing SMTP settings, TLS, namespace, failure and delivery semantics.

### Scenario: An operator customises a layout
- **WHEN** the operator supplies only a shared-layout override and reloads the provider
- **THEN** generated email uses that layout and bundled defaults for remaining assets

### Scenario: A client cannot apply dark-mode styling
- **WHEN** an email client does not support the dark-mode media rules
- **THEN** the message remains readable using its default styling

## Updated: provider-email-verification

Render verification and recovery messages from the shared email templates, providing action links in both alternatives. Preserve nonce issuance, replacement, expiration and asynchronous hand-off.

### Scenario: A verification message is rendered
- **WHEN** the provider prepares verification email
- **THEN** its HTML and plain-text alternatives carry the same verification link

## Updated: account-credentials

Render password-change security emails through the shared renderer without altering the password, session or asynchronous notification lifecycle.

### Scenario: A password changes
- **WHEN** a password-change security notification is prepared
- **THEN** the notification is rendered as a multipart email and handed off using the existing lifecycle

## Updated: provider-administration-cli

Add an optional TOML `email_template_dir`, resolved relative to the selected configuration file. Provider startup and reload invalidate the asset cache; missing individual override files use packaged defaults.

### Scenario: An override is changed
- **WHEN** an operator edits an override and reloads the provider
- **THEN** the next message loads and uses the refreshed asset

Sources: `requirements.md`, `design.md`, `tasks.md`.
