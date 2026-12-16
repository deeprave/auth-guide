# Tasks

Each slice starts with behavioural tests; run pytest in the foreground.

- [x] 1. Add verification persistence and migration (`accounts/models.py`, `accounts/migrations/`, account-store tests).
  - [x] 1.1 Test migration of existing active and inactive accounts with and without `guide:admin`, and restart queryability.
  - [x] 1.2 Add the field and migrate existing accounts using their persisted grants.
- [x] 2. Initialise new accounts (`accounts/`, bootstrap and management API tests).
  - [x] 2.1 Test unverified defaults, bootstrap and administrator-at-creation behaviour, including public management API creation of both account types and later grant additions, with response and persisted state.
  - [x] 2.2 Initialise verification at creation without allowing later grant changes to verify an address.
- [x] 3. Reset verification on email changes (`accounts/models.py`, account and API tests).
  - [x] 3.1 Test changed and unchanged normalised emails, changed local-part spelling, and invalid or conflicting updates.
  - [x] 3.2 Atomically clear verification when the persisted normalised email changes.
- [x] 4. Expose and document account verification state (`management_api.py`, API tests, documentation).
  - [x] 4.1 Test account responses and rejection of attempts to set verification through request models.
  - [x] 4.2 Expose the field and document existing email validation and normalisation.
- [x] 5. Verify the complete change.
  - [x] 5.1 Run the configured Python test matrix and quality gates; confirm all acceptance criteria.
