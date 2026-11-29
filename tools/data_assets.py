"""
Name:        data_assets.py
Description: the program's data as the game's runtime loads it (assets/pieces/): built from the editable assets
             tools/extract_assets.py writes, cut into named pieces at the addresses the program has them at, and
             the check that they are the cartridge's and the BIOS's bytes
Version:     0.1.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The decompiled C reads the cartridge's and the BIOS's data by name (its tables: build/decompiled/table.c's
registry) and by the address the program works out or keeps (data_at, and its reads over the console's bus): both
through the index of the pieces (console-decomp's ngp/data_assets.h), never a dump. This writes those pieces.

The cartridge's bytes come from the forms (tools/extract_assets.py's: each binary file of assets.txt from its PNG,
text or WAV, the listing's palettes, scripts, texts, tables and tile data from theirs), and where the listing's data
has no form yet, from the dump (counted). Which bytes are the program's data: the listing's data and binary files
(build/asm/cartridge_map.tsv's data and binclude rows) below the save area, which is the flash the board keeps
(3F8000-3FFFFF); in the BIOS, which has no listing, the system calls' table and the vectors (FFFE00-FFFFFF), the
bytes ngpref --rom-reads saw read as data in the scenarios run (build/runs/*.reads), and the registry's tables;
and any byte of a code row the reads saw read as data. A piece starts where the data does, at every label of
symbols.txt, every binary file and every table of the registry, and takes the name there (the table's, the label's,
the binary file's), else the last named piece's and its offset (SndDrvData_8F), or in the BIOS bios_ADDRESS.

Written, in --out: pieces.txt (a piece a line: NAME ADDRESS FILE) and FILE.txt by subject (sprites, art, level,
sound, script, text, data, tiles, listing, bios): each piece's [NAME] and its bytes as hex lines. They are a build of
the assets for the runtime, not a form to edit: an edited form reaches the game when this runs again.
With --check, nothing is written: every byte the forms build is the dump's, and the pieces in --out are what the
forms build (the BIOS's: its dump's), every table of the registry is a piece of its name at its address, every byte
of the program's data is in a piece and none of the save area is; it exits 1 on any failure.
  py tools/data_assets.py [--rom FILE] [--bios FILE] [--forms assets] [--out assets/pieces] [--table FILE]
                          [--reads FILE...] [--check]
"""
import argparse
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import extract_assets as xa  # noqa: E402

BIOS_BASE = 0xFF0000
BIOS_TABLES = ((0xFFFE00, "BiosCallTable"), (0xFFFF00, "BiosVectors"))    # the system calls', the vectors
SIZES = {"u8": 1, "s8": 1, "u16": 2, "s16": 2, "u32": 4, "s32": 4}
REGISTRY = re.compile(r'^\t\{ "(\w+)", 0x([0-9A-F]{6})u, &\w+_data \},$')
HEX_LINE = 32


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
	"""Every byte address ngpref --rom-reads files list."""
	found = set()
	for path in paths:
		with open(path, encoding="utf-8") as f:
			for line in f:
				if line.startswith("#") or not line.strip():
					continue
				first, last = (int(value, 16) for value in line.split()[1].split("-"))
				found.update(range(first, last + 1))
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
			if len(words) == 4 and words[1] == "data":
				m = re.fullmatch(r"([us](?:8|16|32))(?:\[(\d+)\])?", words[3])
				if m:
					sizes[int(words[0], 16)] = SIZES[m.group(1)] * int(m.group(2) or 1)
	return sizes


def build_from_forms(rom, entries, symbols, symbols_path, forms, failures):
	"""The cartridge's bytes as the forms build them: (built, source), source[offset] the subject of each byte
	('' where no form put it), as extract_assets.py --check builds them."""
	built = bytearray(len(rom))
	source = [""] * len(rom)
	tile_counts = {}
	tiles_txt = os.path.join(forms, "tiles.txt")
	if os.path.exists(tiles_txt):
		for line in xa.read_lines(tiles_txt):
			parts = line.split()
			if len(parts) == 2:
				tile_counts[parts[0]] = int(parts[1])

	def put(address, data, subject):
		offset = address - xa.CARTRIDGE_BASE
		built[offset:offset + len(data)] = data
		for at in range(offset, offset + len(data)):
			source[at] = subject

	for address, length, path, label in entries:
		offset = address - xa.CARTRIDGE_BASE
		expected = rom[offset:offset + length]
		form = xa.form_of(path)
		if not xa.form_fits(form, path, expected):
			form = "raw"
		data = xa.build_back(form, path, forms, tile_counts)
		if isinstance(data, str):
			failures.append(f"{path}: {data}")
			continue
		put(address, data, path.split("/")[0])
	for label, target, width in xa.LISTING_DATA:
		span = xa.listing_data_range(symbols, label)
		data = xa.words_from_text(xa.read_lines(os.path.join(forms, target)))
		if span is None or data is None:
			failures.append(f"{label}: its form does not build")
			continue
		put(span[0], data, "listing")
	label_names = {}
	for address, name in symbols:
		label_names.setdefault(address, name)
	names = xa.read_all_symbols(symbols_path)
	names.update(label_names)
	label_addresses = {name: address for address, name in names.items()}
	label_addresses.update({name: address for address, name in symbols})
	sprite_names = {address: path for address, length, path, label in entries if path.endswith(".spr")}
	sprite_addresses = {path: address for address, path in sprite_names.items()}
	runs = xa.listing_runs(rom, symbols, xa.read_data_labels(symbols_path), names,
		[address for address, length, path, label in entries])
	for family, sections, end in runs:
		base = sections[0][0]
		expected = rom[base - xa.CARTRIDGE_BASE:end - xa.CARTRIDGE_BASE]
		if not xa.run_fits(family, expected, base, sections, label_names, sprite_names):
			continue
		data = xa.run_back(family, xa.run_path(forms, family, sections), base, label_addresses, sprite_addresses,
			len(expected))
		if isinstance(data, str):
			failures.append(f"{sections[0][1]}: {data}")
			continue
		put(base, data, family)
	return built, source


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
	parser.add_argument("--bios", default=os.path.join(ROOT, "rom", "ngpcbios.rom"))
	parser.add_argument("--assets", default=os.path.join(ROOT, "assets.txt"))
	parser.add_argument("--symbols", default=os.path.join(ROOT, "symbols.txt"))
	parser.add_argument("--forms", default=os.path.join(ROOT, "assets"))
	parser.add_argument("--map", default=os.path.join(ROOT, "build", "asm", "cartridge_map.tsv"))
	parser.add_argument("--table", default=os.path.join(ROOT, "build", "decompiled", "table.c"))
	parser.add_argument("--reads", nargs="*", default=sorted(glob.glob(os.path.join(ROOT, "build", "runs", "*.reads"))))
	parser.add_argument("--out", default=os.path.join(ROOT, "assets", "pieces"))
	parser.add_argument("--check", action="store_true")
	args = parser.parse_args()

	rom_path = args.rom or xa.find_rom(os.path.join(ROOT, "rom"))
	if not rom_path:
		sys.exit("no cartridge dump in rom/ (Sonic Pocket Adventure, World)")
	with open(rom_path, "rb") as f:
		rom = f.read()
	with open(args.bios, "rb") as f:
		bios = f.read()
	entries = xa.read_assets(args.assets)
	symbols = xa.read_cartridge_symbols(args.symbols)
	failures = []
	built, source = build_from_forms(rom, entries, symbols, args.symbols, args.forms, failures)
	formed = sum(1 for subject in source if subject)
	for offset, subject in enumerate(source):
		if subject and built[offset] != rom[offset]:
			failures.append(f"{xa.CARTRIDGE_BASE + offset:06X}: the form of {subject} builds {built[offset]:02X}, "
				f"the dump has {rom[offset]:02X}")

	# the program's data
	rows = read_map(args.map)
	reads = read_reads(args.reads)
	registry = read_registry(args.table)
	sizes = typed_sizes(args.symbols)
	data = set()
	code_read = 0
	for start, length, kind in rows:
		if kind in ("data", "binclude"):
			data.update(at for at in range(start, start + length) if at < xa.SAVE_AREA)
	for at in reads:
		if xa.CARTRIDGE_BASE <= at < xa.SAVE_AREA and at not in data:
			data.add(at)
			code_read += 1
	data.update(range(BIOS_TABLES[0][0], 0x1000000))
	data.update(at for at in reads if at >= BIOS_BASE)
	for name, address in registry:
		data.update(range(address, address + sizes.get(address, 1)))
	from_dump = 0
	for at in data:
		offset = at - xa.CARTRIDGE_BASE
		if at < BIOS_BASE and not source[offset]:
			built[offset] = rom[offset]
			source[offset] = "listing"
			from_dump += 1

	# the pieces
	tables = {address: name for name, address in registry}
	labels = {}
	for address, name in symbols:
		labels.setdefault(address, name)
	files = {address: label for address, length, path, label in entries}
	starts = set(tables) | set(labels) | set(files) | {address for address, _ in BIOS_TABLES}
	bios_names = dict(BIOS_TABLES)

	def named(address):
		return tables.get(address) or labels.get(address) or files.get(address) or bios_names.get(address)

	def first_name(address, last_name, last_start):
		if address >= BIOS_BASE or last_name is None:
			return f"bios_{address:06X}" if address >= BIOS_BASE else f"data_{address:06X}"
		return f"{last_name}_{address - last_start:X}"

	pieces = cut(sorted(data), starts, named, first_name)

	def bytes_of(address, length):
		if address >= BIOS_BASE:
			return bios[address - BIOS_BASE:address - BIOS_BASE + length]
		return bytes(built[address - xa.CARTRIDGE_BASE:address - xa.CARTRIDGE_BASE + length])

	def group_of(address):
		return "bios" if address >= BIOS_BASE else source[address - xa.CARTRIDGE_BASE]

	if args.check:
		check(args, pieces, registry, bytes_of, group_of, rom, bios, failures)
		return
	if failures:
		print("\n".join(failures[:20]))
		sys.exit(f"{len(failures)} failures: nothing written")
	os.makedirs(args.out, exist_ok=True)
	for old in glob.glob(os.path.join(args.out, "*.txt")):
		os.remove(old)
	groups = {}
	for address, length, name in pieces:
		groups.setdefault(group_of(address), []).append((address, length, name))
	with open(os.path.join(args.out, "pieces.txt"), "w", encoding="utf-8", newline="\n") as f:
		f.write("# The program's data as the game loads it (console-decomp's ngp/data_assets.h), built by\n"
			"# tools/data_assets.py from the assets: a piece a line, NAME ADDRESS FILE (the address the program has it\n"
			"# at, its identity). A build for the runtime, not a form to edit.\n")
		for address, length, name in pieces:
			f.write(f"{name} {address:06X} {group_of(address)}\n")
	for group, members in sorted(groups.items()):
		with open(os.path.join(args.out, group + ".txt"), "w", encoding="utf-8", newline="\n") as f:
			f.write(f"# {group}: the pieces' bytes (tools/data_assets.py), a section a piece\n")
			for address, length, name in members:
				f.write(f"[{name}]\n")
				data_bytes = bytes_of(address, length)
				for at in range(0, len(data_bytes), HEX_LINE):
					f.write("hex " + data_bytes[at:at + HEX_LINE].hex().upper() + "\n")
	for group, members in sorted(groups.items()):
		print(f"{group}: {len(members)} pieces, {sum(length for _, length, _ in members)} bytes")
	bios_bytes = sum(length for address, length, _ in pieces if address >= BIOS_BASE)
	print(f"pieces: {len(pieces)}, {sum(length for _, length, _ in pieces)} bytes; {formed} from the forms, "
		f"{from_dump} from the dump (the listing's data with no form yet: {from_dump - code_read}, code read as data: "
		f"{code_read}), {bios_bytes} of the BIOS")


def check(args, pieces, registry, bytes_of, group_of, rom, bios, failures):
	"""The pieces in --out against what the forms build and the dumps hold."""
	written, sections = {}, {}
	index = os.path.join(args.out, "pieces.txt")
	if not os.path.exists(index):
		failures.append(f"{index}: missing")
	else:
		for line in xa.read_lines(index):
			words = line.split()
			if len(words) == 3:
				written[words[0]] = (int(words[1], 16), words[2])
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
	covered = 0
	for address, length, name in pieces:
		if written.get(name, (None,))[0] != address:
			failures.append(f"{name}: no piece at {address:06X} in {index}")
			continue
		got = bytes(sections.get(name, b""))
		dump = bios[address - BIOS_BASE:address - BIOS_BASE + length] if address >= BIOS_BASE else \
			rom[address - xa.CARTRIDGE_BASE:address - xa.CARTRIDGE_BASE + length]
		if got != bytes_of(address, length) or got != dump:
			failures.append(f"{name} at {address:06X}: not what the forms build and the dump holds")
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


if __name__ == "__main__":
	main()
