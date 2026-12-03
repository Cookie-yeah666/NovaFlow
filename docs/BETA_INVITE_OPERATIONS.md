# Beta Invitation Operations

The initial batch contains ten one-time invitation codes. The distributable
plaintext list is stored outside Git at:

```text
studyforge_data/beta_invite_codes.txt
```

Do not paste the plaintext list into the public website, forum post, or source
repository. The Cloud Auth database stores only a SHA-256 digest and the last
four characters of each code.

## List Codes

```powershell
python tools/manage_invite_codes.py list
```

This output masks usable code values and shows the label, status, hint, claimed
user, and invitation ID.

## Add Codes

```powershell
python tools/manage_invite_codes.py issue --count 10 --prefix BETA
```

Plaintext values are printed once. Save them to the private operator list before
closing the terminal.

## Replace A Code

```powershell
python tools/manage_invite_codes.py replace <invite_id>
```

The old value becomes invalid immediately, and the new plaintext value is
printed once. Claimed codes cannot be replaced.

## Disable Or Restore

```powershell
python tools/manage_invite_codes.py disable <invite_id>
python tools/manage_invite_codes.py enable <invite_id>
```

Disabling prevents new registrations without deleting the invitation record.

## Verification Delivery

SMS verification is disabled by default:

```text
STUDYFORGE_CLOUD_AUTH_PHONE_VERIFICATION_ENABLED=false
```

To add SMS later, configure a real `VerificationSender` with the `phone` channel
and explicitly enable the setting. The intermediate verification-code tables,
rate limits, expiry, and confirmation routes are already retained.

Email remains a login identifier for invitation users during the beta. Real
email verification and password recovery still require a delivery provider.
