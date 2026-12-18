"""
Name:        rom_indexes.py
Description: a local reference that only walks one table of the cartridge (set to the table's reference plus an
             offset, stepped by constants, and read at) written as the index of an element of that table: the C reads
             T[i] by the table's name, not the data at a reference
Version:     0.1.2
Created:     17-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) after tools/ref_values.py (the values of one-member records read as
ref_u8...) and tools/page_links.py (a step within a table's page written as the sum it is); py tools/rom_indexes.py
OUT does it alone. The TLCS-900 walks a table with a register it loads with the table's address plus an offset and
steps by constants; the passes before write that as a local reference, v = ROM_REF(T) + offset, and read the data at
it: ref_u16(v), ref_s8(v + 0x1u), VIEW(v)->Field. Where in one function the local is nothing else, it is an
element's place in T: every assignment of it is T's reference (plus an offset), every other write a step by a
constant, every read a value or a record read at it (plus or less a constant); the first of them is an assignment at
the function's top level, so nothing reads it before. Then all the
offsets are whole elements of one size (the reads' width, or the record's size: X * size or X << k, a constant
multiple, or anything where the size is 1), and the local becomes the element's index:

  v = ROM_REF(T) + E;  ... ref_u8(v)            ->  v = E;  ... ROM_AT8(T, v)          (T an array of bytes)
  v = ROM_REF(T);      ... ref_u16(v); v += 4u  ->  v = 0u; ... ROM_AT16(T, v); v += 2u (T an array of words)
  ... ref_s16(v + 0x2u), T's array of bytes     ->  ... ROM_ROW(ROMSWORD, T, v + 1)->Value
  ... VIEW(v - 0x2u)->Field                     ->  ... ROM_ROW(VIEW, T, v - 1)->Field

ROM_AT is the array read the table's other readers use (the PC's build notes a read past its end and reads what the
cartridge has there); ROM_ROW (rom_data.h, tools/rom_walks.py) reads a record by its row where the array is not of
the element's type, and where the table has no array: the data the game loads from its assets (tools/rom_arrays.py's
LOADED, a name of rom_refs.h whose array rom_data.h does not declare), which is read only by its rows. The address
read is the same: ROM_REF(T) plus the index times the size, in 32 bits, as the original's. A local declared RomRef
is declared uint32_t: it is an index now. OUT/rom_indexes.txt lists every local set to a table's reference and why
it was or was not written as an index.
"""
import re
import sys
import time
from collections import Counter
from pathlib import Path

from object_pointers import Parser, parse_file, tokens_of
from rom_walks import row_index

SKIP_FILES = ("bios", "pocket_")    # (the Pocket's side: none of the game's tables)
READERS = {"ref_u8": (1, "uint8_t", False, "ROMBYTE"), "ref_s8": (1, "uint8_t", True, "ROMSBYTE"),
           "ref_u16": (2, "uint16_t", False, "ROMWORD"), "ref_s16": (2, "uint16_t", True, "ROMSWORD"),
           "ref_u32": (4, "uint32_t", False, "ROMLONG"), "ref_s32": (4, "uint32_t", True, None)}
# (the bus's reads at a reference, uint32_t whatever their width: read as the element and widened back, where it is
# narrower than 32 bits)
RAW = {"ref_read8": (1, "uint8_t", "ROMBYTE"), "ref_read16": (2, "uint16_t", "ROMWORD"),
       "ref_read32": (4, "uint32_t", "ROMLONG")}
SIGNED = {"uint8_t": "int8_t", "uint16_t": "int16_t", "uint32_t": "int32_t"}
IDENT = r"[A-Za-z_]\w*"


def reading(macro):
	"""(width, unsigned type, signed, the one-member record's view) of a value reader or a raw one"""
	if macro in RAW:
		width, unsigned, view = RAW[macro]
		return width, unsigned, False, view
	return READERS[macro]


def parse(text):
	"""The expression 'text' as a tree of object_pointers' nodes, or None"""
	try:
		tokens = tokens_of(text)
		return Parser(text, tokens, 0, len(tokens)).expression()
	except SystemExit:
		return None


def constant(text):
	"""The integer 'text' is (a literal with its u), else None"""
	found = re.fullmatch(r"\s*(0x[0-9A-Fa-f]+|\d+)u?\s*", text)
	return int(found.group(1), 0) if found else None


def closing(text, at):
	"""The index of the parenthesis that closes the one at 'at'"""
	depth = 0
	for index in range(at, len(text)):
		depth += {"(": 1, ")": -1}.get(text[index], 0)
		if not depth:
			return index
	return -1


LOADED = "loaded"                   # (the type of a table with no array: no element's type, so read by its rows)


def table_types(out):
	"""{table: the C type of its array's elements} (rom_data.h: the arrays, and the names over another's), and LOADED
	for a datum of rom_refs.h whose array rom_data.h does not declare (the game loads it)"""
	text = (out / "rom_data.h").read_text(encoding="ascii")
	types = {name: kind for kind, name in re.findall(r"^extern const (\w+) (\w+)\[", text, re.M)}
	for name, array in re.findall(r"^#define (\w+) \(&(\w+)\[0x[0-9A-F]+\]\)$", text, re.M):
		if array in types:
			types[name] = types[array]
	held = set(types)
	refs = (out / "rom_refs.h").read_text(encoding="ascii")
	for name, array in re.findall(r"^#define (\w+)_ADDRESS ROM_DATA\((\w+), ", refs, re.M):
		if array not in held and name not in held:
			types[name] = LOADED
	return {name: "uint32_t" if kind == "RomRef" else kind for name, kind in types.items()}


def views_of(out):
	"""{view macro: its struct's size} for the views of the cartridge's records (program.h)"""
	text = (out / "program.h").read_text(encoding="ascii")
	sizes = {name: int(size, 16) for name, size in
	         re.findall(r"_Static_assert\(sizeof\(struct (\w+)\) == 0x([0-9A-F]+),", text)}
	return {macro: sizes[name] for macro, name in
	        re.findall(r"^#define (\w+)\(address\) \(\(const struct (\w+) \*\)ref_at\(address\)\)$", text, re.M)
	        if name in sizes}


def uses_of(body, name, views):
	"""Each use of the local 'name' in the function's body: (kind, start, end, details), kind one of 'set', 'step',
	'read' (a value read, details (reader, offset)), 'view' (details (macro, offset)), 'other'"""
	uses = []
	reader = re.compile(r"\b(" + "|".join(list(READERS) + list(RAW)) + r"|" + "|".join(sorted(views)) + r")\(\s*" + name +
	                    r"\s*(?:([+-])\s*(0x[0-9A-Fa-f]+|\d+)u?)?\s*\)")
	taken = set()
	for found in reader.finditer(body):
		macro = found.group(1)
		offset = constant(found.group(3)) if found.group(3) else 0
		offset = -offset if found.group(2) == "-" else offset
		after = body[found.end():found.end() + 40]
		before = body[:found.start()].rstrip()
		if macro in READERS or macro in RAW:
			uses.append(("read", found.start(), found.end(), (macro, offset)))
		elif re.match(r"->\w+\b(?!\s*(?:[-+*/%&|^]|<<|>>)?=[^=])(?!\s*(?:\+\+|--))", after) \
				and not before.endswith("&"):
			uses.append(("view", found.start(), found.end(), (macro, offset)))
		elif re.match(r"\s*;", after) and re.search(r"(?:^|\n)\t+\w+ = $", body[:found.start()]):
			uses.append(("view", found.start(), found.end(), (macro, offset)))    # (a pointer taken: p = VIEW(v);)
		else:
			uses.append(("other", found.start(), found.end(), None))
		taken.add(found.start() + body[found.start():].index(name))
	for found in re.finditer(r"(?m)^(\t+)" + name + r" = ([^;\n]*);$", body):
		uses.append(("set", found.start(), found.end(), (len(found.group(1)), found.group(2))))
		taken.add(found.start() + len(found.group(1)))
	for found in re.finditer(r"(?m)^\t+" + name + r" (\+=|-=) (0x[0-9A-Fa-f]+|\d+)u;$|^\t+" + name +
	                         r"(\+\+|--);$", body):
		count = constant(found.group(2)) if found.group(2) else 1
		sign = -1 if (found.group(1) or found.group(3)) in ("-=", "--") else 1
		uses.append(("step", found.start(), found.end(), sign * count))
		taken.add(found.start() + body[found.start():].index(name))
	for found in re.finditer(r"(?<![\w.>])" + name + r"\b", body):
		if found.start() not in taken:
			uses.append(("other", found.start(), found.end(), None))
	return sorted(uses, key=lambda use: use[1])


def index_text(name, offset, size):
	"""The index at 'name' plus or less a constant number of bytes"""
	rows = offset // size
	return name if not rows else f"{name} + {rows}" if rows > 0 else f"{name} - {-rows}"


def plan(body, name, views, types, declarations):
	"""(table, size, edits) that write the local 'name' as an index, or (table or None, why); the body's
	declarations end at 'declarations'"""
	uses = [use for use in uses_of(body, name, views) if use[1] >= declarations]
	sets = [use for use in uses if use[0] == "set"]
	if not sets:
		return None, "no assignment"
	if any(use[0] == "other" for use in uses):
		other = next(use for use in uses if use[0] == "other")
		return None, f"used otherwise: {' '.join(body[other[1]:other[1] + 50].split())[:50]}"
	if uses[0][0] != "set" or uses[0][3][0] != 1:
		return None, "its first use is not an assignment at the function's top level"
	tables, offsets = set(), []
	for _, start, end, (_, value) in sets:
		tree = parse(value)
		if tree is None:
			return None, f"an assignment not understood: {value}"
		while tree.kind == "paren":
			tree = tree.kids[0]
		if tree.kind == "call" and tree.kids[0].kind == "id" and tree.kids[0].op == "ROM_REF":
			tables.add(value[tree.kids[1].start:tree.kids[1].end])
			offsets.append(None)
			continue
		if tree.kind != "binary" or tree.op != "+":
			return None, f"an assignment of no table's reference: {value}"
		sides = [tree.kids[0], tree.kids[1]]
		refs = [at for at, side in enumerate(sides) if side.kind == "call" and side.kids[0].kind == "id"
		        and side.kids[0].op == "ROM_REF"]
		if len(refs) != 1:
			return None, f"an assignment of no table's reference: {value}"
		tables.add(value[sides[refs[0]].kids[1].start:sides[refs[0]].kids[1].end])
		other = sides[1 - refs[0]]
		if re.search(r"(?<![\w.>])" + name + r"\b", value[other.start:other.end]):
			return None, "an offset that reads the local"
		offsets.append((value, other))
	if len(tables) != 1:
		return None, f"more than one table: {', '.join(sorted(tables))}"
	table = tables.pop()
	if table not in types:
		return table, "the table has no array"
	reads = [use for use in uses if use[0] == "read"]
	looks = [use for use in uses if use[0] == "view"]
	if not reads and not looks:
		return table, "nothing read at it"
	if reads and looks:
		return table, "read both as values and as records"
	if reads:
		widths = {reading(use[3][0])[0] for use in reads}
		if len(widths) != 1:
			return table, "values of more than one width"
		size = widths.pop()
	else:
		macros = {use[3][0] for use in looks}
		if len(macros) != 1:
			return table, f"records of more than one kind: {', '.join(sorted(macros))}"
		size = views[macros.pop()]
	edits = []
	for (_, start, end, (_, value)), offset in zip(sets, offsets):
		if offset is None:
			index = "0u"
		else:
			value_text, node = offset
			if size == 1:
				index = value_text[node.start:node.end]
				while index.startswith("(") and closing(index, 0) == len(index) - 1:
					index = index[1:-1]          # (the sum's operand in its parentheses: the whole value now)
			elif (number := constant(value_text[node.start:node.end])) is not None:
				if number % size:
					return table, f"an offset of no whole element: {value_text}"
				index = f"0x{number // size:X}u"
			else:
				index = row_index(value_text, node, size, 0)
				if index is None:
					return table, f"an offset of no whole element: {value_text}"
		edits.append((start, end, f"{body[start:end].split(name)[0]}{name} = {index};"))
	for _, start, end, count in (use for use in uses if use[0] == "step"):
		if count % size:
			return table, f"a step of no whole element: {count}"
		rows = count // size
		line = body[start:end]
		indent = line[:len(line) - len(line.lstrip("\t"))]
		edits.append((start, end, f"{indent}{name}{'++' if rows == 1 else '--' if rows == -1 else ''};"
		              if abs(rows) == 1 else f"{indent}{name} {'+=' if rows > 0 else '-='} 0x{abs(rows):X}u;"))
	element = types[table]
	for kind, start, end, (macro, offset) in reads + looks:
		if offset % size:
			return table, f"a read inside an element: {body[start:end]}"
		index = index_text(name, offset, size)
		if kind == "read":
			width, unsigned, signed, view = reading(macro)
			bits = width * 8
			if element == unsigned:
				read = f"ROM_AT{bits}({table}, {index})"
				read = f"({SIGNED[unsigned]}){read}" if signed else read
			elif view is not None:
				read = f"ROM_ROW({view}, {table}, {index})->Value"
			else:
				return table, f"no record for {macro}"
			edits.append((start, end, f"(uint32_t){read}" if macro in RAW and width < 4 else read))
		else:
			edits.append((start, end, f"ROM_ROW({macro}, {table}, {index})"))
	return table, size, edits


def inline_reads(text, types, views, counts):
	"""The file's text with each read at a table's reference plus an offset in place, READER(ROM_REF(T) + E), read
	as T's element by its index (as plan's reads; a raw read, ref_read16, widened back to 32 bits)"""
	readers = sorted(set(READERS) | set(RAW) | set(views), key=len, reverse=True)
	found_re = re.compile(r"\b(" + "|".join(readers) + r")\((?=[^;]*?ROM_REF\()")
	edits = []
	for found in found_re.finditer(text):
		macro = found.group(1)
		end = closing(text, found.end() - 1)
		argument = text[found.end():end]
		tree = parse(argument)
		if tree is None:
			continue
		while tree.kind == "paren":
			tree = tree.kids[0]
		if tree.kind == "cast" and tree.op == "uint32_t":
			tree = tree.kids[0]
			while tree.kind == "paren":
				tree = tree.kids[0]
		is_ref = lambda node: node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op == "ROM_REF"
		if is_ref(tree):
			table, offset = argument[tree.kids[1].start:tree.kids[1].end], None
		elif tree.kind == "binary" and tree.op == "+" and sum(map(is_ref, tree.kids)) == 1:
			at = 0 if is_ref(tree.kids[0]) else 1
			table = argument[tree.kids[at].kids[1].start:tree.kids[at].kids[1].end]
			offset = tree.kids[1 - at]
			if "ROM_REF(" in argument[offset.start:offset.end]:
				continue
		else:
			continue
		if table not in types:
			continue
		if macro in views:
			size = views[macro]
		elif macro in READERS:
			size = READERS[macro][0]
		else:
			size = RAW[macro][0]
		if offset is None:
			index = "0"
		elif size == 1:
			index = argument[offset.start:offset.end]
			while index.startswith("(") and closing(index, 0) == len(index) - 1:
				index = index[1:-1]
		elif (number := constant(argument[offset.start:offset.end])) is not None:
			if number % size:
				continue
			index = f"0x{number // size:X}u"
		else:
			index = row_index(argument, offset, size, 0)
			if index is None:
				continue
		while index.startswith("(") and closing(index, 0) == len(index) - 1:
			index = index[1:-1]                       # (a macro's argument: its own parentheses)
		element = types[table]
		if macro in views:
			new = f"ROM_ROW({macro}, {table}, {index})"
		elif macro in READERS:
			width, unsigned, signed, view = READERS[macro]
			if element == unsigned:
				new = f"ROM_AT{width * 8}({table}, {index})"
				new = f"({SIGNED[unsigned]}){new}" if signed else new
			elif view is not None:
				new = f"ROM_ROW({view}, {table}, {index})->Value"
			else:
				continue
		else:
			width, unsigned, view = RAW[macro]
			new = f"ROM_AT{width * 8}({table}, {index})" if element == unsigned \
				else f"ROM_ROW({view}, {table}, {index})->Value"
			new = f"(uint32_t){new}" if width < 4 else new
		if edits and found.start() < edits[-1][1]:
			continue                                  # (one inside another's argument: the outer one only)
		edits.append((found.start(), end + 1, new))
		counts["in place"] += 1
	for first, past, new in reversed(edits):
		text = text[:first] + new + text[past:]
	return text


def declared_index(header_text, name):
	"""The function's declarations with 'name' declared uint32_t where it was a RomRef; None where it is neither"""
	lines = header_text.split("\n")
	for at, line in enumerate(lines):
		found = re.match(r"^\t(RomRef|uint32_t) (.*);$", line)
		if not found:
			continue
		parts = [part.strip() for part in found.group(2).split(",")]
		names = [re.match(IDENT, part).group() for part in parts]
		if name not in names:
			continue
		if found.group(1) == "uint32_t":
			return header_text
		kept = [part for part, other in zip(parts, names) if other != name]
		own = parts[names.index(name)]
		lines[at:at + 1] = ([f"\tRomRef {', '.join(kept)};"] if kept else []) + [f"\tuint32_t {own};"]
		return "\n".join(lines)
	return None


def apply(out):
	"""Writes OUT's C again with the table walks as indexes; a line of what it did"""
	start = time.time()
	out = Path(out)
	types, views = table_types(out), views_of(out)
	counts, rows = Counter(), []
	for path in sorted(out.glob("*.c")):
		if path.name.startswith(SKIP_FILES):
			continue
		text = path.read_text(encoding="ascii")
		edits = []
		for function in parse_file(path)[1]:
			body_start = function.body_start
			body_end = text.index("\n}", body_start)
			body = text[body_start:body_end]
			declarations = re.match(r"(?:\n\t(?:const )?(?:struct )?\w+ \*?[^;(){}]*;)*", body).end()
			candidates = sorted(set(re.findall(r"(?m)^\t+(" + IDENT + r") = [^;\n]*\bROM_REF\(", body)))
			for name in candidates:
				if not re.search(r"^\t(?:RomRef|uint32_t) [^;]*\b" + name + r" = 0\b", body[:declarations], re.M):
					continue
				found = plan(body, name, views, types, declarations)
				if len(found) == 2:
					table, why = found
					counts["left"] += 1
					rows.append(f"{path.name}\t{function.name}\t{name}\t{table or '-'}\tleft\t{why}")
					continue
				table, size, changes = found
				head = declared_index(body[:declarations], name)
				if head is None:
					counts["left"] += 1
					rows.append(f"{path.name}\t{function.name}\t{name}\t{table}\tleft\tnot declared a RomRef")
					continue
				# (one local at a time: the edits of the next are worked out over the body as this one leaves it)
				for first, past, new in sorted(changes, reverse=True):
					body = body[:first] + new + body[past:]
				body = head + body[declarations:]
				declarations = len(head)
				counts["indexes"] += 1
				counts["reads"] += sum(1 for change in changes if "ROM_AT" in change[2] or "ROM_ROW" in change[2])
				rows.append(f"{path.name}\t{function.name}\t{name}\t{table}\tindex\telements of {size} bytes")
			if body != text[body_start:body_end]:
				edits.append((body_start, body_end, body))
		for first, past, new in sorted(edits, reverse=True):
			text = text[:first] + new + text[past:]
		before = text
		text = inline_reads(text, types, views, counts)
		if edits or text != before:
			path.write_text(text, encoding="ascii", newline="\n")
	(out / "rom_indexes.txt").write_text("".join(row + "\n" for row in rows), encoding="ascii", newline="\n")
	return f"{counts['indexes']} locals as a table's index ({counts['reads']} reads), {counts['left']} left " \
	       f"(rom_indexes.txt), {counts['in place']} reads in place ({time.time() - start:.1f} s)"


if __name__ == "__main__":
	print(apply(sys.argv[1]))
