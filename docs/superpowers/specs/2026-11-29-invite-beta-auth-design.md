# Invite-Only Beta Auth Design

## Intent

Enable a controlled public beta without a working SMS or email delivery
provider. Invitation codes become the usable registration path while the
existing verification-code infrastructure remains in place for later use.

## Goals

- Generate exactly 10 one-time invitation codes for the first beta cohort.
- Let the operator list, add, replace, enable, and disable invitation codes
  without editing frontend code.
- Register with an invitation code, email address, display name, and password.
- Consume an invitation atomically so two concurrent requests cannot claim it.
- Keep email and phone verification backends and routes available for future
  provider integration.
- Keep Email/SMS verification unavailable unless explicitly configured.

## Non-Goals

- Password recovery before an email verification provider is configured.
- A public browser-based invitation administration screen.
- Connecting a real SMS vendor in this change.
- Publishing the application to Qoder Sites in this change.

## Security And Data Rules

- Invitation codes have the form `SF-XXXX-XXXX` and use unambiguous uppercase
  letters and digits.
- The database stores only a SHA-256 digest and a four-character hint, never the
  usable invitation code.
- Codes are single-use and can be disabled. Successful registration marks the
  code as claimed by the new user in the same SQLite transaction.
- Invitation failures use a generic public error and participate in IP-based
  rate limiting.
- The unconfigured SMS channel is disabled by default with
  `STUDYFORGE_CLOUD_AUTH_PHONE_VERIFICATION_ENABLED=false`.

## User Flow

1. The operator runs `python tools/manage_invite_codes.py issue --count 10`.
2. The command prints the 10 plaintext codes once and stores their hashes.
3. A beta user opens `/register`, enters a code, email, display name, and
   password.
4. The backend validates and claims the code, creates the account, starts a
   session, and marks the email identity as unverified.
5. The user can later log in normally with email or username plus password.

## Operator Flow

```text
python tools/manage_invite_codes.py list
python tools/manage_invite_codes.py issue --count 10 --prefix BETA
python tools/manage_invite_codes.py replace <invite_id>
python tools/manage_invite_codes.py disable <invite_id>
```

The script is an administrative CLI. It is not mounted as a public web route.

## Acceptance

- Registration works with a valid unused invitation when no delivery provider
  is configured.
- Reusing a claimed code fails.
- Disabled, unknown, and malformed codes fail without creating a user.
- Replacing an unclaimed code makes the old value invalid and the new value
  valid.
- Two concurrent registration attempts with the same code produce one account.
- Existing email verification tests remain green.
- Phone verification is absent from capabilities unless the setting is true
  and a sender supports it.
