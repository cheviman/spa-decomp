"""
Name:        ram_variables.py
Description: batches 9 and 10 of the typed C (docs/notes-typed-c.md, "Past the registers"): the work RAM's variables
             that nothing reaches by address become C variables, and the Pocket's RAM image that writes them back for
             the check's state hash
Version:     0.1.1
Created:     14-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The generator runs it over the C it has just written (tools/decompile_program.py, RAM_VARIABLES). program.h names each
variable as a macro over the Pocket's RAM (RAM16(NAME_ADDRESS)); a variable moved here is a C object instead:
program.h declares it, ram.c defines it, and the C's names stay as they are.

Names whose bytes meet, by their declarations or by a wider access (AS16, AT8...), are one storage: the widest
name is the variable and the others are parts of it (AT8(NAME, 1)), or a block of bytes where no name covers all.

A storage stays in the RAM where any of its bytes
  - is in the BIOS's work area, 6C00-6FFF (the BIOS and the hardware write it);
  - is in a record of the RAM (symbols.txt's records and arrays of records);
  - is reached by a computed address (tools/ram_reached.txt, the trace of the accesses not by name);
  - has its address taken (NAME_ADDRESS as a value, &NAME), or is a number the C uses as an address of the RAM (one
    it assigns, adds to or reaches the bus with: a mask or a comparison is not).

The program's two fills of the RAM with zeros (an LDIR from a byte just cleared) also clear the variables in their
range (spa_ram_fill_XXXX), and the copies from or to a moved variable's NAME_ADDRESS (the options, to and from the
save data) go through spa_ram_get8/16 and spa_ram_set8/16, which reach the variables by the Pocket's address.

ram_image.c, only in the check's build (tools/console/ngp/reference: NGP_RAM_IMAGE): at the hand-over the variables
take what the BIOS left in the RAM; at each frame's end, before the state's hash, each is written at its address; after
the hashes their bytes are set to A5, so that a read of one by address shows as a difference; a script's poke goes
into the variable too.

Usage: py -B tools/ram_variables.py C_DIR [--symbols symbols.txt] [--reached tools/ram_reached.txt]
                                          [--fault VARIABLE] [--list FILE]
  C_DIR     a generated C whose variables are all over the RAM; it is changed in place
  --fault   (a check of the check) the image writes VARIABLE with its low bit changed: the state has to differ
  --list    writes a line a variable there: moved, or what keeps it in the RAM
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ram_literals  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAM_FIRST, RAM_END = 0x4000, 0x7000
BIOS_AREA = 0x6C00
SIZES = {"uint8_t": 1, "int8_t": 1, "uint16_t": 2, "int16_t": 2, "uint32_t": 4, "int32_t": 4}
# the files of the C that are this tool's (never read as the C's)
OWN_FILES = ("ram.c", "ram_image.c")
HEADER = "/* Written by tools/decompile_program.py (tools/ram_variables.py): {what} */\n"

# a loop that copies: the count's step, the access, then the rest, until the count is over
LOOP_RE = re.compile(r"^(?P<tab>\t+)do\n(?P=tab)\{\n(?P<body>(?:(?P=tab)\t[^\n]*\n)+?)(?P=tab)\} while "
                     r"\(\w+ != 0u\);\n", re.M)
COPY_RE = re.compile(r"ngp_write(8|16)\((\w+), ngp_read\1\((\w+)\)\);")
COUNT_RE = re.compile(r"\b(\w+) = (\w+) - 1u;")
ADDRESS_VALUE = r"(?:(\w+)_ADDRESS|(0x[0-9A-F]+)u)(?: \+ (0x[0-9A-F]+|\d+)u)?"
# a number of the RAM as an address: what the C assigns, adds to, or hands the bus or LINKED
NUMBER_RE = re.compile(r"(?:(?<![=!<>&|^+\-*/])= |\+ |\bngp_(?:read|write)(?:8|16|32)\(|\bLINKED\([^;,]+, )"
                       r"(?:\(uint\d+_t\))?\(?0x0*([4-6][0-9A-F]{3})u\b|\b0x0*([4-6][0-9A-F]{3})u \+")


class Variable:
	def __init__(self, name, address, type_, count):
		self.name, self.address, self.type, self.count = name, address, type_, count
		self.size = SIZES[type_] * (count or 1)


class Storage:
	"""The variables whose bytes meet: one object of the C."""
	def __init__(self, variables, first, end):
		self.variables, self.first, self.end = variables, first, end
		self.size = end - first
		# the name that covers it all, where there is one: the object; else a block of bytes
		whole = [v for v in variables if v.address == first and v.size == self.size]
		self.whole = min(whole, key=lambda v: (v.count is not None, v.name)) if whole else None
		self.block = None if self.whole else f"ram_{first:04X}"
		self.why = []

	@property
	def object(self):
		return self.whole.name if self.whole else self.block


class Copy:
	def __init__(self, path, loop, width, dest, src, count):
		self.path, self.loop, self.width, self.dest, self.src, self.count = path, loop, width, dest, src, count
		self.fill = None       # (first, end) of a fill with zeros
		self.setup, self.names = [], set()     # the lines before the loop that give it its sides and count, and its variables


def defined_addresses(header):
	return {name: int(value, 16) for name, value in re.findall(r"^#define (\w+)_ADDRESS 0x([0-9A-F]+)u$", header, re.M)}


def layout(header, symbols):
	"""program.h's RAM variables: the scalars (RAM8..32S) and the arrays (a pointer over ram_at), whose length is
	symbols.txt's."""
	addresses = defined_addresses(header)
	found = []
	for name, width, signed in re.findall(r"^#define (\w+) RAM(8|16|32)(S?)\(\w+_ADDRESS\)$", header, re.M):
		found.append(Variable(name, addresses[name], f"int{width}_t" if signed else f"uint{width}_t", None))
	for name, type_ in re.findall(r"^#define (\w+) \(\((u?int\d+_t) \*\)ram_at\(\w+_ADDRESS\)\)$", header, re.M):
		line = re.search(rf"^[0-9A-F]{{6}}\s+\w+\s+{name}\s+[us]\d+\[(\d+)\]", symbols, re.M)
		if not line:
			raise SystemExit(f"ram_variables: symbols.txt gives no length for the array {name}")
		found.append(Variable(name, addresses[name], type_, int(line[1])))
	return sorted((v for v in found if RAM_FIRST <= v.address < RAM_END), key=lambda v: (v.address, v.name))


def record_bytes(header, symbols):
	"""{byte: record} of the RAM's records that symbols.txt places: one (a var line of a record) or an array of them."""
	sizes = {name: int(value, 16) for name, value in
	         re.findall(r"^_Static_assert\(sizeof\(struct (\w+)\) == 0x([0-9A-F]+),", header, re.M)}
	found = {}
	for line in symbols.splitlines():
		words = line.partition("#")[0].split()
		if len(words) != 4 or words[1] not in ("var", "bios") or re.fullmatch(r"[us](?:8|16|32)(?:\[\d+\])?", words[3]):
			continue
		struct, _, count = words[3].rstrip("]").partition("[")
		address = int(words[0], 16)
		if RAM_FIRST <= address < RAM_END and struct in sizes:
			for byte in range(address, address + sizes[struct] * int(count or 1)):
				found[byte] = words[2]
	return found


def reached_bytes(text, split=False):
	"""{byte: {kinds}} of tools/ram_reached.txt: record, field, bus, pocket and wide (its header says which). Not split, the
	first run's: the pocket's is the bus, and a field is a record."""
	found = {}
	for line in text.splitlines():
		words = line.partition("#")[0].split()
		if words:
			first, _, last = words[0].partition("-")
			kinds = set(words[1:])
			if not split:
				kinds = {{"pocket": "bus", "field": "record"}.get(kind, kind) for kind in kinds}
			for byte in range(int(first, 16), int(last or first, 16) + 1):
				found[byte] = set(kinds)
	return found


def lone_fields(reached, variables):
	"""'reached' without the 'field' of the runs of bytes a record's pointer reached that lie in one variable: a record
	of one variable is found by its address (spa_rec) whatever it does. A run that goes on past its variable (a pointer
	that steps from one record to the next: the three colours of a palette, each a variable of its own) leaves the
	variable's storage, so it stays as a reason"""
	fields = sorted(byte for byte, kinds in reached.items() if "field" in kinds)
	runs, run = [], []
	for byte in fields:
		if run and byte != run[-1] + 1:
			runs.append(run)
			run = []
		run.append(byte)
	if run:
		runs.append(run)
	kept = {byte: set(kinds) for byte, kinds in reached.items()}
	for run in runs:
		if any(v.address <= run[0] and run[-1] < v.address + v.size for v in variables):
			for byte in run:
				kept[byte].discard("field")
	return {byte: kinds for byte, kinds in kept.items() if kinds}


def record_macros(header):
	"""The macros of program.h that are a record of the RAM at an address (spa_rec), but the objects'"""
	return re.findall(r"^#define ([A-Z0-9]+)\(address\) \(\(struct \w+ \*\)spa_rec\(address\)\)$", header, re.M)


def blank_macro_arguments(text, macros):
	"""The text with the argument of each record macro taken out: what goes through them finds the C's storage by its
	address (spa_rec), whatever the address is"""
	if not macros:
		return text
	pattern = re.compile(r"\b(?:%s)\(" % "|".join(macros))
	out, at = [], 0
	while match := pattern.search(text, at):
		depth, end = 1, match.end()
		while depth:
			depth += {"(": 1, ")": -1}.get(text[end], 0)
			end += 1
		out += [text[at:match.end()], "0)"]
		at = end
	out.append(text[at:])
	return "".join(out)


def assigned(text, variable):
	"""The last value 'variable' is given in 'text' when that is an address or a number: (match, name, value, offset),
	or None."""
	found = None
	for match in re.finditer(rf"^\t+(?:\w+ )?{variable} = ([^;\n]+);\n", text, re.M):
		found = match
	if not found:
		return None
	# (tools/ram_addresses.py wrote a variable's address as rec_addr(&NAME), the same address)
	value = re.fullmatch(ADDRESS_VALUE, re.sub(r"^rec_addr\(&?(\w+)\)", r"\1_ADDRESS", found[1]))
	if not value:
		return None
	return found, value[1], value[2], int(value[3] or "0", 0)


def copies(path, text, addresses):
	"""The copy loops of 'text' whose source or destination is an address the text gives just before. A side is
	(address, the name it was given by or None, the line that gave it)."""
	found = []
	for loop in LOOP_RE.finditer(text):
		access = COPY_RE.search(loop["body"])
		step = COUNT_RE.search(loop["body"])
		if not access or not step:
			continue
		# (what the function gives them before the loop: from its opening brace on)
		before = text[text.rfind("\n{\n", 0, loop.start()):loop.start()]
		width = int(access[1]) // 8
		sides = []
		for variable in (access[2], access[3]):
			value = assigned(before, variable)
			side = None
			if value:
				match, name, number, offset = value
				address = addresses.get(name) if name else int(number, 16)
				if address is not None:
					side = (address + offset, name, match[0])
			sides.append(side)
		counted = assigned(before, step[2])
		count = int(counted[2], 16) if counted and counted[2] else None
		dest, src = sides
		copy = Copy(path, loop, width, dest, src, count)
		copy.setup = [side[2] for side in sides if side] + ([counted[0][0]] if counted else [])
		copy.names = {access[2], access[3], step[1], step[2]}
		# a fill: from a byte the function has just set to 0, to the byte after it
		if dest and src and count and width == 1 and dest[0] == src[0] + 1:
			for name, address in addresses.items():
				seed = re.search(rf"^\t+{name} = 0u;\n", before, re.M) if address == src[0] else None
				if seed:
					copy.fill = (src[0], src[0] + count + 1)
					copy.setup.append(seed[0])
					break
		found.append(copy)
	return found


def analyse(sources, header, symbols, reached, skip=(), macros=()):
	"""(the storages, the copies, the copies' sides that reach variables: {(path, loop's start, address)}). 'skip' are the
	(first, end) of the runs of records that tools/ram_records.py decides on: their variables stay in the RAM here."""
	variables = layout(header, symbols)
	by_name = {v.name: v for v in variables}
	addresses = defined_addresses(header)

	found = []
	for path, text in sources.items():
		found += copies(path, text, addresses)

	# the extent of each access by a name's part: the bytes a storage has to hold together
	extents = [(v.address, v.address + v.size) for v in variables]
	unknown_parts = set()
	for text in sources.values():
		for width, name in re.findall(r"\bAS(8|16|32)\((\w+)\)", text):
			if name in by_name:
				extents.append((by_name[name].address, by_name[name].address + int(width) // 8))
		for width, name, offset in re.findall(r"\bAT(8|16|32)\((\w+), ([^()]*?)\)", text):
			if name not in by_name:
				continue
			if re.fullmatch(r"(?:0x[0-9A-F]+|\d+)u?", offset):
				first = by_name[name].address + int(offset.rstrip("u"), 0)
				extents.append((first, first + int(width) // 8))
			else:
				unknown_parts.add(name)

	# the storages: the variables whose extents meet
	spans = []
	for first, end in sorted(extents):
		if spans and first < spans[-1][1]:
			spans[-1][1] = max(spans[-1][1], end)
		else:
			spans.append([first, end])
	storages = []
	for first, end in spans:
		inside = [v for v in variables if first <= v.address < end]
		if inside:
			storages.append(Storage(inside, first, end))
	at = {byte: storage for storage in storages for byte in range(storage.first, storage.end)}

	def keep(byte, why):
		storage = at.get(byte)
		if storage and why not in storage.why:
			storage.why.append(why)

	for storage in storages:
		if storage.end > BIOS_AREA:
			storage.why.append("in the BIOS's work area")
	for byte, record in record_bytes(header, symbols).items():
		keep(byte, f"in the record {record}")

	# the addresses taken and the numbers of the RAM, but the ones a copy loop's sides are given (its own access
	# reaches the variables)
	rest = dict(sources)
	for copy in sorted(found, key=lambda c: c.loop.start(), reverse=True):
		text = rest[copy.path]
		start = text.rfind("\n{\n", 0, copy.loop.start())
		before = text[start:copy.loop.start()]
		for side in (copy.dest, copy.src):
			if side and side[2] in before:
				where = before.rfind(side[2])
				before = before[:where] + before[where + len(side[2]):]
		rest[copy.path] = text[:start] + before + text[copy.loop.start():]
	for path, text in rest.items():
		text = re.sub(r"/\*.*?\*/", " ", blank_macro_arguments(ram_literals.blank(path.name, text), macros), flags=re.S)
		for name in set(re.findall(r"\b(\w+)_ADDRESS\b", text)):
			if RAM_FIRST <= addresses.get(name, 0) < RAM_END:
				keep(addresses[name], f"its address is taken ({path.name})")
		for match in re.finditer(r"&\s*\(?\s*([A-Za-z_]\w*)", text):
			before = text[max(0, match.start() - 40):match.start()].rstrip()
			if match[1] in by_name and (not before or not (before[-1].isalnum() or before[-1] in "_)]&")) \
					and not before.endswith("rec_addr("):
				keep(by_name[match[1]].address, f"&{match[1]} ({path.name})")
		for groups in NUMBER_RE.findall(text):
			number = groups[0] or groups[1]
			keep(int(number, 16), f"the number {number} ({path.name})")
	for name in unknown_parts:
		keep(by_name[name].address, f"an AT of {name} at an offset worked out")
	for variable in variables:
		if any(first <= variable.address < end for first, end in skip):
			keep(variable.address, "in a run of records (tools/ram_records.py)")

	# the bytes reached by address. A copy from or to a variable's address (not a fill) reaches the variables through
	# spa_ram_get8... where that variable is one of C's: its bus accesses are no reason to keep those it covers. A
	# variable that stays takes its copy's reason away, so until nothing changes
	sides = [(copy, side) for copy in found for side in (copy.dest, copy.src)
	         if side and side[1] and copy.count and not copy.fill]
	own = {id(storage): list(storage.why) for storage in storages}
	while True:
		for storage in storages:
			storage.why = list(own[id(storage)])
		copied = set()
		for copy, side in sides:
			copied.update(range(side[0], side[0] + copy.count * copy.width))
		for byte, kinds in reached.items():
			if byte in at:
				left = sorted(kinds - {"bus"} if byte in copied else kinds)  # (a copy's own access reaches the variables)
				if left:
					keep(byte, "reached by address (" + " ".join(left) + ")")
		kept = [(copy, side) for copy, side in sides if side[0] in at and at[side[0]].why]
		if not kept:
			return storages, found, {(copy.path, copy.loop.start(), side[0]) for copy, side in sides}
		sides = [pair for pair in sides if pair not in kept]


def fill_call(text, copy, call):
	"""The text with the fill's loop as a call of spa_ram_fill_XXXX, which clears the RAM's bytes and the C's variables
	alike, and the lines that gave the loop its sides and its count (and the locals only they used) gone"""
	loop = copy.loop
	function = text.rfind("\n{\n", 0, loop.start())
	text = text[:loop.start()] + call + text[loop.end():]
	for line in copy.setup:
		at = text.find(line, function, loop.start())
		if at >= 0:
			text = text[:at] + text[at + len(line):]
	end = text.find("\n}\n", function)
	body = text[function:end]
	for name in sorted(copy.names):
		if len(re.findall(rf"\b{name}\b", body)) != 1:
			continue
		declaration = re.search(rf"^\t(?:u?int\d+_t|bool) ([^;\n]*\b{name}\b[^;\n]*);\n", body, re.M)
		if not declaration:
			continue
		kind = declaration[0].split(" ", 1)[0].strip("\t")
		keep = [part for part in declaration[1].split(", ") if not re.fullmatch(rf"\*?{name}( = 0)?", part)]
		new = f"\t{kind} {', '.join(keep)};\n" if keep else ""
		body = body[:declaration.start()] + new + body[declaration.end():]
	body = body.replace("{\n\n", "{\n", 1) if body.startswith("\n{\n\n") else body
	return text[:function] + body + text[end:]


def accessor(width, moved):
	"""spa_ram_get/set of 'width' bytes: by the Pocket's address, the copied variables'."""
	bits = width * 8
	type_ = f"uint{bits}_t"
	get = ["/* The byte" + ("s" if width > 1 else "") + " a copy reads at an address of the Pocket's: a variable's, or "
	       "the board's */", f"{type_} spa_ram_get{bits}(uint32_t address)", "{"]
	put = ["/* What a copy writes at an address of the Pocket's: into a variable, or the board's */",
	       f"void spa_ram_set{bits}(uint32_t address, {type_} value)", "{"]
	if width == 1:
		for storage in moved:
			for index in range(storage.size):
				test = f"\tif (address == 0x{storage.first + index:04X}u)"
				place = (storage.whole.name if storage.whole and storage.size == 1 and not storage.whole.count
				         else f"AT8({storage.object}, {index})")
				get += [test, f"\t\treturn {place};"]
				put += [test, "\t{", f"\t\t{place} = value;", "\t\treturn;", "\t}"]
		get += ["\treturn ngp_read8(address);", "}"]
		put += ["\tngp_write8(address, value);", "}"]
	else:
		get += ["\treturn spa_ram_get8(address) | (spa_ram_get8(address + 1u) << 8);", "}"]
		put += ["\tspa_ram_set8(address, value);", "\tspa_ram_set8(address + 1u, value >> 8);", "}"]
	return get + [""] + put


def write_ram_c(moved, fills, widths, copied):
	lines = [HEADER.format(what="the work RAM's variables that are C's"), '#include "program.h"', ""]
	for storage in moved:
		if storage.whole:
			v = storage.whole
			lines.append(f"{v.type} {v.name}" + (f"[{v.count}];" if v.count else ";"))
		else:
			lines.append(f"uint8_t {storage.block}[{storage.size}];")
	for first, end in fills:
		lines += ["", f"/* the program's fill of {first:04X}-{end - 1:04X} with zeros: the RAM's bytes, and the variables there "
		          "that are C's */", f"void spa_ram_fill_{first:04X}(void)", "{",
		          f"\tmemset(ram_at(0x{first:04X}u), 0, {end - first});"]
		for storage in moved:
			if first <= storage.first and storage.end <= end:
				if storage.whole and not storage.whole.count:
					lines.append(f"\t{storage.whole.name} = 0;")
				else:
					lines.append(f"\tmemset({'' if storage.block or storage.whole.count else '&'}{storage.object}, 0, "
					             f"{storage.size});")
			elif storage.first < end and first < storage.end:
				raise SystemExit(f"ram_variables: {storage.object} is half in the fill of {first:04X}")
		lines.append("}")
	for width in sorted(widths):
		lines += [""] + accessor(width, [s for s in moved if any(s.first < end and first < s.end for first, end in copied)])
	text = "\n".join(lines) + "\n"
	if "memset(" in text:
		text = text.replace('#include "program.h"', '#include <string.h>\n#include "program.h"', 1)
	return text


def write_image_c(moved, fault):
	def place(storage):
		return storage.object if (storage.block or storage.whole.count) else f"&{storage.object}"

	lines = [HEADER.format(what="the Pocket's RAM image, for the check's state hash (tools/console/ngp/reference)"),
	         "#include <string.h>", '#include "program.h"', "", "static int loaded;", "",
	         "/* at the hand-over: the variables take what the BIOS left in the RAM */", "void ngp_ram_image_load(void)", "{"]
	lines += [f"\tmemcpy({place(s)}, ram_at(0x{s.first:04X}u), {s.size});" for s in moved]
	lines += ["\tloaded = 1;", "}", "", "/* at a frame's end, before the state's hash: every variable at its address */",
	          "void ngp_ram_image_write(void)", "{", "\tif (!loaded)", "\t\treturn;"]
	lines += [f"\tmemmove(ram_at(0x{s.first:04X}u), {place(s)}, {s.size});" for s in moved]
	if fault:
		lines.append(f"\t*ram_at(0x{fault:04X}u) ^= 1;")
	lines += ["}", "", "/* after the hashes: the variables' bytes in the RAM are junk, so that a read of them by address",
	          "   shows as a difference */", "void ngp_ram_image_poison(void)", "{", "\tif (!loaded)", "\t\treturn;"]
	lines += [f"\tmemset(ram_at(0x{s.first:04X}u), 0xA5, {s.size});" for s in moved]
	lines += ["}", "", "/* a script's poke: into the variable too */",
	          "void ngp_ram_image_poke(uint32_t address, uint8_t value)", "{", "\t(void)address;", "\t(void)value;"]
	for s in moved:
		lines += [f"\tif (address >= 0x{s.first:04X}u && address < 0x{s.end:04X}u)",
		          f"\t\tAT8({s.object}, address - 0x{s.first:04X}u) = value;"]
	return "\n".join(lines + ["}"]) + "\n"


def declare(storage):
	"""{name: program.h's line} of a moved storage's names."""
	lines = {}
	if storage.whole:
		v = storage.whole
		lines[v.name] = f"extern {v.type} {v.name}" + (f"[{v.count}];" if v.count else ";")
		base = f"{v.name}[0]" if v.count else v.name
	else:
		base = f"{storage.block}[0]"
	for v in storage.variables:
		if v.name in lines:
			continue
		offset = v.address - storage.first
		width = SIZES[v.type] * 8
		if v.count:
			lines[v.name] = f"#define {v.name} (({v.type} *)&AT8({base}, {offset}))"
		elif v.type.startswith("int"):
			lines[v.name] = f"#define {v.name} (*(int{width}_t *)&AT{width}({base}, {offset}))"
		else:
			lines[v.name] = f"#define {v.name} AT{width}({base}, {offset})"
	return lines


# what a first run moved, for the second (again=True) to write beside it: ram.c, ram_image.c and the lookup of
# tools/ram_records.py are one file each
PRIOR = {"moved": [], "fills": [], "widths": set(), "copied": set()}


def rewrite(out, symbols_path=ROOT / "symbols.txt", reached_path=ROOT / "tools" / "ram_reached.txt", fault=None,
            listing=None, skip=(), again=False):
	"""Changes the C in 'out' (program.h, its .c files; ram.c and ram_image.c written) and returns a line of what moved.
	'again': the second run, over the C tools/ram_addresses.py has written: the game's bus accesses of the RAM are record
	accesses by address (which find the C's storage), so only the Pocket's side keeps a byte of a variable in the RAM;
	what the first run moved stays moved"""
	out = Path(out)
	header = (out / "program.h").read_text(encoding="utf-8")
	sources = {path: path.read_text(encoding="utf-8") for path in sorted(out.glob("*.c")) if path.name not in OWN_FILES}
	symbols = Path(symbols_path).read_text(encoding="utf-8")
	reached = reached_bytes(Path(reached_path).read_text(encoding="utf-8"), split=again)
	if again:
		reached = lone_fields(reached, layout(header, symbols))
		reached = {byte: kinds - {"bus"} for byte, kinds in reached.items() if kinds - {"bus"}}
	storages, found, reaching = analyse(sources, header, symbols, reached, skip,
	                                    record_macros(header) if again else ())
	moved = [s for s in storages if not s.why]
	prior = PRIOR if again else {"moved": [], "fills": [], "widths": set(), "copied": set()}

	def touches(first, end):
		return any(s.first < end and first < s.end for s in moved)

	# the copies: the fills clear the variables too; the others reach a moved variable by the Pocket's address
	texts = dict(sources)
	fills, widths = [], set()
	blocks_copied = set()      # (first, end) of each side that reaches variables: all the accessors look in
	for copy in sorted(found, key=lambda c: c.loop.start(), reverse=True):
		text = texts[copy.path]
		loop = copy.loop
		if copy.fill:
			if copy.fill not in fills:
				fills.append(copy.fill)
			call = f"{loop['tab']}spa_ram_fill_{copy.fill[0]:04X}();\n"
			if text[:loop.start()].endswith(call):
				continue
			texts[copy.path] = fill_call(text, copy, call)
			continue
		sides = [bool(side and (copy.path, loop.start(), side[0]) in reaching) for side in (copy.dest, copy.src)]
		if not any(sides):
			continue
		bits = copy.width * 8

		def reach(access, sides=sides, bits=bits):
			destination, source = access[2], access[3]
			read = f"spa_ram_get{bits}({source})" if sides[1] else f"ngp_read{bits}({source})"
			return (f"spa_ram_set{bits}({destination}, {read});" if sides[0]
			        else f"ngp_write{bits}({destination}, {read});")

		widths.update((1, copy.width))
		blocks_copied.update((side[0], side[0] + copy.count * copy.width)
		                     for side, reaches in zip((copy.dest, copy.src), sides) if reaches)
		texts[copy.path] = text[:loop.start()] + COPY_RE.sub(reach, loop[0]) + text[loop.end():]

	blocks = [f"extern uint8_t {s.block}[{s.size}];" for s in moved if s.block]
	for storage in moved:
		for name, line in declare(storage).items():
			header, count = re.subn(rf"^#define {name} (?:RAM(?:8|16|32)S?\({name}_ADDRESS\)|\(\(u?int\d+_t \*\)ram_at\("
			                        rf"{name}_ADDRESS\)\))$", lambda _: line, header, flags=re.M)
			if count != 1:
				raise SystemExit(f"ram_variables: program.h has {count} lines for {name}")
	functions = [f"void spa_ram_fill_{first:04X}(void);" for first, _ in sorted(fills)]
	for width in sorted(widths):
		functions += [f"uint{width * 8}_t spa_ram_get{width * 8}(uint32_t address);",
		              f"void spa_ram_set{width * 8}(uint32_t address, uint{width * 8}_t value);"]
	include = '#include "ngp/game.h"\n'
	added = "".join(line + "\n" for line in blocks + functions if line not in header)
	if header.count(include) != 1:
		raise SystemExit("ram_variables: program.h has no include of ngp/game.h to declare after")
	if added:
		header = header.replace(include, include + "\n/* the work RAM's storage and functions of its own (ram.c) */\n" + added)
	(out / "program.h").write_text(header, encoding="ascii", newline="\n")
	for path, text in texts.items():
		if text != sources[path]:
			path.write_text(text, encoding="utf-8", newline="\n")
	everything = prior["moved"] + moved
	all_fills = sorted(set(prior["fills"]) | set(fills))
	all_widths, all_copied = prior["widths"] | widths, prior["copied"] | blocks_copied
	PRIOR.update(moved=everything, fills=all_fills, widths=all_widths, copied=all_copied)
	if again:
		PRIOR["second"] = PRIOR.get("second", []) + moved
	(out / "ram.c").write_text(write_ram_c(everything, all_fills, all_widths, all_copied), encoding="ascii", newline="\n")
	fault_at = None
	if fault:
		places = [v.address for s in storages for v in s.variables if v.name == fault]
		if not places:
			raise SystemExit(f"ram_variables: no variable {fault}")
		fault_at = places[0]
	(out / "ram_image.c").write_text(write_image_c(everything, fault_at), encoding="ascii", newline="\n")
	names = sum(len(s.variables) for s in moved)
	total = sum(len(s.variables) for s in storages)
	if listing:
		lines = {}
		if again:
			for line in Path(listing).read_text(encoding="utf-8").splitlines(True):
				lines[line.split()[1]] = line
		for s in storages:
			for v in s.variables:
				lines[v.name] = f"{v.address:04X} {v.name} {v.size} {'moved' if not s.why else 'kept: ' + '; '.join(s.why)}\n"
		Path(listing).write_text("".join(sorted(lines.values(), key=lambda line: (int(line.split()[0], 16), line))) if again
		                         else "".join(lines.values()), encoding="utf-8", newline="\n")
	return (f"ram:        {names} of {total} variables of the work RAM are C's ({sum(s.size for s in moved)} bytes, "
	        f"{len(blocks)} blocks); {len(fills)} fills clear them" + (" (the second run)" if again else ""))


def unused(out):
	"""(round 9) program.h's macros over the RAM of the names no code names (the BIOS's object list at 6400h, its
	transfer counters at 665Bh, PalColEntries in its work area: what only the Pocket's side reaches, by a computed
	address), left out: the C declares what it uses. Their NAME_ADDRESS lines stay, the RAM's map; the bytes stay in
	the RAM. Returns a line of what was left out."""
	out = Path(out)
	path = out / "program.h"
	header = path.read_text(encoding="ascii")
	code = "\n".join(source.read_text(encoding="utf-8") for source in sorted(out.glob("*.c")))
	macro = re.compile(r"^#define (\w+) (?:RAM(?:8|16|32)S?\(\1_ADDRESS\)|\(\((?:const )?[\w ]+\*\)ram_at\(\w+_ADDRESS\)\))\n",
	                   re.M)
	dropped = []

	def drop(found):
		name = found.group(1)
		named = re.compile(rf"\b{name}\b")
		if named.search(code) or len(named.findall(header)) > 1:
			return found.group(0)
		dropped.append(name)
		return ""

	header = macro.sub(drop, header)
	path.write_text(header, encoding="ascii", newline="\n")
	listing = out / "ram_variables.txt"
	if listing.exists() and dropped:
		names = set(dropped)
		lines = [line.rstrip("\n") + ("; no code names it: no macro" if line.split()[1:2] and line.split()[1] in names else "")
		         + "\n" for line in listing.read_text(encoding="utf-8").splitlines()]
		listing.write_text("".join(lines), encoding="utf-8", newline="\n")
	return f"{len(dropped)} macros of the RAM's names no code names left out of program.h ({' '.join(dropped)})"


def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("out")
	parser.add_argument("--symbols", default=str(ROOT / "symbols.txt"))
	parser.add_argument("--reached", default=str(ROOT / "tools" / "ram_reached.txt"))
	parser.add_argument("--fault")
	parser.add_argument("--list")
	args = parser.parse_args()
	print(rewrite(args.out, args.symbols, args.reached, args.fault, args.list))


if __name__ == "__main__":
	main()
