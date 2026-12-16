# Summary: Account email verification

## Summary

The provider can issue account-bound verification links and hand their codes to the login page without changing account state on a GET request.

## Outcome

Verification codes expire after 24 hours, can be consumed once for the matching account and current address, and are replaced when a new link is issued.

## What changed

The provider sends verification emails through its configured SMTP service, transfers codes to the login page in a secure short-lived cookie, and cleans up expired records.

## Key decisions and limits

The provider serves no verification UI. Password login and the management UI will consume the code in separate work; both configured locations require HTTPS and the same hostname.
