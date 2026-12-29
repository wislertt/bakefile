# A `CallableFetchFn` switches off the type check of stored values

Label: Navigation
Seen: 2026-12-23

`src/bakelib/refreshable_cache/cache.py` takes the stored type from `inspect.signature(fetch_fn).return_annotation`. For a `CallableFetchFn` that is the bare type variable `T_co`, also when it is written `CallableFetchFn[str]`, so `CacheEntry` checks nothing unless `cached_type` is passed. No doc says so.

Fix: raise a `TypeError` that asks for `cached_type` when the annotation is a type variable, with a test.
