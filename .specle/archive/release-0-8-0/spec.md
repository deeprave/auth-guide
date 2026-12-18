# Release 0.8.0

## Problem and outcome

Prepare auth-guide 0.8.0 for release. The current package version and previous release tag are 0.7.1; changes since `v0.7.1` add management UI support and change password-related API behaviour. Give operators and API consumers a concise, accurate account of those changes.

## Scope and boundaries

- Set the package version to `0.8.0` in `pyproject.toml` and update the corresponding project entry in `uv.lock` using the supported tooling.
- Add a brief `v0.8.0` entry to `CHANGELOG.md`, retaining earlier entries. Review the committed changes from `v0.7.1` through the release candidate and describe material features, added endpoints, fixes and changes accurately; omit internal process history.
- Cover account-bound sessions and password login, email verification and SMTP delivery, public signup, password recovery and security changes, and editable multipart email templates. Name the new session, signup, verification and recovery endpoints as appropriate.
- Review `README.md` against the current implementation and distinguish public endpoints from bearer-protected operations and session credential types. The changelog describes security email as an asynchronous hand-off without a delivery guarantee. Describe API changes accurately; no upgrade procedure is required for this reference implementation.
- Deliver the version and changelog changes through the configured branch and PR workflow. The existing Publish workflow builds and publishes from a verified `main` commit and creates the matching GitHub tag and release; do not publish from an unmerged branch or bypass its checks. Actual publication follows the applicable workflow and authorisation.

## Verification direction

Check that the package metadata, lockfile and changelog agree on `0.8.0`; compare the release summary and endpoint list against `v0.7.1..HEAD`; check the README against current code; run the project quality gates and package build, then ensure release publication uses the exact verified merged commit.
