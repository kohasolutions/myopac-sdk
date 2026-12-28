# Security

Found a weakness? Please do not open a public issue. Use **Report a vulnerability** on this repository's Security
tab, and give the version, the steps and what an attacker could reach.

## Keeping a key safe

- Keep the secret on your server, in an environment variable or a secret store. Never put it in a web page, a
  mobile app or a repository.
- Give each program its own key with only the permissions it needs, so that one can be revoked alone.
- If a secret leaks, revoke the key in the staff interface at once and make a new one.

## What the SDKs do

- Refuse an address that is not `https`, except on your own computer.
- Do not follow redirects, so a token is never carried to another address.
- Keep the secret out of errors, printed objects and the request callback.
- Send a password check once. A repeat by itself could lock the patron out.
- Compare webhook signatures in constant time and refuse old ones.
