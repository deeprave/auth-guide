# Track email verification

## Problem and outcome

Email syntax validation does not prove mailbox ownership. Persist and expose whether the account's current email address is verified, with explicit migration and administrator-creation behaviour.

## Scope and boundaries

Add the account state, migration, API exposure and reset on email change. Keep existing email validation and normalisation rules visible to clients. Verification messages and nonce redemption belong to `add-email-verification`.

Bootstrap administrators and accounts created with `guide:admin` start verified; the migration treats existing administrator accounts as verified and other accounts as unverified. Adding `guide:admin` to an already existing unverified account must not verify its address. The precise identification of legacy bootstrap administrators should be established from available persisted evidence during design rather than inferred.

## Verification direction

Exercise migration, account creation, profile changes, administrator grant changes, normalisation and API responses.
