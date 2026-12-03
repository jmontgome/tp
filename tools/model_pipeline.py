#!/usr/bin/env python3
"""
Pipeline for turning a Blender-exported model into a new actor's model
resource archive (.arc), matching the layout the game actually uses.

Usage pattern:
  1. In Blender, export the model as DAE (Collada) -- SuperBMD's README lists
     .dae/.fbx as the recommended input formats (it imports via Assimp).
     - Textures must be BMP/JPG/PNG/TGA -- bake any PBR (metallic/roughness)
       setup down to a plain diffuse map first, GameCube's TEV pipeline has
       no equivalent.
     - For a skinned/rigged model, parent the skeleton's root bone to a
       dummy object literally named `skeleton_root` -- SuperBMD looks for
       that name specifically (see build/tools/superbmd/README.md). Without
       it, SuperBMD imports a single root bone with no skin, which is fine
       for a static Phase-1 test model but not for an animated enemy.
  2. Acquire SuperBMD (one-time):
       py tools/download_tool.py superbmd build/tools/superbmd --tag v2.5.0
  3. convert_to_bmd(...) below wraps the actual SuperBMD.exe invocation.
  4. package_actor_model_arc(...) builds the archive.

Confirmed against the real files/res/Object/Zelda.arc on-disc layout (read
directly via gclib, not guessed): a RARC with a root "archive" node and
flat subdirectories named exactly "bmde" (the main model, e.g. zelda.bmd),
"bck" (joint animations), "btk" (texture SRT animations), "btp" (texture
pattern animations). Only "bmde" is required for a static, unanimated
test actor.
"""

import subprocess
import sys
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "gclib"))
from gclib.rarc import RARC
from gclib.yaz0_yay0 import Yaz0


def convert_to_bmd(
    superbmd_exe: Path,
    input_model: Path,
    output_bmd: Path,
    *,
    bdl: bool = False,
    rotate: bool = True,
    tristrip: str = "static",
) -> None:
    """Wraps SuperBMD.exe. `rotate` fixes the Z-up (Blender) -> Y-up (GC)
    axis mismatch -- see build/tools/superbmd/README.md's Modeling note.
    `bdl=True` is only needed for models that get resource-container-driven
    material animation; Zelda's own model is a plain .bmd, so default to
    that for a static test actor.
    """
    if output_bmd.suffix not in (".bmd", ".bdl"):
        raise ValueError(f"output must end in .bmd or .bdl, got {output_bmd}")
    if bdl and output_bmd.suffix != ".bdl":
        raise ValueError("bdl=True requires an output path ending in .bdl")

    args = [str(superbmd_exe), str(input_model), str(output_bmd), "--tristrip", tristrip]
    if rotate:
        args.append("--rotate")
    if bdl:
        args.append("--bdl")

    subprocess.run(args, check=True)


def package_actor_model_arc(
    bmd_path: Path,
    *,
    bck_paths: list[Path] | None = None,
    btk_paths: list[Path] | None = None,
    btp_paths: list[Path] | None = None,
) -> bytes:
    """Builds a new actor model resource archive from scratch, Yaz0-
    compressed and ready to inject into gcm.changed_files at a path like
    f"files/res/Object/{ActorName}.arc". Only creates the subdirectories
    that have content -- an actor with no animations just gets "bmde"."""
    rarc = RARC()
    rarc.add_root_directory()
    root_node = rarc.nodes[0]

    # Directory type tags are a separate 4-byte field from the name string --
    # the engine's dRes_info_c::loadResource() dispatches on this exact tag
    # (e.g. nodeType == 'BMDE') to decide how to parse each file. Confirmed
    # against the real files/res/Object/Zelda.arc layout on disc.
    FOLDER_TYPE_TAGS = {
        "bmde": "BMDE",
        "bck": "BCK ",
        "btk": "BTK ",
        "btp": "BTP ",
    }

    def add_folder_with_files(folder_name: str, paths: list[Path]):
        if not paths:
            return
        _, node = rarc.add_new_directory(folder_name, FOLDER_TYPE_TAGS[folder_name], root_node)
        for p in paths:
            rarc.add_new_file(p.name, BytesIO(p.read_bytes()), node)

    add_folder_with_files("bmde", [bmd_path])
    add_folder_with_files("bck", bck_paths or [])
    add_folder_with_files("btk", btk_paths or [])
    add_folder_with_files("btp", btp_paths or [])

    rarc.save_changes()
    rarc.data.seek(0)
    raw_bytes = rarc.data.read()

    compressed = Yaz0.compress(BytesIO(raw_bytes))
    compressed.seek(0)
    return compressed.read()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("superbmd_exe", type=Path)
    parser.add_argument("input_model", type=Path)
    parser.add_argument("output_arc", type=Path)
    parser.add_argument("--bdl", action="store_true")
    args = parser.parse_args()

    bmd_ext = ".bdl" if args.bdl else ".bmd"
    bmd_out = args.input_model.with_suffix(bmd_ext)
    convert_to_bmd(args.superbmd_exe, args.input_model, bmd_out, bdl=args.bdl)

    arc_bytes = package_actor_model_arc(bmd_out)
    args.output_arc.write_bytes(arc_bytes)
    print(f"Wrote {args.output_arc} ({len(arc_bytes)} bytes)")
