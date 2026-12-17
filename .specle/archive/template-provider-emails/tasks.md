# Tasks

- [x] 1. Test optional `email_template_dir` resolution against the selected TOML file and default behaviour; add configuration and runtime propagation in `src/auth_guide/cli/config.py` and `src/auth_guide/server/runtime.py`.
- [x] 2. Test asynchronous loading and per-file override fallback, missing/unreadable assets, package resource availability, and lazy first-use loading, concurrent access and startup/reload cache invalidation; implement the renderer asset lifecycle in `src/auth_guide/`.
- [x] 3. Test the owned CSS-inlining worker's async operation, no-network setting, lifecycle and safe failure; implement the dedicated email worker using `css-inline`.
- [x] 4. Test Chevron async rendering, inheritance and named blocks from in-memory partials, HTML escaping, plain-text values and secret-safe failures; implement the small documented message context and renderer.
- [x] 5. Add and test shared editable default HTML and plain-text templates and local stylesheet for verification, recovery and password-change notification, with UI-aligned light/dark styling, responsive narrow-screen behaviour and accessible links.
- [x] 6. Test multipart `text/plain` and `text/html` composition and equivalent action URLs, using injected assets; integrate with the existing `EmailMessage` and SMTP delivery interface.
- [x] 7. Test verification and recovery issuance, one-time-code lifecycle and background hand-off with templated messages; replace existing body construction in `src/auth_guide/accounts/verification.py`.
- [x] 8. Test successful and failed password-change notifications through existing paths, retaining password and session semantics; replace the embedded body in `src/auth_guide/management_api.py` and wire the renderer lifecycle into provider runtime.
- [x] 9. Document configuration, overridable asset names, lifecycle, context fields, default styling and email-client limits; verify built-package assets and run the project's quality gates.
