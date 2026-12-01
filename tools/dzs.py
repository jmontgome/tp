"""
Read/modify/write support for TP's stage/room data container ("DZS"/"DZR").

Format (confirmed against real disc data in F_SP103/{stage.dzs,room.dzr} and
against src/d/d_stage.cpp / include/d/d_stage.h):

    dStage_fileHeader:
        u32 chunk_count
        dStage_nodeHeader nodes[chunk_count]   (12 bytes each)

    dStage_nodeHeader:
        char tag[4]       (not null-terminated, e.g. b"ACTR")
        u32  entry_num
        u32  offset       (absolute byte offset into the file)

Chunk data isn't necessarily laid out in header order (see PAL0 in
stage.dzs), so to know how many bytes a chunk occupies we sort by offset
and take the gap to the next distinct offset (EOF for the last one).

This module only supports editing in terms of whole chunks: appending one
or more entries to an existing chunk, which is what's needed to add a new
actor placement. It is intentionally narrower than gclib's RARC/J3D
support -- no attempt is made to generically understand what's *inside*
each chunk's entries except where we've mapped it ourselves (see
ACTR_ENTRY_FORMAT below, == stage_actor_data_class).
"""

import struct

HEADER_NODE_SIZE = 12

# stage_actor_data_class (include/d/d_stage.h:203), 0x20 bytes:
#   char name[8]; fopAcM_prmBase_class base;
# fopAcM_prmBase_class (include/f_op/f_op_actor_mng.h), 0x18 bytes:
#   u32 parameters; cXyz position (3x f32); csXyz angle (3x s16); u16 setID
ACTR_ENTRY_SIZE = 0x20
ACTR_ENTRY_STRUCT = ">8sIfffhhhH"


class DzsFile:
    def __init__(self, data: bytes):
        self.data = bytearray(data)
        self._read_header()

    def _read_header(self):
        (chunk_count,) = struct.unpack_from(">I", self.data, 0)
        self.chunks = []  # list of dicts: tag, entry_num, offset (in header order)
        for i in range(chunk_count):
            off = 4 + i * HEADER_NODE_SIZE
            tag = bytes(self.data[off:off + 4])
            entry_num, data_offset = struct.unpack_from(">II", self.data, off + 4)
            self.chunks.append({"tag": tag, "entry_num": entry_num, "offset": data_offset})

    def _header_region_size(self):
        return 4 + len(self.chunks) * HEADER_NODE_SIZE

    def chunk_span(self, chunk):
        """Returns (start, end) byte range of this chunk's data, computed from
        the next distinct offset among all chunks (or EOF)."""
        offsets = sorted(set(c["offset"] for c in self.chunks))
        start = chunk["offset"]
        idx = offsets.index(start)
        end = offsets[idx + 1] if idx + 1 < len(offsets) else len(self.data)
        return start, end

    def find_chunk(self, tag: bytes, index: int = 0):
        matches = [c for c in self.chunks if c["tag"] == tag]
        return matches[index]

    def append_entry(self, tag: bytes, entry_bytes: bytes):
        """Appends one raw entry to the end of the named chunk's data,
        shifting every later byte in the file and updating every header
        offset that pointed past the insertion point."""
        chunk = self.find_chunk(tag)
        start, end = self.chunk_span(chunk)
        insert_at = end
        n = len(entry_bytes)

        self.data[insert_at:insert_at] = entry_bytes

        for c in self.chunks:
            if c["offset"] >= insert_at and c is not chunk:
                c["offset"] += n
        chunk["entry_num"] += 1

        self._write_header()

    def _write_header(self):
        for i, c in enumerate(self.chunks):
            off = 4 + i * HEADER_NODE_SIZE
            struct.pack_into(">4sII", self.data, off, c["tag"], c["entry_num"], c["offset"])

    def save(self) -> bytes:
        return bytes(self.data)

    # --- ACTR-specific helpers ---

    def read_actr_entries(self, index: int = 0, tag: bytes = b"ACTR"):
        chunk = self.find_chunk(tag, index)
        out = []
        for i in range(chunk["entry_num"]):
            off = chunk["offset"] + i * ACTR_ENTRY_SIZE
            name, params, px, py, pz, ax, ay, az, set_id = struct.unpack_from(
                ACTR_ENTRY_STRUCT, self.data, off)
            out.append({
                "name": name.rstrip(b"\x00").decode("ascii"),
                "params": params,
                "pos": (px, py, pz),
                "angle": (ax, ay, az),
                "set_id": set_id,
            })
        return out

    @staticmethod
    def pack_actr_entry(name: str, params: int, pos, angle, set_id: int) -> bytes:
        name_bytes = name.encode("ascii")
        if len(name_bytes) > 8:
            raise ValueError(f"actor name {name!r} too long for 8-byte field")
        name_bytes = name_bytes.ljust(8, b"\x00")
        return struct.pack(ACTR_ENTRY_STRUCT, name_bytes, params, *pos, *angle, set_id)

    def add_actor(self, name: str, params: int, pos, angle, set_id: int = 0xFFFF, index: int = 0,
                  tag: bytes = b"ACTR"):
        # NOTE: dStage_dt_c_roomLoader (src/d/d_stage.cpp) does NOT process the
        # "ACTR" tag at all for room.dzr -- that tag is only read from the
        # stage-wide stage.dzs by dStage_dt_c_stageLoader. Per-room actors live
        # in the day/story "layer" chunks ACT0-ACT9/ACTa-ACTe, selected at
        # runtime by dComIfG_play_c::getLayerNo(0). Pass tag=b"ACT0" (etc.) to
        # actually be read for a room archive.
        entry = self.pack_actr_entry(name, params, pos, angle, set_id)
        self.append_entry(tag, entry)
