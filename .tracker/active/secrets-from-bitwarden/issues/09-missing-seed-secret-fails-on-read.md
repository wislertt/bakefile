# 09: A missing seed secret fails only on read, with a fix-it message

Status: ready-for-agent

**What to build:** When a secret read (`bake secret get`, `publish`) fails because no seed secret is available, the error names the missing seed secret and `bake setup-fnox`, not only fnox's auth failure. An env value still wins over the cache.

**Blocked by:** 06

- [ ] A read with no seed secret raises an error naming the seed secret and `bake setup-fnox`
- [ ] An env value wins over the cached one
- [ ] Covered through the fnox vault and fetch function tests
