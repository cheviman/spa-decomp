"""
Name:        extract_assets.py
Description: the cartridge's binary files (the ones Valley Bell's disassembly includes whole) and the data the
             listing holds that has a form of its own, cut from the player's own cartridge dump, as they are and
             in forms one can edit, and the check that the edited forms build the cartridge's bytes back exactly
Version:     0.9.0
Created:     28-11-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The cartridge's binary files are the ones Valley Bell's disassembly includes whole (binclude), listed in
assets.txt (tools/listing_map.py writes it: ADDRESS LENGTH PATH LABEL, the address at 200000 in the
cartridge, so its byte at ADDRESS is the dump's offset ADDRESS - 0x200000). The dump is the file in rom/
whose CRC32 is 356F0849 or 8BD22145 and whose size is 2097152 (the World release, with its default save or
with the save area erased). Without --check, each file is written raw (raw/PATH), and in the form its kind
has, from the code that reads it (tools/forms/ has the text and WAV forms):
  - tile sets (.til: a count, then 16 bytes a tile) and the tile data with no count (the sprites' Tiles.bin,
    the levels' TileData.bin, art/*_Tiles.bin) as a PNG (tiles/PATH.png: 16 tiles a row, 4-bit indexed, the
    K2GE's order: row r is the little-endian 16-bit word at tile offset 2*r, pixel x (0 the left) is
    (word >> (14 - 2*x)) & 3); tiles.txt holds each set's count so the padding tiles are not part of it;
  - tile maps (.map) as text (maps/PATH.txt: width, height, offset, then the entries row by row);
  - sprites (.spr, read by CopySprites) as text (sprites/PATH.txt: the tile count, then each tile or column
    of tiles with its offset), and a picture of each sprite drawn from the sprites' tiles (sprites/PATH.png,
    index 0 see-through), which is not read back;
  - the levels' block layouts (BlkPlane1/2, as wide as the level's header says), block tile maps (a block a
    line), tile collision values, plane palette lists, the scripted objects' paths (ObjParams, a point a line),
    and the hidden Sonic screen's tile map, as lines of 16-bit words (words/PATH.txt);
  - the levels' object layouts (Objects.bin, read by LoadObjects) as a list a screen (objects/PATH.txt), with the
    point of the level's paths (ObjParams) that some objects start at by its number;
  - the SEGA voice (sound/SegaSound.bin, 8-bit unsigned PCM played by WAVE_OUT on timer 2 at 8000 Hz) as a WAV
    (sound/PATH.wav);
  - the songs and effects (sound/bgm*.bin, se*.bin: the Z80 driver's bit streams, tools/forms/seq.py) as a channel
    and an event a line (sequences/PATH.txt); the driver itself (sound/SoundDriver.bin, Z80 code: its listing is
    tools/sound_driver.py's) stays raw.
The listing's own data with a form, each label's from its address to the next label's in symbols.txt:
PalCollection (the palette lines every palette ID indexes, 3 colours of 0BGR a line) as words, 3 a line
(palettes/PalCollection.txt); and the scripts and tables (tools/forms/script.py: the animation scripts, the hit
box lists, the special stage's and boss 6's scripts, the objects' definitions ObjectPtrList points at,
CollisionData, LevelTable and the level headers; the single hit boxes IDA typed HitBoxDat2), a text a run of
consecutive labels of those kinds, a command a line (scripts/LABEL.txt, LABEL the run's first); the texts PrintText
prints (tools/forms/text.py: a line of the screen a line, the letters in PrintText's codes, JIS X 0201's half-width
katakana for A1-DF), as UTF-8 text (texts/LABEL.txt); the pointer tables (each entry by the name of what it points
at), the sound groups LoadSoundGroup reads, the sequences' headers and the driver's instrument data
(tools/forms/data.py, data/LABEL.txt); and the font block's tile data as a PNG (tiles/listing/LABEL.png). A run
never holds a binary file's bytes, and the save area and the system's block (3F8000-3FFFFF) have no form.
The small tables and records that are left are tables/FILE.txt, a section a table, by subject (tools/forms/records.py;
tools/forms/records.txt says where each one is, its layout, what reads it, and the bytes nothing reads), and so are
the BIOS's few that the game reads after the BIOS hands over to it, from the player's BIOS dump (64 KB, CRC32
6EEB6F40).
An extraction is written to --out/.extracting first, then moved in, and extracted.txt is written last, beside the
forms: the list's format, the versions of this tool and of tools/forms' modules, records.txt's SHA-256, then each file
it wrote as 'file SHA-256 SIZE PATH' (all of them but pieces/; nothing of the dump). It is how an edited form is told
from one the tools read wrong. The list is taken away before the first file is moved in, so a cut extraction leaves
none. A file already in --out is only written over when it is as the list says, or the same as the new one: if any is
not (an edit, or a file of an extraction with no list), nothing is written, and it says which. An edited form is
carried to a new extraction by hand, in another folder.
With --check, nothing is written: each file is built back from its form and compared with the dump's bytes
at its address (a tile set from its PNG and its count in tiles.txt, the rest from their text, WAV or raw
copy, a run of the listing's data from its text or PNG). A file missing, a picture of the wrong size or an index above 3, a text
that does not parse, any byte that differs, and a file in the folders of the listing's forms that is none of them
(an older extraction's, which nothing reads) are each a failure, printed as PATH: what, at most 20 of them, then the
count of each form and of the failures. It exits 1 if there is any failure, else 0.
  py tools/extract_assets.py [--rom FILE] [--bios FILE] [--assets assets.txt] [--symbols symbols.txt]
                             [--out assets] [--check]
"""
import argparse
import bisect
import glob
import hashlib
import os
import re
import shutil
import struct
import sys
import zlib

# Find the repository root (the folder that holds tools/core/) by walking up from this file's folder.
_d = os.path.dirname(os.path.abspath(__file__))
while not os.path.isdir(os.path.join(_d, "tools", "core")):
	if os.path.dirname(_d) == _d:
		sys.exit(f"{os.path.abspath(__file__)}: no folder above it has tools/core (the arcade-decomp submodule)")
	_d = os.path.dirname(_d)
sys.path.insert(0, os.path.join(_d, "tools", "core"))
sys.path.insert(0, os.path.join(_d, "tools"))
from asset_formats import write_png_indexed, read_png_indexed
from forms.sprite import sprite_to_text, sprite_from_text, sprite_picture
from forms.words import words_to_text, words_from_text
from forms.objects import objects_to_text, objects_from_text
from forms.wav import pcm_to_wav, wav_to_pcm
from forms.script import script_to_text, script_from_text
from forms.text import text_to_text, text_from_text
from forms.data import data_to_text, data_from_text
from forms.seq import seq_to_text, seq_from_text
from forms.order import goes_on
from forms.records import OTHER_FORMS, fields_line, read_records, read_sections, record_from_lines, record_to_text

TILE_PALETTE = [(255, 255, 255), (170, 170, 170), (85, 85, 85), (0, 0, 0)]
ROM_SIZE = 2097152
ROM_CRC = (0x356F0849, 0x8BD22145)
CARTRIDGE_BASE = 0x200000
BIOS_SIZE = 0x10000
BIOS_CRC = 0x6EEB6F40
BIOS_BASE = 0xFF0000
SYMBOL_ADDRESS = re.compile(r"[0-9A-F]{6}")
SEGA_VOICE_RATE = 8000  # timer 2 on T1 (the clock / 128, 48000 Hz) with TREG2 6, as WAVE_OUT sets it
HEADERLESS_TILES = re.compile(r"^(sprites/Tiles|level/.*_TileData|art/.*_Tiles)\.bin$")
LEVEL_WORDS = re.compile(r"^level/.*_(BlkPlane[12]|BlkTileMap|Coll|PalsPlane[12]|ObjParams)\.bin$")
# The words a line of each kind of word file: a block's 4x4 tile map, 16 collision values, one palette ID (a
# plane's palette line each), a path's point (X, Y: GetPathData reads the scripted objects' paths a point at a
# time, forward or back, each path between two points with X 0), the hidden Sonic screen's 20 tiles a row; a
# block layout is a level's row.
WORDS_WIDTH = {"BlkTileMap": 16, "Coll": 16, "PalsPlane1": 1, "PalsPlane2": 1, "ObjParams": 2}
OTHER_WORDS = {"art/HiddenSonic_TileMap.bin": 20}
# The songs and effects the Z80 driver plays (tools/forms/seq.py, the driver's bit streams: tools/sound_driver.py).
SEQUENCES = re.compile(r"^sound/(bgm|se)[0-9A-F]{2}\.bin$")
# The listing's data with a form: label, the form's file, words a line.
LISTING_DATA = [("PalCollection", "palettes/PalCollection.txt", 3)]
# The listing's data the game reads as scripts and tables (tools/forms/script.py): each data label's kind, from
# its name; the objects' definitions are the labels ObjectPtrList points at (InitializeObj reads them through it).
SCRIPT_KINDS = [
	("script", re.compile(r"^(AniScr|PAniScr|asLoc)_")),
	("hitbox", re.compile(r"^((HbBdy|HbAtk|HbGen)_|Spikes_[AB]B[0-9]+$|stru_(3A5786|3A578C|3A5792|3A5798|3A579E|"
		r"3CFDA8|3D260A|3D2618|3D261E|3D30A2|3D30A8|3D30AE|3DAF22|3DAF28|3DAF2E|3DAF34|3DAF3A|3DAF40|3DAF46|3DAF4C|"
		r"3DAF52|3DAF58|3E0BEF)$)")),
	("spcstg", re.compile(r"^(SpcStg_|ss[A-Z])")),
	("boss6", re.compile(r"^B6Scr_")),
	("boss6spin", re.compile(r"^(Boss6sScript$|b6sloc_)")),
	("collision", re.compile(r"^CollisionData$")),
	("level", re.compile(r"^LevelTable$")),
	("lvlhdr", re.compile(r"^LvlHdr_")),
]
OBJECT_LIST = "ObjectPtrList"
# The rest of the listing's data with a form, each label's kind from its name (tools/forms/text.py and data.py):
# the texts PrintText prints (IDA's string names, Valley Bell's str* and the menus' texts), the sound groups
# LoadSoundGroup reads, the sequences' headers in front of each song and effect, the driver's instrument data, and
# the pointer tables: IDA's off_* (offset tables), the player's sprite list (low words), the puzzle's parts (3-byte
# pointers), and every other data label whose bytes are all u32 that are 0 or
# a symbol's address, at least one not 0. The tile data in the font block (the K2GE's 16 bytes a tile): the font
# CopyFontTile copies a letter at a time (16 bytes a letter code), the pause menu's letters, the small digits and
# the continue screen's tiles after them.
LISTING_KINDS = [
	("text", re.compile(r"^(a[A-Z0-9][A-Za-z0-9_]*|asc_[0-9A-F]+|str[A-Z][A-Za-z0-9]*|DebugMenuTxt|LevelSelectTxt|"
		r"SndTst_(Text|BGMTxt|SETxt|BankTxt)|GetMoreEmText|Credits_StaffTxt|DuelRingsZones)$")),
	("tiles", re.compile(r"^(Font_Tiles|SmallFnt_[A-Za-z0-9]+|Txt_Continue1)$")),
	("sndgrp", re.compile(r"^SndGrp_[0-9A-F]{2}$")),
	("seq", re.compile(r"^Seq_(BGM|SE)_[0-9A-F]{4}$")),
	("insdata", re.compile(r"^SndDrv_InsData$")),
	("pointers", re.compile(r"^(off_|Player_SprList$|PuzParts_Ofs[12]$)")),
]
# Which form each kind's runs go to; a run holds consecutive labels of one family.
FAMILY = {"text": "text", "tiles": "tiles", "sndgrp": "data", "seq": "data", "insdata": "data", "pointers": "data"}
# The save area and the system's block (the cartridge's last 32 KB): the console's, not the game's data.
SAVE_AREA = 0x3F8000


def find_rom(rom_dir):
	"""The file in rom_dir whose CRC32 is 356F0849 or 8BD22145 and whose size is 2097152, or None."""
	for name in sorted(os.listdir(rom_dir)):
		path = os.path.join(rom_dir, name)
		if not os.path.isfile(path):
			continue
		if os.path.getsize(path) != ROM_SIZE:
			continue
		with open(path, "rb") as f:
			if zlib.crc32(f.read()) & 0xFFFFFFFF in ROM_CRC:
				return path
	return None


def find_bios(rom_dir):
	"""The Neo Geo Pocket Color's BIOS in rom_dir (64 KB, CRC32 6EEB6F40), or None."""
	for name in sorted(os.listdir(rom_dir)):
		path = os.path.join(rom_dir, name)
		if os.path.isfile(path) and os.path.getsize(path) == BIOS_SIZE:
			with open(path, "rb") as f:
				if zlib.crc32(f.read()) & 0xFFFFFFFF == BIOS_CRC:
					return path
	return None


def dump_bytes(rom, bios, address, length):
	"""The bytes the dumps have at an address: the BIOS's from FF0000 on, the cartridge's below."""
	if address >= BIOS_BASE:
		return bios[address - BIOS_BASE:address - BIOS_BASE + length]
	return rom[address - CARTRIDGE_BASE:address - CARTRIDGE_BASE + length]


def read_assets(path):
	"""The lines of assets.txt: (address, length, path, label), skipping blanks and #."""
	lines = []
	with open(path, encoding="latin-1") as f:
		for line in f:
			line = line.strip()
			if not line or line.startswith("#"):
				continue
			parts = line.split()
			if len(parts) < 4:
				continue
			address = int(parts[0], 16)
			length = int(parts[1])
			lines.append((address, length, parts[2], parts[3]))
	return lines


def read_symbol_rows(path):
	"""symbols.txt's rows at an address: (address, kind, name). Its other lines (struct, field, scoped, comment) start
	with a word that is no address."""
	rows = []
	with open(path, encoding="latin-1") as f:
		for line in f:
			parts = line.partition("#")[0].split()
			if len(parts) >= 3 and SYMBOL_ADDRESS.fullmatch(parts[0]):
				rows.append((int(parts[0], 16), parts[1], parts[2]))
	return rows


def read_cartridge_symbols(path):
	"""The cartridge's labels of symbols.txt (func, code and data; none of the BIOS's, which it also has): a list of
	(address, name), by address."""
	return sorted((address, name) for address, kind, name in read_symbol_rows(path)
		if kind in ("func", "code", "data") and CARTRIDGE_BASE <= address < CARTRIDGE_BASE + ROM_SIZE)


def listing_data_range(symbols, label):
	"""The address of label and the address of the next label after it (the cartridge's end after the last one), or
	None if it is not there."""
	for i, (address, name) in enumerate(symbols):
		if name == label:
			return address, next((a for a, _ in symbols[i + 1:] if a > address), CARTRIDGE_BASE + ROM_SIZE)
	return None


def read_data_labels(path):
	"""The names of symbols.txt's data labels (the cartridge's data, not its code)."""
	return {name for _, kind, name in read_symbol_rows(path) if kind == "data"}


def read_all_symbols(path):
	"""Every address of symbols.txt but the values (const) mapped to its first name: the names a pointer of the
	listing's data is written by."""
	names = {}
	for address, kind, name in read_symbol_rows(path):
		if kind != "const":
			names.setdefault(address, name)
	return names


def listing_runs(rom, symbols, data_labels, names, stops, tables):
	"""The runs of consecutive labels of the listing's data that have a form: a list of (family, sections, end),
	family "script" (tools/forms/script.py), "text", "data" or "tiles", sections the run's (address, name, kind)
	in order, end the address of the next label after it, or of what starts before it and is no part of it ('stops':
	the binary files, and the bytes between that nothing reads). The labels of records.txt's 'tables' are in no run,
	but the ones it gives one of these kinds. A label at the address of the section before it (another name of it) is
	left out."""
	kinds = {}
	given = {table.address: table.layout for table in tables if table.layout in OTHER_FORMS}
	own = {table.address for table in tables if table.layout not in OTHER_FORMS}
	for address, name in symbols:
		if name in data_labels and address < SAVE_AREA and address not in own:
			kind = given.get(address) or next((k for k, pattern in SCRIPT_KINDS + LISTING_KINDS if pattern.match(name)),
				None)
			if kind:
				kinds[name] = kind
	span = listing_data_range(symbols, OBJECT_LIST)
	if span:
		first_name = {}
		for address, name in symbols:
			first_name.setdefault(address, name)
		for (pointer,) in struct.iter_unpack("<I", rom[span[0] - CARTRIDGE_BASE:span[1] - CARTRIDGE_BASE]):
			if pointer in first_name:
				kinds[first_name[pointer]] = "object"
	starts = sorted(own.union(stops))
	addresses = [address for address, _ in symbols]
	following = {}
	for address, name in symbols:
		k = bisect.bisect_right(addresses, address)
		end = addresses[k] if k < len(addresses) else CARTRIDGE_BASE + ROM_SIZE
		j = bisect.bisect_right(starts, address)
		following[name] = min(end, starts[j]) if j < len(starts) else end
	for address, name in symbols:
		data = rom[address - CARTRIDGE_BASE:following[name] - CARTRIDGE_BASE]
		if name in data_labels and name not in kinds and address < SAVE_AREA and address not in own and data \
				and len(data) % 4 == 0:
			values = [v for (v,) in struct.iter_unpack("<I", data)]
			if any(values) and all(v == 0 or v in names for v in values):
				kinds[name] = "pointers"
	runs = []
	current = []
	current_family = None
	for address, name in symbols:
		if current and address == current[-1][0]:
			continue
		kind = kinds.get(name)
		family = FAMILY.get(kind, "script")
		if current and (not kind or family != current_family or following[current[-1][1]] < address):
			runs.append((current_family, current, min(address, following[current[-1][1]])))
			current = []
		if kind:
			current_family = family
			current.append((address, name, kind))
	if current:
		runs.append((current_family, current, following[current[-1][1]]))
	return runs


def table_names(tables, names):
	"""{address: name} of records.txt's tables: each one's label, or table_ADDRESS where it has none."""
	return {table.address: names.get(table.address, f"table_{table.address:06X}") for table in tables}


def tables_to_text(rom, bios, tables, names, sprites):
	"""The tables of records.txt with a layout of records.py, as their files' lines: ({file: lines}, [the names of
	the ones whose bytes do not fit their layout])."""
	called = table_names(tables, names)
	pointed = dict(names)
	pointed.update(called)
	files, unfit, explained = {}, [], set()
	for table in tables:
		if table.layout in OTHER_FORMS:
			continue
		data = dump_bytes(rom, bios, table.address, table.length)
		lines = record_to_text(table.layout, called[table.address], table.address, data, table.unread, pointed, sprites)
		if lines is None:
			unfit.append(called[table.address])
			continue
		out = files.setdefault(table.file, [f"# {table.file}: small tables and records (tools/forms/records.py), a "
			"section a table: LAYOUT NAME, then its rows"])
		out += ["", f"# {table.what}"]
		if (table.file, table.layout) not in explained and fields_line(table.layout):
			out.append(f"# {table.layout}: {fields_line(table.layout)}")
		explained.add((table.file, table.layout))
		out += lines
	return files, unfit


def tables_back(forms, tables, names, sprite_addresses, failures, refs=None, going_on=None):
	"""The bytes the tables of records.txt build back from tables/FILE.txt: [(table, name, bytes)]. What does not
	build, and a section that is no table's, go to 'failures'; refs as the forms take it, and going_on, a list, takes
	the address of each table whose reader goes on past it (tools/forms/order.py)."""
	called = table_names(tables, names)
	addresses = {name: address for address, name in names.items()}
	addresses.update({name: address for address, name in called.items()})
	built, files = [], {}
	for table in tables:
		if table.layout in OTHER_FORMS:
			continue
		if table.file not in files:
			path = os.path.join(forms, "tables", table.file + ".txt")
			files[table.file] = read_sections(path) if os.path.exists(path) else {}
			if files[table.file] is None:
				failures.append(f"tables/{table.file}.txt: a line before any section, or a name twice")
				files[table.file] = {}
		name = called[table.address]
		lines = files[table.file].pop(name, None)
		if lines is None:
			failures.append(f"{name}: no section in tables/{table.file}.txt")
			continue
		data = record_from_lines(lines, table.address, addresses, sprite_addresses, refs)
		if data is None or lines[0].split()[0] != table.layout:
			failures.append(f"{name}: its section of tables/{table.file}.txt does not parse as {table.layout}")
			continue
		if going_on is not None and goes_on(table.layout, lines[1:]):
			going_on.append(table.address)
		built.append((table, name, data))
	for group, sections in files.items():
		failures += [f"tables/{group}.txt: {name} is no table of records.txt" for name in sections]
	return built


def raw_copies(out_dir):
	"""The paths of the files in raw/."""
	found, top = [], os.path.join(out_dir, "raw")
	for folder, _, names in os.walk(top):
		found += [os.path.relpath(os.path.join(folder, name), top).replace(os.sep, "/") for name in names]
	return sorted(found)


def stray_files(out_dir, runs, tables):
	"""The files in the folders of the listing's forms that are no form of it, which nothing reads."""
	used = {run_path(out_dir, family, sections) for family, sections, end in runs}
	used |= {os.path.join(out_dir, "tables", table.file + ".txt") for table in tables}
	used = {os.path.normcase(os.path.normpath(path)) for path in used}
	strays = []
	for folder in sorted(RUN_FOLDERS.values()) + ["tables", os.path.join("tiles", "listing")]:
		path = os.path.join(out_dir, folder)
		for name in sorted(os.listdir(path)) if os.path.isdir(path) else []:
			if os.path.normcase(os.path.normpath(os.path.join(path, name))) not in used:
				strays.append(f"{folder}/{name}")
	return strays


def tool_versions():
	"""[(what, version)]: the list's format, this tool's version and each module's of tools/forms (their Version
	lines), and records.txt's SHA-256 (the tables' layouts): what the forms of an extraction are made with."""
	found = [("format", str(EXTRACTED_FORMAT))]
	tools = os.path.dirname(os.path.abspath(__file__))
	for path in [os.path.abspath(__file__)] + sorted(glob.glob(os.path.join(tools, "forms", "*.py"))):
		with open(path, encoding="utf-8") as f:
			version = re.search(r"^Version:\s*(\S+)", f.read(), re.M)
		found.append((os.path.relpath(path, tools).replace(os.sep, "/"), version.group(1) if version else "none"))
	found.append(("forms/records.txt", file_sha256(os.path.join(tools, "forms", "records.txt"))))
	return found


def file_sha256(path):
	with open(path, "rb") as f:
		return hashlib.sha256(f.read()).hexdigest()


def extraction_files(folder):
	"""The paths (with /) of the files in an output folder that an extraction writes: all of them but pieces/ (the
	runtime's build, tools/data_assets.py's), the list itself and a cut extraction's folder."""
	found = []
	for top, folders, names in os.walk(folder):
		if top == folder:
			folders[:] = [name for name in folders if name not in ("pieces", EXTRACTING)]
		for name in names:
			path = os.path.relpath(os.path.join(top, name), folder).replace(os.sep, "/")
			if path not in (EXTRACTED, EXTRACTED + ".partial"):
				found.append(path)
	return sorted(found)


def read_extracted(out_dir):
	"""(the versions, {path: (size, SHA-256)}) of out_dir's extracted.txt: the files the last extraction wrote, as it
	wrote them. None when there is no list, or it cannot be read."""
	versions, files = [], {}
	try:
		with open(os.path.join(out_dir, EXTRACTED), encoding="utf-8") as f:
			for line in f:
				line = line.rstrip("\n")
				if not line or line.startswith("#"):
					continue
				kind, _, rest = line.partition(" ")
				if kind == "version":
					what, _, version = rest.rpartition(" ")
					versions.append((what, version))
				elif kind == "file":
					sha, size, path = rest.split(" ", 2)
					files[path] = (int(size), sha)
				else:
					return None
	except (OSError, ValueError):
		return None
	return (versions, files) if versions else None


def install(out_dir, staging):
	"""Moves an extraction from 'staging' into out_dir and writes extracted.txt last. A file in out_dir is only written
	over when it is as the list says it was extracted, or the same as the new one: if any is not (an edit, or a file
	with no list), it stops before it writes anything, with the names. Taking the list away first means that an
	extraction cut while it moves leaves none."""
	listed = read_extracted(out_dir)
	files = extraction_files(staging)
	kept = []
	for path in files:
		target = os.path.join(out_dir, path)
		if os.path.isdir(target):
			kept.append(f"{path} (a folder)")
		elif os.path.exists(target):
			sha = file_sha256(target)
			if not (listed and listed[1].get(path, (0, None))[1] == sha) and sha != file_sha256(os.path.join(staging, path)):
				kept.append(path)
	if kept:
		shutil.rmtree(staging)
		sys.exit(f"{len(kept)} files of {out_dir} are not as {EXTRACTED} says they were extracted"
			+ (" (there is no list)" if listed is None else "") + ": nothing was written\n" + "\n".join(kept[:20])
			+ (f"\n... and {len(kept) - 20} more" if len(kept) > 20 else ""))
	list_path = os.path.join(out_dir, EXTRACTED)
	if os.path.exists(list_path):
		os.remove(list_path)
	lines = []
	for path in files:
		target = os.path.join(out_dir, path)
		os.makedirs(os.path.dirname(target), exist_ok=True)
		os.replace(os.path.join(staging, path), target)
		lines.append(f"file {file_sha256(target)} {os.path.getsize(target)} {path}")
	shutil.rmtree(staging)
	left = sorted(set(listed[1]) - set(files)) if listed else []
	with open(list_path + ".partial", "w", encoding="utf-8", newline="\n") as f:
		f.write("# The files tools/extract_assets.py wrote, as it wrote them: the versions it made them with, then "
			"'file SHA-256 SIZE PATH'. Nothing of the dump\n")
		f.write("".join(f"version {what} {version}\n" for what, version in tool_versions()))
		f.write("".join(line + "\n" for line in lines))
	os.replace(list_path + ".partial", list_path)
	print(f"{EXTRACTED}: {len(lines)} files" + (f"; {len(left)} of the last list's are not written by this "
		"extraction, are left as they were and are in no list: " + " ".join(left[:20]) if left else ""))


# the list of the files an extraction wrote (assets/extracted.txt), its format, and the folder in the output where an
# extraction is written before it is moved in
EXTRACTED = "extracted.txt"
EXTRACTED_FORMAT = 1
EXTRACTING = ".extracting"

RUN_FOLDERS = {"script": "scripts", "text": "texts", "data": "data"}
RUN_HEADERS = {
	"script": "the listing's data as the game reads it (tools/forms/script.py), a section a label: KIND NAME, then "
		"its commands",
	"text": "the texts as PrintText prints them (tools/forms/text.py), a section a label: text NAME, then its lines",
	"data": "the listing's tables, sound groups and headers (tools/forms/data.py), a section a label: KIND NAME, then "
		"its entries",
}


def run_path(out_dir, family, sections):
	"""Where the form of a run of the listing's data is written: a text named by its first label, or for tile
	data a PNG."""
	if family == "tiles":
		return os.path.join(out_dir, "tiles", "listing", sections[0][1] + ".png")
	return os.path.join(out_dir, RUN_FOLDERS[family], sections[0][1] + ".txt")


def run_to_text(family, data, base, sections, names, sprites):
	"""The text lines of a run of the listing's data (not tiles), or None if its bytes do not fit the form."""
	if family == "script":
		return script_to_text(data, base, sections, names, sprites)
	if family == "text":
		return text_to_text(data, base, sections)
	return data_to_text(data, base, sections, names)


def run_fits(family, data, base, sections, names, sprites):
	"""Whether the bytes of a run fit its family's form (if not, the asm source stays their only form)."""
	if family == "tiles":
		return len(data) % 16 == 0 and 0 < len(data) // 16 <= 0xFFFF
	return run_to_text(family, data, base, sections, names, sprites) is not None


def run_back(family, path, base, addresses, sprite_addresses, length, refs=None):
	"""The bytes the form of a run builds back, or a str saying why it cannot; refs as the forms take it."""
	if not os.path.exists(path):
		return f"missing {path}"
	if family == "tiles":
		try:
			rows, _ = read_png_indexed(path)
		except Exception as e:
			return str(e)
		built = build_tile_data(rows, length // 16)
		return "picture of the wrong size or an index above 3" if built is None else built[2:]
	if family == "text":
		with open(path, encoding="utf-8") as f:
			built = text_from_text([line.rstrip("\r\n") for line in f])
	elif family == "data":
		built = data_from_text(read_lines(path), base, addresses, refs)
	else:
		built = script_from_text(read_lines(path), base, addresses, sprite_addresses, refs)
	return f"the {family} text does not parse" if built is None else built


def level_widths(rom, symbols):
	"""Each block layout's address mapped to its level's width in blocks, from the level headers (LvlHdr_*:
	u16 SizeX, SizeY, RingCount, then the pointers; the plane 2 layout's at 10, the plane 1 layout's at 26)."""
	widths = {}
	for address, name in symbols:
		if not name.startswith("LvlHdr_"):
			continue
		header = rom[address - CARTRIDGE_BASE:address - CARTRIDGE_BASE + 34]
		if len(header) < 34:
			continue
		size_x = struct.unpack_from("<H", header, 0)[0]
		for at in (10, 26):
			widths[struct.unpack_from("<I", header, at)[0]] = size_x
	return widths


def form_of(path):
	"""The form a file of assets.txt is kept in: tiles, map, sprite, words, objects, sequence, wav or raw; driver for
	the Z80's, which has no file of its own (its data is in records.txt's tables, its code in the C)."""
	if path == "sound/SoundDriver.bin":
		return "driver"
	if path.endswith(".til") or HEADERLESS_TILES.match(path):
		return "tiles"
	if path.endswith(".map"):
		return "map"
	if path.endswith(".spr"):
		return "sprite"
	if LEVEL_WORDS.match(path) or path in OTHER_WORDS:
		return "words"
	if path.endswith("_Objects.bin"):
		return "objects"
	if path == "sound/SegaSound.bin":
		return "wav"
	if SEQUENCES.match(path):
		return "sequence"
	return "raw"


def form_path(out_dir, form, path):
	"""Where the form of the file at path is written."""
	return os.path.normpath(_form_path(out_dir, form, path))


def _form_path(out_dir, form, path):
	"""Where the form of the file at path is written, with the path's own slashes."""
	if form == "tiles":
		return os.path.join(out_dir, "tiles", path + ".png")
	if form == "map":
		return os.path.join(out_dir, "maps", path + ".txt")
	if form == "wav":
		return os.path.join(out_dir, "sound", path + ".wav")
	if form == "raw":
		return os.path.join(out_dir, "raw", path)
	return os.path.join(out_dir, form + "s" if form in ("sprite", "sequence") else form, path + ".txt")


def tile_to_pixels(data, offset):
	"""The 8 rows of 8 pixels of the tile at offset in data (little-endian 16-bit words, K2GE's order)."""
	rows = []
	for r in range(8):
		word = struct.unpack_from("<H", data, offset + 2 * r)[0]
		rows.append([(word >> (14 - 2 * x)) & 3 for x in range(8)])
	return rows


def build_tile_png(data):
	"""The rows and count of a tile set's PNG, or None if data is not a valid tile set."""
	if len(data) < 2:
		return None
	n = struct.unpack_from("<H", data, 0)[0]
	if n < 1 or len(data) != 2 + 16 * n:
		return None
	rows = []
	tiles_per_row = min(n, 16)
	for tr in range(0, n, 16):
		pixel_rows = []
		for r in range(8):
			row_pixels = []
			for t in range(tiles_per_row):
				tile_idx = tr + t
				if tile_idx < n:
					row_pixels.extend(tile_to_pixels(data, 2 + 16 * tile_idx)[r])
				else:
					row_pixels.extend([0] * 8)
			pixel_rows.append(row_pixels)
		rows.extend(pixel_rows)
	return rows, n


def build_tile_data(rows, count):
	"""The bytes of a tile set from its PNG rows and count, or None if the picture is wrong."""
	if not rows:
		return None
	width = len(rows[0])
	if any(len(r) != width for r in rows):
		return None
	tiles_per_row = width // 8
	if width % 8 != 0:
		return None
	needed_rows = (count + tiles_per_row - 1) // tiles_per_row
	if len(rows) < needed_rows * 8:
		return None
	data = bytearray()
	data += struct.pack("<H", count)
	for i in range(count):
		tile_row = i // tiles_per_row
		tile_col = i % tiles_per_row
		base_pixel_row = tile_row * 8
		base_pixel_col = tile_col * 8
		for y in range(8):
			word = 0
			for x in range(8):
				px = rows[base_pixel_row + y][base_pixel_col + x]
				if px > 3:
					return None
				word |= px << (14 - 2 * x)
			data += struct.pack("<H", word)
	return bytes(data)


def build_map_text(data):
	"""The lines of a map's text, or None if data is not a valid map."""
	if len(data) < 4:
		return None
	w = data[0]
	h = data[1]
	offset = struct.unpack_from("<H", data, 2)[0]
	if len(data) != 4 + 2 * w * h:
		return None
	lines = [f"width {w} height {h} offset {offset:04X}"]
	for r in range(h):
		entries = []
		for c in range(w):
			entries.append("%04X" % struct.unpack_from("<H", data, 4 + 2 * (r * w + c))[0])
		lines.append(" ".join(entries))
	return lines


def build_map_data(lines):
	"""The bytes of a map from its text lines, or None if the text is wrong."""
	if not lines:
		return None
	parts = lines[0].split()
	if len(parts) != 6 or parts[0] != "width" or parts[2] != "height" or parts[4] != "offset":
		return None
	try:
		w = int(parts[1])
		h = int(parts[3])
		offset = int(parts[5], 16)
	except ValueError:
		return None
	if len(lines) != 1 + h:
		return None
	data = bytearray()
	data.append(w)
	data.append(h)
	data += struct.pack("<H", offset)
	for r in range(h):
		tokens = lines[1 + r].split()
		if len(tokens) != w:
			return None
		for token in tokens:
			try:
				data += struct.pack("<H", int(token, 16))
			except ValueError:
				return None
	return bytes(data)


def write_lines(path, lines):
	"""Write text lines to path, each ending in a newline, making its folder."""
	os.makedirs(os.path.dirname(path), exist_ok=True)
	with open(path, "w", encoding="latin-1", newline="\n") as f:
		f.write("\n".join(lines) + "\n")


def read_lines(path):
	"""The lines of a text file, without their newlines."""
	with open(path, encoding="latin-1") as f:
		return [line.rstrip("\r\n") for line in f]


def form_fits(form, path, data):
	"""Whether the bytes of a file fit the form of its kind (if not, the extraction keeps it only raw)."""
	if form == "tiles":
		if path.endswith(".til"):
			return build_tile_png(data) is not None
		return len(data) % 16 == 0 and 0 < len(data) // 16 <= 0xFFFF
	if form == "map":
		return build_map_text(data) is not None
	if form == "sprite":
		return sprite_to_text(data) is not None
	if form == "words":
		return words_to_text(data, 1) is not None
	if form == "objects":
		return objects_to_text(data) is not None
	if form == "sequence":
		return seq_to_text(data) is not None
	return form in ("wav", "driver")


def write_form(form, path, data, out_dir, widths, address, sprite_tiles, paths):
	"""Write the form of one file; returns the tile count for tiles.txt, True for any other form written,
	or None when the data does not fit its form (and only the raw copy holds it)."""
	target = form_path(out_dir, form, path)
	if form == "tiles":
		headerless = not path.endswith(".til")
		if headerless and (len(data) % 16 or not 0 < len(data) // 16 <= 0xFFFF):
			return None
		result = build_tile_png(struct.pack("<H", len(data) // 16) + data if headerless else data)
		if not result:
			return None
		os.makedirs(os.path.dirname(target), exist_ok=True)
		write_png_indexed(target, result[0], TILE_PALETTE, 4)
		return result[1]
	if form == "map":
		lines = build_map_text(data)
	elif form == "sprite":
		lines = sprite_to_text(data)
		picture = sprite_picture(data, sprite_tiles) if lines is not None and sprite_tiles else None
		if picture:
			rows, left, top = picture
			png = os.path.join(out_dir, "sprites", path + ".png")
			os.makedirs(os.path.dirname(png), exist_ok=True)
			write_png_indexed(png, rows, TILE_PALETTE, 4, transparent=0)
			lines = [f"# picture {os.path.basename(png)}: its top left pixel is at ({left}, {top})"] + lines
	elif form == "words":
		kind = re.sub(r"^.*_", "", path)[:-4]
		width = OTHER_WORDS.get(path) or WORDS_WIDTH.get(kind) or widths.get(address, 16)
		lines = words_to_text(data, width, True)
	elif form == "objects":
		lines = objects_to_text(data, paths.get(path))
	elif form == "sequence":
		lines = seq_to_text(data)
	elif form == "wav":
		os.makedirs(os.path.dirname(target), exist_ok=True)
		with open(target, "wb") as f:
			f.write(pcm_to_wav(data, SEGA_VOICE_RATE))
		return True
	else:
		return None
	if lines is None:
		return None
	write_lines(target, lines)
	return True


def level_paths(entries):
	"""Each object layout's path mapped to where its level's paths (ObjParams) are: (address, length)."""
	where = {path: (address, length) for address, length, path, _ in entries if path.endswith("_ObjParams.bin")}
	return {path.replace("_ObjParams", "_Objects"): found for path, found in where.items()}


def build_back(form, path, out_dir, tile_counts, paths, address=0, refs=None):
	"""The bytes the form of one file builds back, or a str saying why it cannot; paths is level_paths', and refs
	as the listing's forms take it, from the file's address."""
	target = form_path(out_dir, form, path)
	if form == "tiles" and path not in tile_counts:
		return "no count in tiles.txt"
	if not os.path.exists(target):
		return f"missing {target}"
	if form == "tiles":
		try:
			rows, _ = read_png_indexed(target)
		except Exception as e:
			return str(e)
		built = build_tile_data(rows, tile_counts[path])
		if built is None:
			return "picture of the wrong size or an index above 3"
		return built if path.endswith(".til") else built[2:]
	if form == "raw":
		with open(target, "rb") as f:
			return f.read()
	if form == "wav":
		with open(target, "rb") as f:
			built = wav_to_pcm(f.read())
		return "not an 8-bit mono PCM WAV" if built is None else built
	lines = read_lines(target)
	if form == "objects":
		built = objects_from_text(lines, paths.get(path), address, refs)
	else:
		built = {"map": build_map_data, "sprite": sprite_from_text, "words": words_from_text,
			"sequence": seq_from_text}[form](lines)
	return f"the {form} text does not parse" if built is None else built


def compare(failures, path, built, expected):
	"""Add a failure for path if built (bytes, or a str saying why there are none) is not expected."""
	if isinstance(built, str):
		failures.append(f"{path}: {built}")
	elif built != expected:
		for i in range(min(len(built), len(expected))):
			if built[i] != expected[i]:
				failures.append(f"{path}: byte {i} differs")
				break
		else:
			failures.append(f"{path}: length differs")


def main():
	parser = argparse.ArgumentParser(description="The cartridge's binary files cut from the dump, and the check that the edited forms build the bytes back.")
	parser.add_argument("--rom", help="the cartridge dump")
	parser.add_argument("--bios", help="the BIOS's dump")
	parser.add_argument("--assets", default=None, help="the assets list (default: the repository's assets.txt)")
	parser.add_argument("--symbols", default=None, help="the symbols (default: the repository's symbols.txt)")
	parser.add_argument("--out", default=None, help="the output folder (default: the repository's assets/)")
	parser.add_argument("--check", action="store_true", help="build back from the output and compare with the dump")
	args = parser.parse_args()

	root = _d
	rom_dir = os.path.join(root, "rom")
	if args.rom:
		rom_path = args.rom
	else:
		rom_path = find_rom(rom_dir)
		if not rom_path:
			print(f"no cartridge dump in {rom_dir} with CRC32 356F0849 or 8BD22145 and size {ROM_SIZE}", file=sys.stderr)
			sys.exit(1)
	assets_path = args.assets or os.path.join(root, "assets.txt")
	symbols_path = args.symbols or os.path.join(root, "symbols.txt")
	out_dir = args.out or os.path.join(root, "assets")

	bios_path = args.bios or find_bios(rom_dir)
	if not bios_path:
		print(f"no Neo Geo Pocket Color BIOS in {rom_dir} with CRC32 {BIOS_CRC:08X} and size {BIOS_SIZE}", file=sys.stderr)
		sys.exit(1)

	with open(rom_path, "rb") as f:
		rom = f.read()
	with open(bios_path, "rb") as f:
		bios = f.read()
	entries = read_assets(assets_path)
	symbols = read_cartridge_symbols(symbols_path)
	listing = []
	for label, target, width in LISTING_DATA:
		span = listing_data_range(symbols, label)
		if span is None:
			print(f"{label} is not in {symbols_path}", file=sys.stderr)
			sys.exit(1)
		listing.append((label, span[0], span[1] - span[0], target, width))
	label_names = {}
	for address, name in symbols:
		label_names.setdefault(address, name)
	# The names the data's pointers are written by: every symbol's, the cartridge's labels as the scripts name them.
	names = read_all_symbols(symbols_path)
	names.update(label_names)
	label_addresses = {name: address for address, name in names.items()}
	label_addresses.update({name: address for address, name in symbols})
	tables, gaps, copies, drivers = read_records()
	runs = listing_runs(rom, symbols, read_data_labels(symbols_path), names,
		[address for address, *_ in entries + gaps], tables)
	sprite_names = {address: path for address, length, path, label in entries if path.endswith(".spr")}
	sprite_addresses = {path: address for address, path in sprite_names.items()}
	paths = level_paths(entries)

	if args.check:
		tile_counts = {}
		tiles_txt_path = os.path.join(out_dir, "tiles.txt")
		if os.path.exists(tiles_txt_path):
			for line in read_lines(tiles_txt_path):
				parts = line.split()
				if len(parts) == 2:
					tile_counts[parts[0]] = int(parts[1])
		failures = []
		counts = {}
		for address, length, path, label in entries:
			offset = address - CARTRIDGE_BASE
			expected = rom[offset:offset + length]
			if len(expected) != length:
				failures.append(f"{path}: dump shorter than {length} bytes at {address:06X}")
				continue
			form = form_of(path)
			# A file whose bytes do not fit its form is kept only raw, as the extraction wrote it: decided
			# from the dump's bytes, so a form that is missing is a failure, not a fall back to the raw copy.
			if not form_fits(form, path, expected):
				form = "raw"
			counts[form] = counts.get(form, 0) + 1
			if form == "driver":
				if (address, length) not in [driver[:2] for driver in drivers]:
					failures.append(f"{path}: no z80 line of records.txt")
				continue
			compare(failures, path, build_back(form, path, out_dir, tile_counts, paths), expected)
		for label, address, length, target, width in listing:
			counts["listing"] = counts.get("listing", 0) + 1
			path = os.path.join(out_dir, target)
			built = words_from_text(read_lines(path)) if os.path.exists(path) else f"missing {path}"
			compare(failures, label, "the words text does not parse" if built is None else built,
				rom[address - CARTRIDGE_BASE:address - CARTRIDGE_BASE + length])
		for family, sections, end in runs:
			base = sections[0][0]
			expected = rom[base - CARTRIDGE_BASE:end - CARTRIDGE_BASE]
			# As for the binary files, whether a run fits its form is decided from the dump's bytes.
			if not run_fits(family, expected, base, sections, label_names, sprite_names):
				counts["listing raw"] = counts.get("listing raw", 0) + 1
				continue
			key = "listing tiles" if family == "tiles" else family  # apart from the binary files' tile sets
			counts[key] = counts.get(key, 0) + 1
			counts[key + " labels"] = counts.get(key + " labels", 0) + len(sections)
			built = run_back(family, run_path(out_dir, family, sections), base, label_addresses, sprite_addresses,
				len(expected))
			compare(failures, sections[0][1], built, expected)
		for table, name, data in tables_back(out_dir, tables, names, sprite_addresses, failures):
			counts["table"] = counts.get("table", 0) + 1
			compare(failures, name, data, dump_bytes(rom, bios, table.address, table.length))
		failures += [f"{name}: its bytes do not fit its layout"
			for name in tables_to_text(rom, bios, tables, names, sprite_names)[1]]
		failures += [f"{path}: a file no form of the listing is in" for path in stray_files(out_dir, runs, tables)]
		failures += [f"raw/{path}: a raw copy of a file that has a form" for path in raw_copies(out_dir)
			if not any(path == name and not form_fits(form_of(name), name, rom[address - CARTRIDGE_BASE:address
				- CARTRIDGE_BASE + length]) for address, length, name, _ in entries)]

		for failure in failures[:20]:
			print(failure)
		names = [("tiles", "tile sets"), ("map", "maps"), ("sprite", "sprites"), ("words", "word files"),
			("objects", "object layouts"), ("wav", "WAV"), ("sequence", "songs and effects"), ("listing", "listing data"),
			("script", "script and table runs"), ("script labels", "labels in them"), ("text", "text runs"),
			("text labels", "labels in them"), ("data", "data runs"), ("data labels", "labels in them"),
			("listing tiles", "listing tile sets"), ("listing tiles labels", "labels in them"),
			("table", "tables"), ("driver", "Z80 driver (its data in the tables, its code in none)"),
			("listing raw", "runs with no form"), ("raw", "raw")]
		unused = [table.length for table in tables if table.unused]
		print("checked: " + ", ".join(f"{counts.get(k, 0)} {name}" for k, name in names) + "; nothing reads "
			f"{len(unused)} of the tables ({sum(unused)} bytes), {sum(table.unread for table in tables)} bytes at the end "
			f"of others and {sum(length for _, length, _ in gaps)} in no form; {len(failures)} failures")
		sys.exit(1 if failures else 0)

	# (written in a folder of its own first, and moved in by install(), which never writes over an edit)
	final_dir, out_dir = out_dir, os.path.join(out_dir, EXTRACTING)
	if os.path.isdir(out_dir):
		shutil.rmtree(out_dir)
	widths = level_widths(rom, symbols)
	sprite_tiles =next((rom[a - CARTRIDGE_BASE:a - CARTRIDGE_BASE + n] for a, n, p, _ in entries
		if p == "sprites/Tiles.bin"), b"")
	tile_sets = []
	written = {}
	raw_only = []
	total_bytes = 0
	for address, length, path, label in entries:
		offset = address - CARTRIDGE_BASE
		data = rom[offset:offset + length]
		total_bytes += len(data)
		form = form_of(path)
		if form == "driver":
			continue
		result = write_form(form, path, data, out_dir, widths, address, sprite_tiles, paths)
		if result is None:
			raw_path = os.path.join(out_dir, "raw", path)
			os.makedirs(os.path.dirname(raw_path), exist_ok=True)
			with open(raw_path, "wb") as f:
				f.write(data)
			raw_only.append(path)
			continue
		written[form] = written.get(form, 0) + 1
		if form == "tiles":
			tile_sets.append((path, result))
	for label, address, length, target, width in listing:
		lines = words_to_text(rom[address - CARTRIDGE_BASE:address - CARTRIDGE_BASE + length], width, True)
		write_lines(os.path.join(out_dir, target), [f"# {label}: {length // 6} palette lines of 3 colours (0BGR), "
			"the line's palette ID after the #"] + lines)

	written_runs = {}
	for family, sections, end in runs:
		base = sections[0][0]
		data = rom[base - CARTRIDGE_BASE:end - CARTRIDGE_BASE]
		path = run_path(out_dir, family, sections)
		if family == "tiles":
			result = build_tile_png(struct.pack("<H", len(data) // 16) + data) if len(data) % 16 == 0 else None
			if not result:
				continue
			os.makedirs(os.path.dirname(path), exist_ok=True)
			write_png_indexed(path, result[0], TILE_PALETTE, 4)
		else:
			lines = run_to_text(family, data, base, sections, label_names, sprite_names)
			if lines is None:
				continue
			header = [f"# {base:06X}-{end:06X}: {RUN_HEADERS[family]}"]
			os.makedirs(os.path.dirname(path), exist_ok=True)
			with open(path, "w", encoding="utf-8" if family == "text" else "latin-1", newline="\n") as f:
				f.write("\n".join(header + lines) + "\n")
		runs_done, labels_done = written_runs.get(family, (0, 0))
		written_runs[family] = (runs_done + 1, labels_done + len(sections))

	table_files, unfit = tables_to_text(rom, bios, tables, names, sprite_names)
	for group, lines in table_files.items():
		path = os.path.join(out_dir, "tables", group + ".txt")
		os.makedirs(os.path.dirname(path), exist_ok=True)
		with open(path, "w", encoding="utf-8", newline="\n") as f:
			f.write("\n".join(lines) + "\n")

	tiles_txt_path = os.path.join(out_dir, "tiles.txt")
	os.makedirs(out_dir, exist_ok=True)
	with open(tiles_txt_path, "w", encoding="latin-1", newline="\n") as f:
		for path, n in tile_sets:
			f.write(f"{path} {n}\n")
	install(final_dir, out_dir)
	out_dir = final_dir

	print(f"tile sets as PNG: {len(tile_sets)} ({sum(n for _, n in tile_sets)} tiles)")
	print(f"maps as text: {written.get('map', 0)}")
	print(f"sprites as text: {written.get('sprite', 0)}")
	print(f"word files as text: {written.get('words', 0)}")
	print(f"object layouts as text: {written.get('objects', 0)}")
	print(f"sounds as WAV: {written.get('wav', 0)}")
	print(f"songs and effects as text: {written.get('sequence', 0)}")
	print(f"listing data as text: {len(listing)} ({', '.join(label for label, *_ in listing)})")
	for family, what in (("script", "script and table runs as text"), ("text", "text runs as text"),
			("data", "pointer table and sound data runs as text"), ("tiles", "listing tile data as PNG")):
		runs_done, labels_done = written_runs.get(family, (0, 0))
		print(f"{what}: {runs_done} of {sum(1 for f, _, _ in runs if f == family)} ({labels_done} labels)")
	print(f"tables as text: {sum(table.layout not in OTHER_FORMS for table in tables) - len(unfit)} in "
		f"{len(table_files)} files; {len(unfit)} do not fit their layout {' '.join(unfit)}".rstrip())
	for path in stray_files(out_dir, runs, tables):
		print(f"{path}: a file no form of the listing is in")
	kinds = {}
	for path in raw_only:
		kind = os.path.splitext(path)[1] or "(none)"
		kinds[kind] = kinds.get(kind, 0) + 1
	print(f"raw only: {len(raw_only)} (" + ", ".join(f"{count} {kind}" for kind, count in sorted(kinds.items())) + ")")
	print(f"bytes in all: {total_bytes}")


if __name__ == "__main__":
	main()
