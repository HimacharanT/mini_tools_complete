import struct
import os

MAGIC = b'MFSS'
VERSION = 1

class MiniFATFileSystem:
    HEADER_FMT = '<4sBIII'
    HEADER_SIZE = struct.calcsize(HEADER_FMT)
    FAT_ENTRY_FMT = '<i'
    FAT_ENTRY_SIZE = struct.calcsize(FAT_ENTRY_FMT)
    DIR_ENTRY_FMT = '<32sIib3s'
    DIR_ENTRY_SIZE = struct.calcsize(DIR_ENTRY_FMT)

    def __init__(self, path):
        self.path = path
        self.fd = None
        self.block_size = None
        self.total_blocks = None
        self.max_files = None
        self.fat_offset = None
        self.dir_offset = None
        self.data_offset = None

    def create_disk(self, total_blocks=1024, block_size=4096, max_files=128):
        self.block_size = int(block_size)
        self.total_blocks = int(total_blocks)
        self.max_files = int(max_files)
        self.fat_offset = self.HEADER_SIZE
        self.dir_offset = self.fat_offset + self.total_blocks * self.FAT_ENTRY_SIZE
        self.data_offset = self.dir_offset + self.max_files * self.DIR_ENTRY_SIZE
        total_size = self.data_offset + self.total_blocks * self.block_size
        with open(self.path, 'wb') as f:
            header = struct.pack(self.HEADER_FMT, MAGIC, VERSION, self.block_size, self.total_blocks, self.max_files)
            f.write(header)
            f.write(b'\x00' * (self.total_blocks * self.FAT_ENTRY_SIZE))
            f.write(b'\x00' * (self.max_files * self.DIR_ENTRY_SIZE))
            f.write(b'\x00' * (self.total_blocks * self.block_size))
        return {'total_blocks': self.total_blocks, 'block_size': self.block_size, 'total_size': total_size}

    def open(self):
        if self.fd:
            return
        if not os.path.exists(self.path):
            raise FileNotFoundError(self.path)
        self.fd = open(self.path, 'r+b')
        self.fd.seek(0)
        header_data = self.fd.read(self.HEADER_SIZE)
        if len(header_data) != self.HEADER_SIZE:
            self.fd.close()
            self.fd = None
            raise ValueError(f"Disk file too small or corrupt ({len(header_data)} bytes)")
        magic, ver, block_size, total_blocks, max_files = struct.unpack(self.HEADER_FMT, header_data)
        if magic != MAGIC:
            raise ValueError('Not a MiniFAT disk file (bad magic)')
        self.block_size = block_size
        self.total_blocks = total_blocks
        self.max_files = max_files
        self.fat_offset = self.HEADER_SIZE
        self.dir_offset = self.fat_offset + self.total_blocks * self.FAT_ENTRY_SIZE
        self.data_offset = self.dir_offset + self.max_files * self.DIR_ENTRY_SIZE

    def close(self):
        if self.fd:
            self.fd.flush()
            self.fd.close()
            self.fd = None

    def read_fat(self):
        self.open()
        self.fd.seek(self.fat_offset)
        fat_bytes = self.fd.read(self.total_blocks * self.FAT_ENTRY_SIZE)
        return list(struct.unpack('<' + 'i'*self.total_blocks, fat_bytes))

    def write_fat(self, fat):
        self.open()
        self.fd.seek(self.fat_offset)
        self.fd.write(struct.pack('<' + 'i'*self.total_blocks, *fat))

    def read_dir(self):
        self.open()
        entries = []
        self.fd.seek(self.dir_offset)
        for i in range(self.max_files):
            raw = self.fd.read(self.DIR_ENTRY_SIZE)
            name_b, size, start_block, used, _ = struct.unpack(self.DIR_ENTRY_FMT, raw)
            name = name_b.split(b'\x00',1)[0].decode('utf-8',errors='ignore')
            entries.append({'name': name, 'size': size, 'start': start_block, 'used': bool(used), 'index': i})
        return entries

    def write_dir_entry(self, index, name, size, start_block, used):
        self.open()
        if len(name.encode('utf-8')) > 32:
            raise ValueError('Filename too long (max 32 bytes)')
        name_b = name.encode('utf-8').ljust(32, b'\x00')
        used_b = 1 if used else 0
        packed = struct.pack(self.DIR_ENTRY_FMT, name_b, size, start_block, used_b, b'\x00\x00\x00')
        self.fd.seek(self.dir_offset + index * self.DIR_ENTRY_SIZE)
        self.fd.write(packed)

    def find_free_dir_index(self):
        for e in self.read_dir():
            if not e['used']:
                return e['index']
        return None

    def find_dir_entry(self, name):
        for e in self.read_dir():
            if e['used'] and e['name'] == name:
                return e
        return None

    def alloc_blocks(self, num):
        fat = self.read_fat()
        free_idxs = [i for i,v in enumerate(fat) if v == 0]
        if len(free_idxs) < num:
            return None
        chosen = free_idxs[:num]
        for i in range(len(chosen)-1):
            fat[chosen[i]] = chosen[i+1] + 1
        fat[chosen[-1]] = -1
        self.write_fat(fat)
        return chosen

    def free_chain(self, start_block):
        if start_block < 0:
            return
        fat = self.read_fat()
        idx = start_block
        while idx >= 0:
            entry = fat[idx]
            fat[idx] = 0
            if entry == -1:
                break
            next_idx = entry - 1
            idx = next_idx
        self.write_fat(fat)

    def write_file(self, name, data_bytes):
        if isinstance(data_bytes, str):
            data_bytes = data_bytes.encode('utf-8')
        existing = self.find_dir_entry(name)
        if existing:
            if existing['start'] >= 0:
                self.free_chain(existing['start'])
        needed = (len(data_bytes) + self.block_size - 1) // self.block_size
        blocks = self.alloc_blocks(needed)
        if blocks is None:
            raise IOError('Not enough space on disk')
        for i, bidx in enumerate(blocks):
            start = i * self.block_size
            chunk = data_bytes[start:start+self.block_size]
            self.fd.seek(self.data_offset + bidx * self.block_size)
            self.fd.write(chunk.ljust(self.block_size, b'\x00'))
        dir_index = self.find_free_dir_index()
        if dir_index is None:
            self.free_chain(blocks[0])
            raise IOError('No free directory entries')
        self.write_dir_entry(dir_index, name, len(data_bytes), blocks[0], True)

    def read_file(self, name):
        entry = self.find_dir_entry(name)
        if not entry:
            raise FileNotFoundError(name)
        size = entry['size']
        if entry['start'] < 0:
            return b''
        fat = self.read_fat()
        chunks = []
        idx = entry['start']
        while idx >= 0:
            self.open()
            self.fd.seek(self.data_offset + idx * self.block_size)
            chunk = self.fd.read(self.block_size)
            chunks.append(chunk)
            next_entry = fat[idx]
            if next_entry == -1:
                break
            idx = next_entry - 1
        data = b''.join(chunks)[:size]
        return data

    def delete_file(self, name):
        entry = self.find_dir_entry(name)
        if not entry:
            raise FileNotFoundError(name)
        if entry['start'] >= 0:
            self.free_chain(entry['start'])
        self.write_dir_entry(entry['index'], '', 0, -1, False)

    def list_files(self):
        return [e for e in self.read_dir() if e['used']]

