# Proposed capability changes

These are proposed changes, not current behaviour. Sources: requirements and design for `add-email-delivery`.

## Added: Provider email delivery

### Requirement: Configurable encrypted SMTP delivery

The provider offers an asynchronous SMTP delivery interface with configurable sender and server settings. It supports required STARTTLS and implicit TLS with certificate and hostname validation against the operating system trust store rather than bundled certificates, without plaintext fallback. Environment CA overrides cannot replace system trust. SMTP authentication and message transmission occur only after TLS is established. Successful delivery means server acceptance for all intended recipients, not final recipient delivery. Definite rejection, partial acceptance and uncertain acceptance are distinguishable without exposing secrets; automatic retry and deduplication are not provided.

#### Scenario: STARTTLS is unavailable

- **WHEN** the selected server does not offer or complete the required STARTTLS upgrade
- **THEN** delivery fails without transmitting authentication or message contents

#### Scenario: A certificate is not trusted by the operating system

- **WHEN** the SMTP server presents a certificate outside the system trust store, including when an environment override or bundled CA would otherwise trust it
- **THEN** the service rejects the connection

#### Scenario: An unsupported TLS mode is supplied

- **WHEN** any caller supplies an unsupported SMTP TLS mode
- **THEN** delivery fails before opening a connection

#### Scenario: A recipient is refused

- **WHEN** an SMTP server refuses any intended recipient
- **THEN** the service reports failure rather than claiming complete acceptance

### Requirement: Namespace-scoped SMTP settings

SMTP passwords are keyring references only; other applicable settings, including host, authentication email, port, TLS mode and timeout, can be literals or keyring references. Typed values are validated after resolution, and the default port follows the resolved TLS mode. References resolve using the existing provider namespace; SMTP key names use an `smtp` prefix. Failures and diagnostics do not reveal secret values.

When authentication is configured, the resolved username and password must be non-empty; an empty value fails startup with a secret-safe error. Omitting both leaves authentication disabled.

#### Scenario: Empty authentication value

- **WHEN** an SMTP authentication username or password resolves to an empty value
- **THEN** provider startup fails without disclosing the value

#### Scenario: Shared configuration across namespaces

- **WHEN** two instances use the same SMTP references in a shared configuration with different namespaces
- **THEN** each instance resolves its own namespace's keyring entries

## Updated: Provider administration cli

Extend local operations to include `smtp-`-prefixed keyring entry creation, replacement and removal without an API connection, alongside existing first-administrator initialisation and local service preparation. Preserve existing API-only account, password and grant management, local help and secret-safe interaction requirements. Values enter through a hidden prompt or controlled channel and are not included in ordinary output or logs.

#### Scenario: An operator stores an SMTP keyring entry

- **WHEN** an operator supplies a value for an `smtp`-prefixed reference
- **THEN** the CLI stores it under the selected provider namespace without printing the value
