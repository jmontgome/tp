# Adding new content to this fork (GZ2E01 DLC project)

This file is for **adding genuinely new content** (new actors, new models,
new dialogue, new rooms) to this personal fork -- not for normal decomp
matching work. It exists so this process is reproducible without needing
an AI assistant to re-derive it from scratch. Keep it up to date whenever
the process changes.

Division of labor on this project: binary-format/file-system/build-config
tooling (this document's territory) vs. actor C++ implementation and 3D
asset authoring (done by hand, as a learning exercise -- see `model_pipeline.py`'s
own docstring for the Blender/SuperBMD side of things).

## Adding a brand-new actor (no retail counterpart)

Based on the Dark Knight (`d_a_e_darkknight`) pilot. Mirror an existing
similar actor (we used `d_a_e_oc`, the Bokoblin) rather than writing from
scratch -- copy its `.h`/`.cpp`, then rename consistently.

### 1. Register the actor in the engine's name/profile system

All of these must be renamed consistently to the SAME new actor name:

- `include/f_pc/f_pc_name.h` -- add `fpcNm_<NAME>_e,` immediately before
  `fpcNm_MAX_NUM`. The hex comments are documentation only; the enum
  auto-increments.
- `src/d/d_stage.cpp` -- add `OBJNAME("<ACTR name, max 8 chars>", fpcNm_<NAME>_e, -1)`.
  The `-1` sub-argument is a *fixed* per-name-row disambiguator (only
  relevant if multiple ACTR names map to the same actor), **not** the
  per-instance `parameters`/`mType` field set from room DZS data.
- `include/f_pc/f_pc_profile_lst.h` -- add
  `extern process_profile_definition g_profile_<NAME>;`
- `src/f_pc/f_pc_profile_lst.cpp` -- add `&g_profile_<NAME>,` to
  `g_fpcPfLst_ProfileList[]`.
  **CRITICAL**: this array is indexed by raw enum value with **zero**
  bounds-checking or name-matching (`fpcPf_Get` is a bare array index).
  The entry's position must exactly match where the enum value landed in
  step 1 (i.e. immediately before the trailing `NULL,` sentinel, since the
  new enum value was added right before `fpcNm_MAX_NUM`). Inserting it
  anywhere else silently corrupts every actor whose enum value comes after
  the insertion point.
- `include/f_pc/f_pc_draw_priority.h` -- add `fpcDwPi_<Name>_e,` anywhere
  reasonable; this one is NOT used as a positional array index anywhere,
  just a sort-order value, so position doesn't matter.
- **`src/c/c_dylink.cpp` -- add `{fpcNm_<NAME>_e, "d_a_e_<name>"},` to the
  `DynamicNameTable[]` array. DO NOT SKIP THIS -- see the callout below.**

#### Do not skip `DynamicNameTable[]` -- this is the step that actually makes the REL load

This one cost an entire multi-session debugging saga, because every other
part of registration (enum, `OBJNAME`, profile-list entry, the REL itself
linking and passing `dtk rel info` checks) looks completely fine without
it, and the failure is **silent** -- no crash, no error message, the actor
simply never spawns.

Here's why: `g_fpcPfLst_ProfileList[]` holds a pointer into the actor's
*own* REL memory (e.g. `g_profile_E_OC` lives inside `d_a_e_oc.rel`, not in
`f_pc_profile_lst.rel`). That pointer is only valid once the target REL is
actually loaded into RAM -- and nothing in the generic actor-creation path
(`dStage_actorCreate` -> `fopAcM_Create` -> `fpcM_Create` ->
`fpcSCtRq_Request`) ever loads a REL. The *only* place in the entire
codebase that maps an `fpcNm_*_e` enum to an actual REL filename to
dynamically load is this one hand-written table in `c_dylink.cpp`. Every
existing retail actor already has an entry (`{fpcNm_E_OC_e, "d_a_e_oc"}`,
etc.) -- a new actor's enum/profile registration is otherwise complete,
but with no entry here, its REL is simply never requested, its profile
slot never gets populated, and `fpcBs_Create` reads garbage out of
`g_fpcPfLst_ProfileList[your_enum]` every time the engine tries to spawn
it.

**How to diagnose this class of bug if you hit it again**: look for a
Dolphin log warning like `Warning: Invalid read from 0x00000010, PC =
0x80020848` (reading `process_profile_definition::process_size` off a
NULL profile pointer, inside `fpcBs_Create` in `f_pc_base.cpp`) that
recurs periodically with no accompanying crash -- the game tolerates it
and keeps running, it just silently drops that one creation attempt every
time it's retried. Confirm by placing a known-working **retail** actor
(e.g. `E_oc`) at the exact same position/layer as your new one: if the
retail actor spawns fine and yours doesn't, with this exact warning
showing up, you're almost certainly missing this table entry. The table
itself is searched linearly by enum value (`for i in
range(ARRAY_SIZEU(DynamicNameTable))`), so position within it doesn't
matter -- append anywhere.

**Good news / bad news about this fix**: `DynamicNameTable[]` lives in
`src/c/c_dylink.cpp`, which compiles into `framework.dol`, not a REL. So
fixing this means recompiling the DOL -- and recompiling the DOL can shift
addresses elsewhere in it, which means **every REL must be resynced
again**, exactly as described in "A built ISO must resync EVERY REL, not
just the DOL + your new one" below. Rebuilding just `framework.dol` after
this kind of fix and re-injecting only that file (skipping the REL
resync) reproduces the *other* documented boot-freeze bug. Always run a
full `ninja` (or at least force the `makerel` step to rerun) and redo the
full `RELS.arc` resync after any change to `c_dylink.cpp` or any other
framework-only file.

### 2. Write the actor header/source

Mirror a similar existing actor's `.h`/`.cpp`. Watch for:
- A `#define` (not `static const char*`) for any resource-name string
  that gets passed to a macro relying on adjacent string-literal
  concatenation (e.g. `fopAcM_RegisterDeleteID`) -- that mechanism only
  works on literal string tokens, not runtime pointers, even const ones.
- Keep the model-archive resource name and the animation-archive resource
  name as two separate strings if the actor will eventually have its own
  animation archive (retail convention: `E_<Name>` for the model `.arc`,
  `E_<name>b` for the animation `.arc`).

### 3. Add the Python-side build declaration

In `configure.py`, add:
```python
ActorRel(Equivalent, "d_a_e_<name>"),  # new DLC actor, no retail counterpart
```
`Equivalent` (`config.non_matching`) is the status for "builds, intentionally
not byte-matching retail" -- correct for all genuinely new content.

This alone is **not sufficient** to get a linked `.rel` -- see step 4.

### 4. Why a brand-new actor won't link by default, and the fix

`dtk.exe dol split` (the step that produces `build/GZ2E01/config.json`,
which `tools/project.py` actually reads to decide what REL link steps to
emit) only knows how to discover modules that exist on a retail disc --
by content hash, or by literal path. A wholly new actor has neither. So
declaring it in `configure.py` alone gets you a compiled `.o`, but no link
step, no `.plf`, no `.rel`.

**The fix, already applied in `tools/project.py`:** a small
`EXTRA_REL_MODULES` list + `inject_extra_rel_modules()` function, called
right after `load_build_config()` in `generate_build()`. It injects a
synthetic module entry (constructed by hand) into the in-memory
`config.json` data before `generate_build_ninja()` reads it, which makes
`project.py`'s existing, unmodified link-step logic treat the new actor
exactly like a real one.

**To add another brand-new actor**, add a new entry to
`EXTRA_REL_MODULES` in `tools/project.py`:

```python
{
    "name": "d_a_e_<newactor>",
    "module_id": <next free id>,       # see below -- MUST be max+1
    "ldscript": "build/GZ2E01/d_a_e_<newactor>/ldscript.lcf",  # see step 5
    "entry": "_prolog",
    "units": [
        {"object": None, "name": "REL/executor.c", "autogenerated": False},
        {"object": None, "name": "REL/global_destructor_chain.c", "autogenerated": False},
        {
            # IMPORTANT: point this at the real compiled .o, not None.
            # add_unit() only uses the freshly-built object when
            # obj.completed is True (i.e. status == Matching). Our
            # Equivalent/new-content objects have completed == False, so
            # add_unit() falls back to this "object" path instead -- and
            # there's no retail .o to fall back to for new content. If
            # this is left as None, the unit silently links in NOTHING
            # and the REL comes out nearly empty (this bit us once).
            "object": "build/GZ2E01/src/d/actor/d_a_e_<newactor>.o",
            "name": "d/actor/d_a_e_<newactor>.cpp",
            "autogenerated": False,
        },
    ],
},
```

**Module ID**: must be exactly one past the current highest module_id, so
it sorts last in the single combined `rel make` invocation and gets a
brand-new REL id instead of colliding with (and shifting) every existing
module's id. Check the current max with:
```sh
python -c "import json; print(max(m['module_id'] for m in json.load(open('build/GZ2E01/config.json'))['modules']))"
```
Do **not** pick an arbitrary id, and do not insert the new actor in the
"natural" alphabetical spot in `configure.py`'s `config.libs` list expecting
it to get a matching module id automatically -- the id comes entirely from
this `EXTRA_REL_MODULES` entry, independent of where the `ActorRel(...)`
line physically sits in `configure.py`.

### 5. Hand-write `ldscript.lcf`

Normally `dtk dol split` generates this file per-module as a side effect of
analyzing retail disc content -- there's no ninja rule that produces it,
so for a module with no retail counterpart it must be hand-written once
and checked in at `build/GZ2E01/d_a_e_<name>/ldscript.lcf`.

The `SECTIONS` block is pure boilerplate, identical across every module --
just copy it from any existing module's `ldscript.lcf`.

The `FORCEACTIVE` block lists symbols the linker would otherwise garbage-
collect (vtables, destructors, anything reached only through a function
pointer table like the actor's method struct, not a direct call). Get the
real mangled names from your own compiled object -- don't guess:
```sh
build\tools\dtk.exe elf info build\GZ2E01\src\d\actor\d_a_e_<name>.o
```
Then mirror the `FORCEACTIVE` list of the actor you copied from, swapping
in your own mangled names for the class-specific ones (destructors,
vtables, the profile struct, the method-pointer table, the group-AI search
callbacks). Generic engine symbols (`_prolog`, `_epilog`, `cNullVec__6Z2Calc`,
etc.) stay as-is.

Expect (and ignore) linker warnings like `FORCEACTIVE symbol 'X' is either
not a global symbol or doesn't exist` for file-static functions -- those
are already kept alive because something in the same file takes their
address (e.g. the method-pointer table), so `FORCEACTIVE` is a no-op for
them, not an error.

### 6. Build and verify

```sh
python configure.py
ninja build\GZ2E01\d_a_e_<name>\d_a_e_<name>.rel
```
Sanity-check the result:
```sh
build\tools\dtk.exe rel info build\GZ2E01\d_a_e_<name>\d_a_e_<name>.rel
```
Confirm the module id matches what you expect, and (if debugging a link
issue) compare `dtk.exe elf info` symbol counts between your `.plf` and a
real actor's `.plf` -- a module that's missing its own source's symbols
entirely is the "object: None" bug from step 4.

## Modifying an EXISTING retail actor's content (not just reorganizing code)

This is a different situation from adding a brand-new actor: the module
already has a retail `hash:` in `config/GZ2E01/config.yml`, and
`dtk rel make -c config.yml` hash-verifies every module's *compiled
output* against that value as part of a normal build. The project's
pre-existing non-matching entries (`Equivalent` status, e.g. `d_a_mg_rod`)
still pass this check because "non-matching" there means differently-
organized source producing byte-identical output -- not changed content.

**If you intentionally change an existing actor's actual behavior/content**
(e.g. the Zelda dialogue pilot, `d_a_npc_zelda`), the compiled bytes can
never match retail again, and a normal `ninja` build will fail with
`Hash mismatch` on that module -- even though your own actor links fine.

**The fix**: remove that module's `hash:` line in `config/GZ2E01/config.yml`
(leave a comment explaining why). This tells `dtk rel make -c` to skip
verification for that module only -- every other module is still checked
normally, and `dtk dol split` still finds the module fine via its literal
path on the disc image for initial analysis. See `d_a_npc_zelda`'s entry
in `config.yml` for the exact pattern.

Do **not** remove the `-c $config` flag from the `makerel` rule in
`tools/project.py` to "fix" this -- that would disable hash verification
for every module in the game, defeating the actual purpose of a decomp
project for anyone else working in this codebase.

## Placing an actor in a room and building a test disc

Based on placing the Dark Knight in Ordon Spring (`F_SP104`). This is
read-only against the retail disc until the final export step -- nothing
here touches `orig/GZ2E01/game.iso` itself, only produces a new output ISO.

### 1. Find the stage's internal codename and room archive path

`tools/stage_names.py` has a human-name -> codename lookup
(`STAGE_NAMES`), confirmed against real `strcmp()` comments in the source
-- e.g. Ordon Spring = `F_SP104`. The room archive path on disc isn't
always `R00_00.arc`; confirm the real room number by listing disc paths:
```python
sys.path.insert(0, 'tools/gclib'); from gclib.gcm import GCM
gcm = GCM('orig/GZ2E01/game.iso'); gcm.read_entire_disc()
[p for p in gcm.files_by_path if 'SP104' in p.upper()]
# -> files/res/Stage/F_SP104/R01_00.arc  (room 1, not 0, for this stage)
```

### 2. Edit `room.dzr` with `tools/dzs.py`

Open the room archive with `gclib.rarc.RARC`, get the `room.dzr` file
entry, parse it with `DzsFile`, and use `add_actor()`:
```python
rarc = RARC(gcm.read_file_data(room_path)); rarc.read()
entry = rarc.get_file_entry('room.dzr')
dzr = DzsFile(entry.data.read())
dzr.add_actor(name="DKnight", params=..., pos=(x, y, z), angle=(ax, ay, az),
              set_id=0xFFFF, tag=b'ACT0')
entry.data = BytesIO(dzr.save())
rarc.save_changes()
```
**Important**: `d_stage.cpp`'s room loader does NOT read the plain `ACTR`
tag from `room.dzr` at all -- that tag is only read from the stage-wide
`stage.dzs`. Per-room actors live in the day/story "layer" chunks
(`ACT0`-`ACT9`, `ACTa`-`ACTe`), selected at runtime by
`dComIfG_play_c::getLayerNo(0)`. Use `tag=b'ACT0'` for a plain always-on
placement. A room archive's `room.dzr` must be **Yaz0-recompressed**
before writing it back into `gcm.changed_files` -- it's stored compressed
on disc, same as actor model `.arc`s.

### 3. Pick a sane `params` value -- don't guess, read `create()`

The `params` field is a raw `u32` that the actor's own `create()` method
parses byte-by-byte (mirrors however the original actor it was copied
from parses it, since the code was mirrored 1:1). Read `create()` and
decode each byte's meaning before placing the actor, don't just borrow a
real retail placement's value wholesale -- a real placement's byte
meanings are often room/context-specific. Case that bit us: borrowing a
Bokoblin's `params` from a Snowpeak dungeon placement carried over a
"defeated switch" byte (`0xFF0000` bits) referencing *that dungeon's*
specific save-flag index; if that switch happened to coincidentally
already be set, `create()` would've silently self-deleted the actor
(`return cPhs_ERROR_e`) instead of spawning it. Fix: decode the borrowed
value's bytes in Python first, and force any byte whose meaning doesn't
apply to the new placement to its actor's own "disabled" sentinel (often
`0xFF` for a single byte) rather than leaving in a stale, contextual value.

### 4. Inject into the ISO -- adding a brand-new file is different from replacing one

`gcm.changed_files[path] = data` only works for a path that **already
exists** in the disc's file table (it replaces content in place). A REL
that's never shipped on any disc has no existing entry, so use
`gcm.add_new_file(path, data)` instead -- it creates the FST entry and the
parent directory automatically, then populates `changed_files` itself.
Don't use the project's existing `tools/rebuild-decomp-tp.py` as-is for a
brand-new REL that also needs a new room placement -- it's a generic
"resync every REL from the build output" tool with its own CLI/map-file
requirements; write a small one-off script instead (see the Dark Knight /
Ordon Spring session for a full worked example) that does just: patch
`sys/main.dol` from `framework.dol`, `add_new_file()` the new `.rel`, patch
the target room's `room.dzr`, export.

### 5. Exporting the final ISO is slow

`gcm.export_disc_to_iso_with_changed_files()` rewrites the entire ~1 GB
disc image and reliably takes several minutes in pure Python -- always
run it as a background/non-blocking command, don't wait on it
synchronously.

## Adding new dialogue for an actor

Based on the Zelda dialogue pilot (`d_a_npc_zelda`). The byte-level format
of each file involved is already fully documented in the docstring at the
top of its own tool module -- `tools/dzs.py`, `tools/event_list.py`,
`tools/stb.py`, `tools/bmg.py` -- confirmed against real game files, not
guessed from source alone. This section is the *workflow*, not a repeat
of those format docs; read the relevant module's docstring for exact byte
layouts when actually writing the code.

### The full chain, in order

```
DZR ACTR entry (actor's name)
  -> event_list.dat: a "PACKAGE" staff -> "PLAY" cut -> a Data entry
     named "FileName" pointing at a .stb file
       (plain NPC talk with no scripted event, e.g. "DEFAULT_TALK",
        skips the .stb entirely -- only scripted/staged dialogue needs one)
  -> .stb: a JMSG object's paragraph content is a raw BMG message INDEX
     (not a string, not a message id -- see tools/stb.py's TObject_message
     notes)
  -> zel_00.bmg (always-resident, id-packed 1-5000, ZERO free slots) at
     that index -- its `message_id` field is what `getMessageIDAlways()`
     actually returns
  -> if message_id > 5000, the engine routes to the CURRENT STAGE's own
     BMG group instead (e.g. zel_01.bmg for Ordon, named by the DZS
     STAG chunk's `mMsgGroup` field) and looks up that id there.
```

### Why you can't just add a message to `zel_00.bmg` directly

`zel_00.bmg` is full -- every id slot 1-5000 is already used by retail
text, so there's no room to append a new entry there with a free id.
**The trick**: add a small "forwarding" entry to `zel_00.bmg` at a *new
index* (appending a new INF1 entry is fine, indices aren't the same thing
as ids) whose `message_id` field is something > 5000 (e.g. 5001+), then
put the actual new text as a normal entry in the CURRENT STAGE's own BMG
file (`zel_01.bmg` for Ordon, etc.) at that same id. The `.stb` continues
to just reference the zel_00.bmg INDEX as before -- the id-based redirect
to the per-stage file happens inside the engine's `getMessageIDAlways()`,
nothing on the authoring side needs to know about it except picking an id
above 5000 that isn't already used in the target stage's BMG.

### Practical steps

1. Decide: does this need a scripted/staged `.stb` event, or just plain
   talk? Plain talk (no camera work, no sequencing) can often reuse
   `"DEFAULT_TALK"` and skip `event_list.dat`/`.stb` entirely -- only
   build a new `.stb` if the actor needs an actual scripted event.
2. If a new `.stb` is needed: build one with `tools/stb.py` (it already
   supports exactly the "wait -> show one message -> wait -> end" shape
   real simple NPC dialogue events use) and add an `event_list.dat` entry
   pointing at it with `tools/event_list.py` (same "insert and shift
   everything after" pattern as `dzs.py`).
3. Add the forwarding entry to `zel_00.bmg` and the real text entry to the
   target stage's own BMG with `tools/bmg.py`. Don't reuse gclib's own
   `bmg.py` for TP files -- it assumes Wind Waker's 24-byte entry stride,
   TP's is 20 bytes, and it will misalign or crash.
4. Inject all modified archives into `gcm.changed_files` the same way as
   a room's `room.dzr` (see above) -- Yaz0-recompress whichever RARC each
   file lives in.
5. Expect to need the `config.yml` `hash:` removal fix (see above) for
   `d_a_npc_zelda` (or whichever existing retail actor's `.cpp` you
   changed) before a full `ninja` build succeeds again -- this is the
   generic case that fix exists for, not a one-off.

### Sharp edges in `gclib` worth knowing before using it for any of this

- `Yaz0.compress()` returns a stream NOT seeked to 0 -- call `.seek(0)`
  before `.read()` or you'll get an empty/wrong result.
- `RARC.save_changes()` likewise does NOT leave `rarc.data` seeked to 0 --
  it leaves the stream position wherever its last internal write left it.
  Reading `rarc.data.read()` right after `save_changes()` without a
  `.seek(0)` first silently returns a truncated/empty result -- this
  produced a genuinely broken (0-byte) room archive once, caught only by
  round-tripping the result (decompress -> re-parse -> verify the actor
  count) before trusting a multi-minute ISO export.
- `GCM.export_disc_to_iso_with_changed_files()` is a **generator** -- it
  silently no-ops unless you actually iterate it (`for _ in gen: pass`).
- File access is `gcm.read_file_data(path)` / `gcm.changed_files[path] =
  BytesIO(...)`, not a `.data` attribute -- but RARC file entries DO use
  `.data` directly. Easy to mix these up.

### A built ISO must resync EVERY REL, not just the DOL + your new one

This one cost a full boot-freeze debugging cycle: a freshly built,
non-matching `framework.dol` is not guaranteed to be address-compatible
with the *original retail* `RELS.arc`. Non-matching compilation can shift
internal addresses just enough that cross-module relocations (computed
at link time against one specific compile's addresses) break -- and this
can manifest almost anywhere, including boot-time code with nothing to do
with whatever you actually changed (hit as a heap-size-estimate failure
loading the opening logo, long before any actor or room data is touched).

**Fix**: any test ISO must patch *every* REL in `RELS.arc` with a freshly
built one from the same `ninja` run as the DOL, not just add your one new
actor's REL as a loose file. `tools/rebuild-decomp-tp.py` exists
specifically to do this (resync `RELS.arc` + `main.dol` as a matched set).
Prefer it, or replicate its full approach, over a partial patch -- even
when testing content that has nothing to do with existing retail actors.
See `TECHNOLOGY.md` section 8 for why this happens at the REL/relocation
level.

## Save data capacity and cutscene authoring capability

See `TECHNOLOGY.md` sections 9b and 9c for the full detail. Short version:

- **Save flags**: `dSv_event_c::mEvent` has 1,080 bits (135 of its 256
  bytes) that retail never touches at all -- use those for new storyline
  flags with zero collision risk. `dSv_reserve_c` (80 bytes) is
  completely dead/unused space for anything that doesn't fit a bit flag.
- **Cutscenes**: the engine's demo/camera/actor system already fully
  supports rich, multi-actor, camera-driven cutscenes -- that's not a
  limitation. `tools/stb.py` is the actual limitation: it only knows how
  to build the single simplest case (one scripted text message). Adding
  actor-animation or camera-movement cutscenes requires extending it to
  emit `JACT`/`JCMR` JStudio object blocks, which means reverse-engineering
  their real byte layout against actual retail `.stb` files first (same
  approach already used for the `JMSG` support that exists today).

## Dark Knight pilot: resource-loading and heap debugging saga (resolved chain)

A long debugging chain this fork hit getting a brand-new, Blender-authored
actor to actually spawn. Each bug below was real, confirmed via direct
log/binary evidence (not guessed), and each one *masked* the next --
fixing one just exposed the next failure further down the call chain.
Recorded in order encountered so a future actor doesn't have to
re-discover all of this.

### 1. `DynamicNameTable[]` (see above) -- REL never dynamically loads
Fixed by adding the actor's entry to `src/c/c_dylink.cpp`. See the
callout above. This is a `framework.dol`-only file, so fixing it requires
a full REL resync too (every REL's relocations against the DOL shift).

### 2. Resource/archive name longer than 9 characters silently corrupts
`dRes_info_c::mArchiveName` is `char[11]` (`include/d/d_resorce.h`), and
`NAME_MAX = 9` is the real limit -- not 10, not 11. Registration
(`dRes_info_c::set()`) does `strncpy(mArchiveName, i_arcName, sizeof(mArchiveName) - 1)`
(copies 10 bytes). **`strncpy` only null-terminates the destination if the
source is *strictly shorter* than the copy length.** At exactly 10
characters, all 10 bytes get overwritten and no terminator is written --
the 11th byte is leftover garbage. A resource name of 10+ characters
(e.g. our original `"E_darkknight"`, 12 chars, or even `"E_dknightb"`,
exactly 10) gets silently truncated/corrupted on registration. The
*registration* call (`dComIfG_setObjectRes`) reports success with no
error logged (it only checks `resInfo->set()`'s return value, not the
string's integrity) -- but the *later* lookup (`dComIfG_syncObjectRes` ->
`dRes_control_c::getResInfo`, a case-insensitive exact-string `stricmp`)
can never match the corrupted stored name against the real one, and
fails with a generic, un-diagnostic `"<name>.arc Sync Read Error !!"`.
**Fix: keep every custom resource/archive name to 9 characters or fewer.**
Also watch for *collisions* with existing retail archive names when
picking a short name -- `files/res/Object/<name>.arc` already exists on
the retail disc for plenty of short names (we hit this with `E_dk`,
which collides with the retail `d_a_e_dk` actor's archive).

### 3. `OS_REPORT(...)` and `OSReport(...)` are NOT reliable debug output here
Two separate, independent gotchas, easy to conflate:
- **`OS_REPORT(...)` (the macro)** expands to nothing outside `#if DEBUG`
  (`libs/dolphin/include/dolphin/os.h`), and this fork has no working
  DEBUG config for GCN/Wii (see the gotcha below). Any `OS_REPORT(...)`
  call anywhere in the existing codebase is a complete no-op here --
  its absence from a log proves nothing.
- **`OSReport(...)` (the raw SDK function, not a macro)** *does* compile
  and link, but every actor method call (`create`/`execute`/`draw`, etc.)
  is wrapped by `print_error_check_c` (`src/f_op/f_op_actor.cpp`), whose
  constructor calls `OSReportDisable()` for the call's entire duration
  (when `mPrintDisable` is set). This silences plain `OSReport` output
  specifically -- it does NOT touch `OSReport_Error`'s own, separate
  disable flag.
- **For temporary debug prints inside actor code, use `OSReport_Error(...)`
  directly** -- it is the one output path confirmed to actually reach the
  Dolphin log from inside an actor's method call.

### 4. Hardcoded animation-archive indices assume the retail template's archive size
This actor's `create()`/behavior-state-machine code was mirrored from an
existing retail enemy, including ~87 `setBck(<index>, ...)`/`checkBck(<index>)`
calls referencing animation-archive slot *positions* (e.g. `0x1b` = 27) that
only exist because the retail template's own `_b` animation archive has
that many entries. **There is no declared "animation count" anywhere for
an actor -- the valid index range is purely `archive->countFile()` on
your own `<name>b.arc`.** With only one real/placeholder animation (index
`0`), every other index is out of range, and `dRes_control_c::getRes`
returns `NULL` for them (logged as `<name>b.arc getRes: res index over`;
not immediately fatal, since `NULL` just means "no animation" to most
callers, but still wrong). Fixed for now by zeroing every `setBck`/
`checkBck` index to `0` (all calls now point at the single idle anim,
each with a `// TODO(anim): was 0x1b ...` comment marking the original
value) -- restore these once a real, fully-populated animation set exists.

### 5. `fopAcM_entrySolidHeap` heap-size failure -- NOT caused by model complexity
The actor's per-instance heap, sized via `fopAcM_entrySolidHeap(this, useHeapInit, <size>)`,
kept failing to fit the model (`CreateHeap()` -> `mDoExt_J3DModel__create`
returning `NULL`), logged as `見積もりヒープサイズ(...)で登録失敗しました` followed
by a `最大空きヒープサイズで登録失敗` fallback failure. **The tempting
assumption -- "the model is too big, shrink it" -- was tested directly
and disproven**: cutting the model's triangle count by ~40% (decimating
`chest` 3004->1213 tris, `cape` 1151->239 tris) and capping bone
influences at 4/vertex changed the `.bmd`'s on-disk size by a real,
measured 28% (455,744 -> 323,936 bytes) but produced the **exact same**
heap-failure numbers, byte for byte, both times. That is the tell that
the failing allocation isn't proportional to geometry at all.

The actual culprit: `mDoExt_J3DModel__create`/`mDoExt_McaMorfSO` were
being called with the `J3DMdlFlag_DifferedDLBuffer` flag (`0x80000`,
`libs/JSystem/include/JSystem/J3DGraphAnimator/J3DModel.h`) -- again,
copied unchanged from the retail template. This flag makes
`J3DModel::newDifferedDisplayList()` reserve a scratch display-list
buffer sized by **material TEV-stage count × shape-packet (mesh-part)
count** (`J3DShapePacket::calcDifferedBufferSize`,
`libs/JSystem/src/J3DGraphBase/J3DPacket.cpp`) -- not by vertex or
triangle count at all. Since decimation never touched material count,
TEV stages, or the number of separate mesh parts (still 8), this
specific allocation request was always going to be identical regardless
of how much geometry got cut. This flag exists for models that change
material/TEV state *mid-frame* (e.g. dynamic texture swaps); nothing
about this actor needs that. **Fix: use `J3DMdlFlag_None` instead of
`J3DMdlFlag_DifferedDLBuffer` in both model-creation calls inside
`CreateHeap()`.** (As of this writing: fix applied, a rebuild to confirm
is in flight -- update this note once confirmed.)

**Lesson for future actors mirrored from a retail template:** almost
every "magic number" copied verbatim from the template -- resource
names, animation indices, model-creation flags, heap-size estimates --
encodes an assumption specific to *that* template's own resource
archives. Don't assume any of them transfer correctly to a new archive
with different contents; verify each one against your own archive's
actual structure.

### 6. The actual root cause: `.arc` directory type tags, and raw file index != file count
Two compounding bugs in how we built our *own* model/animation archives,
neither related to the model's content, heap sizing, or anything in #1-5
above (those were all real, worth-fixing issues, but none of them were
*the* reason the model silently failed to load every single time).

**6a. RARC directory "type" tags are a separate field from the folder
name string.** `tools/model_pipeline.py`'s `package_actor_model_arc`
called `rarc.add_new_directory(folder_name, "", root_node)` -- an empty
string for the type tag. The engine's `dRes_info_c::loadResource()`
dispatches on this exact 4-byte tag (confirmed against the real
`files/res/Object/Zelda.arc`: `bmde`->`'BMDE'`, `bck`->`'BCK '`,
`btk`->`'BTK '`, `btp`->`'BTP '`) to decide how to parse each file.
Fixed in `model_pipeline.py` to pass the correct tag per folder name.

**6b. The resource index passed to `dComIfG_getObjectRes(name, i_index)`
is the file's *raw position in the archive's flat file-entry list*,
NOT a zero-based "which file is this among real files only" count.**
A RARC's file-entry list is flat and includes directory markers
(including the self-referencing `.`/`..` entries every directory gets),
e.g. for a single-file `bmde`-only archive: `[0]=bmde(dir) [1]=.(dir)
[2]=..(dir) [3]=<your file> [4]=.(dir) [5]=..(dir)` -- **the one real
file sits at index 3, not 0.** `dRes_info_c::getRes(s32 i_index)` does a
raw `*(mRes + i_index)` with no remapping, and `mRes` is populated using
exactly this raw position during `loadResource()`. Passing index 0 reads
whatever is at raw position 0 (the directory entry itself, which never
gets populated, since only genuine files get processed) -- permanently
`NULL`, with **zero error messages anywhere**, since every other check
along the way (`getResInfoLoaded`, archive mount, `countFile()` bounds
check) genuinely succeeds. This is what made it so hard to pin down: the
failure signature (silent `NULL`, valid archive, valid mount) looks
identical to several completely different real bugs along the way (the
`DynamicNameTable` issue, the `OS_REPORT` suppression, the
`fopAcM_entrySolidHeap` flag red herring), none of which were it.

**Takeaway for any single-file-per-folder archive** (the common case for
a new actor's own model/animation, as opposed to a retail archive that
bundles many files under one folder): use index `3` for `bmde`/`bck`/etc
lookups, not `0`. If an archive folder ever holds N real files, they
occupy raw indices `3` through `3+N-1` (still after the folder's own
`.`/`..` pair), in whatever order they were added.

### 7. Unit scale: Blender's meters vs. the engine's centimeters
Once the model actually loads, a second, unrelated surprise: it renders
at roughly 1/100th the expected size. Confirmed by comparing bounding
sphere radii against a retail actor's `.bmd` (`E_oc`/Bokoblin): the
retail model's root joint has `bounding_sphere_radius ≈ 171.6` game
units (and is ~170 units tall) for a roughly human-sized creature --
meaning **the engine's unit convention is ~1 unit = 1 centimeter**.
Blender's default scene unit is meters, so a character modeled at a
natural ~1.4m real-world height exports at `bounding_sphere_radius ≈
0.88` -- a clean ~100x undersized result that has nothing to do with
the model/animation pipeline itself, just the authoring unit.

**Fix, and the way that's actually safe to do it**: don't just set the
object's `scale` property to 100 and leave it -- that's a transient
transform that various export/animation steps may or may not respect
consistently. Select every affected object (the armature *and* every
mesh part parented/deformed by it) together, set scale to 100 on all of
them, then **apply** the transform (`Object > Apply > Scale`, or
`bpy.ops.object.transform_apply(scale=True)` with all of them selected
and the armature active) so the 100x is baked directly into the mesh
vertex positions and the armature's edit-bone rest data, not left as a
live multiplier. Confirmed correct by checking a bone's rest-pose head
position before/after: it should come out at exactly 100x the original
value. **Do this before re-exporting the DAE** -- any animation data
extracted/baked afterward (ours is sampled per-frame from Blender's pose
bones, not taken from the `.dae` export directly) will then naturally
come out already in the correct scale too, with no separate conversion
step needed.

**For a future model authored from scratch**, the cleaner alternative is
setting Blender's Scene Properties -> Units -> Unit Scale to `0.01`
*before* modeling, so Blender's own displayed units already read as
centimeters matching the engine -- avoiding the need for this kind of
after-the-fact corrective scale entirely.

### Model/texture memory hygiene (good practice, independent of the above)
Separately from the heap-flag bug, the Dark Knight's source Blender file
was carrying genuinely oversized assets that are still worth trimming,
especially for headroom if multiple instances are ever on screen at
once (the *static* resource data loads once and is shared/refcounted
across instances, but each instance's *own* `J3DModel` runtime object
and solid heap is a separate, per-instance cost):
- **No PBR on GX.** TP's GX pipeline is fixed-function with no normal-map
  or roughness/metalness support. Drop those texture maps entirely before
  export -- they're pure dead weight if they make it into the model data.
- **Texture resolution.** GC/Wii-era enemy textures commonly run
  64x64-256x256, rarely above 512x512. 2048x2048 (a modern PBR default)
  is wildly oversized; at the engine's CMPR format (0.5 bytes/pixel),
  texture memory scales with the *square* of linear size, so 2048x2048
  costs 16x what 512x512 does.
- **Polygon count / bone influences.** Capping per-vertex bone influences
  (Blender: Weight Paint -> Limit Total) had a surprisingly small effect
  on file size here (~1%) -- the format seems to dedupe vertices sharing
  identical weight sets rather than storing per-influence data linearly.
  Polygon count is the real lever for `SHP1`/`VTX1` chunk size.
- **Measuring real impact**: parse the `.bmd`'s own chunk headers directly
  (`INF1`/`VTX1`/`EVP1`/`DRW1`/`JNT1`/`SHP1`/`MAT3`/`TEX1`, each a 4-byte
  tag + big-endian `u32` size, starting at file offset `0x20`) rather than
  guessing from the whole-file size -- this is how the numbers above were
  confirmed, and it's a fast, reusable way to see exactly which chunk a
  change actually affects.

## General build-system gotchas

- **Bare `ninja` builds and hash-verifies the WHOLE game.** For DLC work,
  always build an explicit target, e.g.
  `ninja build/GZ2E01/d_a_e_<name>/d_a_e_<name>.rel`. Use
  `ninja -t targets all | grep <name>` to find exact target names.
- **No DEBUG build exists for GCN/Wii.** `-DDEBUG=1` only exists for the
  `ShieldD` (Nvidia Shield) config, a different platform that can't run in
  Dolphin. Every `#if DEBUG` block is dead code for GZ2E01 regardless of
  `--debug`.
- **Actor `.rel` loading is a flat global pool, not stage-scoped**
  (`src/DynamicLink.cpp`: `DynamicModuleControl::do_load()` loads
  `<ActorName>.rel` from `RELS.arc` by name on demand). There's no
  per-stage REL allowlist to worry about.
- **Disc injection** (for testing in an actual ISO, via gclib):
  ```python
  gcm.changed_files["sys/main.dol"] = BytesIO(<framework.dol bytes>)
  gcm.changed_files["files/rel/Final/Release/<Name>.rel"] = BytesIO(<.rel bytes>)
  ```
  Same `changed_files` mechanism used for RARC/BMG asset patches.
- **Model/texture pipeline** (DAE -> BMD -> packaged `.arc`): see the
  docstring at the top of `tools/model_pipeline.py` for the full recipe
  (`skeleton_root` empty object requirement, CMPR/power-of-two texture
  constraints, the real on-disc RARC folder layout: `bmde`/`bck`/`btk`/`btp`).
