"""
Name:        data_assets.py
Description: the program's data as the game's runtime loads it (assets/pieces/): built from the editable assets
             tools/extract_assets.py writes, cut into named pieces at the addresses the program has them at, and
             the check that they are the cartridge's and the BIOS's bytes
Version:     0.11.0
Created:     29-11-2026
Modified:    10-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The decompiled C reads the cartridge's and the BIOS's data by name (its tables: build/decompiled/table.c's
registry) and by the address the program works out or keeps (data_at, and its reads over the console's bus): both
through the index of the pieces (console-decomp's ngp/data_assets.h), never a dump. This writes those pieces.

Every byte comes from a form of tools/extract_assets.py: each binary file of assets.txt from its PNG, text or WAV, the
listing's palettes, scripts, texts, tables, records and tile data, and the BIOS's tables, from theirs. Of the Z80
driver (sound/SoundDriver.bin, records.txt's "z80" line) only its data is there, from its tables: the rest, its code
and its variables, is zeros, and z80_code.txt says where the dump has anything else (the bytes of the Z80's RAM, FIRST
LAST, with none of the dump's): the C has that code, and the reference's RAM is compared with zeros there.
Which bytes are the program's data: the listing's data and binary files (build/asm/cartridge_map.tsv's data and
binclude rows) below the save area, which is the flash the board keeps (3F8000-3FFFFF), but for what
tools/forms/records.txt says nothing reads; and records.txt's other tables: the BIOS's that the game reads after the
hand-over, and the few places the program takes as numbers past the end of a table, where its code is. What else
the scenarios read of the dumps (ngpref --rom-reads: build/runs/*.reads) is no data:
  - the code the program copies to the RAM (records.txt's "copied" lines), which the C has as functions;
  - the byte after a stretch of data, which a reader takes and drops (PAST_READERS): a byte of zero is there in its
    place, after every stretch, as no scenario goes through them all. Not after the numbers past a table's end:
    nothing but a wrong index reads there, and a zero would hide it;
  - in the BIOS, what it reads before it hands over to the game, and after the game turns the console off (the
    reads' files do not say when: docs/notes-rom.md has how it was found, from the C's calls).
A read of any other byte of the cartridge fails. --from-dump also writes the first and the last, and the Z80's code, as the dumps have
them, and counts them, for a C that still copies its code and goes on to the BIOS's power off, or for the driver on a
Z80 core: a step on the way, as the pieces must hold none of the program's code.

A piece starts where the data does, at every label of symbols.txt, every binary file, every table of records.txt and
every one of the registry, and takes the name there (the registry's, the label's, the one asset_names.txt gives the
file where the label is only its address, the binary file's), else the last named piece's and its offset
(SndDrvData_8F), or data_ADDRESS. A label inside a table of records.txt does not cut it.

A pointer is written by the name of what it points at, where its form names it and it is a piece's place (NAME, or
NAME+0xNN inside it) or a code place: what the address is comes from the index when the pieces are loaded. The rest
(the RAM, the registers, code with no label) are numbers.
  ref NAME...          4 bytes: the address
  ref24 NAME...        3 bytes: the address
  ref16 NAME...        2 bytes: the low word of an address in 200000-20FFFF (the sprites', Player_SprList's)
  dist16 NAME FROM     2 bytes: how far NAME is from FROM, at most FFFFh (the tables of distances from their start)
A name is NAME or NAME+0xNN. --no-refs writes every byte as hex, for a loader that only knows ref.

A piece whose reader goes on into the next one is said in follows.txt ("SECOND FIRST": SECOND comes right after
FIRST): what the forms' last lines say (tools/forms/order.py), each sequence's header and its file, the font's tiles
(one array, by the letter's code), and what tools/forms/follows.txt adds, with why. No other two pieces need to be
neighbours, but for the byte after a piece that a reader takes and drops.

Written, in --out: pieces.txt (a piece a line: NAME ADDRESS FILE) and FILE.txt by subject (a theme's tile maps,
maps_THEME; a level's files, levels_ZONE; sprites, sound, script, text, data, tiles, tables, listing, bios...): each
piece's [NAME], its bytes as hex lines and its pointers as above; code.txt (the code places the pointers name: NAME
ADDRESS); and follows.txt. All in the order of the names. They are a build of the assets for the runtime, not a form
to edit: an edited form reaches the game when this runs again.
In every mode, each form, and each section of a run built alone, has to build as many bytes as the cartridge has of
it, and no two forms may build the same byte: a failure names the form, and nothing is written.
With --exact (the stages' and the tests' builds), every byte the forms build has to be the dump's. Without it, the
pieces can have edits: tools/extract_assets.py's list of the files as it wrote them (assets/extracted.txt, of this
version of the tools) tells an edited file from a form the tools read wrong. A byte that differs from the dump is an
edit where its file is not as it was extracted, and a failure where it is. With no list, a list of other versions, a
file it has that is not there, or a file there that it does not have, nothing is written. An edit cannot change an
address of the code (but an asCall's, to another of bounds.CALLED), the sound driver's tables, or BOUND_NUMBERS. The
edits are printed and written to edits.txt beside the pieces, by file, section and place: "no edits" when the pieces
are the dump's, which --check asks for. An edit of a byte the generation took a fact from is refused: its facts.txt,
beside --table, has them, with the hashes of the C there, which have to be its files'. An edit this
accepts is not proved to be safe: an address of other data can give its reader another length, or a list with no end.
With --check, nothing is written: every byte the forms build is the dump's, and the pieces in --out are what the
forms build (the pointers worked out from their names, as the loader does), what follows what is as follows.txt
says, every table of the registry is a piece of its name at its address, every byte of the program's data has
a form, none of the save area's is in a piece, and none of a code row is, but the numbers past a table's end; it
exits 1 on any failure.
  py tools/data_assets.py [--rom FILE] [--bios FILE] [--forms assets] [--out assets/pieces] [--map FILE]
                          [--names asset_names.txt] [--table FILE] [--reads FILE...] [--from-dump] [--no-refs]
                          [--exact] [--check]
"""
import argparse
import bisect
import glob
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import extract_assets as xa  # noqa: E402
from asset_names import ADDRESSY  # noqa: E402
from forms import bounds  # noqa: E402
from forms.order import goes_on, read_follows, sections_of  # noqa: E402

BIOS_BASE = xa.BIOS_BASE
# The readers that take the byte after their data, whose value does not matter: a 3-byte address read as 4 bytes and
# cut to 3 (the animation script's jump, and the last script of boss 6's spin), and the look at the letter after a
# text's end for a voicing mark (JIS X 0201's DE and DF: --check finds that none is there).
PAST_READERS = {0x23E5C0: "as2_Jump", 0x3A519E: "Boss6_SpinSpr", 0x23EF65: "PrintText", 0x23EF6A: "PrintText"}
VOICING_MARKS = (0xDE, 0xDF)
SIZES = {"u8": 1, "s8": 1, "u16": 2, "s16": 2, "u32": 4, "s32": 4}
REGISTRY = re.compile(r'^\t\{ "(\w+)", 0x([0-9A-F]{6})u, &\w+_data \},$')
HEX_LINE = 32
SPRITES_BASE = 0x200000    # where the low words' addresses are
REF_ITEMS = {("address", 4): "ref", ("address", 3): "ref24", ("low", 2): "ref16"}
REF_SIZES = {"ref": 4, "ref24": 3, "ref16": 2, "dist16": 2}
# the numbers that give another table its bound: an edit of one would need a limit like tools/forms/bounds.py's,
# which is not written yet
BOUND_NUMBERS = ("Demo_LevelList", "SndTst_IDStart", "SndTst_IDEnd", "SndDrv_CmdData")
# beside the pieces: the edits they have, by file, section and place ("no edits" when there are none)
EDITS = "edits.txt"
# beside the C's table.c: the facts the generation took from the data (tools/decompile_program.py)
FACTS = "facts.txt"


def read_map(path):
	"""The cartridge map's rows: (start, length, kind)."""
	rows = []
	with open(path, encoding="utf-8") as f:
		for line in f:
			if line.startswith("#") or not line.strip():
				continue
			start, length, kind = line.split("\t")[:3]
			rows.append((int(start, 16), int(length), kind))
	return rows


def read_reads(paths):
	"""{byte address: the PCs that read it} of ngpref --rom-reads files."""
	found = {}
	for path in paths:
		with open(path, encoding="utf-8") as f:
			for line in f:
				if line.startswith("#") or not line.strip():
					continue
				pc, span = line.split()
				first, last = (int(value, 16) for value in span.split("-"))
				for address in range(first, last + 1):
					found.setdefault(address, set()).add(int(pc, 16))
	return found


def read_registry(path):
	"""[(name, address)] of the tables of table.c's registry (none when it has none)."""
	if not os.path.exists(path):
		return []
	with open(path, encoding="utf-8") as f:
		return [(m.group(1), int(m.group(2), 16)) for m in map(REGISTRY.match, f.read().splitlines()) if m]


def typed_sizes(path):
	"""{address: bytes} of symbols.txt's data lines with a type (TYPE or TYPE[N])."""
	sizes = {}
	with open(path, encoding="latin-1") as f:
		for line in f:
			words = line.partition("#")[0].split()
			if len(words) == 4 and words[1] == "data" and xa.SYMBOL_ADDRESS.fullmatch(words[0]):
				m = re.fullmatch(r"([us](?:8|16|32))(?:\[(\d+)\])?", words[3])
				if m:
					sizes[int(words[0], 16)] = SIZES[m.group(1)] * int(m.group(2) or 1)
	return sizes


def piece_group(path, names):
	"""The file of pieces a binary file's go to: of its name where asset_names.txt gives one (maps_title,
	levels_aerobase), else of its folder in assets.txt."""
	if path in names:
		folders = names[path][0].split("/")
		return folders[0] if folders[0] in ("music", "effects", "voices") else "_".join(folders[:2])
	return path.split("/")[0]


def build_from_forms(rom, entries, symbols, symbols_path, forms, names, themes, records, gaps, failures, where=None):
	"""What the forms build, as extract_assets.py --check builds it: ({address: byte}, {address: its subject}, the
	pointers the forms name (address, bytes, how), {(first, second)} of the places where a reader goes on from what
	starts at 'first' into what starts at 'second'). 'where', a dict, gets {address: (the form's file in 'forms',
	its section or None)}."""
	built, source, refs, follows = {}, {}, [], set()
	read_maps = {}
	where = {} if where is None else where
	tile_counts, paths = {}, xa.level_paths(entries)
	tiles_txt = os.path.join(forms, "tiles.txt")
	if os.path.exists(tiles_txt):
		for line in xa.read_lines(tiles_txt):
			parts = line.split()
			if len(parts) == 2:
				tile_counts[parts[0]] = int(parts[1])

	owner, overlaps = {}, set()

	def file_of(path):
		return os.path.relpath(path, forms).replace(os.sep, "/")

	def put(address, data, subject, length, name, file=None, section=None):
		"""The bytes of the form 'name' at its address. Each form builds as many bytes as it has in the cartridge
		('length'), and no two forms build the same byte: a failure says which, else a form of another length would
		write over the one after it with no other sign. The Z80 driver's zeros (name None) are no form: its tables
		are built over them."""
		if len(data) != length:
			failures.append(f"{name}: its form builds {len(data)} bytes, and it has {length} at {address:06X}")
		for at, byte in enumerate(data, address):
			if name is not None:
				if at in owner and (owner[at], name) not in overlaps:
					overlaps.add((owner[at], name))
					failures.append(f"{at:06X}: {name} builds it, and so does {owner[at]}")
				owner[at] = name
			built[at] = byte
			source[at] = subject
			where[at] = (file or name, section)

	def section_lengths(family, base, sections, end, data, addresses, sprite_addresses):
		"""Each section of a run built alone has its length in the cartridge, and is its part of the run: one
		command more in a section and one of the same size less in another keep the run's length, and would move
		the labels between them. Each byte of the run gets its section."""
		ends = [section[0] for section in sections[1:]] + [end]
		for (at, label, *_), stop in zip(sections, ends):
			path = xa.section_path(forms, family, themes, at)
			part = xa.theme_sections(path, family, read_runs)[label]
			if family == "text":
				alone = xa.text_from_text(part)
			elif family == "data":
				alone = xa.data_from_text(part, at, addresses, None)
			else:
				alone = xa.script_from_text(part, at, addresses, sprite_addresses, None)
			if alone is None:
				failures.append(f"{file_of(path)} [{label}]: it does not build alone")
			elif len(alone) != stop - at:
				failures.append(f"{file_of(path)} [{label}]: its form builds {len(alone)} bytes, and it has {stop - at} "
					f"at {at:06X}")
			elif bytes(alone) != bytes(data[at - base:stop - base]):
				failures.append(f"{file_of(path)} [{label}]: alone, it builds other bytes than in its run")
			for k in range(at, stop):
				if k in where:
					where[k] = (file_of(path), label)

	for address, length, path, label in entries:
		offset = address - xa.CARTRIDGE_BASE
		expected = rom[offset:offset + length]
		form = xa.form_of(path)
		if not xa.form_fits(form, path, expected):
			form = "raw"
		if form == "driver":
			put(address, bytes(length), path.split("/")[0], length, None)
			continue
		data = xa.build_back(form, path, forms, tile_counts, paths, names, read_maps, address, refs)
		if isinstance(data, str):
			failures.append(f"{path}: {data}")
			continue
		put(address, data, piece_group(path, names), length, path, file_of(xa.form_path(forms, form, path, names)),
			names.get(path, (None, None))[1])
	failures.extend(xa.stray_sections(forms, entries, names, read_maps))
	for label, target, width in xa.LISTING_DATA:
		span = xa.listing_data_range(symbols, label)
		data = xa.words_from_text(xa.read_lines(os.path.join(forms, target)))
		if span is None or data is None:
			failures.append(f"{label}: its form does not build")
			continue
		put(span[0], data, "listing", span[1] - span[0], label, target, label)
	label_names = {}
	for address, name in symbols:
		label_names.setdefault(address, name)
	pointed = xa.read_all_symbols(symbols_path)
	pointed.update(label_names)
	label_addresses = {name: address for address, name in pointed.items()}
	label_addresses.update({name: address for address, name in symbols})
	sprites = xa.sprite_names(entries, names)
	sprite_addresses = {name: address for address, name in sprites.items()}
	runs = xa.listing_runs(rom, symbols, xa.read_data_labels(symbols_path), pointed,
		[address for address, *_ in entries + gaps], records)
	read_runs, script_files = {}, set()
	for family, sections, end in runs:
		base = sections[0][0]
		expected = rom[base - xa.CARTRIDGE_BASE:end - xa.CARTRIDGE_BASE]
		if not xa.run_fits(family, expected, base, sections, label_names, sprites):
			continue
		if family == "tiles":
			source_of = path = xa.run_path(forms, family, sections)
		else:
			source_of = xa.run_lines(forms, family, sections, themes, read_runs)
			path = xa.section_path(forms, family, themes, base)
		data = xa.run_back(family, source_of, base, label_addresses, sprite_addresses, len(expected), refs)
		if isinstance(data, str):
			failures.append(f"{sections[0][1]}: {data}")
			continue
		put(base, data, family, len(expected), sections[0][1], file_of(path))
		if family != "tiles":
			section_lengths(family, base, sections, end, data, label_addresses, sprite_addresses)
		if family == "script":
			script_files.update(xa.section_path(forms, family, themes, address) for address, _, _ in sections)
		ends = [section[0] for section in sections[1:]] + [end]
		if family == "tiles":
			follows.update((section[0], after) for section, after in zip(sections, ends[:-1]))
			continue
		for section, after, (kind, _, lines) in zip(sections, ends, sections_of(source_of)):
			if kind == "seq" or goes_on(kind, lines):
				follows.add((section[0], after))
	failures.extend(xa.stray_run_sections(forms, runs, themes, read_runs))
	for path in sorted(script_files):
		failures.extend(bounds.check_script(file_of(path), xa.read_lines(path), label_addresses))
	going_on = []
	for table, name, data in xa.tables_back(forms, records, pointed, sprite_addresses, failures, refs, going_on):
		put(table.address, data, "tables" if table.address < BIOS_BASE else "bios", table.length, name,
			f"tables/{table.file}.txt", name)
		if table.address in going_on:
			follows.add((table.address, table.address + table.length))
	return built, source, refs, follows


def worked_out(words, places):
	"""The bytes of a pointer item of the pieces, from its words and {name: address}, as the loader works them out; or
	None."""
	def address(word):
		name, plus, offset = word.partition("+")
		return places[name] + int(offset or "0", 16) if name in places else None

	kind, names = words[0], [address(word) for word in words[1:]]
	if None in names or not names or (kind == "dist16" and len(names) != 2):
		return None
	if kind == "dist16":
		names = [names[0] - names[1]]
	elif kind == "ref16":
		names = [name - SPRITES_BASE for name in names]
	limit = 1 << 8 * REF_SIZES[kind]
	if not all(0 <= name < limit for name in names):
		return None
	return b"".join(name.to_bytes(REF_SIZES[kind], "little") for name in names)


def cut(addresses, starts, named, first_name):
	"""The pieces of the sorted 'addresses': (address, length, name), a piece starting where the addresses do and
	at every address of 'starts', named by named() or after the last named piece (first_name() at a gap)."""
	pieces, used = [], {}
	last_name, last_start = None, 0
	previous = None
	for address in addresses:
		if previous is not None and address == previous + 1 and address not in starts:
			pieces[-1][1] += 1
			previous = address
			continue
		name = named(address)
		if name is not None:
			last_name, last_start = name, address
		elif last_name is not None and previous is not None and address == previous + 1:
			name = f"{last_name}_{address - last_start:X}"
		else:
			name = first_name(address, last_name, last_start)
		if name in used:
			used[name] += 1
			name = f"{name}_{used[name]}"
		else:
			used[name] = 1
		pieces.append([address, 1, name])
		previous = address
	return [tuple(piece) for piece in pieces]


def main():
	parser = argparse.ArgumentParser(description="The program's data as the game loads it, from the assets.")
	parser.add_argument("--rom")
	parser.add_argument("--bios")
	parser.add_argument("--assets", default=os.path.join(ROOT, "assets.txt"))
	parser.add_argument("--symbols", default=os.path.join(ROOT, "symbols.txt"))
	parser.add_argument("--forms", default=os.path.join(ROOT, "assets"))
	parser.add_argument("--names", default=os.path.join(ROOT, xa.NAMES))
	parser.add_argument("--map", default=os.path.join(ROOT, "build", "asm", "cartridge_map.tsv"))
	parser.add_argument("--table", default=os.path.join(ROOT, "build", "decompiled", "table.c"))
	parser.add_argument("--reads", nargs="*", default=sorted(glob.glob(os.path.join(ROOT, "build", "runs", "*.reads"))))
	parser.add_argument("--out", default=os.path.join(ROOT, "assets", "pieces"))
	parser.add_argument("--from-dump", action="store_true", help="also what a C that still copies its code to the RAM "
		"and goes on to the BIOS's power off reads, as the dumps have it")
	parser.add_argument("--no-refs", action="store_true", help="every byte as hex, for a loader that only knows ref")
	parser.add_argument("--check", action="store_true")
	parser.add_argument("--exact", action="store_true", help="every byte the forms build has to be the dump's: no "
		"edits (the stages' and the tests' builds)")
	args = parser.parse_args()
	exact = args.exact or args.check

	rom_path = args.rom or xa.find_rom(os.path.join(ROOT, "rom"))
	if not rom_path:
		sys.exit("no cartridge dump in rom/ (Sonic Pocket Adventure, World)")
	bios_path = args.bios or xa.find_bios(os.path.join(ROOT, "rom"))
	if not bios_path:
		sys.exit("no BIOS dump in rom/ (Neo Geo Pocket Color)")
	with open(rom_path, "rb") as f:
		rom = f.read()
	with open(bios_path, "rb") as f:
		bios = f.read()
	entries = xa.read_assets(args.assets)
	asset_names = xa.read_asset_names(args.names)
	themes = xa.read_themes(args.names)
	symbols = xa.read_cartridge_symbols(args.symbols)
	records, gaps, copies, drivers = xa.read_records()
	failures = []
	# the list of the files as the extraction wrote them (extract_assets.py's extracted.txt): what tells an edit from a
	# form the tools read wrong. Without --exact, a file that is not as it was extracted is an edit
	listed, changed = xa.read_extracted(args.forms), set()
	if listed is None:
		if not exact:
			failures.append(f"{os.path.join(args.forms, xa.EXTRACTED)}: there is no list of the files as they were "
				"extracted")
		list_check = "none (there is no list)"
	else:
		then, now = dict(listed[0]), dict(xa.tool_versions(args.names))
		for what in sorted(set(then) | set(now)):
			if then.get(what) != now.get(what):
				line = f"{xa.EXTRACTED}: {what} {then.get(what, 'none')} when the files were extracted, {now.get(what, 'none')} now"
				(print if exact else failures.append)(line)
		present = set(xa.extraction_files(args.forms))
		for path in sorted(set(listed[1]) - present):
			failures.append(f"{path}: the list of the extraction has it, and it is not there")
		for path in sorted(present - set(listed[1])):
			failures.append(f"{path}: a file the list of the extraction does not have")
		changed = {path for path in present & set(listed[1])
			if xa.file_sha256(os.path.join(args.forms, path)) != listed[1][path][1]}
		list_check = f"{len(listed[1])} files, {len(changed)} not as they were extracted"
	origin = {}
	built, source, refs, follows = build_from_forms(rom, entries, symbols, args.symbols, args.forms, asset_names,
		themes, records, gaps, failures, origin)
	failures.extend(bounds.check_bytes(built, source))

	def dumped(address):
		return xa.dump_bytes(rom, bios, address, 1)[0]

	# the Z80's driver: what is in no table of it is zeros, where the dump has its code or a zero
	z80 = {at for address, length, _ in drivers for at in range(address, address + length)}
	for table in records:
		z80.difference_update(range(table.address, table.address + table.length))
	z80_code = {at for at in z80 if dumped(at)}
	# what differs from the dump: with --exact (and --check), a failure; else an edit where its file is not as it was
	# extracted, and a form the tools read wrong where it is: {file: {section: [addresses]}}
	edits = {}
	for address in sorted(set(built) - z80):
		if built[address] != dumped(address):
			file, section = origin.get(address, (source[address], None))
			if not exact and file in changed:
				edits.setdefault(file, {}).setdefault(section, []).append(address)
				continue
			failures.append(f"{address:06X}: the form of {source[address]} builds {built[address]:02X}, the dump has "
				f"{dumped(address):02X}" + ("" if exact else f" ({file} is as it was extracted: the form is read wrong)"))

	# the program's data
	rows = read_map(args.map)
	reads = read_reads(args.reads)
	registry = read_registry(args.table)
	sizes = typed_sizes(args.symbols)
	code, data, unread = set(), set(), set()
	for address, length, _ in gaps:
		unread.update(range(address, address + length))
	for table in records:
		(unread if table.unused else data).update(range(table.address, table.address + table.length))
	for start, length, kind in rows:
		if kind in ("data", "binclude"):
			data.update(at for at in range(start, start + length) if at < xa.SAVE_AREA and at not in unread)
		else:
			code.update(range(start, start + length))
	for name, address in registry:
		data.update(range(address, address + sizes.get(address, 1)))
	past = {at for at in data if at in code}
	copied = {at for address, length, _ in copies for at in range(address, address + length)}
	after = {at + 1 for at in data - past if at < xa.SAVE_AREA} - data - {xa.SAVE_AREA}
	boot = set()
	for at in sorted(reads):
		if at in data or at in copied or xa.SAVE_AREA <= at < xa.CARTRIDGE_BASE + xa.ROM_SIZE:
			continue
		if at >= BIOS_BASE:
			boot.add(at)
		elif xa.CARTRIDGE_BASE <= at < xa.SAVE_AREA and not (at in after and reads[at] <= set(PAST_READERS)):
			failures.append(f"{at:06X}: a scenario reads it ({', '.join(f'{pc:06X}' for pc in sorted(reads[at]))}), and "
				"it is no data of the program's")
	for at in sorted(data - set(built)):
		failures.append(f"{at:06X}: no form")
	data &= set(built)
	for at in sorted(after):
		if built.get(at - 1) == 0 and dumped(at) in VOICING_MARKS and source[at - 1] == "text":
			failures.append(f"{at:06X}: a voicing mark after a text")
	formed = len(data - z80_code)
	from_dump = set()
	if args.from_dump:
		from_dump = ((copied | boot) - data) | z80_code
		for at in from_dump:
			built[at] = dumped(at)
			source.setdefault(at, "bios" if at >= BIOS_BASE else "dump")
		data |= from_dump
	after -= from_dump
	for at in after:
		built[at] = 0
	source.update({at: source.get(at - 1, "") for at in sorted(after)})
	data |= after

	# the pieces
	tables = {address: name for name, address in registry}
	labels = {}
	for address, name in symbols:
		labels.setdefault(address, name)
	called = xa.table_names(records, xa.read_all_symbols(args.symbols))
	files = {address: label for address, length, path, label in entries}
	# the name of a file whose label is only its address: its name of asset_names.txt
	asset_labels = {}
	for address, length, path, label in entries:
		if path in asset_names and ADDRESSY.match(labels.get(address, label)):
			file, section = asset_names[path]
			asset_labels[address] = section or file.rsplit("/", 1)[1]
	inside = {at for table in records for at in range(table.address + 1, table.address + table.length)}
	starts = (set(tables) | ((set(labels) | set(files)) - inside) | set(called)) - after

	def named(address):
		return (tables.get(address) or asset_labels.get(address) or labels.get(address) or files.get(address)
			or called.get(address))

	def first_name(address, last_name, last_start):
		return f"bios_{address:06X}" if address >= BIOS_BASE else f"data_{address:06X}"

	pieces = cut(sorted(data), starts, named, first_name)

	def bytes_of(address, length):
		return bytes(built[at] for at in range(address, address + length))

	def group_of(address):
		return source[address]

	# the pointers: each one's place by name
	first = [address for address, _, _ in pieces]
	piece_names = {address: name for address, _, name in pieces}
	all_names = xa.read_all_symbols(args.symbols)
	all_names.update(labels)
	code_places = {}

	def place(address):
		"""What is at an address, by name: a piece's place or a code place, or None."""
		k = bisect.bisect_right(first, address) - 1
		if address in data and address not in after:
			start = first[k]
			return piece_names[start] + (f"+0x{address - start:X}" if address > start else "")
		if address in all_names and (address in code or address >= BIOS_BASE):
			code_places[all_names[address]] = address
			return all_names[address]
		return None

	items, numbers = {}, 0
	for at, size, how in [] if args.no_refs else refs:
		value = sum(built[at + k] << 8 * k for k in range(size) if at + k in built)
		where = first[bisect.bisect_right(first, at) - 1]
		if at not in data or first[bisect.bisect_right(first, at + size - 1) - 1] != where:
			if at in data:
				failures.append(f"{at:06X}: a pointer in two pieces")
			continue
		if isinstance(how, int):
			target, base = place(how + value), place(how)
			items[at] = (size, f"dist16 {target} {base}") if target and base else None
		else:
			target = place(value + SPRITES_BASE if how == "low" else value)
			items[at] = (size, f"{REF_ITEMS[how, size]} {target}") if target else None
		if items[at] is None:
			del items[at]
			numbers += 1
	for name in set(code_places) & set(piece_names.values()):
		failures.append(f"{name}: a code place and a piece")

	# what an edit cannot change in this version, each with its place: an address of the code (the C's cases and rows
	# come from the dump's data; an asCall may go to any of bounds.CALLED, as they all have a case), the sound driver's
	# tables (its C is made from them), and the numbers that give another table its bound (BOUND_NUMBERS)
	edited = {at: (file, section) for file, sections in edits.items() for section, ats in sections.items() for at in ats}

	def edit_place(at):
		file, section = edited[at]
		return f"{at:06X} ({file}" + (f" [{section}]" if section is not None else "") + ")"

	def is_code(address):
		return address in code or address >= BIOS_BASE

	for at, size, how in refs if edited else []:
		changed_at = next((k for k in range(at, at + size) if k in edited), None)
		if changed_at is None or isinstance(how, int) or how == "low":
			continue
		before = sum(dumped(at + k) << 8 * k for k in range(size))
		now = sum(built.get(at + k, 0) << 8 * k for k in range(size))
		if (is_code(before) or is_code(now)) and not (before in bounds.CALLED and now in bounds.CALLED):
			failures.append(f"{edit_place(changed_at)}: an address of the code cannot be edited "
				f"({all_names.get(before, f'{before:06X}')} to {all_names.get(now, f'{now:06X}')})")
	driver_bytes = {at for address, length, _ in drivers for at in range(address, address + length)}
	bound_names = {name: address for address, name in labels.items() if name in BOUND_NUMBERS}
	bound_bytes = {at: name for address, length, name in pieces if name in bound_names.keys()
		for at in range(address, address + length)}
	for at in sorted(edited):
		if at in driver_bytes:
			failures.append(f"{edit_place(at)}: the sound driver's tables cannot be edited: its C is made from them")
		elif at in bound_bytes:
			failures.append(f"{edit_place(at)}: {bound_bytes[at]} gives another table its bound, and cannot be edited yet")
	# the facts the generation took from the data (its facts.txt, beside the C's table.c): an edit of any of their bytes
	# is refused, and the C's hashes in it say that it is the list of the C beside it
	facts_check = "not needed (--exact)"
	if not exact:
		facts, why = read_facts(os.path.dirname(os.path.abspath(args.table)))
		if facts is None:
			failures.append(why)
			facts_check = "none"
		else:
			for at in sorted(edited):
				if at in facts:
					failures.append(f"{edit_place(at)}: the generation takes a fact from it ({facts[at]})")
			facts_check = f"{len(facts)} bytes, of the C beside it"

	# (the driver's pieces are one copy to the Z80's RAM)
	for address, length, _ in drivers:
		inner = [start for start, _, _ in pieces if address <= start < address + length]
		follows.update(zip(inner, inner[1:]))

	# what goes on into what
	ends = {address + length: name for address, length, name in pieces}
	going = {}
	for first_at, second_at, _ in read_follows():
		follows.add((first_at, second_at))
	for first_at, second_at in sorted(follows):
		if first_at in unread:
			continue
		if second_at not in piece_names or second_at not in ends or not any(
				address <= first_at < address + length and address + length == second_at for address, length, _ in pieces):
			failures.append(f"{first_at:06X}: {second_at:06X} does not come right after it")
			continue
		going[piece_names[second_at]] = ends[second_at]

	# the edits, never in silence: printed, and in edits.txt beside the pieces
	for name in BOUND_NUMBERS:
		if name not in piece_names.values():
			failures.append(f"{name}: no piece of that name (BOUND_NUMBERS)")
	report = edit_report(edits, changed)
	print("\n".join(report[:21]) + (f"\n... and {len(report) - 21} more lines" if len(report) > 21 else ""))
	print("checks: the lengths of the forms and of their sections, the bytes two forms build, the indexes (bounds.py), "
		+ ("every byte against the dump" if exact else "the bytes of the files as they were extracted against the dump, "
		"and what an edit cannot change (the code's addresses, the sound driver's tables, BOUND_NUMBERS)")
		+ f"; the list of the extraction: {list_check}; the generation's facts: {facts_check}")
	if not failures:
		raw = sum(length for _, length, path, _ in entries if xa.form_of(path) == "raw")
		print(f"{formed} bytes from the forms, {raw} of them raw and {len(past)} numbers past a table's end; "
			f"{len(after)} of zero after the data; {len(from_dump)} from the dumps. Left out: "
			f"{len(z80_code - from_dump)} of the Z80's code (zeros), {len(copied - from_dump)} of code copied to the RAM, "
			f"{len(unread)} nothing reads, and {len(boot - from_dump)} of the BIOS's the scenarios read outside the game")
	z80_lines = []
	for at in sorted(z80_code - from_dump):
		at -= drivers[0][0]
		if z80_lines and z80_lines[-1][1] == at - 1:
			z80_lines[-1][1] = at
		else:
			z80_lines.append([at, at])
	z80_lines = [(f"{start:04X}", f"{last:04X}") for start, last in z80_lines]
	if args.check:
		print_pointers(items, numbers, code_places, going)
		if read_edits(os.path.join(args.out, EDITS)) != "no edits":
			failures.append(f"{EDITS}: it does not say \"no edits\"")
		if read_pairs(os.path.join(args.out, "z80_code.txt"), failures) != z80_lines:
			failures.append("z80_code.txt: not where the driver's code is")
		check(args, pieces, registry, bytes_of, dumped, after | (z80_code - from_dump),
			(code - past - copied) if args.from_dump else code - past, code_places, going, failures)
		return
	if failures:
		print("\n".join(failures[:20]))
		sys.exit(f"{len(failures)} failures: nothing written")
	os.makedirs(args.out, exist_ok=True)
	for old in glob.glob(os.path.join(args.out, "*.txt")):
		os.remove(old)
	# in the order of their names: none of the cartridge's layout in the files
	ordered = sorted(pieces, key=lambda piece: xa.natural(piece[2]))
	groups = {}
	for address, length, name in ordered:
		groups.setdefault(group_of(address), []).append((address, length, name))
	with open(os.path.join(args.out, "pieces.txt"), "w", encoding="utf-8", newline="\n") as f:
		f.write("# The program's data as the game loads it (console-decomp's ngp/data_assets.h), built by\n"
			"# tools/data_assets.py from the assets: a piece a line, NAME ADDRESS FILE (the address the program has it\n"
			"# at, its identity). A build for the runtime, not a form to edit.\n")
		for address, length, name in ordered:
			f.write(f"{name} {address:06X} {group_of(address)}\n")
	for group, members in sorted(groups.items()):
		with open(os.path.join(args.out, group + ".txt"), "w", encoding="utf-8", newline="\n") as f:
			f.write(f"# {group}: the pieces' bytes (tools/data_assets.py), a section a piece\n")
			for address, length, name in members:
				f.write(f"[{name}]\n")
				at, end = address, address + length
				while at < end:
					if at in items:
						size, item = items[at]
						f.write(item + "\n")
						at += size
						continue
					stop = next((k for k in range(at, min(at + HEX_LINE, end)) if k in items), min(at + HEX_LINE, end))
					f.write("hex " + bytes_of(at, stop - at).hex().upper() + "\n")
					at = stop
	with open(os.path.join(args.out, "code.txt"), "w", encoding="utf-8", newline="\n") as f:
		f.write("# the code places the pieces' pointers name: NAME ADDRESS\n")
		for name, address in sorted(code_places.items(), key=lambda item: xa.natural(item[0])):
			f.write(f"{name} {address:06X}\n")
	with open(os.path.join(args.out, "follows.txt"), "w", encoding="utf-8", newline="\n") as f:
		f.write("# the pieces a reader goes on into from the one before: SECOND FIRST (SECOND comes right after FIRST)\n")
		for second, before in sorted(going.items(), key=lambda item: xa.natural(item[0])):
			f.write(f"{second} {before}\n")
	with open(os.path.join(args.out, "z80_code.txt"), "w", encoding="utf-8", newline="\n") as f:
		f.write("# where the Z80's RAM has the driver's code, which the pieces have as zeros: FIRST LAST\n")
		for start, last in z80_lines:
			f.write(f"{start} {last}\n")
	with open(os.path.join(args.out, EDITS), "w", encoding="utf-8", newline="\n") as f:
		f.write("# the edits these pieces have (tools/data_assets.py): what differs from the dump, by the form's file and section,\n"
			"# with its places; \"no edits\" when the pieces are the dump's. Names, places and counts, no value\n")
		f.write("".join(line + "\n" for line in report))
	print_pointers(items, numbers, code_places, going)
	for group, members in sorted(groups.items()):
		print(f"{group}: {len(members)} pieces, {sum(length for _, length, _ in members)} bytes")
	print(f"pieces: {len(pieces)}, {sum(length for _, length, _ in pieces)} bytes")


def edit_report(edits, changed):
	"""The lines of edits.txt: "no edits" when no byte differs from the dump, else "edits: F files, S sections, B
	bytes", then a line a section with bytes that differ (FILE [SECTION]: N bytes at PLACES), and a line a file that is
	not as it was extracted and builds the dump's bytes (an edit of 0 bytes, a comment for example)."""
	lines = []
	for file in sorted(changed | set(edits)):
		sections = edits.get(file, {})
		if not sections:
			lines.append(f"{file}: not as it was extracted, and it builds the dump's bytes")
		for section in sorted(sections, key=lambda name: min(sections[name])):
			ats, spans, start = sections[section], [], None
			for k, at in enumerate(ats):
				start = at if start is None else start
				if k + 1 == len(ats) or ats[k + 1] != at + 1:
					spans.append(f"{start:06X}" if start == at else f"{start:06X}-{at:06X}")
					start = None
			lines.append(file + (f" [{section}]" if section is not None else "") + f": {len(ats)} bytes at "
				+ " ".join(spans))
	count = sum(len(ats) for sections in edits.values() for ats in sections.values())
	head = "no edits" if not edits else (f"edits: {len(edits)} files, {sum(map(len, edits.values()))} sections, "
		f"{count} bytes")
	return [head] + lines


def read_facts(folder):
	"""({address: what} of the bytes of the data the generation took a fact from, None) from 'folder's facts.txt
	(tools/decompile_program.py's, beside table.c), or (None, why) when there is none, it has a line it does not know,
	or the C's files there are not the ones of its hashes (its .c files, table.c among them, and program.h, their line
	ends made LF,
	and 'all' over 'NAME SHA-256' lines in the order of their names)."""
	path = os.path.join(folder, FACTS)
	if not os.path.exists(path):
		return None, f"{path}: there is no list of the facts the generation took from the data"
	hashes, facts = {}, {}
	for line in xa.read_lines(path):
		words = line.split()
		if not words or line.startswith("#"):
			continue
		if words[0] == "hash" and len(words) == 3:
			hashes[words[1]] = words[2]
		elif words[0] in ("read", "code") and len(words) >= 4:
			what = ("read by " if words[0] == "read" else "") + " ".join(words[3:])
			for at in range(int(words[1], 16), int(words[1], 16) + int(words[2])):
				facts.setdefault(at, what)
		else:
			return None, f"{path}: a line it does not know: {line}"
	names = sorted(os.path.basename(name) for name in glob.glob(os.path.join(folder, "*.c"))) + ["program.h"]
	if sorted(set(hashes) - {"all"}) != sorted(names):
		return None, f"{path}: the C's files in {folder} are not the ones it has the hashes of"
	lines = []
	for name in sorted(names):
		with open(os.path.join(folder, name), "rb") as f:
			lines.append((name, hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()))
	for name, sha in lines:
		if hashes[name] != sha:
			return None, f"{os.path.join(folder, name)}: not the C that {FACTS} goes with"
	if hashes.get("all") != hashlib.sha256("".join(f"{name} {sha}\n" for name, sha in lines).encode()).hexdigest():
		return None, f"{path}: its hash of all of the C is not the one of its files"
	return facts, None


def read_edits(path):
	"""The first line of an edits.txt that is not a comment ("no edits", or its count), or None."""
	if not os.path.exists(path):
		return None
	return next((line for line in xa.read_lines(path) if line.strip() and not line.startswith("#")), None)


def print_pointers(items, numbers, code_places, going):
	kinds = {}
	for _, item in items.values():
		kinds[item.split()[0]] = kinds.get(item.split()[0], 0) + 1
	print("pointers by name: " + ", ".join(f"{count} {kind}" for kind, count in sorted(kinds.items())) + f" ({numbers} "
		f"the forms name are numbers: what they point at is no piece or code place), {len(code_places)} code places; "
		f"{len(going)} pieces that follow another")


def check(args, pieces, registry, bytes_of, dumped, after, code, code_places, going, failures):
	"""The pieces in --out against what the forms build and the dumps hold ('after' the bytes of zero after the
	data), with none of the program's 'code'."""
	places = dict(read_pairs(os.path.join(args.out, "code.txt"), failures, 16))
	if places != code_places and not args.no_refs:
		failures.append("code.txt: not the code places the pointers name")
	if sorted(read_pairs(os.path.join(args.out, "follows.txt"), failures)) != sorted(going.items()):
		failures.append("follows.txt: not what goes on into what")
	written, sections = {}, {}
	index = os.path.join(args.out, "pieces.txt")
	if not os.path.exists(index):
		failures.append(f"{index}: missing")
	else:
		for line in xa.read_lines(index):
			words = line.split()
			if len(words) == 3:
				written[words[0]] = (int(words[1], 16), words[2])
				places.setdefault(words[0], int(words[1], 16))
		for group in sorted({group for _, group in written.values()}):
			path = os.path.join(args.out, group + ".txt")
			if not os.path.exists(path):
				failures.append(f"{path}: missing")
				continue
			current = None
			for line in xa.read_lines(path):
				if line.startswith("["):
					current = line[1:line.index("]")]
					sections[current] = bytearray()
				elif line.startswith("hex ") and current is not None:
					try:
						sections[current] += bytes.fromhex(line[4:].strip())
					except ValueError:
						failures.append(f"{group}.txt [{current}]: not hex")
				elif line.split(" ")[0] in REF_SIZES and current is not None:
					pointed = worked_out(line.split(), places)
					if pointed is None:
						failures.append(f"{group}.txt [{current}]: {line}: no such place, or too far")
					else:
						sections[current] += pointed
	covered = 0
	for address, length, name in pieces:
		if written.get(name, (None,))[0] != address:
			failures.append(f"{name}: no piece at {address:06X} in {index}")
			continue
		got = bytes(sections.get(name, b""))
		dump = bytes(0 if at in after else dumped(at) for at in range(address, address + length))
		if got != bytes_of(address, length) or got != dump:
			failures.append(f"{name} at {address:06X}: not what the forms build and the dump holds")
		if any(at in code and at not in after for at in range(address, address + length)):
			failures.append(f"{name} at {address:06X}: code of the program")
		covered += length
	for name in sorted(set(written) - {name for _, _, name in pieces}):
		failures.append(f"{name}: a piece the data does not have")
	for name, address in registry:
		if written.get(name, (None,))[0] != address:
			failures.append(f"the table {name} is no piece at {address:06X}")
	for name, (address, _) in written.items():
		if xa.SAVE_AREA <= address < 0x400000:
			failures.append(f"{name}: in the save area")
	for failure in failures[:20]:
		print(failure)
	print(f"checked: {len(pieces)} pieces, {covered} bytes; {len(failures)} failures")
	sys.exit(1 if failures else 0)


def read_pairs(path, failures, base=None):
	"""The lines of a file of two words (the second a number in 'base', where it is given); none, and a failure, when
	there is no such file."""
	if not os.path.exists(path):
		failures.append(f"{path}: missing")
		return []
	pairs = [line.split() for line in xa.read_lines(path) if line.strip() and not line.startswith("#")]
	return [(first, int(second, base) if base else second) for first, second in pairs]


if __name__ == "__main__":
	main()
