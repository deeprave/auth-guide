# Summary: Account email verification state

## Summary

The provider records and exposes whether an account’s current email is verified.

## Outcome

Account clients can read verification state, and changing the stored email clears that state.

## What changed

Existing accounts with the administrator grant are migrated as verified. New administrator accounts start verified; other new accounts start unverified, and adding the administrator grant later does not verify an address.

## Key decisions and limits

Verification messages and confirmation are separate from this account-state change.
