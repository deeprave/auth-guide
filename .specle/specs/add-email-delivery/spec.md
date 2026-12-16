# Add email delivery

## Problem and outcome

Verification and security notifications require provider-owned mail delivery. Establish a reusable, configured SMTP delivery capability that reports outcomes truthfully and supports the project's async-first boundary.

## Scope and boundaries

Provide SMTP delivery with TLS required and configuration for server, sender and applicable authentication. SMTP transport choice is confirmed; TLS mode, configuration shape, credential handling, timeouts and operational details require design. This spec does not add verification or password-change policy.

## Verification direction

Exercise successful SMTP acceptance, rejected delivery, required TLS and secret-safe errors through the delivery interface with a controllable SMTP service.
