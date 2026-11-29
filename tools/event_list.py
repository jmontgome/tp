"""
Read/modify/write support for TP's "event_list.dat" (dEvDtBase_c binary
format, include/d/d_event_data.h). This drives the Event/Staff/Cut
sequencing system used both for plain NPC talk (e.g. "DEFAULT_TALK", which
needs no .stb at all) and for scripted, STB-driven events (e.g.
"toal_enter01", confirmed against real room data: a PACKAGE staff with a
"PLAY" cut pointing at a "FileName" string data entry, which names the
.stb file to hand to JStudio's TParse/dDemo_c::start()).

Layout (all confirmed against real game data, not just source reading):
    event_binary_data_header (0x40 bytes): 7x (u32 top, s32 num) + 8 unk
        bytes, one pair per section, in this fixed order:
            event, staff, cut, data, fdata, idata, sdata
    Event  (dEvDtEvent_c,  0xB0 bytes): name[32], ..., staff[20] (u32 idx
        into the Staff array), nStaff
    Staff  (dEvDtStaff_c,  0x50 bytes): name[8], ..., type (StaffType),
        startCut (idx into Cut array)
    Cut    (dEvDtCut_c,    0x50 bytes): name[32], ..., dataTop (idx into
        Data array, or -1), next (idx of next Cut in this staff's chain,
        or -1)
    Data   (dEvDtData_c,   0x40 bytes): name[32] (e.g. "FileName"), type
        (0=float/1=vec/3=int/4=string), dataIndex (byte offset into SData
        for strings, element index into FData/IData otherwise), next
    FData/IData: flat f32/s32 arrays
    SData: flat byte blob; strings are addressed by raw byte offset (not
        a fixed stride) and are null-terminated

All 7 sections are laid out back-to-back in that order, so appending to
any section means shifting every later section's start offset -- same
"insert and relocate everything after" approach as tools/dzs.py, just
with 7 fixed sections instead of an arbitrary tag table.
"""

import struct

HEADER_FMT = ">IiIiIiIiIiIiIi8s"
HEADER_SIZE = 0x40
SECTION_ORDER = ["event", "staff", "cut", "data", "fdata", "idata", "sdata"]
ENTRY_SIZE = {"event": 0xB0, "staff": 0x50, "cut": 0x50, "data": 0x40}

STAFF_TYPE_PACKAGE = 11
STAFF_TYPE_ALL = 1


class EventListFile:
    def __init__(self, data: bytes):
        self.data = bytearray(data)
        self._read_header()

    def _read_header(self):
        vals = struct.unpack_from(HEADER_FMT, self.data, 0)
        (eventTop, eventNum, staffTop, staffNum, cutTop, cutNum,
         dataTop, dataNum, fDataTop, fDataNum, iDataTop, iDataNum,
         sDataTop, sDataNum, self.unk) = vals
        self.top = {"event": eventTop, "staff": staffTop, "cut": cutTop,
                    "data": dataTop, "fdata": fDataTop, "idata": iDataTop,
                    "sdata": sDataTop}
        self.num = {"event": eventNum, "staff": staffNum, "cut": cutNum,
                    "data": dataNum, "fdata": fDataNum, "idata": iDataNum,
                    "sdata": sDataNum}

    def _write_header(self):
        struct.pack_into(
            HEADER_FMT, self.data, 0,
            self.top["event"], self.num["event"],
            self.top["staff"], self.num["staff"],
            self.top["cut"], self.num["cut"],
            self.top["data"], self.num["data"],
            self.top["fdata"], self.num["fdata"],
            self.top["idata"], self.num["idata"],
            self.top["sdata"], self.num["sdata"],
            self.unk)

    def _section_end(self, section):
        """Byte offset right after this section's last entry -- i.e. where
        the next section starts, since they're laid out contiguously."""
        idx = SECTION_ORDER.index(section)
        if idx + 1 < len(SECTION_ORDER):
            return self.top[SECTION_ORDER[idx + 1]]
        return len(self.data)

    def _insert_bytes(self, at_offset: int, new_bytes: bytes):
        self.data[at_offset:at_offset] = new_bytes
        n = len(new_bytes)
        for section in SECTION_ORDER:
            if self.top[section] >= at_offset:
                self.top[section] += n

    def append_entry(self, section: str, entry_bytes: bytes) -> int:
        """Appends one fixed-size entry to the end of a section, returning
        its new index."""
        insert_at = self._section_end(section)
        self._insert_bytes(insert_at, entry_bytes)
        new_index = self.num[section]
        self.num[section] += 1
        self._write_header()
        return new_index

    def append_sdata_string(self, s: str) -> int:
        """Appends a null-terminated string to the flat SData blob,
        returning its byte offset (relative to sdata top) for use as a
        TYPE_STRING Data entry's dataIndex."""
        insert_at = self._section_end("sdata")
        offset_in_sdata = insert_at - self.top["sdata"]
        encoded = s.encode("ascii") + b"\x00"
        self._insert_bytes(insert_at, encoded)
        self.num["sdata"] += len(encoded)
        self._write_header()
        return offset_in_sdata

    # --- typed helpers matching the real structs ---

    def add_string_data(self, name: str, sdata_offset: int) -> int:
        """dEvDtData_c with type=TYPE_STRING(4). 0x40 bytes total, incl.
        the trailing field_0x34[12] padding."""
        name_b = name.encode("ascii")[:32].ljust(32, b"\x00")
        entry = struct.pack(">32sIiiii12s", name_b, 0, 4, sdata_offset, 0, -1, b"\x00" * 12)
        assert len(entry) == 0x40, len(entry)
        return self.append_entry("data", entry)

    def add_cut(self, name: str, data_top: int = -1, next_cut: int = -1, flag_id: int = 0) -> int:
        """dEvDtCut_c. flags[3] left at -1 (unused); flag_id is a save-flag
        slot the real game allocates sequentially -- 0 is safe for a cut
        that doesn't need its own persistent flag. 0x50 bytes total, incl.
        the trailing field_0x40[0x10] padding."""
        name_b = name.encode("ascii")[:32].ljust(32, b"\x00")
        entry = struct.pack(">32sII3iIii16s", name_b, 0, 0, -1, -1, -1, flag_id, data_top, next_cut, b"\x00" * 16)
        assert len(entry) == 0x50, len(entry)
        return self.append_entry("cut", entry)

    def add_staff(self, name: str, staff_type: int, start_cut: int) -> int:
        """dEvDtStaff_c. mWork[0x18] left zeroed -- it's runtime scratch
        space, not file-authored data."""
        name_b = name.encode("ascii")[:8].ljust(8, b"\x00")
        work = b"\x00" * 0x18
        entry = struct.pack(">8s24sIIIiih h i i ? ? 14s", name_b, work,
                             0, 0, 0, staff_type, start_cut,
                             0, 0, 0, 0, False, False, b"\x00" * 14)
        assert len(entry) == 0x50, len(entry)
        return self.append_entry("staff", entry)

    def add_event(self, name: str, staff_indices: list[int], priority: int = 100) -> int:
        """dEvDtEvent_c. Only mName/mStaff/mNStaff/mPriority are authored
        here; the rest (mFlags, mPlaySound, runtime timers) matches how
        dEvDtEvent_DBG_c::Init() resets a fresh event."""
        name_b = name.encode("ascii")[:32].ljust(32, b"\x00")
        staff = list(staff_indices)[:20]
        staff += [0] * (20 - len(staff))
        entry = struct.pack(
            ">32sIii20iiii3i?xhfffii4s",
            name_b, 0, 1, priority, *staff, len(staff_indices),
            0, 0, -1, -1, -1, False, 0, 0.0, 0.0, 0.0, 0, 0, b"\x00" * 4)
        assert len(entry) == 0xB0, len(entry)
        return self.append_entry("event", entry)

    def add_package_talk_event(self, event_name: str, stb_filename: str) -> int:
        """Builds a minimal scripted event with the exact shape confirmed
        against the real 'toal_enter01' event: a PACKAGE staff whose PLAY
        cut names the .stb file to load, chained to a WAIT cut, plus an
        ALL/DUMMY staff for completion signaling. No CAMERA/DIRECTOR staff
        -- those are optional dressing toal_enter01 has and DEFAULT_TALK's
        conversation camera also has, not something the PACKAGE/STB path
        requires structurally.
        """
        sdata_off = self.append_sdata_string(stb_filename)
        filename_data_idx = self.add_string_data("FileName", sdata_off)

        wait_cut_idx = self.add_cut("WAIT")
        play_cut_idx = self.add_cut("PLAY", data_top=filename_data_idx, next_cut=wait_cut_idx)
        dummy_cut_idx = self.add_cut("DUMMY")

        package_staff_idx = self.add_staff("PACKAGE", STAFF_TYPE_PACKAGE, play_cut_idx)
        all_staff_idx = self.add_staff("ALL", STAFF_TYPE_ALL, dummy_cut_idx)

        return self.add_event(event_name, [package_staff_idx, all_staff_idx])

    def save(self) -> bytes:
        return bytes(self.data)
