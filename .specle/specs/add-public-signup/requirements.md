# Requirements

1. A public registration contract creates a new account using provider-owned email and password validation, with a defined response and safe handling of duplicate or invalid input.
2. A newly registered account has no grants, an unverified email address and `must_change_password` set to false. Public registration cannot grant management or administrator privileges; grants are assigned by an administrator.
3. Registration initiates the email verification flow and does not issue a session. The API truthfully reports delivery outcomes and supports recovery from mail failure without claiming success or creating uncontrolled duplicate accounts.
4. Passwords and verification secrets are not logged or returned except as necessary for the verification message. Tests cover successful registration, validation and duplicate errors, grants, missing session and delivery failure.
