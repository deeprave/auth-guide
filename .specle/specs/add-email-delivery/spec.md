# Add email delivery

## Problem and outcome

Verification and security notifications require provider-owned mail delivery. Establish a reusable, configured SMTP delivery capability that reports outcomes truthfully and supports the project's async-first boundary.

## Scope and boundaries

Provide SMTP delivery with STARTTLS and implicit TLS, no cleartext fallback, system CA certificate verification, and configuration for server, sender and applicable authentication. SMTP transport choice is confirmed. Configuration can source settings from the existing namespace-scoped keyring, including the host, authentication email, port, TLS mode and timeout; passwords are keyring-only while other applicable settings may be literals or keyring references. When SMTP authentication is configured, its resolved username and password must be non-empty. Provide CLI management restricted to SMTP-prefixed keyring values using the existing namespace-scoped secret provider; SMTP entry names use an `smtp` prefix. Configuration syntax, the precise key naming and command interface, timeouts and operational details require design. Report uncertain acceptance distinctly from definite rejection and identify partial recipient acceptance. This spec does not add automatic retries, deduplication, verification or password-change policy.

## Verification direction

Exercise successful SMTP acceptance, rejected delivery, required TLS and secret-safe errors through the delivery interface with a controllable SMTP service.
