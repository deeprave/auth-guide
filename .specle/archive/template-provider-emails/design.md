# Design

## Overview

Introduce a provider-owned email renderer for verification, password recovery and password-change notifications. It produces `EmailMessage` multipart alternatives for the existing asynchronous SMTP service. Preserve existing verification-code issuance, replacement, session revocation, background hand-off and SMTP outcomes. Complete code issuance before hand-off, then perform template rendering, CSS inlining and sending within the background delivery operation so request handling does not wait for them.

## Architecture and lifecycle

`provider startup/reload → invalidate asset cache; email hand-off → lazy async asset load → cached defaults plus per-file overrides → Chevron async render → owned CSS-inlining worker → EmailMessage → existing SMTP service`

Package the default HTML and plain-text Mustache templates, shared parent layout and stylesheet under the provider's `src/` package resources. Resolve an optional `email_template_dir` TOML setting relative to the selected configuration file, consistent with existing relative configuration paths. For each known asset, use the override file when present and the corresponding packaged default otherwise. Load each small local asset on first use with asynchronous file and path APIs and cache it until server startup or reload invalidates the cache. Missing override files fall back individually; unreadable or malformed selected assets fail the affected render safely rather than silently discarding an explicit override. Prevent concurrent first-use loads and reload invalidation from exposing stale or partial asset sets. Include defaults in built distributions.

Register the cached templates and shared layout as in-memory `partials_dict` entries and call `chevron.async_render` with filesystem partial lookup disabled and callable extensions disabled. Use Chevron's parent and named-block syntax for shared layouts. Pass only documented primitive values required for each message: recipient email, optional name, applicable configured provider values, and the action link where relevant. Do not pass account objects or secret-bearing configuration wholesale. Default HTML interpolation is escaped; use explicitly unescaped substitutions in plain-text templates to preserve literal URLs and text. Do not expose link or context values in errors or logs.

A renderer-owned worker with an async public interface owns the synchronous `css-inline` operation and has an explicit startup/shutdown lifecycle, following the existing owned-worker pattern. It receives only rendered HTML and the cached local stylesheet. Embed the stylesheet in the render input and disable remote stylesheet loading; do not resolve external assets. Retain supported at-rules for responsive and colour-scheme media queries. Keep this worker independent of certificate operations so email formatting cannot occupy the TLS worker. Use conservative markup and inline styles suitable for common clients, including explicit Outlook-friendly attributes where useful; do not guarantee identical visual results across clients. Use the UI's current light/dark palette and system font stack, fluid width with sensible narrow-screen behaviour, and light defaults for clients without dark-mode media support.

Build each message with subject, sender and recipient, a readable `text/plain` body, then `add_alternative` for HTML. Verification and recovery HTML provide an action button and their text alternatives include the same URL. Password-change notification includes no action link unless required by its existing contract.

## Errors and configuration

`email_template_dir` is optional; omission uses packaged defaults. Validate each selected asset when first loaded or rendered; do not include rendered content, action links or underlying template context in errors. If rendering or inlining fails during a delivery attempt, preserve existing fire-and-forget outcome and secret-safe logging behaviour. Existing SMTP TLS, sender, keyring and namespace settings remain unchanged.

## Capability impact

- **Updated: provider-email-delivery** — reusable editable templates, local CSS and multipart alternatives, preserving transport semantics.
- **Updated: provider-email-verification** — verification and recovery mail uses the renderer without changing code lifecycle.
- **Updated: account-credentials** — password-change security mail uses the renderer without changing password or session behaviour.
- **Updated: provider-administration-cli** — optional configuration-file-relative template override directory and reload semantics.

## Verification

Use injected temporary template assets to test per-file fallback, relative path resolution, lazy cache loading, concurrent access, reload invalidation and failure handling. Verify HTML escaping, plain-text URLs, Chevron inheritance, MIME alternatives, local CSS inlining with network access disabled, preserved responsive/dark media rules, and the worker lifecycle. Integration tests cover all existing message flows and demonstrate unchanged code/session and async email semantics. Validate built-package resources, Python 3.12–3.15, and project quality gates. Use behavioural assertions against test fixtures rather than literal production-template content.
