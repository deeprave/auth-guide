# Estimate

## T-shirt size: M

Approximately 7–12 new files (renderer, editable templates, stylesheet and tests), 5–9 modified files and 7–10 tasks. Existing verification, recovery and security notification paths already use the same SMTP boundary.

## Risks

Preserve one-time verification and recovery behaviour, asynchronous delivery and secret-safe errors; ensure generated plain-text and HTML alternatives carry correct links and escape untrusted HTML. Editable template loading and CSS inlining must respect async boundaries and avoid network access. Email client support for responsive and dark-mode CSS varies. Template location, reload and CSS inliner execution boundaries require design decisions.

## Confidence

Medium: Chevron supplies async Mustache rendering and inheritance, and the SMTP boundary accepts multipart messages, but editable asset lifecycle and integration need design.

## Recommendation

Design the shared renderer, asset ownership and failure behaviour before planning test-first implementation. Keep this as one change.

## Similar past work

See archived `add-email-delivery`, `add-email-verification` and `secure-password-changes` for current delivery and verification behaviour.
