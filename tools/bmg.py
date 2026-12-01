"""
Minimal reader/writer for TP's own BMG ("MESGbmg1") message files.

Not the same shape as Wind Waker's BMG (which gclib's bmg.py targets):
confirmed against a real file (res/Msgus/bmgres1.arc/zel_01.bmg) that TP's
INF1 message-entry size is 0x14 (20) bytes, not WW's 0x18 (24) -- gclib's
Message.read()/save_changes() assume the WW layout and crash (or would
silently misalign) on every entry in a real TP BMG.

Per include/d/../libs/JSystem/include/JSystem/JMessage/{data.h,resource.h}
(the real, shared, decompiled message library both games build on), the
ONLY field the generic engine itself interprets inside a message entry is
the first 4 bytes: a u32 byte offset into DAT1's string pool
(TResource::getMessageText_messageEntry: `pMessageText_ + *(int*)pEntry`).
Everything after that (box type, position, sound, etc. in WW's layout) is
game-specific display metadata this module treats as an opaque blob --
we don't need to know what every byte means to add a working new message,
we just need to clone a real, working template entry's trailing bytes
rather than invent our own and risk getting some display behavior wrong.

Strings are plain ASCII with embedded control codes starting with 0x1A
(JMessage::data::gcTagBegin), confirmed against real string bytes, and
are NOT separately null-terminated in the file (next string's offset is
what bounds the previous one) -- we add our own trailing \\x00 since that
matches what every real string in the inspected file ends with before
the next one starts.

Layout (0x20-byte THeader, confirmed against libs/JSystem/include/JSystem/
JMessage/data.h's TParse_THeader/TParse_TBlock_info):
    signature[8] = "MESGbmg1"
    length: u32, num_sections: u32, encoding: u8 @0x10, ...
    INF1 section: tag[4]="INF1", size:u32, num_messages:u16, entry_size:u16,
        group_id:u16, then num_messages * entry_size bytes of raw entries
    DAT1 section: tag[4]="DAT1", size:u32, then raw string bytes (indexed
        by each entry's string_offset, relative to right after this
        8-byte section header)
"""

import struct

HEADER_SIZE = 0x20
INF1_ENTRIES_OFFSET = 0x10


class BMGFile:
    def __init__(self, data: bytes):
        self.data = bytearray(data)
        self._read()

    def _read(self):
        assert self.data[0:8] == b"MESGbmg1", self.data[0:8]
        self.num_sections = struct.unpack_from(">I", self.data, 0xC)[0]

        inf1_off = HEADER_SIZE
        assert self.data[inf1_off:inf1_off+4] == b"INF1"
        self.inf1_off = inf1_off
        self.inf1_size = struct.unpack_from(">I", self.data, inf1_off + 4)[0]
        self.num_messages = struct.unpack_from(">H", self.data, inf1_off + 8)[0]
        self.entry_size = struct.unpack_from(">H", self.data, inf1_off + 0xA)[0]
        self.group_id = struct.unpack_from(">H", self.data, inf1_off + 0xC)[0]

        dat1_off = inf1_off + self.inf1_size
        assert self.data[dat1_off:dat1_off+4] == b"DAT1", self.data[dat1_off:dat1_off+4]
        self.dat1_off = dat1_off
        self.dat1_size = struct.unpack_from(">I", self.data, dat1_off + 4)[0]

    def _entry_offset(self, index: int) -> int:
        return self.inf1_off + INF1_ENTRIES_OFFSET + index * self.entry_size

    def get_entry_raw(self, index: int) -> bytes:
        off = self._entry_offset(index)
        return bytes(self.data[off:off + self.entry_size])

    def get_message_id(self, index: int) -> int:
        return struct.unpack_from(">H", self.data, self._entry_offset(index) + 4)[0]

    def find_index_by_id(self, message_id: int) -> int | None:
        for i in range(self.num_messages):
            if self.get_message_id(i) == message_id:
                return i
        return None

    def get_string(self, index: int) -> bytes:
        string_offset = struct.unpack_from(">I", self.data, self._entry_offset(index))[0]
        content_start = self.dat1_off + 8
        start = content_start + string_offset
        if index + 1 < self.num_messages:
            next_offset = struct.unpack_from(">I", self.data, self._entry_offset(index + 1))[0]
            end = content_start + next_offset
        else:
            end = self.dat1_off + self.dat1_size
        return bytes(self.data[start:end])

    def add_message(self, message_id: int, text: bytes, template_id: int) -> int:
        """Clones template_id's full entry (box type, sound, etc. -- every
        byte we don't independently understand) and only overrides the
        message_id and string. Appends the new string to the end of DAT1's
        content and the new entry to the end of INF1's entries, shifting
        every byte after each insertion point exactly like tools/dzs.py
        and tools/event_list.py do."""
        if self.find_index_by_id(message_id) is not None:
            raise ValueError(f"message id {message_id} already exists")

        template_idx = self.find_index_by_id(template_id)
        if template_idx is None:
            raise ValueError(f"template id {template_id} not found")
        template_entry = bytearray(self.get_entry_raw(template_idx))

        # Append the new string (plus a trailing NUL, matching every real
        # string's end-of-data byte before the next string starts) to the
        # end of DAT1's content.
        dat1_content_start = self.dat1_off + 8
        string_insert_at = self.dat1_off + self.dat1_size
        new_string_offset = string_insert_at - dat1_content_start
        new_string_bytes = bytes(text) + b"\x00"
        self.data[string_insert_at:string_insert_at] = new_string_bytes
        self.dat1_size += len(new_string_bytes)

        # Append the new entry (shifts DAT1's start, which is why we did
        # the string insert above using the *current* dat1_off first).
        entry_insert_at = self.inf1_off + INF1_ENTRIES_OFFSET + self.num_messages * self.entry_size
        struct.pack_into(">IH", template_entry, 0, new_string_offset, message_id)
        self.data[entry_insert_at:entry_insert_at] = template_entry
        self.num_messages += 1
        self.inf1_size += self.entry_size
        self.dat1_off += self.entry_size  # shifted by the entry insert

        self._write_section_headers()
        new_index = self.num_messages - 1
        assert self.get_string(new_index) == new_string_bytes

        # Also append to MID1 -- confirmed via libs/JSystem/src/JMessage/
        # resource.cpp (TResource::toMessageIndex_messageID) that the
        # in-game string-rendering subsystem (JMessage::TControl /
        # TProcessor) does NOT look messages up by scanning INF1 at all.
        # It binary-searches MID1, a separate sorted u32 array that must
        # stay index-aligned with INF1 (MID1[i] == INF1.entries[i].message_id
        # for every real entry -- confirmed by direct inspection of
        # zel_01.bmg: 1820/1820 entries matched, isOrdered=True, form=0).
        # Without a MID1 entry, dMsgObject_c's own getMessageIndex (which
        # scans INF1 directly) finds the new entry fine, camera/flow setup
        # all succeeds -- but the actual text renderer's lookup silently
        # returns "not found" every frame, which is the exact "turns to
        # face you, then hangs waiting on a textbox that never appears"
        # symptom. Because MID1's array position must match INF1's
        # append-only index, new message_id values MUST sort after every
        # existing MID1 value -- there's no safe way to insert a smaller
        # id without breaking the binary search for other entries.
        mid1_off, mid1_size = self._find_section(b"MID1")
        mid1_count = struct.unpack_from(">H", self.data, mid1_off + 8)[0]
        mid1_content_off = mid1_off + 0x10
        if mid1_count:
            last_value = struct.unpack_from(
                ">I", self.data, mid1_content_off + (mid1_count - 1) * 4
            )[0]
            if message_id <= last_value:
                raise ValueError(
                    f"message_id {message_id} must be greater than the "
                    f"highest existing MID1 value ({last_value}) -- MID1 "
                    "must stay sorted and index-aligned with INF1"
                )
        mid1_insert_at = mid1_content_off + mid1_count * 4
        self.data[mid1_insert_at:mid1_insert_at] = struct.pack(">I", message_id)
        struct.pack_into(">H", self.data, mid1_off + 8, mid1_count + 1)
        struct.pack_into(">I", self.data, mid1_off + 4, mid1_size + 4)
        self._write_total_length()

        return new_index

    def _write_section_headers(self):
        struct.pack_into(">I", self.data, self.inf1_off + 4, self.inf1_size)
        struct.pack_into(">H", self.data, self.inf1_off + 8, self.num_messages)
        struct.pack_into(">I", self.data, self.dat1_off + 4, self.dat1_size)
        self._write_total_length()

    def _write_total_length(self):
        """Overall file length @ offset 0x08 of the THeader. Never updated
        before -- if the game's resource loader trusts this field (rather
        than the archive entry's real byte count) to know how much of the
        file to actually load into memory, every byte appended past the
        ORIGINAL file size (anything in FLI1, since it's always the last
        section) would be silently truncated on load, even though it's
        correctly written to disk. Call after every append that grows the
        file."""
        struct.pack_into(">I", self.data, 8, len(self.data))

    def _find_section(self, tag: bytes):
        """Scans sections after DAT1 (MID1, FLW1, FLI1, ...) using CURRENT
        offsets -- must be called fresh each time, not cached, since earlier
        add_message() calls shift everything after DAT1's content."""
        off = self.dat1_off + self.dat1_size
        for _ in range(self.num_sections - 2):  # INF1 and DAT1 already parsed
            cur_tag = bytes(self.data[off:off + 4])
            size = struct.unpack_from(">I", self.data, off + 4)[0]
            if cur_tag == tag:
                return off, size
            off += size
        raise KeyError(tag)

    def _flw1_idx_table_bounds(self):
        """FLW1's own trailing u16 table (after the node table) is NOT the
        flow-id lookup -- confirmed against src/d/d_msg_flow.cpp line 687
        (`setNodeIndex(mFlowIdxTBL[node->next_node_idx], ...)`), it's indexed
        by a node's own next_node_idx for cross-flow jumps mid-conversation,
        unrelated to the initial flow_id -> node lookup. Not used by
        add_flow_message_node; kept only for reference/future use."""
        flw_off, flw_size = self._find_section(b"FLW1")
        node_count = struct.unpack_from(">H", self.data, flw_off + 8)[0]
        node_tbl_start = flw_off + 0x10
        return flw_off, flw_size, node_count, node_tbl_start

    def add_flow_message_node(self, flow_id: int, msg_index: int) -> int:
        """Appends a new terminal (type=1 MESSAGE, next_node_idx=0xFFFF) node
        to the FLW1 flow-chart table, pointing at msg_index (a raw INF1
        entry index -- e.g. add_message()'s return value, NOT a message_id),
        then binds it to flow_id via a new entry appended to FLI1 (the real
        flow-id lookup table), so dMsgFlow_c::getInitNodeIndex(flow_id) finds
        it when an actor's ACTR angle.x == flow_id is passed to initTalk().
        Returns the new node's index.

        Format confirmed against real zel_00.bmg/zel_01.bmg data and
        src/d/d_msg_flow.cpp:
        - FLW1 (dMsgFlow_c::init, mFlowNodeTBL): 16-byte sub-header (u16
          node_count @ +8), then node_count * 8-byte mesg_flow_node entries
          (type, field_0x1, msg_index:u16, next_node_idx:u16, unk_0x6:u16 --
          0xFF00 confirmed as the universal value on every real terminal
          MESSAGE node).
        - FLI1 (dMsgFlow_c::getInitNodeIndex, mLabelInfo_p): 16-byte
          sub-header (u16 entry_count @ +8), then entry_count * 8-byte
          entries: u32 (top 16 bits = flow_id, bottom 16 bits always 0 on
          every real entry inspected) + u16 node_idx + u16 (always 0).
          getInitNodeIndex does a LINEAR SCAN of this table for
          `entry_u32 >> 16 == flow_id` -- it is NOT indexed/keyed by
          position, so appending a new entry at the end is safe regardless
          of existing flow_id ordering."""
        flw_off, flw_size, node_count, node_tbl_start = self._flw1_idx_table_bounds()
        nodes_bytes = node_count * 8
        idx_tbl_start = node_tbl_start + nodes_bytes

        new_node_idx = node_count
        new_node_bytes = struct.pack(">BBHHH", 1, 0, msg_index, 0xFFFF, 0xFF00)

        # Insert the new node right before FLW1's trailing idx table (shifts
        # it +8 bytes -- harmless, it's addressed by its own node_count-based
        # start offset, recomputed fresh every time, not a fixed position).
        self.data[idx_tbl_start:idx_tbl_start] = new_node_bytes
        struct.pack_into(">H", self.data, flw_off + 8, node_count + 1)
        struct.pack_into(">I", self.data, flw_off + 4, flw_size + 8)

        # Now bind flow_id -> new_node_idx via a new FLI1 entry, appended at
        # FLI1's end (always the last section in every file inspected, so no
        # further sections need shifting).
        fli_off, fli_size = self._find_section(b"FLI1")
        label_count = struct.unpack_from(">H", self.data, fli_off + 8)[0]
        existing_scan_start = fli_off + 0x10
        for i in range(label_count):
            eoff = existing_scan_start + i * 8
            if struct.unpack_from(">I", self.data, eoff)[0] >> 16 == flow_id:
                raise ValueError(f"flow_id {flow_id} already bound (FLI1 entry {i})")

        new_entry = struct.pack(">IHH", flow_id << 16, new_node_idx, 0)
        fli_entries_end = fli_off + fli_size
        self.data[fli_entries_end:fli_entries_end] = new_entry
        struct.pack_into(">H", self.data, fli_off + 8, label_count + 1)
        struct.pack_into(">I", self.data, fli_off + 4, fli_size + 8)

        self._write_total_length()
        return new_node_idx

    def save(self) -> bytes:
        return bytes(self.data)
