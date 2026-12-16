# Requirements

1. Persist and expose whether the current account email is verified. New accounts default to unverified, except the bootstrap administrator and accounts created with `guide:admin`, which start verified.
2. Existing administrator accounts are migrated to verified; other existing accounts are migrated to unverified. The migration identifies existing administrators from supported evidence and must not silently assert verification for other accounts.
3. Changing an account's email clears verification for the new address. Adding `guide:admin` to an existing unverified account does not mark its address verified.
4. The account API exposes the verification state and documents email format, normalisation and validation errors consistently with provider behaviour. Syntax validation alone does not verify ownership.
5. Public-interface tests cover verified and unverified creation and migration, email changes, grant changes, and invalid or normalised addresses.
