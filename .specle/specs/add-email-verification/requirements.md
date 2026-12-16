# Requirements

1. The provider creates a verification nonce record for the account's current email address, with an expiry 24 hours after creation, and sends an email containing a URL from which the nonce can be recovered.
2. A valid, unexpired nonce can be used once to mark the associated current address verified. On successful use the nonce record is deleted; expired records are deleted automatically. Expired, invalid and replayed nonces cannot verify an address.
3. Resending invalidates the previous outstanding nonce for that verification and issues a fresh one. A nonce issued for an earlier address cannot verify a changed address.
4. Expose an outcome the UI can use, including failed or expired confirmation. Do not claim a message was sent unless SMTP acceptance was confirmed; do not expose or log verification secrets.
5. Tests cover accepted and failed SMTP delivery, resend, use, expiry, replay, address change and cleanup.
