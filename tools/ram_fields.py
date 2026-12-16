"""
Name:        ram_fields.py
Description: the RAM's names that are a part of a record as that record's fields: the names inside an object the RAM
             keeps by name (PlayerFlags is PLAYER_OBJECT->Flags) and the BIOS's work area as one struct (ClkNow_Min is
             BIOS_WORK->ClkNow_Min)
Version:     0.1.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The generator runs it over the C the names pass has left (tools/decompile_program.py, RAM_FIELDS), so that the names
pass and tools/local_names.txt's fingerprints see the C as they did before it.

symbols.txt names a byte of the RAM where the code reads or writes it by name, and ram_variables.py keeps in the RAM
the names that are inside a record (an object the RAM keeps by name: the player, the power-up, the root of the object
list) or in the BIOS's work area (6C00-6FFF, which the BIOS and the hardware write). Each of those is a macro over the
RAM (#define PlayerFlags RAM8(PlayerFlags_ADDRESS)), the same byte the record's field is: the C says one thing in two
ways. Here
  - a name inside an object of OBJECTS is the field of struct Object at its offset, of its width and signedness: in the
    struct's own fields, else in the union member of that object (Plr, PowerUp); a name no field fits stays as it is;
  - the BIOS's work area is struct BiosWork, with a field for each name of program.h there (unions where names
    meet, padding where none is), and BIOS_WORK is it at 6C00; a name the C reads inside a wider access (AS16(name),
    AT8(name, n)) stays as it is.
The names' macros go from program.h (their NAME_ADDRESS stay, for the code that reaches them by number), and the C's
code says RECORD->Field. Comments are not changed: they speak of symbols.txt's names.

Usage: py -B tools/ram_fields.py C_DIR      (changes C_DIR in place; writes C_DIR/ram_fields.txt)
"""
import re
import sys
from pathlib import Path

# the objects the RAM keeps by name: (the name of its first field, its macro in program.h, the union member of its kind)
OBJECTS = [("RootObject", "ROOT_OBJECT", None), ("NoObject", "NO_OBJECT", None), ("GlobalObject", "GLOBAL_OBJECT", None),
           ("PlayerObject", "PLAYER_OBJECT", "Plr"), ("PowerUpObject", "POWERUP_OBJECT", "PowerUp")]
BIOS_FIRST, BIOS_END = 0x6C00, 0x7000
BIOS_STRUCT, BIOS_MACRO = "BiosWork", "BIOS_WORK"
SIZES = {"uint8_t": 1, "int8_t": 1, "uint16_t": 2, "int16_t": 2, "uint32_t": 4, "int32_t": 4, "ObjRef": 2,
         "RomRef": 4, "RoutineRef": 4}
# a name's macro over the RAM: its type by the macro
MACRO_RE = re.compile(r"^#define (\w+) RAM(8|16|32)(S?)\(\1_ADDRESS\)$")
ADDRESS_RE = re.compile(r"^#define (\w+)_ADDRESS 0x([0-9A-F]+)u$")
OWN_FILES = ("ram.c", "ram_image.c")
# (where struct BiosWork goes in program.h, put in after the names are renamed there)
PLACE = "@@BIOS_WORK@@"


def macro_type(bits, signed):
	return f"{'' if signed else 'u'}int{bits}_t"


def struct_fields(header, name):
	"""The leaf fields of 'struct name' in the header's text: [(offset, size, type, path)], arrays by element
	(path 'PalSlot[1]'), the anonymous unions' and structs' fields by their own names, a named member's as
	'Member.Field'. None where the struct is not there or has a type of no known size."""
	lines = header.split("\n")
	try:
		start = lines.index(f"struct {name}")
	except ValueError:
		return None
	if lines[start + 1] != "{":
		return None
	fields = []

	def block(at, offset, prefix, is_union):
		"""Reads the block whose '{' is lines[at]; returns (the line after its closing, its size, the closing's member
		name or None)."""
		at += 1
		size = 0
		cursor = offset
		while True:
			line = lines[at].strip()
			closing = re.fullmatch(r"\}\s*(\w*)\s*;", line)
			if closing:
				return at + 1, size, closing.group(1) or None
			if line in ("struct", "union"):
				# (the member's name is on its closing line: read the block once to learn it, then again with it)
				end, inner, member = block_probe(at + 1, line == "union")
				where = cursor if not is_union else offset
				sub = (prefix + member + ".") if member else prefix
				block(at + 1, where, sub, line == "union")
				if is_union:
					size = max(size, inner)
				else:
					cursor += inner
					size = cursor - offset
				at = end
				continue
			found = re.fullmatch(r"(\w+)\s+(\w+)(?:\[(0x[0-9A-F]+|\d+)\])?;", line)
			if not found or found.group(1) not in SIZES:
				raise ValueError(line)
			ctype, field, count = found.group(1), found.group(2), found.group(3)
			width = SIZES[ctype]
			where = cursor if not is_union else offset
			if count is None:
				fields.append((where, width, ctype, prefix + field))
				total = width
			else:
				count = int(count, 0)
				if not field.startswith("pad_"):
					fields.extend((where + k * width, width, ctype, f"{prefix}{field}[{k}]") for k in range(count))
				total = width * count
			if is_union:
				size = max(size, total)
			else:
				cursor += total
				size = cursor - offset
			at += 1

	def block_probe(at, is_union):
		saved = list(fields)
		end, size, member = block(at, 0, "", is_union)
		fields[:] = saved
		return end, size, member

	try:
		_, size, _ = block(start + 1, 0, "", False)
	except (ValueError, IndexError):
		return None
	return fields, size


def code_spans(text):
	"""The spans of the text that are code: not a comment, a string or a character."""
	spans, at, start = [], 0, 0
	pattern = re.compile(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.S)
	for found in pattern.finditer(text):
		spans.append((start, found.start()))
		start = found.end()
	spans.append((start, len(text)))
	return spans


def rename(text, table):
	"""The text with each name of 'table' in its code (not after -> or ., not a part of a longer word) put as its
	expression."""
	if not table:
		return text, 0
	word = re.compile(r"(?<![\w.>])(" + "|".join(sorted(table, key=len, reverse=True)) + r")\b(?!\s*\()")
	parts, count, last = [], 0, 0
	for start, end in code_spans(text):
		parts.append(text[last:start])
		piece, n = word.subn(lambda m: table[m.group(1)], text[start:end])
		parts.append(piece)
		count += n
		last = end
	parts.append(text[last:])
	return "".join(parts), count


def bios_struct(names):
	"""struct BiosWork's lines from the BIOS area's names [(address, name, type)]: each name a field at its address,
	the names that meet in one union, padding between."""
	clusters = []
	for address, name, ctype in sorted(names):
		end = address + SIZES[ctype]
		if clusters and address < clusters[-1][1]:
			clusters[-1][1] = max(clusters[-1][1], end)
			clusters[-1][2].append((address, name, ctype))
		else:
			clusters.append([address, end, [(address, name, ctype)]])
	lines = ["#pragma pack(push, 1)", f"struct {BIOS_STRUCT}", "{"]
	cursor = BIOS_FIRST
	for first, end, members in clusters:
		if first > cursor:
			lines.append(f"\tuint8_t pad_{cursor:04X}[0x{first - cursor:X}];")
		if len(members) == 1:
			lines.append(f"\t{members[0][2]} {members[0][1]};")
		else:
			lines += ["\tunion", "\t{"]
			for address, name, ctype in members:
				if address == first:
					lines.append(f"\t\t{ctype} {name};")
				else:
					lines += ["\t\tstruct", "\t\t{", f"\t\t\tuint8_t pad_{first:04X}[0x{address - first:X}];",
					          f"\t\t\t{ctype} {name};", "\t\t};"]
			lines.append("\t};")
		cursor = end
	# packed as the objects are: a compiler would put its 32-bit fields at a multiple of 4, not at their addresses
	lines += ["};", "#pragma pack(pop)",
	          f"_Static_assert(sizeof(struct {BIOS_STRUCT}) == 0x{cursor - BIOS_FIRST:X}, "
	          f"\"struct {BIOS_STRUCT} reaches the last name of the BIOS's area\");"]
	return lines


def apply(out):
	out = Path(out)
	header_path = out / "program.h"
	header = header_path.read_text(encoding="utf-8")
	header_lines = header.split("\n")
	addresses, macros = {}, {}
	for line in header_lines:
		found = ADDRESS_RE.match(line)
		if found:
			addresses[found.group(1)] = int(found.group(2), 16)
		found = MACRO_RE.match(line)
		if found:
			macros[found.group(1)] = macro_type(found.group(2), found.group(3) == "S")
	sources = {path: path.read_text(encoding="ascii") for path in sorted(out.glob("*.c")) if path.name not in OWN_FILES}
	# (a name a wider access reads a part of, or that the files of the RAM's own use, stays a name)
	held = set()
	for path, text in sources.items():
		held |= set(re.findall(r"\bA[ST](?:8|16|32)\((\w+)", text))
	for name in OWN_FILES:
		if (out / name).exists():
			text = (out / name).read_text(encoding="ascii")
			held |= {name for name in macros if re.search(rf"\b{name}\b", text)}

	table, listing, kept = {}, [], []
	layout = struct_fields(header, "Object")
	if layout is None:
		return "none: no struct Object in program.h"
	fields, object_size = layout
	for first_name, macro, member in OBJECTS:
		if first_name not in addresses or f"#define {macro} " not in header:
			continue
		base = addresses[first_name]
		for name, ctype in sorted(macros.items(), key=lambda item: addresses.get(item[0], 0)):
			address = addresses.get(name)
			if address is None or not base <= address < base + object_size or name in held:
				continue
			fits = [path for offset, size, field_type, path in fields
			        if offset == address - base and size == SIZES[ctype]
			        and (field_type == ctype or field_type in ("ObjRef", "RomRef", "RoutineRef")
			             and ctype == f"uint{size * 8}_t")]
			own = [path for path in fits if "." not in path]
			kind = [path for path in fits if member and path.startswith(member + ".") and path.count(".") == 1]
			choice = (own or kind or [None])[0]
			if choice is None:
				kept.append(f"{name} {address:06X} {ctype}: no field of struct Object at +{address - base:02X}h of that type"
				            + (f" in {member}" if member else ""))
				continue
			table[name] = f"{macro}->{choice}"
			listing.append(f"{address:06X} {name} {macro}->{choice}")
	# the objects' macros over the RAM, not over a name that is gone
	for first_name, macro, _ in OBJECTS:
		if first_name in table:
			header = re.sub(rf"^#define {macro} \(\(struct Object \*\)\(void \*\)&{first_name}\)$",
			                f"#define {macro} ((struct Object *)ram_at({first_name}_ADDRESS))", header, flags=re.M)
	# the BIOS's work area
	bios = [(addresses[name], name, ctype) for name, ctype in macros.items()
	        if name in addresses and BIOS_FIRST <= addresses[name] < BIOS_END and name not in held]
	if bios:
		struct = bios_struct(bios)
		for address, name, _ in sorted(bios):
			table[name] = f"{BIOS_MACRO}->{name}"
			listing.append(f"{address:06X} {name} {BIOS_MACRO}->{name}")
	kept += [f"{name} {addresses[name]:06X}: read inside a wider access or by ram.c" for name in sorted(held)
	         if name in addresses and (BIOS_FIRST <= addresses[name] < BIOS_END)]

	# program.h: the names' macros go; the BIOS's struct and its macro go where its first name's macro was
	lines, placed = [], False
	for line in header.split("\n"):
		found = MACRO_RE.match(line)
		if found and found.group(1) in table:
			if bios and not placed and table[found.group(1)].startswith(BIOS_MACRO):
				lines.append(PLACE)
				placed = True
			continue
		lines.append(line)
	header, in_header = rename("\n".join(lines), table)
	if placed:
		header = header.replace(PLACE, "\n".join(
			["/* the BIOS's work area (6C00-6FFF), which the BIOS and the hardware write: a field for each name of",
			 "   symbols.txt there */"] + struct +
			[f"#define {BIOS_STRUCT}_ADDRESS 0x{BIOS_FIRST:06X}u",
			 f"#define {BIOS_MACRO} ((struct {BIOS_STRUCT} *)ram_at({BIOS_STRUCT}_ADDRESS))"]), 1)
	header_path.write_text(header, encoding="utf-8", newline="\n")
	count = in_header
	for path, text in sources.items():
		new, n = rename(text, table)
		if n:
			path.write_text(new, encoding="ascii", newline="\n")
			count += n
	(out / "ram_fields.txt").write_text(
		"# the RAM's names that are a record's fields (tools/ram_fields.py): ADDRESS NAME FIELD; then the ones kept\n"
		+ "\n".join(listing) + "\n" + "".join(f"# kept: {line}\n" for line in kept), encoding="utf-8", newline="\n")
	objects = sum(1 for line in listing if BIOS_MACRO not in line)
	return f"{objects} names as an object's fields, {len(bios)} as {BIOS_MACRO}'s, {count} uses; {len(kept)} kept"


if __name__ == "__main__":
	if len(sys.argv) != 2:
		raise SystemExit(__doc__)
	print(apply(sys.argv[1]))
