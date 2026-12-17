# Summary: Provider email templates

## Summary

Provider verification, recovery and security emails use editable Mustache templates with plain-text and HTML alternatives.

## Outcome

Packaged defaults and per-file local overrides load lazily and are cached until server restart or reload. Local CSS is inlined through an owned asynchronous boundary.

## Key decisions and limits

Templates share layouts and follow the management UI's colours and fonts. Email clients vary in their support for responsive and dark-mode styling. Existing SMTP and security-code lifecycles are retained.
