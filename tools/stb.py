"""
Minimal writer for JStudio "STB" cutscene/event binary files
(libs/JSystem/include/JSystem/JStudio/JStudio/stb-data.h and friends).

This only builds what's needed to author a scripted dialogue event the
same way the real game's "toal_enter01.stb" does: one JMSG object whose
timeline is wait -> show one BMG message -> wait -> end. It does not
attempt general JACT/JCMR support (those use a richer, not-yet-mapped
per-type content format on top of the same container).

Layout, confirmed byte-for-byte against the real toal_enter01.stb (not
just read from source):

    THeader (0x20 bytes):
        signature[4] = "STB\0", byte_order = 0xFEFF, version (3 seen in
        retail), block_number, target.name[8] = "jstudio", ...

    Per block: TBlock (size:u32, type:u32 e.g. 'JMSG') followed, for an
    *object* block, by TBlock_object's flag:u16, id_size:u16, id[] (the
    object's name, padded to a multiple of 4).

    An object's content is a stream of TSequence entries (4 bytes: type
    = top byte, param = low 24 bits):
        type 0          -> terminator (param must be 0)
        type 1          -> setFlag(param)
        type 2          -> setWait(param)
        type 0x80        -> "paragraph batch": param = byte size of a run
                            of TParagraph entries immediately following

    A TParagraph header is 4 bytes, read via
    JGadget::binary::parseVariableUInt_16_32_following -- confirmed by
    hand-decoding real bytes that the FIRST u16 is the paragraph's
    `param` (content byte size) and the SECOND u16 is its `type`
    (id<<5 | op), when both fit in 15/16 bits (true for everything we
    need here). Content follows immediately, padded to a 4-byte
    boundary; the next paragraph starts right after that padding.

    For TObject_message, paragraph id 0x42 ("MESSAGE") with op 0x19
    (JStudio::data::UNK_0x19, "immediate set") takes a 4-byte content:
    the raw BMG message index. Confirmed against src/d/d_demo.cpp
    (jstudio_tAdaptor_message::adaptor_do_MESSAGE) and against real
    toal_enter01.stb bytes, which decode to exactly this shape.
"""

import struct

MESSAGE_PARAGRAPH_ID = 0x42
MESSAGE_OP_SET_IMMEDIATE = 0x19


def align4(n: int) -> int:
    return (n + 3) & ~3


def _pad(b: bytes) -> bytes:
    return b + b"\x00" * (align4(len(b)) - len(b))


def build_message_paragraph(bmg_id: int) -> bytes:
    ptype = (MESSAGE_PARAGRAPH_ID << 5) | MESSAGE_OP_SET_IMMEDIATE
    content = struct.pack(">I", bmg_id)
    header = struct.pack(">HH", len(content), ptype)  # param, type (see module docstring)
    return _pad(header + content)


def build_sequence_wait(frames: int) -> bytes:
    return struct.pack(">I", (2 << 24) | (frames & 0xFFFFFF))


def build_sequence_paragraph_batch(paragraph_bytes: bytes) -> bytes:
    header = struct.pack(">I", (0x80 << 24) | (len(paragraph_bytes) & 0xFFFFFF))
    return header + paragraph_bytes


def build_sequence_terminator() -> bytes:
    return struct.pack(">I", 0)


def build_message_object(object_id: str, bmg_id: int, pre_wait: int = 0, post_wait: int = 0) -> bytes:
    """One JMSG TBlock_object: optionally wait, show one BMG message,
    optionally wait, then end -- the same shape as real single-line
    talk events like toal_enter01's "midona1" object."""
    content = b""
    if pre_wait:
        content += build_sequence_wait(pre_wait)
    content += build_sequence_paragraph_batch(build_message_paragraph(bmg_id))
    if post_wait:
        content += build_sequence_wait(post_wait)
    content += build_sequence_terminator()

    id_bytes = _pad(object_id.encode("ascii") + b"\x00")
    body = struct.pack(">HH", 0, len(object_id) + 1) + id_bytes + content
    header = struct.pack(">4s", b"JMSG")
    size = 8 + len(body)
    return struct.pack(">I", size) + header + body


def build_stb(blocks: list[bytes], version: int = 3) -> bytes:
    header = struct.pack(
        ">4sHHII8s3HH", b"STB\x00", 0xFEFF, version, 0, len(blocks),
        b"jstudio\x00", 0, 0, 0, 0)
    assert len(header) == 0x20, len(header)
    return header + b"".join(blocks)


def build_simple_talk_stb(object_id: str, bmg_id: int, pre_wait: int = 0, post_wait: int = 0) -> bytes:
    return build_stb([build_message_object(object_id, bmg_id, pre_wait, post_wait)])
