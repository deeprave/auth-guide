# Design

## Overview

Persist verification status for the account's current email. This change establishes account state and administrative defaults; it does not send verification messages or provide nonce redemption.

## Architecture and data

Add a non-null `email_verified` boolean to `AccountRecord`, defaulting to false, and a native account-store migration following `0002_sessions`. During the migration, explicitly set it true for existing accounts whose stored recognised grants include `guide:admin`, and leave all other accounts false. Use current persisted grants, including for inactive accounts; the store does not retain a distinct bootstrap identity. Apply the migration through the existing explicit migration lifecycle and preserve encrypted-store startup requirements.

On account creation, initialise the field true only when the initial grants include `guide:admin`; bootstrap uses that same rule. Subsequent grant additions must not change verification. Do not expose a general API operation that allows clients to set the flag directly.

When saving an existing account's email, compare its newly normalised stored email with the persisted stored email. If the stored email changes, clear verification in the same database operation; an identical normalised value leaves it unchanged. Preserve existing validation, uniqueness and error behaviour. Treat a changed local-part spelling as a changed stored address even if the comparison key is the same. Avoid relying on a caller's in-memory pre-update value as the original persisted address.

## API and errors

Expose `email_verified: boolean` on the existing account response model, consistently for create, self-service and administrative read/update responses. Keep it out of request models. Describe the email format, domain normalisation, comparison and validation errors in API documentation, matching existing provider behaviour. Invalid or duplicate email updates leave both the address and verification state unchanged.

## Capability impact

- **MODIFIED: Encrypted account store** — persist and migrate email verification state, preserve normalisation and explicit migrations.
- **MODIFIED: Management API** — expose verification state on account responses without permitting clients to set it directly.
- **MODIFIED: Provider authorisation / bootstrap** — initialise new administrators as verified; subsequent grant changes do not assert verification.

## Test strategy

Use observable account-store and HTTPS management interfaces. Cover migration of existing active and inactive administrators and non-administrators, default and administrator account creation including bootstrap, later grant additions, changed and unchanged normalised emails, failed updates, responses and restart queryability. Exercise the real encrypted migration and run the configured Python matrix and project quality gates.
