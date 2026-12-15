"""
Name:        rom_refs.py
Description: the last pass of the C's writer (batch 13 of the typed C, docs/notes-addresses.md): the ROM's data by
             reference. Every address of a datum of the cartridge is a RomRef from a header of its own, which a port's
             build replaces, and every read through one goes through an accessor
Version:     0.1.0
Created:     14-12-2026
Modified:    14-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) after object_pointers, on the C as it is written. It writes:

  rom_refs.h   the NAME_ADDRESS of every datum of the cartridge (they leave program.h): what a port's build replaces
               with where it lays each piece out
  ref.h        RomRef and its accessors. On the PC a RomRef is the Pocket's address, so what the C keeps in the RAM
               is the Pocket's value; a port defines NGP_REF_PORT and gives its own

and rewrites the C: a ROM struct is read at ref_at(ref); a bus read at an address that may be a reference is
ref_read8/16/32 (a reference may point into the RAM: a hit box a record keeps for itself); a move within a 64 KB
block is ref_step, and a link by its low word (the sprites' 2-byte pointers) ref_link. The rest of IN_PAGE, which
only writes the low byte of a number, is written out.

A value "may be a reference" when something that is put in it may be one: a datum's address, a field the structs
declare as a reference, an entry of a table read 32 bits wide, a 32-bit read by a reference, or another such value
(through assignments, parameters and results). It is taken wide on purpose: a reference read with the bus's own
call is the mistake a port cannot take, one of the RAM read with ref_read is not.
"""
import re
from collections import Counter, defaultdict
from pathlib import Path

from object_pointers import edited, parse_file

ROM = (0x200000, 0x400000)
# the RAM's records and ROM structs: the fields that hold a reference (declared RomRef)
OBJECT_FIELDS = ("AniScript", "LvlData", "BodyBox", "AtkBox", "ScriptPtr", "MovePtr", "ListPtr", "ObjDef", "PartAni",
                 "NumSprites", "TextSpr", "PathData", "PalList1", "PalCursor1", "BtnTable")
STRUCT_FIELDS = {
	"LevelHdr": ("BlockMaps", "Blocks1", "Blocks2", "Collision", "Pal1", "Pal2", "TileData"),
	"LevelEntry": ("Header",), "LevelCur": ("Header",), "TileMap": ("Data",), "MapSlot": ("Map",),
	"TileReq": ("Src",), "BtnRef": ("Button",), "CollDef": ("FloorMap", "WallMap"), "TileRows": ("Rows",),
	"BossDef": ("PalDead", "PalNormal", "TileData", "TileMap"), "EscapeDef": ("Anim", "FaceDef"),
	"EggDef": ("Anim", "AnimBit3", "AnimBit4", "AnimBit5", "AnimLeft", "AnimRight"),
	"SSBGData": ("Map1", "Map2", "Tiles1", "Tiles2"), "YesNoLayout": ("Picks",), "RoomButton": ("PalsLit",),
	"TubePalCmd": ("Palettes",), "PalStep": ("Palettes",), "DacSample": ("Bytes",), "TubeDirJump": ("Target",),
	"TubeJump": ("Target",), "TubeCmd": ("Target",), "AniJump": ("Target",), "AniCond": ("Target",),
	"Boss4Move": ("Target",),
}
# fields of a narrower type that are a part of a reference (a 3-byte pointer in two fields, a low word)
PART_FIELD = re.compile(r"(Lo|Bank|Layout)$")
# the bus reads that stay: what is in the RAM by the way it is written
RAM_BY_FORM = re.compile(r"\bobj_addr\(")
NAME_OF_ADDRESS = re.compile(r"\b(\w+?)_ADDRESS\b")

HEADER = """/* A reference to the cartridge's data (RomRef) and what reads through one. A RomRef is 4 bytes: here the Pocket's
   address, so what the C keeps in the RAM is what the original had there. A port defines NGP_REF_PORT and gives its
   own of everything here, and its own rom_refs.h; a value under 10000h is then still the Pocket's RAM (or a
   register): a record's own hit box, a null pointer. The port's references add and compare as numbers do, pieces that
   follow each other in the cartridge stay together, and the data's pointers are rewritten as it lays them out. */
#ifndef REF_H
#define REF_H

#include <stdint.h>

typedef uint32_t RomRef;

#ifdef NGP_REF_PORT
#include "ref_port.h"
/* a datum's reference: the place 'offset' bytes into the array that holds it (ref_port.h's ROM_REF_IN) */
#define ROM_DATA(array, offset, address) ROM_REF_IN(array, offset)
#else
/* (rom_refs.h, where the data is laid out as arrays: the PC's reference is the Pocket's address) */
#define ROM_DATA(array, offset, address) (address)
/* a struct or a byte of the data, where it can be read */
#define ref_at(ref)     data_at(ref)
/* what a reference points at, the cartridge's or the RAM's */
#define ref_read8(ref)  ngp_read8(ref)
#define ref_read16(ref) ngp_read16(ref)
#define ref_read32(ref) ngp_read32(ref)
/* 'offset' bytes further on, within the reference's 64 KB block */
#define ref_step(ref, offset) ((((RomRef)(ref)) & 0xFFFF0000u) | (uint16_t)((uint32_t)(ref) + (uint32_t)(offset)))
/* the place a 2-byte pointer names, in the block of the reference 'base' (the sprites') */
#define ref_link(base, link)  ((((RomRef)(base)) & 0xFFFF0000u) | (uint16_t)(link))
#endif

#endif
"""


def closing(text, at):
	"""The place of the parenthesis that closes the one before 'at'"""
	depth = 1
	while depth:
		depth += {"(": 1, ")": -1}.get(text[at], 0)
		at += 1
	return at - 1


def arguments(text, at):
	"""The arguments of the call whose "(" is just before 'at', and the place past its ")" """
	end, depth, parts, first = closing(text, at), 0, [], at
	for place in range(at, end):
		depth += {"(": 1, "[": 1, ")": -1, "]": -1}.get(text[place], 0)
		if text[place] == "," and not depth:
			parts.append(text[first:place])
			first = place + 1
	parts.append(text[first:end])
	return [part.strip() for part in parts], end + 1


class Taint:
	"""The variables, parameters and results that may hold a reference"""

	def __init__(self, functions, data, fields):
		self.functions = {function.name: function for function in functions}
		self.data, self.fields = data, fields
		self.held = set()             # (function or "", name)
		self.scopes = {name: self.scope(function) for name, function in self.functions.items()}

	@staticmethod
	def scope(function):
		names = {name: stars for _, stars, name in function.params}
		for what, item in function.body:
			if what == "declaration":
				names.update({name: stars for stars, name, _, _ in item[1]})
		return names

	def key(self, function, node):
		while node.kind in ("paren", "cast"):
			node = node.kids[0]
		if node.kind == "id":
			return (function.name if node.op in self.scopes[function.name] else "", node.op)
		if node.kind == "unary" and node.op == "*" and node.kids[0].kind == "id":
			return function.name, "*" + node.kids[0].op
		return None

	def may(self, function, node):
		kind = node.kind
		if kind == "id":
			if node.op.endswith("_ADDRESS"):
				return node.op[:-8] in self.data
			return self.key(function, node) in self.held
		if kind in ("paren", "cast"):
			return node.op not in ("uint8_t", "int8_t", "int16_t") and self.may(function, node.kids[0])
		if kind == "member":
			return node.op in self.fields or bool(PART_FIELD.search(node.op)) or ("", "." + node.op) in self.held
		if kind == "call":
			name, args = node.kids[0].op, node.kids[1:]
			if name in ("TABLE32", "DATA32", "data32"):
				return True
			if name in ("ngp_read32", "ref_read32"):
				return self.may(function, args[0])
			if name in ("LINKED", "PAGE_ADD", "IN_PAGE", "ref_link", "ref_step", "AT8", "AT16", "AT32"):
				return self.may(function, args[0])
			if name in self.functions:
				return (name, "return") in self.held
			return False
		if kind == "unary":
			return node.op == "*" and self.key(function, node) in self.held
		if kind == "assign":
			return self.may(function, node.kids[1])
		if kind == "binary":
			if node.op in ("==", "!=", "<", ">", "<=", ">=", "&&", "||", ">>", "*", "/", "%"):
				return False
			if node.op == "&":
				# (a mask that keeps the low word at most leaves no reference)
				for side in node.kids:
					text = side.op if side.kind == "num" else ""
					if text and int(text.rstrip("uUlL"), 0) <= 0xFFFF:
						return False
			return any(self.may(function, kid) for kid in node.kids)
		if len(node.kids) >= 2 and node.op in ("?", "?:", None):      # a conditional
			return any(self.may(function, kid) for kid in node.kids[-2:])
		return any(self.may(function, kid) for kid in node.kids)

	def solve(self):
		"""Widens what may hold a reference until nothing more does"""
		flows = []                    # (key, function, node)
		pairs = []                    # (key, key): lent by pointer
		for function in self.functions.values():
			for what, item in function.body:
				if what == "declaration":
					nodes = []
					for stars, name, init, _ in item[1]:
						if init is not None:
							if not stars:
								flows.append(((function.name, name), function, init))
							nodes.append(init)
				else:
					nodes = [item]
					if what == "return":
						flows.append(((function.name, "return"), function, item))
				for top in nodes:
					for node in top.walk():
						if node.kind == "assign":
							target, value = node.kids
							if target.kind == "member":
								flows.append((("", "." + target.op), function, value))
							elif (key := self.key(function, target)) is not None:
								flows.append((key, function, value))
						elif node.kind == "call" and node.kids[0].op in self.functions:
							callee = self.functions[node.kids[0].op]
							for (_, stars, param), arg in zip(callee.params, node.kids[1:]):
								if not stars:
									flows.append(((callee.name, param), function, arg))
								elif arg.kind == "unary" and arg.op == "&":
									if (key := self.key(function, arg.kids[0])) is not None:
										pairs.append((key, (callee.name, "*" + param)))
								elif arg.kind == "id":
									pairs.append(((function.name, "*" + arg.op), (callee.name, "*" + param)))
		changed = True
		while changed:
			changed = False
			for key, function, node in flows:
				if key not in self.held and self.may(function, node):
					self.held.add(key)
					changed = True
			for first, second in pairs:
				for one, other in ((first, second), (second, first)):
					if one in self.held and other not in self.held:
						self.held.add(other)
						changed = True


def is_reference(function, node, data, fields, ram=frozenset(), seen=frozenset()):
	"""Whether 'node' is a reference for certain, by what is put in it in this function: a datum's address, a field
	declared RomRef, an entry of a 32-bit table, one of those moved. For a link by the low word and a move within a
	block, where the same C also builds a number out of two halves and must stay as it is. A variable a RAM record's
	macro ('ram') reads at is the RAM's"""
	if node.kind in ("paren", "cast"):
		return is_reference(function, node.kids[0], data, fields, ram, seen)
	if node.kind == "id":
		if node.op.endswith("_ADDRESS"):
			return node.op[:-8] in data
		if node.op in seen:
			return False
		seen = seen | {node.op}
		for what, item in function.body:
			tops = [init for _, _, init, _ in item[1] if init is not None] if what == "declaration" else [item]
			if any(one.kind == "call" and one.kids[0].op in ram and one.kids[1].kind == "id" and one.kids[1].op == node.op
			       for top in tops for one in top.walk()):
				return False
		for what, item in function.body:
			if what == "declaration":
				values = [init for _, name, init, _ in item[1] if name == node.op and init is not None]
			else:
				values = [one.kids[1] for one in item.walk() if one.kind == "assign" and one.op == "="
				          and one.kids[0].kind == "id" and one.kids[0].op == node.op]
			if any(is_reference(function, value, data, fields, ram, seen) for value in values):
				return True
		return False
	if node.kind == "member":
		return node.op in fields
	if node.kind == "call":
		name, args = node.kids[0].op, node.kids[1:]
		if name in ("TABLE32", "DATA32"):
			return True
		return name in ("LINKED", "PAGE_ADD", "ref_link", "ref_step") and \
			is_reference(function, args[0], data, fields, ram, seen)
	if node.kind == "binary" and node.op in ("+", "-"):
		return any(is_reference(function, kid, data, fields, ram, seen) for kid in node.kids)
	return False


def reference_globals(header, functions, data, fields, rom_structs):
	"""The RAM's 32-bit variables that keep a reference: what a ROM struct is read at, or what is given one"""
	variables = set(re.findall(r"^extern uint32_t (\w+);", header, re.M))
	macros = {name for name, _ in rom_structs}
	found = set()
	for function in functions:
		for what, item in function.body:
			tops = [init for _, _, init, _ in item[1] if init is not None] if what == "declaration" else [item]
			for top in tops:
				for node in top.walk():
					if node.kind == "call" and node.kids[0].op in macros:
						arg = node.kids[1]
						while arg.kind in ("paren", "cast"):
							arg = arg.kids[0]
						if arg.kind == "id" and arg.op in variables:
							found.add(arg.op)
					elif node.kind == "assign" and node.op == "=" and node.kids[0].kind == "id" \
							and node.kids[0].op in variables \
							and is_reference(function, node.kids[1], data, fields):
						found.add(node.kids[0].op)
	return found


def step_of_block(text, counts):
	"""(T_ADDRESS & 0xFFFF0000u) | (uint16_t)((T_ADDRESS & 0xFFFFu) + n), as the lifted C writes a move within the
	table's block: ref_step(T_ADDRESS, n)"""
	head = re.compile(r"\((\w+_ADDRESS) & 0xFFFF0000u\) \| \(uint16_t\)\(\(\1 & 0xFFFFu\) \+ ")
	while match := head.search(text):
		end = closing(text, match.end())
		offset = text[match.end():end]
		# (the move's own steps are rewritten first: the offset may hold another)
		offset = step_of_block(offset, counts)
		first, past = match.start(), end + 1
		if text[first - 1] == "(" and text[past] == ")" and not re.search(r"[\w\]]$", text[:first - 1]):
			first, past = first - 1, past + 1
		text = f"{text[:first]}ref_step({match.group(1)}, {offset}){text[past:]}"
		counts["ref_step"] += 1
	return text


def written_in_page(text, counts):
	"""IN_PAGE(value, byte) written out: it writes a value's low byte, and moves no reference"""
	while (at := text.rfind("IN_PAGE(")) >= 0:
		(base, low), past = arguments(text, at + len("IN_PAGE("))
		if not re.fullmatch(r"[\w>.\-]+(\(\w+\))?", base):
			base = f"({base})"
		if not re.match(r"\(uint8_t\)|(0x)?[0-9A-Fa-f]+u$", low):
			low = f"(uint8_t)({low})"
		new = f"({base} & 0xFFFFFF00u) | {low}"
		# (its own parentheses only where an operator beside it would take a half)
		if not (re.search(r"(?<![=!<>])= $|\breturn $", text[:at]) and text[past] == ";"):
			new = f"({new})"
		text = text[:at] + new + text[past:]
		counts["IN_PAGE written out"] += 1
	return text


def typed_fields(header, counts):
	"""program.h with the fields that hold a reference declared RomRef"""
	wanted = {"Object": OBJECT_FIELDS, **STRUCT_FIELDS}
	found = set()

	def struct(match):
		name, body = match.group(1), match.group(2)
		for field in wanted.get(name, ()):
			body, count = re.subn(rf"\buint32_t {field}\b", f"RomRef {field}", body)
			if count:
				found.add((name, field))
				counts["RomRef fields"] += count
		return f"struct {name}\n{{{body}\n}};"

	header = re.sub(r"^struct (\w+)\n\{(.*?)\n\};", struct, header, flags=re.S | re.M)
	missing = [f"{name}.{field}" for name, fields in wanted.items() for field in fields if (name, field) not in found]
	if missing:
		raise SystemExit(f"rom_refs: program.h has no 32-bit field {', '.join(missing)}")
	return header


def header_text(folder):
	"""program.h and, where the C has them apart, the data's addresses (rom_refs.h): what a checker reads names from"""
	return "".join((Path(folder) / name).read_text(encoding="utf-8")
	               for name in ("program.h", "rom_refs.h") if (Path(folder) / name).exists())


def apply(out):
	"""Writes OUT's C again with the ROM's data by reference; a line of what it did"""
	out = Path(out)
	header_path = out / "program.h"
	header = header_path.read_text(encoding="ascii")
	counts = Counter()

	# the sources: the inline moves and IN_PAGE first, as the parser reads them
	paths = sorted(out.glob("*.c"))
	for path in paths:
		text = path.read_text(encoding="ascii")
		new = written_in_page(step_of_block(text, counts), counts)
		if new != text:
			path.write_text(new, encoding="ascii", newline="\n")
	texts, functions = {}, []
	for path in paths:
		texts[path], found = parse_file(path)
		functions += found
	names = {function.name for function in functions}

	# the data: the cartridge's addresses that are no function of the C
	defines = re.findall(r"^#define (\w+)_ADDRESS (0x[0-9A-Fa-f]+)u\b(.*)\n", header, re.M)
	code = set(re.findall(r"\{ 0x([0-9A-F]{6})u, \w+ \},", (out / "table.c").read_text(encoding="ascii")))
	data = {name: (value, rest) for name, value, rest in defines
	        if ROM[0] <= int(value, 16) < ROM[1] and name not in names and f"{int(value, 16):06X}" not in code}

	rom_structs = re.findall(r"^#define (\w+)\(address\) \(\(const struct (\w+) \*\)data_at\(", header, re.M)
	fields = set(OBJECT_FIELDS).union(*STRUCT_FIELDS.values())
	ram = frozenset(re.findall(r"^#define (\w+)\(address\) ", header, re.M)) - {macro for macro, _ in rom_structs}
	taint = Taint(functions, data, fields)
	taint.solve()

	# the sources: each call that reads or moves a reference
	renames = {"ngp_read8": "ref_read8", "ngp_read16": "ref_read16", "ngp_read32": "ref_read32",
	           "LINKED": "ref_link", "PAGE_ADD": "ref_step"}
	for path in paths:
		edits = []
		for function in functions:
			if function.path != path:
				continue
			for what, item in function.body:
				nodes = [init for _, _, init, _ in item[1] if init is not None] if what == "declaration" else [item]
				for top in nodes:
					for node in top.walk():
						if node.kind != "call" or node.kids[0].op not in renames:
							continue
						name, base = node.kids[0].op, node.kids[1]
						moves = name in ("LINKED", "PAGE_ADD")
						if RAM_BY_FORM.search(texts[path][base.start:base.end]) or not (
								is_reference(function, base, data, fields, ram) if moves else taint.may(function, base)):
							counts[f"{name} left"] += 1
							continue
						edits.append((node.kids[0].start, node.kids[0].end, renames[name]))
						counts[renames[name]] += 1
		if edits:
			path.write_text(edited(texts[path], edits), encoding="ascii", newline="\n")

	# program.h: the data's addresses apart, the structs read by reference
	for name in data:
		header, found = re.subn(rf"^#define {name}_ADDRESS 0x[0-9A-Fa-f]+u\b.*\n", "", header, count=1, flags=re.M)
		counts["references"] += found
	header, found = re.subn(r"\*\)data_at\(address\)\)", "*)ref_at(address))", header)
	counts["ROM structs"] = found
	if "data_at(" in header:
		raise SystemExit("rom_refs: program.h still reads by data_at")
	header = typed_fields(header, counts)
	kept = reference_globals(header, functions, data, fields, rom_structs)
	for name in kept:
		header, found = re.subn(rf"^extern uint32_t {name};", f"extern RomRef {name};", header, flags=re.M)
		counts["RomRef variables"] += found
	for path in paths:
		text = path.read_text(encoding="ascii")
		new = re.sub(r"^uint32_t (\w+);", lambda match: f"RomRef {match.group(1)};" if match.group(1) in kept
		             else match.group(), text, flags=re.M)
		if new != text:
			path.write_text(new, encoding="ascii", newline="\n")
	include = '#include "ngp/game.h"\n'
	if include not in header:
		raise SystemExit("rom_refs: program.h does not include ngp/game.h")
	header = header.replace(include, include + '#include "ref.h"\n#include "rom_refs.h"\n', 1)
	header_path.write_text(header, encoding="ascii", newline="\n")

	lines = ["/* Where each datum of the cartridge is, as a reference (ref.h). These are the Pocket's addresses: a port's",
	         "   build gives this file anew, with where it lays each piece out. */", "#ifndef ROM_REFS_H",
	         "#define ROM_REFS_H", ""]
	lines += [f"#define {name}_ADDRESS {value}u{rest}" for name, (value, rest)
	          in sorted(data.items(), key=lambda entry: (int(entry[1][0], 16), entry[0]))]
	(out / "rom_refs.h").write_text("\n".join(lines + ["", "#endif", ""]), encoding="ascii", newline="\n")
	(out / "ref.h").write_text(HEADER, encoding="ascii", newline="\n")
	return ", ".join(f"{count} {what}" for what, count in sorted(counts.items()))


if __name__ == "__main__":
	import sys
	print(apply(sys.argv[1]))
