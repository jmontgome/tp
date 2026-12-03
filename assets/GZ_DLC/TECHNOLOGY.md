# How this repo (and the game it decompiles) actually works

A conceptual reference for the binary formats and build pipeline behind
this fork's DLC work. Where `CONTRIBUTING.md` is task-oriented ("how to
add a new actor"), this file is concept-oriented ("why that recipe works
the way it does"). Read this first if a term in `CONTRIBUTING.md` is
unfamiliar.

## 1. Why the game is split into pieces at all

The GameCube has 24MB of RAM. Twilight Princess has far more compiled
code than that -- every enemy, every NPC, every scene-specific object --
so it can't all be resident in memory at once. Nintendo's solution: split
the game into a small always-loaded core plus many swappable pieces that
get loaded from disc and unloaded on demand as the player moves between
areas.

## 2. DOL -- the always-loaded core

**DOL** (Dolphin executable format -- a GameCube binary format, unrelated
to the Dolphin *emulator*) is the main executable, `sys/main.dol` on disc.
It boots first and stays resident for the whole play session. It contains
the engine core: rendering, physics, menus, the actor-management/profile
system (`f_pc_*`), memory allocators -- anything every scene needs
regardless of what's in it. In this repo's build output, this is
`build/GZ2E01/framework.dol` (and `framework.elf` before the final
ELF->DOL conversion step).

## 3. REL -- the swappable pieces

**REL** (relocatable module) is a separate, smaller compiled binary --
conceptually "a DOL for one specific thing." Most enemies, many NPCs, and
many scene-specific objects are each their own `.rel` file. When the game
needs one, it loads the file into whatever RAM happens to be free at that
moment and **relocates** it -- patches up all its internal pointers and
cross-references to work at that specific address, since (unlike the DOL)
a REL isn't compiled for one fixed, known-in-advance address.

Two things that matter a lot for this fork's work:

- **Module ID**: every loaded REL gets a numeric id, used so that if REL
  A's code needs to call into REL B's code, the relocation process knows
  which loaded module to point at. Retail module ids go `0` (the DOL
  itself) through `757` (the last real REL), contiguous, no gaps -- this
  is why a brand-new REL with no retail counterpart (see
  `CONTRIBUTING.md`) must get id `758`: one past the existing max, so it
  never collides with (or shifts) anything retail code already expects.
- **Cross-module relocations must be resolved against a *matched* set**.
  A REL's relocations are computed at link time against the actual
  addresses everything in the build ended up at. If you pair a freshly
  rebuilt DOL with the *original retail* RELs (or vice versa), their
  relocations were computed against two different compiles -- a mismatch
  that can break things anywhere, including very early, unrelated-looking
  code paths. (This bit us directly: see section 8.)

## 4. RARC -- a folder, zipped into one file

**RARC** is this game's (and several other GameCube-era Nintendo titles')
archive/container format -- conceptually like a `.zip`, but simpler. It
packs a whole directory tree (subfolders + filenames) into one file.
Examples on this disc:

- `RELS.arc` -- a RARC containing `rels/mmem/*.rel`, essentially all the
  enemy/NPC/object RELs bundled together.
- `files/res/Stage/<stage>/R01_00.arc` -- a room archive: that room's 3D
  model, textures, collision data, and `room.dzr` (actor placement data).
- An actor's model archive (e.g. `E_darkknight.arc`, see
  `model_pipeline.py`) -- a RARC with a `bmde/` folder holding the `.bmd`
  3D model, optionally `bck`/`btk`/`btp` folders for animations.

So the real hierarchy is: **disc -> RARC archives -> individual files
inside them** (which can themselves be DZR actor-placement data, 3D
models, textures, or even further nested archives).

## 5. Yaz0 -- the compression

**Yaz0** is a simple LZ-style compression format used throughout
GameCube/Wii titles to shrink files before writing them to disc (disc
read speed was a real bottleneck). Most RARC archives on this disc are
Yaz0-compressed; the game decompresses them into RAM when loading. This
is why every tool in this repo that modifies a RARC (`tools/dzs.py`'s
room edits, `model_pipeline.py`'s actor archives) **must re-Yaz0-compress
it before writing it back** -- writing raw bytes where the game expects
compressed data means it fails to even parse the file.

## 6. The DZS/DZR family -- where things live in the world

**DZS**/**DZR** are this game's stage/room data container format
(`tools/dzs.py` has the full byte-level layout, confirmed against real
disc data, not just source reading). A tagged-chunk format: `ACTR` for
stage-wide actor placements, `ACT0`-`ACT9`/`ACTa`-`ACTe` for per-room,
per-story-layer actor placements, plus many other tags (camera data,
paths, lighting, etc). Each actor placement entry has a name (which maps
to the REL/profile system -- see section 7), a raw `u32 parameters` field
whose meaning is entirely up to that actor's own `create()` method, a 3D
position, a rotation, and a "set id" grouping field.

## 7. How a name in room data becomes running code

This is the full chain that makes an `ACTR`/`ACT0` entry actually spawn
something:

```
room data entry's name (e.g. "E_oc", 8 chars max)
  -> OBJNAME table (src/d/d_stage.cpp): maps that literal string to an
     fpcNm_*_e enum value
  -> g_fpcPfLst_ProfileList[] (src/f_pc/f_pc_profile_lst.cpp): a RAW,
     POSITIONALLY-INDEXED array (fpcPf_Get just does array[enum_value],
     no bounds checking, no name matching) mapping that enum value to a
     process_profile_definition -- the actor's class size, its Create/
     Delete/Execute/Draw function pointers, its resource name, etc.
  -> when that profile is instantiated, the resource name tells the
     engine which .rel to load (by filename, from RELS.arc) and which
     model .arc to load (also by name).
```

The positional-array step is the single most dangerous place to make a
mistake when adding a new actor -- inserting a new entry anywhere except
exactly where its enum value lands silently corrupts every other actor
whose enum value comes after the insertion point. (This happened once
during this fork's work; see `tools/project.py`'s comments and
`CONTRIBUTING.md` for the fix.)

## 8. How this repo builds all of that from source

```
configure.py  (declares every object/REL in Python: config.libs)
  |
  v
dtk.exe dol split <config.yml> <build dir>   ("SPLIT" step)
  - extracts/verifies every known module from a REFERENCE retail disc
    image, by content hash or literal path
  - writes build/GZ2E01/config.json (the "modules" list: each module's
    name, module_id, ldscript path, and source-unit list)
  - also writes each module's ldscript.lcf, disassembly stubs, etc. as a
    side effect of this analysis
  |
  v
tools/project.py generate_build_ninja()
  - reads config.json (NOT configure.py's config.libs directly) to decide
    which REL link steps to actually emit
  - emits: compile each module's units -> link steps (.preplf -> .plf
    partial links) -> ONE combined `dtk.exe rel make` invocation that
    links every module's .plf into its final .rel, resolving all
    cross-module relocations together, all in one pass
  |
  v
ninja   (actually runs all of the above)
```

**The key limitation this exposed**: `dol split` is fundamentally a
disc-archaeology tool -- it can only discover modules that exist on a
retail disc, by hash or by path. A wholly new module (no retail
counterpart) can never be discovered that way. This fork's fix
(`EXTRA_REL_MODULES` in `tools/project.py`, see `CONTRIBUTING.md`)
sidesteps `dol split` entirely for new content by hand-constructing the
module's `config.json` entry and hand-writing its `ldscript.lcf` (derived
from the real compiled object's own symbol table, not guessed).

**The other key lesson, learned the hard way** (see the Dark Knight pilot
session): a freshly built, non-matching `framework.dol` is not
guaranteed to be address-compatible with the *original retail* `RELS.arc`
-- non-matching compilation can shift addresses just enough to break
things, even in code paths with nothing to do with whatever you actually
changed. **Any test build must replace every REL in `RELS.arc` with a
freshly-built one from the same compile as the DOL**, not just the DOL
plus one new actor's REL. `tools/rebuild-decomp-tp.py` exists specifically
to do this (resync the whole `RELS.arc` + `main.dol` from one build) --
prefer it, or replicate its full approach, over a partial patch.

## 9. The save file format (GCI)

Briefly (full byte layout lives in session history / `d_save.h`'s class
layouts, which mirror the on-disk format closely): a `.gci` file is a
standard 0x40-byte header followed by an 0x8000-byte data payload. This
game's own save container is written **twice** inside that payload (a
primary copy and a backup copy, at fixed offsets), each holding 3 "quest
log" slots. Each slot's data mirrors the RAM layout of `dSv_save_c`
(`d_save.h`) closely -- e.g. `dSv_player_c` sits at the very start of
each slot. Two separate checksum algorithms protect different scopes
(a whole-sector checksum and a per-slot checksum); getting either wrong
silently corrupts the save, which is why this fork prefers patching live
RAM via a Dolphin memory patch for quick experiments (reversible, zero
save-file risk) over hand-editing the `.gci` and recomputing checksums.

## 9b. Save-data capacity for new storyline content

Before adding any persistent flag for new storyline content (has the
player met the Dark Knight, defeated him, etc.), it's worth knowing how
much genuinely free, zero-collision-risk space already exists in the
save structure rather than guessing or disturbing anything retail uses.

**`dSv_event_c::mEvent`** (`d_save.h`) is a general-purpose, 256-byte
flag array -- 2048 addressable bits in total. Its addressing is unusual:
`onEventBit(u16 i_no)` does `mEvent[i_no >> 8] |= u8(i_no)` -- the high
byte of `i_no` selects which of the 256 bytes, and the *low byte itself*
is used directly as the bitmask (so valid values look like `0x5c01`,
`0x0380`, etc., not sequential integers). `include/d/d_save_bit_labels.inc`
lists every flag retail actually uses -- 821 of them, but spread across
only **121 of the 256 bytes**. That leaves **135 bytes (1,080 bits)
retail never touches at all**, free for a new storyline's own flags with
no risk of colliding with existing save data.

**`dSv_reserve_c`** (`/* 0x8F0 */ dSv_reserve_c reserve;` inside
`dSv_save_c`) is 80 bytes that are referenced **nowhere** in the entire
codebase except a single debug `OS_REPORT` printing its `sizeof()`.
Genuinely dead, Nintendo-reserved space -- good for anything that doesn't
fit a bit flag (small counters, etc.), with the same zero-collision
guarantee.

(There's also a per-room/per-stage `dSv_memBit_c` "zone" system for
switches/items/dungeon-items, dynamically allocated per visited area --
useful for room-scoped one-time state, but a separate, more complex
mechanism from the two flat pools above.)

## 9c. Cutscene authoring: engine capability vs. our tooling

**The engine itself is not the limitation.** The decompiled demo/cutscene
system (`d_demo.cpp`/`d_demo.h`, `dDemo_object_c`) is a fully-working,
general-purpose cinematic system: up to 32 actors, 8 lights, ambient,
fog, and a full camera (`dDemo_camera_c`: near/far/fovy/aspect/position,
etc.) -- all driven by JStudio keyframe data. Every retail cutscene in
the game already proves this works.

**The actual limitation is `tools/stb.py`.** Its own docstring is
explicit: it currently only knows how to build the single simplest case
-- one `JMSG` object, "wait -> show one message -> wait -> end." The
richer JStudio object types -- `JACT` (actor transform/animation/shape
control, via the `dDemo_actor_c::JSGSet*` methods in `d_demo.cpp`: see
`JSGSetTranslation`, `JSGSetRotation`, `JSGSetScaling`, `JSGSetAnimation`,
`JSGSetAnimationFrame`, `JSGSetTextureAnimation`, etc.) and `JCMR`
(camera control) were originally an unmapped gap in `stb.py` ("a richer,
not-yet-mapped per-type content format" per its original docstring).
**Update, confirmed against the real decompiled JStudio dispatch code**
(`libs/JSystem/src/JStudio/JStudio/jstudio-object.cpp`,
`TObject_actor::do_paragraph` / `TObject_camera::do_paragraph`): this gap
is smaller than it looked, and splits cleanly into an easy half and a
hard half.

Every paragraph type dispatches the same way `MESSAGE` already does:
`paragraph_id = header_type >> 5`, `operation = header_type & 0x1F` (this
is the general JStudio paragraph scheme, not something specific to
messages). What differs per paragraph id is just which operation codes
are valid and what they do:

- **`operation == 0x2` ("`IMMEDIATE`")** -- read one raw `f32` (or, for
  function-pointer-style setters like `SHAPE`/`ANIMATION`, one raw `u32`
  via a slightly different immediate op) from the paragraph content and
  set it as a static value, right now, no animation. **Exactly the same
  complexity as our existing `MESSAGE` support** -- just a different id
  and content type.
- **`operation == 0x10` / `0x12` ("`FVR_NAME`"/`FVR_INDEX`")** -- bind
  this value to a separate keyframed curve (a "Function Value" --
  `TFunctionValue`/`fvb` binary data, referenced by name or index) that
  gets evaluated continuously over time. This is the genuinely harder,
  not-yet-reverse-engineered piece -- needed only for **smoothly
  animated** movement (a camera that pans/dollies, not a static framed
  shot).

Confirmed real paragraph ids (decimal, from the actual dispatch switches,
not guessed):

| Target | Paragraph id | Mechanism |
|---|---|---|
| Actor `SHAPE` | 57 | immediate (function-pointer setter) |
| Actor `ANIMATION` | 58 | immediate |
| Actor `ANIMATION_MODE` | 67 | immediate |
| Actor `TEXTURE_ANIMATION` | 76 | immediate |
| Actor `TEXTURE_ANIMATION_MODE` | 78 | immediate |
| Actor translation X/Y/Z | 9 / 10 / 11 | immediate float (var-value slots 3/4/5) |
| Actor rotation X/Y/Z | 13 / 14 / 15 | immediate float (slots 6/7/8) |
| Actor scaling X/Y/Z | 17 / 18 / (19) | immediate float (slots 9/10/11) |
| Camera position X/Y/Z | 24 | immediate float, 3-component (slots 0/1/2) |
| Camera target position X/Y/Z | 28 | immediate float, 3-component |
| Camera near/far distance | 42 | immediate float, 2-component |

**Practical takeaway**: a cutscene with a *static* camera cut (place the
camera at a fixed position/target/FOV for this shot) and actor
placement/animation/shape triggers is buildable **today**, using the
exact same "immediate value" paragraph mechanism `stb.py` already
implements for `MESSAGE` -- just with the ids above instead of `0x42`,
and `operation = 0x2` instead of `0x19` where the content is a float
rather than a u32 index. Only *smoothly animated* camera movement needs
the harder Function-Value curve format, which is a separate, bigger
reverse-engineering task (confirm `fvb`'s real byte layout against actual
retail curve data) -- not needed for a basic scripted cut.

## 10. The dialogue/text pipeline (BMG/STB/event_list)

See `CONTRIBUTING.md`'s "Adding new dialogue for an actor" section for
the full chain and the `zel_00.bmg` id-forwarding trick. The short
version: an actor's scripted dialogue event is reached via
`room data -> event_list.dat -> a .stb cutscene file -> a raw index into
zel_00.bmg -> (if that entry's id is > 5000) redirected to the current
stage's own BMG file`. Each format's exact byte layout is documented in
its own tool module's docstring (`tools/bmg.py`, `tools/event_list.py`,
`tools/stb.py`), confirmed against real game files rather than guessed
from source alone.

## 11. Custom tools in `tools/`, at a glance

| Tool | Purpose |
|---|---|
| `dzs.py` | Read/edit stage & room data (`stage.dzs`/`room.dzr`) -- actor placement |
| `event_list.py` | Read/edit `event_list.dat` -- cutscene/event sequencing |
| `stb.py` | Build JStudio `.stb` cutscene files (minimal: one scripted message) |
| `bmg.py` | Read/edit this game's own BMG message-text format (NOT gclib's WW-shaped one) |
| `model_pipeline.py` | DAE (Blender export) -> BMD -> packaged actor model `.arc` |
| `stage_names.py` | Human-readable name <-> internal stage/room codename lookup |
| `project.py` | The real `configure.py`/ninja build-graph generator (see section 8) |
| `gclib/` (vendored) | Low-level GCM/disc, RARC, Yaz0, J3D support |

`gclib` sharp edges worth remembering: `Yaz0.compress()` returns a stream
not seeked to 0; `RARC.save_changes()` likewise leaves its internal
stream position wherever the last write left it -- **always
`.seek(0)` before reading back** from either. `GCM.export_disc_to_iso_
with_changed_files()` is a generator -- it silently no-ops unless
actually iterated.
