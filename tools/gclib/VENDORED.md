# Vendored dependency: gclib

Source: https://github.com/LagoLunatic/gclib
Pinned commit: dff7278b54d4b7c94ddb4dfbe3251203f098b3cb
Pulled: 2026-11-29
License: MIT (see LICENSE.txt in this directory)

## Why this is vendored instead of a pip dependency

`tools/rebuild-decomp-tp.py` imports `gclib.gcm`, `gclib.rarc`, and `gclib.yaz0_yay0`
but the dependency was never actually included in this repo (it's copy-paste
residue from zeldaret/tww tooling, which also doesn't vendor or declare it). This
copy makes that script actually runnable without a network fetch at build time
and without exposure to upstream changing underneath us.

## Local patches (divergence from upstream pin)

- `gclib/bunfoe.py`: `@dataclasses._recursive_repr` -> `@dataclasses.recursive_repr`
  on the `Field.__repr__` method. The private `_recursive_repr` helper was removed
  in Python 3.13 (replaced by the now-public `recursive_repr`); upstream still uses
  the private name as of the pinned commit (confirmed still present on upstream
  `master` as of 2026-11-29, no open issue tracking it). Without this, importing
  anything that touches the `@bunfoe` decorator (i.e. any J3D chunk class — ANK1,
  TTK1, MAT3, SHP1, etc.) fails immediately with
  `AttributeError: module 'dataclasses' has no attribute '_recursive_repr'`.
  Re-check whether this is still needed when re-vendoring from a newer commit.

- `gclib/bunfoe.py`: reordered the type-dispatch checks in `read_value`,
  `save_value`, and `get_byte_size` so the `isinstance(field_type, GenericAlias)`
  check (which handles `MagicStr[N]`/`FixedStr[N]` field types, e.g. every
  `JChunk.magic` field) runs BEFORE any `issubclass(field_type, ...)` check.
  `issubclass()` raises `TypeError: issubclass() arg 1 must be a class` when given
  a `GenericAlias` instead of a plain class, which `MagicStr[4]` is. Upstream has
  this ordering bug in all three functions as of the pinned commit (confirmed by
  reproducing on a bare, undecorated `JChunk` subclass with none of our own code
  involved) — it had just never been hit because nothing exercising this repo's
  usage (RARC/GCM/Yaz0, all non-`@bunfoe` classes) ever called `.save()`/`.read()`
  through the generic BUNFOE path on a class with a `MagicStr`/`FixedStr` field
  until we implemented `ANK1`. No open upstream issue found for this either.

## Known gclib usage gotcha (not a patch, just how the API works)

Constructing a `@bunfoe`-decorated `JChunk` subclass (e.g. `ANK1()`) from scratch
(not read from existing bytes) and calling `.save()` immediately will crash with
`struct.error: required argument is not an integer` for every header field you
haven't explicitly set first — `JChunk.save()` does a pre-pass over ALL declared
fields (including the subclass's own) before `save_chunk_specific_data()` gets a
chance to compute real values. Set placeholder values (0 for ints, a real 4-char
string for `magic`) on every declared field before calling `.save()` on a
from-scratch object. See the ANK1 round-trip test for an example.

## Updating

To pull a newer version, re-copy the `gclib/` package contents from a chosen
commit of the upstream repo and update the pinned commit hash above. Do this
deliberately, not automatically — check upstream's diff first, and re-apply (or
re-verify the need for) the local patch above.
