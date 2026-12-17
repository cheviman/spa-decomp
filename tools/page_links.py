"""
Name:        page_links.py
Description: the moves within a 64 KB page (LINKED, PAGE_ADD, ref_step) written as the plain values they are where
             the value ranges prove the page is 0, or that the move never leaves its page
Version:     0.1.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT, PIECES) over the C the names and the walks left. The TLCS-900 writes a
register's low 16 bits and keeps its high 16 (a 64 KB page): the core writes that as LINKED(base, low) and
PAGE_ADD(base, offset) (the runtime's ngp/game.h), and rom_refs.py the same moves of a reference as ref_link and
ref_step (ref.h). Each says that the value keeps the page of 'base'. Where tools/value_ranges.py (with its page rules:
obj_addr and rec_addr are addresses of the work RAM in every port, the PC's and a banked one's) proves that every value
'base' can hold there is under 10000h, the page is 0 and the move is its low 16 bits:

  LINKED(base, low)      -> low, or (uint16_t)(low) where low may be outside 0-FFFFh
  PAGE_ADD(base, offset) -> (uint16_t)(base + offset)

A move of a reference within its page, ref_step(ROM_REF(T), offset), is T's reference plus the offset where the
offset's range keeps the Pocket's address inside T's 64 KB page (on the PC a RomRef is that address; a port's ref_step
is the plain sum, ref_port.h):

  ref_step(ROM_REF(T), offset) -> ROM_REF(T) + offset

The value is the same only where it is converted where it goes: the whole right side of an assignment, an argument of
a function (not of a macro), a value returned or a declaration's. A move inside arithmetic is left: a 16-bit value
there is an int, which on SDCC is 16 bits wide, so a sum would wrap at 16 bits where the 32-bit move's did not. ref_link (the sprites'
2-byte links, the data's own) is left: its base is a reference of the cartridge.

OUT/page_links.txt lists every move and why it was or was not written as a value.
"""
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import rom_arrays
import routine_refs
import value_ranges
from object_pointers import edited, number_of, parse_file

MOVES = ("LINKED", "PAGE_ADD", "IN_PAGE", "ref_link", "ref_step")


def parents_of(top, into):
	for node in top.walk():
		for kid in node.kids:
			into[id(kid)] = node


def sink(node, parents, top):
	"""Whether the value of 'node' is only converted where it goes (see the module's doc)"""
	while True:
		parent = parents.get(id(node))
		if parent is None:
			return node is top           # (the statement's own value: a return's, a declaration's)
		if parent.kind == "paren":
			node = parent
			continue
		if parent.kind == "assign":
			return parent.kids[-1] is node
		if parent.kind == "call":
			callee = parent.kids[0]
			return callee is not node and callee.kind == "id" and not re.fullmatch(r"[A-Z][A-Z0-9_]*", callee.op)
		if parent.kind == "binary" and parent.op in ("+", "-") and parent.kids[0] is node:
			# (a sum with a datum's reference, 32 bits on every compiler: the value is converted to it)
			return any(inner.kind == "call" and inner.kids[0].kind == "id" and inner.kids[0].op == "ROM_REF"
			           for inner in parent.kids[1].walk())
		return False


def narrowed(node, parents):
	"""The type of the cast to 16 bits or fewer the value of 'node' goes straight into, or None"""
	parent = parents.get(id(node))
	while parent is not None and parent.kind == "paren":
		node, parent = parent, parents.get(id(parent))
	if parent is not None and parent.kind == "cast" and parent.op in ("uint16_t", "int16_t", "uint8_t", "int8_t"):
		return parent.op
	return None


def joined(base, text, function):
	"""'(uint32_t)hi' where 'base' is ((uint32_t)hi << 16 | lo) with lo a variable the function declares 16 bits wide
	(nothing of it reaches the high half), or None"""
	found = re.fullmatch(r"\(\(uint32_t\)(\w+) << 16 \| (\w+)\)", text[base.start:base.end].strip())
	if not found:
		return None
	own = text[function.header[0]:text.find("\n}", function.body_start)]
	if not re.search(r"\buint16_t\b[^;(){}]*\b" + found.group(2) + r"\b", own):
		return None
	return f"(uint32_t){found.group(1)}"


def same_base(args, text, ranges):
	"""(the value, why) where LINKED(base, low) changes only bits of the base's own low half: low is the base masked
	by a number of 16 bits, LINKED(b, b & M) -> b & (FFFF0000h | M), or the base or'ed with a value of 0-FFFFh,
	LINKED(b, (uint16_t)(b | v)) -> b | v; the base a variable or a field (read twice, the same value). Else None"""
	base = text[args[0].start:args[0].end].strip()
	if not re.fullmatch(r"\w+(?:(?:\.|->)\w+)*", base):
		return None
	low = value_ranges.unparen(args[1])
	if low.kind == "cast" and low.op == "uint16_t":
		low = value_ranges.unparen(low.kids[0])
	if low.kind != "binary" or low.op not in ("&", "|"):
		return None
	sides = [value_ranges.unparen(kid) for kid in low.kids]
	own = [at for at, side in enumerate(sides) if text[side.start:side.end].strip() == base]
	if len(own) != 1:
		return None
	other = sides[1 - own[0]]
	if low.op == "&":
		mask = number_of(other)
		if mask is None or not 0 <= mask <= 0xFFFF:
			return None
		return f"{base} & 0x{0xFFFF0000 | mask:X}u", f"the low half is the base masked by {mask:X}h"
	found = ranges.range_of(other)
	if found is None or found[0] < 0 or found[1] > 0xFFFF:
		return None
	shown = text[other.start:other.end].strip()
	return f"{base} | {held(shown)}", f"the low half is the base or'ed with a value of {found[0]:X}h-{found[1]:X}h"


def held(text):
	"""'text' as an operand of '+': as it is where it holds together (a name, a number, a parenthesis, a cast of one),
	else in parentheses"""
	text = text.strip()
	rest = re.sub(r"^\((?:u?int(?:8|16|32)_t|RomRef)\)", "", text)
	if re.fullmatch(r"\w+(?:(?:\.|->)\w+)*", rest) or rest.startswith("(") and closes_at_end(rest):
		return text
	return f"({text})"


def closes_at_end(text):
	"""Whether the parenthesis that opens 'text' closes at its end"""
	depth = 0
	for at, char in enumerate(text):
		depth += (char == "(") - (char == ")")
		if not depth:
			return at == len(text) - 1
	return False


def is_cast16(text):
	"""Whether 'text' is all one cast to 16 bits: (uint16_t)x or (uint16_t)(...)"""
	if not text.startswith("(uint16_t)"):
		return False
	rest = text[len("(uint16_t)"):]
	if re.fullmatch(r"[\w.>\-]+", rest):
		return True
	if not rest.startswith("("):
		return False
	depth = 0
	for at, char in enumerate(rest):
		depth += (char == "(") - (char == ")")
		if not depth:
			return at == len(rest) - 1
	return False


def apply(out, pieces_folder):
	"""Writes OUT's C again with the page moves proved; a line of what it did"""
	start = time.time()
	out = Path(out)
	header = (out / "program.h").read_text(encoding="ascii")
	refs = (out / "rom_refs.h").read_text(encoding="ascii")
	addresses = {name: int(address, 16) for name, address in
	             re.findall(r"^#define (\w+)_ADDRESS ROM_DATA\(\w+, 0x[0-9A-Fa-f]+u, (0x[0-9A-Fa-f]+)u\)", refs, re.M)}
	routines = routine_refs.listed(header)
	pieces, _, _ = rom_arrays.load(pieces_folder)
	texts, functions = {}, []
	for path in sorted(out.glob("*.c")):
		texts[path], found = parse_file(path)
		functions += found
	sites, wanted = [], set()          # [(function, call node, statement's top node, parents)]
	for function in functions:
		for what, item in function.body:
			for top in value_ranges.tops_of(what, item):
				parents = {}
				parents_of(top, parents)
				for node in top.walk():
					if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in MOVES:
						sites.append((function, node, top, parents))
						wanted.update(id(inner) for kid in node.kids[1:] for inner in kid.walk())
	ranges = value_ranges.analyse(functions, header, routines, rom_arrays.table_values(pieces), wanted, pages=True)
	counts, edits, rows = Counter(), defaultdict(list), []
	for function, node, top, parents in sites:
		text = texts[function.path]
		name = node.kids[0].op
		args = node.kids[1:]
		shown = " ".join(text[node.start:node.end].split())
		new, why = None, ""
		if len(args) != 2:
			why = "not two arguments"
		elif name == "LINKED" and (same := same_base(args, text, ranges)):
			# (the low half made of the base's own low half and a mask or a 16-bit value: the move is that mask or
			# that value on the whole base, whatever its page)
			new, why = same
			if parents.get(id(node)) is not None and parents[id(node)].kind not in ("paren", "assign", "call"):
				new = f"({new})"
		elif name == "LINKED" and (cut := narrowed(node, parents)):
			# (a cast to 16 bits or fewer keeps only the low part: the page goes, whatever it is)
			low = text[args[1].start:args[1].end]
			new = low if closes_at_end(low) or re.fullmatch(r"[\w.>\-]+", low) else f"({low})"
			why = f"cast to {cut}: the page is cut away"
		elif name == "LINKED" and (join := joined(args[0], text, function)):
			# (the base is two halves joined: the move keeps the high half, and is that join with the new low half)
			low = text[args[1].start:args[1].end]
			new = f"({join} << 16 | {low if is_cast16(low) else f'(uint16_t)({low})'})"
			why = "the base is a join: its high half is kept"
		elif name in ("LINKED", "PAGE_ADD"):
			base = ranges.range_of(args[0])
			if base is None:
				why = "the base's range is not known"
			elif base[1] > 0xFFFF or base[0] < 0:
				why = f"the base can be {base[0]:X}h-{base[1]:X}h"
			elif not sink(node, parents, top):
				why = "the value is not only converted where it goes"
			else:
				low = text[args[1].start:args[1].end]
				if name == "PAGE_ADD":
					new = f"(uint16_t)({held(text[args[0].start:args[0].end])} + {held(low)})"
				else:
					found = ranges.range_of(args[1])
					if is_cast16(low) or found is not None and 0 <= found[0] and found[1] <= 0xFFFF:
						new = low
						# (the argument's own parentheses, where the move is all of what is assigned or passed)
						parent = parents.get(id(node))
						if new.startswith("(") and closes_at_end(new) and (
								parent is None or parent.kind in ("assign", "call")):
							new = new[1:-1]
					else:
						new = f"(uint16_t)({low})"
				why = f"the base is {base[0]:X}h-{base[1]:X}h: page 0"
		elif name == "ref_step":
			base = args[0]
			table = base.kids[1].op if base.kind == "call" and base.kids[0].kind == "id" and \
				base.kids[0].op == "ROM_REF" and len(base.kids) == 2 and base.kids[1].kind == "id" else None
			offset = ranges.range_of(args[1])
			literal = number_of(args[1])
			if literal is not None:
				offset = (literal, literal)
			if table is None or table not in addresses:
				why = "the base is no datum's reference"
			elif offset is None:
				why = "the offset's range is not known"
			elif offset[0] < 0 or (addresses[table] & 0xFFFF) + offset[1] > 0xFFFF:
				why = f"the offset can be {offset[0]:X}h-{offset[1]:X}h, past {table}'s page"
			elif not sink(node, parents, top):
				why = "the value is not only converted where it goes"
			else:
				new = f"ROM_REF({table}) + {held(text[args[1].start:args[1].end])}"
				if parents.get(id(node)) is not None and parents[id(node)].kind not in ("paren", "assign", "call"):
					new = f"({new})"
				why = f"the offset is {offset[0]:X}h-{offset[1]:X}h: inside {table}'s page"
		elif name == "ref_link" and (base := ranges.range_of(args[0])) is not None and 0 <= base[0] \
				and base[1] <= 0xFFFF and sink(node, parents, top):
			# (a register the original used as a reference's page with nothing of a page in it: the base a number
			# under 10000h, the move its low half)
			low = text[args[1].start:args[1].end]
			found = ranges.range_of(args[1])
			new = low if is_cast16(low) or found is not None and 0 <= found[0] and found[1] <= 0xFFFF \
				else f"(uint16_t)({low})"
			why = f"the base is {base[0]:X}h-{base[1]:X}h: page 0"
		else:
			why = "a low byte"
			if name == "ref_link":
				found = ranges.range_of(args[0])
				why = "a link of the data's own (its base is a reference: " + \
				      ("of no known range)" if found is None else f"{found[0]:X}h-{found[1]:X}h)")
		if new is not None:
			counts[f"{name} written as a value"] += 1
			edits[function.path].append((node.start, node.end, new))
		else:
			counts[f"{name} kept"] += 1
		rows.append(f"{function.path.name}\t{function.name}\t{'value' if new else 'kept'}\t{why}\t{shown}")
	for path, changes in edits.items():
		# (a move inside another's argument: the outer one's text holds the inner one's as it was, which is put there
		# as it is written now)
		kept = []
		for first, past, new in sorted(changes, key=lambda change: (change[0], -change[1])):
			if kept and first < kept[-1][1]:
				outer_first, outer_past, outer_new = kept[-1]
				old = texts[path][first:past]
				if outer_new.count(old) > 1:
					raise SystemExit(f"page_links: a move inside another, twice in its text: {old!r}")
				# (none: the outer one's value left that argument out, the base of a move whose page is cut away)
				kept[-1] = (outer_first, outer_past, outer_new.replace(old, new))
				counts["inside another"] += 1
			else:
				kept.append((first, past, new))
		path.write_text(edited(texts[path], kept), encoding="ascii", newline="\n")
	(out / "page_links.txt").write_text("".join(row + "\n" for row in rows), encoding="ascii", newline="\n")
	counts["sweeps of the value ranges"] = ranges.sweeps
	return ", ".join(f"{key} {value}" for key, value in sorted(counts.items())) + f" ({time.time() - start:.1f} s)"
