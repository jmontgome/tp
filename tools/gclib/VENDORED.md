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

## Updating

To pull a newer version, re-copy the `gclib/` package contents from a chosen
commit of the upstream repo and update the pinned commit hash above. Do this
deliberately, not automatically — check upstream's diff first.
