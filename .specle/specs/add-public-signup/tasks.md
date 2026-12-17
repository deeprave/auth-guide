# Tasks

- [x] 1. Test disabled-by-default signup configuration and explicit enablement, including invalid configuration; implement configuration and runtime propagation in `src/auth_guide/cli/config.py` and `src/auth_guide/server/runtime.py`.
- [x] 2. Test signup password complexity and whole-word matching with injected dictionaries, including digit and punctuation removal; implement signup-only async validation in `src/auth_guide/accounts/`.
- [x] 3. Select and bundle a versioned, licence-compatible English word list with provenance; test packaged resource availability and asynchronous startup loading without relying on the host dictionary.
- [x] 4. Test name validation for empty, alphabetic Unicode, spaces, accepted punctuation, digits and rejected characters; implement the signup validator.
- [x] 5. Test account creation preserves no grants, unverified email and a false password-change flag while administrator creation remains unchanged; implement the atomic account-store path in `src/auth_guide/accounts/__init__.py`.
- [x] 6. Test signup request validation, well-formed email normalisation, unexpected fields, duplicate and concurrent duplicate cases, and identical generic rejections; implement the public endpoint and secret-safe validation handling in `src/auth_guide/management_api.py`.
- [x] 7. Test successful signup returns only the accepted status, creates no session and issues and hands off verification immediately; integrate existing verification and background-email services and enforce usable verification configuration.
- [x] 8. Test failed email delivery leaves an unverified account and that a subsequent valid login triggers a replacement link; implement any needed failure handling without reporting SMTP outcomes.
- [x] 9. Update configuration and API documentation in `README.md`, verify installed-package word-list availability, and run project quality gates.
