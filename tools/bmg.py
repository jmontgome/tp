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
        return new_index

    def _write_section_headers(self):
        struct.pack_into(">I", self.data, self.inf1_off + 4, self.inf1_size)
        struct.pack_into(">H", self.data, self.inf1_off + 8, self.num_messages)
        struct.pack_into(">I", self.data, self.dat1_off + 4, self.dat1_size)

    def save(self) -> bytes:
        return bytes(self.data)
