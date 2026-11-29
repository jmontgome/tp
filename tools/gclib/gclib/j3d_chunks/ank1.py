from gclib import fs_helpers as fs
from gclib.fs_helpers import u32, u24, u16, u8, s32, s16, s8, u16Rot, FixedStr, MagicStr
from gclib.jchunk import JChunk
from gclib.animation import Animation, AnimationTrack, LoopMode
from gclib.bunfoe import bunfoe, field, BUNFOE

class JointAnimation(Animation):
  DATA_SIZE = 3*3*AnimationTrack.DATA_SIZE

  def read(self, data, offset, scale_track_data, rotation_track_data, translation_track_data):
    offset = self.read_track("scale_x",       data, offset, scale_track_data)
    offset = self.read_track("rotation_x",    data, offset, rotation_track_data)
    offset = self.read_track("translation_x", data, offset, translation_track_data)
    offset = self.read_track("scale_y",       data, offset, scale_track_data)
    offset = self.read_track("rotation_y",    data, offset, rotation_track_data)
    offset = self.read_track("translation_y", data, offset, translation_track_data)
    offset = self.read_track("scale_z",       data, offset, scale_track_data)
    offset = self.read_track("rotation_z",    data, offset, rotation_track_data)
    offset = self.read_track("translation_z", data, offset, translation_track_data)

  def save(self, data, offset, scale_track_data, rotation_track_data, translation_track_data):
    offset = self.save_track("scale_x",       data, offset, scale_track_data)
    offset = self.save_track("rotation_x",    data, offset, rotation_track_data)
    offset = self.save_track("translation_x", data, offset, translation_track_data)
    offset = self.save_track("scale_y",       data, offset, scale_track_data)
    offset = self.save_track("rotation_y",    data, offset, rotation_track_data)
    offset = self.save_track("translation_y", data, offset, translation_track_data)
    offset = self.save_track("scale_z",       data, offset, scale_track_data)
    offset = self.save_track("rotation_z",    data, offset, rotation_track_data)
    offset = self.save_track("translation_z", data, offset, translation_track_data)

@bunfoe
class ANK1(JChunk):
  loop_mode:                LoopMode
  rotation_frac:            u8
  duration:                 u16
  anims_count:              u16
  scale_table_count:        u16
  rotation_table_count:     u16
  translation_table_count:  u16
  anims_offset:             u32
  scale_table_offset:       u32
  rotation_table_offset:    u32
  translation_table_offset: u32
  
  def read_chunk_specific_data(self):
    BUNFOE.read(self, 0)

    scale_track_data = []
    for i in range(self.scale_table_count):
      scale_track_data.append(fs.read_float(self.data, self.scale_table_offset + i*4))

    rotation_track_data = []
    for i in range(self.rotation_table_count):
      rotation_track_data.append(fs.read_s16(self.data, self.rotation_table_offset + i*2))

    translation_track_data = []
    for i in range(self.translation_table_count):
      translation_track_data.append(fs.read_float(self.data, self.translation_table_offset + i*4))

    self.anims: list[JointAnimation] = []
    offset = self.anims_offset
    for i in range(self.anims_count):
      anim = JointAnimation()
      anim.read(self.data, offset, scale_track_data, rotation_track_data, translation_track_data)
      offset += JointAnimation.DATA_SIZE
      self.anims.append(anim)

  def save_chunk_specific_data(self):
    # Cut off all the data, we're rewriting it entirely.
    self.data.truncate(0)

    # Placeholder for the header.
    self.data.seek(0)
    self.data.write(b'\0'*0x24)

    fs.align_data_to_nearest(self.data, 0x20)
    offset = self.data.tell()

    scale_track_data = []
    rotation_track_data = []
    translation_track_data = []

    self.anims_offset = offset
    if not self.anims:
      self.anims_offset = 0
    for anim in self.anims:
      anim.save(self.data, offset, scale_track_data, rotation_track_data, translation_track_data)
      offset += JointAnimation.DATA_SIZE

    fs.align_data_to_nearest(self.data, 4)
    offset = self.data.tell()
    self.scale_table_offset = offset
    if not scale_track_data:
      self.scale_table_offset = 0
    for scale in scale_track_data:
      fs.write_float(self.data, offset, scale)
      offset += 4

    fs.align_data_to_nearest(self.data, 4)
    offset = self.data.tell()
    self.rotation_table_offset = offset
    if not rotation_track_data:
      self.rotation_table_offset = 0
    for rotation in rotation_track_data:
      fs.write_s16(self.data, offset, rotation)
      offset += 2

    fs.align_data_to_nearest(self.data, 4)
    offset = self.data.tell()
    self.translation_table_offset = offset
    if not translation_track_data:
      self.translation_table_offset = 0
    for translation in translation_track_data:
      fs.write_float(self.data, offset, translation)
      offset += 4

    self.anims_count = len(self.anims)
    self.scale_table_count = len(scale_track_data)
    self.rotation_table_count = len(rotation_track_data)
    self.translation_table_count = len(translation_track_data)

    # Write the header fields (loop_mode, rotation_frac, duration, counts, offsets).
    BUNFOE.save(self, 0)
