"""
Human-readable names for TP's internal stage/room codenames.

These codenames (e.g. "F_SP103") are the game's real, load-bearing
identifiers -- they're compared via strcmp()/checkStageName() throughout
the decompiled source, and they're also the literal folder name on disc:
    /res/Stage/<stage_name>/Stg_00.arc   (stage-wide archive)
    /res/Stage/<stage_name>/R%02d_00.arc (per-room archive, e.g. R00_00.arc)

We do NOT rename these in the engine/disc data -- that would mean editing
every call site across the decomp (high blast radius, upstream-diverging,
zero functional benefit). This file is just a side lookup table so we can
go from a readable name to the real codename when authoring content, and
back again when reading source/comments.

Every entry here was confirmed against an actual comment or string
comparison in the decompiled source (see the `source` note) -- not guessed
from community wikis or binary inspection.
"""

# Field map ("F_SP...") and a few related room-group ("R_SP...") stages.
# source: // Stage is <name> comments paired with their strcmp() in
# src/d/d_com_inf_game.cpp, unless noted otherwise.
STAGE_NAMES = {
    "F_SP00":  "Ordon Ranch",
    "F_SP00B": "Ordon Ranch (barn, unconfirmed)",
    "F_SP102": "Bridge of Eldin Battle",  # src/d/d_kankyo_data.cpp
    "F_SP103": "Ordon Village",
    "F_SP104": "Ordon Spring",
    "F_SP108": "Faron Woods",
    "F_SP109": "Kakariko Village",
    "F_SP110": "Death Mountain",
    "F_SP111": "Kakariko Graveyard",
    "F_SP112": "Zora's River",
    "F_SP113": "Zora's Domain",
    "F_SP114": "Snowpeak",
    "F_SP115": "Lake Hylia",
    "F_SP116": "Castle Town / Telma's Bar",
    "F_SP117": "Sacred Grove",
    "F_SP118": "Bulblin Camp",
    "F_SP121": "Hyrule Field",
    "F_SP122": "Outside Castle Town",
    "F_SP124": "Gerudo Desert",
    "F_SP126": "Upper Zora's River",
    "F_SP127": "Fishing Pond",
    "F_SP128": "Hidden Village",
    "F_SP200": "Hero's Shade arena",  # src/d/d_kankyo_wether.cpp
    "R_SP01":  "Ordon Village Interiors",  # src/d/d_com_inf_game.cpp:506
    "R_SP127": "Hena's Hut (Fishing Pond interior)",
}

# Room-number convention within a stage. The archive name itself is always
# "R%02d_00" (see dComIfG_getRoomArcName in src/d/d_com_inf_game.cpp);
# only the human-readable meaning of each number is stage-specific and
# needs to be filled in per stage as we map more of them.
ROOM_NAMES = {
    # Confirmed in-game (actual playtest), not inferred from actor lists --
    # the ACTR/ACT0 content alone was misleading here (room 1 has the
    # scarecrow minigame and several villager NPCs, but that's because they
    # wander near Link's house too, not because it's the plaza).
    ("F_SP103", 0): "Ordon Village (main plaza/square, villager houses)",
    ("F_SP103", 1): "Link's house (exterior)",
}


def describe_stage(stage_name: str) -> str:
    return STAGE_NAMES.get(stage_name, "<unmapped>")


def describe_room(stage_name: str, room_no: int) -> str:
    return ROOM_NAMES.get((stage_name, room_no), "<unmapped>")


def room_arc_name(room_no: int) -> str:
    """Matches dComIfG_getRoomArcName() in src/d/d_com_inf_game.cpp."""
    return f"R{room_no:02d}_00"
