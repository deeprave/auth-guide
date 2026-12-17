# Capability: Provider email delivery

## Purpose

Provide asynchronous, encrypted SMTP delivery for provider-owned email.

## Requirement: Configurable encrypted SMTP delivery

The provider offers an asynchronous SMTP delivery interface with configurable sender and server settings. It supports required STARTTLS and implicit TLS with certificate and hostname validation against the operating system trust store rather than bundled certificates, without plaintext fallback. Environment CA overrides cannot replace system trust. SMTP authentication and message transmission occur only after TLS is established. Successful delivery means server acceptance for all intended recipients, not final recipient delivery. Definite rejection, partial acceptance and uncertain acceptance are distinguishable without exposing secrets; automatic retry and deduplication are not provided.

### Scenario: STARTTLS is unavailable

- **WHEN** the selected server does not offer or complete the required STARTTLS upgrade
- **THEN** delivery fails without transmitting authentication or message contents

### Scenario: A certificate is not trusted by the operating system

- **WHEN** the SMTP server presents a certificate outside the system trust store, including when an environment override or bundled CA would otherwise trust it
- **THEN** the service rejects the connection

### Scenario: An unsupported TLS mode is supplied

- **WHEN** any caller supplies an unsupported SMTP TLS mode
- **THEN** delivery fails before opening a connection

### Scenario: A recipient is refused

- **WHEN** an SMTP server refuses any intended recipient
- **THEN** the service reports failure rather than claiming complete acceptance

## Requirement: Namespace-scoped SMTP settings

SMTP passwords are keyring references only; other applicable settings, including host, authentication email, port, TLS mode and timeout, can be literals or keyring references. Typed values are validated after resolution, and the default port follows the resolved TLS mode. References resolve using the existing provider namespace; SMTP key names use an `smtp` prefix. Failures and diagnostics do not reveal secret values.

When authentication is configured, the resolved username and password must be non-empty; an empty value fails startup with a secret-safe error. Omitting both leaves authentication disabled.

### Scenario: Empty authentication value

- **WHEN** an SMTP authentication username or password resolves to an empty value
- **THEN** provider startup fails without disclosing the value

### Scenario: Shared configuration across namespaces

- **WHEN** two instances use the same SMTP references in a shared configuration with different namespaces
- **THEN** each instance resolves its own namespace's keyring entries

## Requirement: Provider email rendering

The provider SHALL render its email messages using editable Mustache templates with Chevron, including shared parent layouts, and produce multipart plain-text and HTML alternatives. Default templates and a local stylesheet SHALL be packaged with the provider. Assets SHALL be loaded asynchronously on first use, cached and invalidated on startup or reload. The provider SHALL inline local CSS without network access through an owned asynchronous boundary. SMTP transport, TLS, namespace and failure semantics remain unchanged.

### Scenario: An operator customises a layout
- **WHEN** an operator supplies only a shared-layout override and reloads the provider
- **THEN** generated email uses that layout and bundled defaults for remaining assets

### Scenario: A client cannot apply dark-mode styling
- **WHEN** an email client does not support the dark-mode media rules
- **THEN** the message remains readable using its default styling
