# Security

Credentials, bearer tokens and other secrets must not appear in logs or ordinary output. Display raw credentials only during explicitly authorised one-time issuance. Keep provider secrets in the platform secret store. Run Betterleaks as a pre-commit gate. Never bypass commit checks or signing except as expressly permitted by root `AGENTS.md`.
