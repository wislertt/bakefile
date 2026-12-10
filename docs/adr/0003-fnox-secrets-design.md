# fnox secrets: a remote vault is the source, a disposable local age cache sits in front

Secrets resolve from a remote vault (1Password, AWS Secrets Manager, Bitwarden and others) through `fnox get`, with `fnox.toml` committed holding references only. Under `FnoxSpace`, the refreshable cache is a local age-encrypted file, `fnox.local.toml` (gitignored) at the project root. Storage strategy stays the user's choice in `fnox.toml`, so one fetch function covers every mode.

## Considered Options

- **Age-encrypted secrets committed to git as the recommended default.** Rejected: multi-recipient age needs teammate public keys collected upfront and re-encryption on every join, and a departure forces rotating every real secret, because git history keeps the old ciphertext. A remote vault gives team sharing, MFA and instant revocation without that ceremony. Committed-encrypted storage stays supported as a `fnox.toml` read through the fetch function.
- **The refreshable cache writing into a committed file.** Rejected: a cache churns git on every refresh, and a shared committed cache lets stale values mask newer source values.
- **One central cache file under `~/.cache`.** Rejected: the first repo's age `key_file` won and later repos' were silently ignored.
- **Naming the cache's provider `age`.** Rejected: fnox replaces a same-named provider as a whole, so it would clobber a project's committed `age` provider. It is `bake-cache-age`.
- **Bootstrap secrets in a separate store.** Rejected: `secret get/set/del/refresh/list` behaved differently for two kinds of secret. A bootstrap secret is a tracked secret like any other.
