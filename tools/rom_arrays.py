"""
Name:        rom_arrays.py
Description: the cartridge's data as const C arrays (the rest of batch 13 of the typed C, docs/notes-typed-c.md): one
             array for each piece of assets/pieces (or for the pieces that follow each other), the data's pointers
             inside them as references to the arrays or as routine numbers, and the game's reads of a table as NAME[i]
Version:     0.2.0
Created:     15-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT, PIECES) as the writer's last pass (after widths, before facts.txt: the
facts hash the C), when assets/pieces is there; tools/rom_arrays.py OUT PIECES does the same alone. The pieces are the
cartridge's data as tools/data_assets.py builds them (their format is in its header): NAME ADDRESS FILE a line of
pieces.txt, and each piece's bytes and pointers (ref, ref24, ref16, dist16) in the theme's file. What it writes:

  rom_data.h            the arrays (extern), the data's names that are inside another piece's array (NAME is a macro
                        over it), NAME_COUNT (the elements from NAME to the end of its array), ROM_AT, and the macros
                        that write a pointer (PTR4, PTR3, LINK2, CODE4, CODE3: the PC's build writes the Pocket's
                        address, a build with NGP_REF_PORT the port's reference and the routine's number)
  rom_data/rom_*.c      the arrays, by the theme of the piece's file: const uint8_t NAME[size] = { ... }, and a
                        table of 16-bit or 32-bit values (uint16_t, RomRef) where the C reads it as one
  rom_data/rom_map.c    rom_pieces: each piece's place in them (address, size, array, offset), the check's table
  rom_refs.h            each NAME_ADDRESS as ROM_DATA(array, offset, address): the Pocket's address on the PC, a
                        reference to the place in the array in a build with NGP_REF_PORT (ref.h)

and rewrites the C: TABLE8/16/32(NAME, offset) read the table by an offset in bytes through the runtime (data_at);
where the offset is an index scaled by the width of the element, NAME[index]. The index is proved to be inside the
table where its range is known (a mask, the width of its type, a number) and written ROM_AT(NAME, index) elsewhere
(the PC's build checks it, a port's is the plain index); the offsets that are no scaled index stay TABLEn, each with
its reason in rom_data/rest.txt. DATA8/16/32 (a read at an address that is a reference) are ref_read8/16/32.

A group of pieces is one array: the pieces a reader goes on into (follows.txt), the pieces between a dist16 and what
it measures from (the distance has to stay), and the sprites' 64 KB block (200000-20FFFF: a ref16 is a place in it).
Pieces that nothing joins are an array each. A table is typed (16-bit, 32-bit values) when it is a piece of its own,
every read of it is scaled by the element's width, and its bytes are whole elements.

The subjects of LOADED (the pieces' files NAME and NAME_THEME: the tile sets) are no C arrays: the game loads them from
its assets (assets/pieces, each piece its own), the C reads them through their references, and the program holds none
of their bytes. Their names keep their ROM_DATA lines in rom_refs.h (the place in their piece: the Pocket's address on
the PC, the port's reference with NGP_REF_PORT) and their places in port_test's rom_ids.h; a TABLEn read of one stays
TABLEn (rest.txt says why), and the C may not read one as an array.
"""
import bisect
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

from extract_assets import find_rom
import routine_refs
import value_ranges
from object_pointers import edited, number_of, parse_file

SIZES = {"ref": 4, "ref24": 3, "ref16": 2, "dist16": 2}
BLOCK = (0x200000, 0x210000)                      # the sprites' block: a ref16 is a place in it
OBJECT_PTR_LIST = 0x39F580                                  # the cartridge address of ObjectPtrList
OBJECT_DEF_NONE_AT = 0xFFF8FFE8                         # what the type 0 object's definition is, the program reads it from the bytes past the table
PAST_READS = {"ObjectPtrList": "object_def"}      # tables whose index the game takes past the end, and the call that says what it reads
TABLE_CALLS = {"TABLE8": 1, "TABLE16": 2, "TABLE32": 4}
DATA_CALLS = {"DATA8": ("ref_read8", ""), "DATA16": ("ref_read16", ""), "DATA32": ("ref_read32", ""),
              "DATA8S": ("ref_read8", "int8_t"), "DATA16S": ("ref_read16", "int16_t"),
              "DATA32S": ("ref_read32", "int32_t")}
ELEMENTS = {1: "uint8_t", 2: "uint16_t", 4: "uint32_t"}
LOADED = ("tiles",)                               # the pieces' subjects (a file NAME or NAME_THEME) the game loads, not the C
TYPE_RANGE = {"uint8_t": (0, 0xFF), "int8_t": (-0x80, 0x7F), "uint16_t": (0, 0xFFFF), "int16_t": (-0x8000, 0x7FFF)}
CAST_LIMIT = {"uint8_t": 0xFF, "int8_t": 0x7F, "uint16_t": 0xFFFF, "int16_t": 0x7FFF}
CHECK_PROVED = bool(os.environ.get("ROM_CHECK_PROVED"))   # a variant of the C for the check: each proved index is read checked
CAST_OF = {limit: name for name, limit in CAST_LIMIT.items()}
RAM_WIDTH = {"8": "uint8_t", "16": "uint16_t", "32": "uint32_t"}
PER_LINE = 24                                      # bytes in a line of an array
MACROS = """/* The cartridge's data as C arrays (tools/rom_arrays.py). An array is one piece of assets/pieces, or the pieces that
   follow each other; NAME of a piece that is not the first of its array is a macro over it, NAME_COUNT the elements
   from there to the array's end. A pointer inside the data is written by what it points at: the PC's build writes the
   Pocket's address (so the arrays are the cartridge's bytes), a build with NGP_REF_PORT the port's reference to the
   place (ROM_REF_IN, ref_port.h: an integer constant, whose low 16 bits are the place within its array) and, for a
   routine, its number (table.c's list) */
#ifdef NGP_REF_PORT
#define ROM_PTR(array, offset, address)  ROM_REF_IN(array, offset)
#define ROM_CODE(name, address)          ((uint32_t)name##_ROUTINE)
#define ROM_LINK(array, offset, address) (ROM_REF_IN(array, offset) & 0xFFFFu)
#else
#define ROM_PTR(array, offset, address)  (address)
#define ROM_CODE(name, address)          (address)
#define ROM_LINK(array, offset, address) ((address) & 0xFFFFu)
#endif
#define ROM_BYTES2(value) (uint8_t)(value), (uint8_t)((value) >> 8)
#define ROM_BYTES3(value) (uint8_t)(value), (uint8_t)((value) >> 8), (uint8_t)((value) >> 16)
#define ROM_BYTES4(value) (uint8_t)(value), (uint8_t)((value) >> 8), (uint8_t)((value) >> 16), (uint8_t)((value) >> 24)
#define PTR4(array, offset, address)  ROM_BYTES4(ROM_PTR(array, offset, address))
#define PTR3(array, offset, address)  ROM_BYTES3(ROM_PTR(array, offset, address))
#define LINK2(array, offset, address) ROM_BYTES2(ROM_LINK(array, offset, address))
#define CODE4(name, address)          ROM_BYTES4(ROM_CODE(name, address))
#define CODE3(name, address)          ROM_BYTES3(ROM_CODE(name, address))
#define CODEA(address)                ROM_BYTES4(address)
#define CODEA3(address)               ROM_BYTES3(address)
/* the same as a value of a table of 32-bit values */
#define PTRV(array, offset, address)  ROM_PTR(array, offset, address)
#define CODEV(name, address)          ROM_CODE(name, address)
#define LINKV(array, offset, address) ROM_LINK(array, offset, address)

/* a datum's reference, as a RomRef: the Pocket's address on the PC, the place in the array in a port (ref.h) */
#define ROM_REF(name) name##_ADDRESS

/* a read past the end of a table's array is told apart: ROM_AT (below) notes it in the PC's build */
extern void rom_past_note(const char *table, uint32_t index);

/* an element of a table, its index not proved to be inside it (ROM_AT8/16/32 by the width of the element): the
   index is the game's own, and a read past the end is the game's bug. The PC's build notes it (rom_past_note) and reads
   what the cartridge holds there; a port's is the plain index, which reads what the array's layout has after it */
#ifdef NGP_REF_PORT
#define ROM_AT8(table, index)  ((table)[index])
#define ROM_AT16(table, index) ((table)[index])
#define ROM_AT32(table, index) ((table)[index])
#else
static inline uint8_t rom_at8(const char *name, const uint8_t *table, uint32_t index, uint32_t count, uint32_t address)
{
	if (index < count)
		return table[index];
	rom_past_note(name, index);
	return (uint8_t)ref_read8(address + index);
}
static inline uint16_t rom_at16(const char *name, const uint16_t *table, uint32_t index, uint32_t count, uint32_t address)
{
	if (index < count)
		return table[index];
	rom_past_note(name, index);
	return (uint16_t)ref_read16(address + index * 2u);
}
static inline uint32_t rom_at32(const char *name, const uint32_t *table, uint32_t index, uint32_t count, uint32_t address)
{
	if (index < count)
		return table[index];
	rom_past_note(name, index);
	return (uint32_t)ref_read32(address + index * 4u);
}
#define ROM_AT8(table, index)  rom_at8(#table, table, (uint32_t)(index), table##_COUNT, table##_ADDRESS)
#define ROM_AT16(table, index) rom_at16(#table, table, (uint32_t)(index), table##_COUNT, table##_ADDRESS)
#define ROM_AT32(table, index) rom_at32(#table, table, (uint32_t)(index), table##_COUNT, table##_ADDRESS)
#endif
"""
CHECK_MACROS = """/* (ROM_CHECK_PROVED: the variant for checking the proofs) an index the analysis proved inside its table, read checked:
   a read past the array's end is noted as ROM_PAST_LOG's file says */
#ifndef NGP_REF_PORT
static inline uint32_t rom_idx(const char *name, uint32_t index, uint32_t count)
{
	if (index >= count)
		rom_past_note(name, index);
	return index;
}
#define ROM_IDX(table, index) rom_idx(#table, (uint32_t)(index), table##_COUNT)
#else
#define ROM_IDX(table, index) (index)
#endif
"""
AFTER_COUNTS = """/* a level object's definition, by its type (ObjectPtrList[type - 1]). The table has 7Ah entries and the type is a
   byte: the program reads the 4 bytes at the index all the same, past the table's end. What it reads there is the
   cartridge's bytes after the table (ObjectPtrList_Past, index 7Ah to FEh, 133 words in rom_extra.c, mostly not
   references to anything: the bus has nothing at most of what they say, so a read through them gives 0, and the
   scenarios reach 18 of the indices), and for type 0 the index is 3FFFh (the cartridge's 3AF57C: FFF8FFE8h, a
   reference to nothing too): OBJECT_DEF_NONE, a definition of zeros, ObjectDef_None. A port keeps the 133 words
   as the cartridge has them, and a type read through one gives what the reference gives (zeros if nothing is there) */
#define OBJECT_DEF_NONE ROM_REF(ObjectDef_None)
extern const uint8_t ObjectDef_None[0x10];
extern const RomRef ObjectPtrList_Past[0x85];
static inline RomRef object_def(uint8_t type)
{
	const uint32_t index = (uint16_t)((type - 1u) * 4u) / 4u;

	if (index < ObjectPtrList_COUNT)
		return ObjectPtrList[index];
	if (type == 0u)
		return OBJECT_DEF_NONE;
	return ObjectPtrList_Past[index - ObjectPtrList_COUNT];
}
"""
PORT_TEST = """/* A port's references as the check has them (tools/rom_data_check.c, built with NGP_REF_PORT): where rom_ids.h lays
   the array out, and the place in it. A port gives its own: integer constants (24 bits, for the 3-byte pointers),
   over 10000h, and the sprites' block (ROMBase) at a multiple of 64 KB, so that the low 16 bits of a reference into
   it are the place in it */
#ifndef REF_PORT_H
#define REF_PORT_H

#include "rom_ids.h"

#define ROM_REF_IN(array, offset) (ROM_BASE_##array + (uint32_t)(offset))
#define ref_at(ref)     ((const uint8_t *)0)
#define ref_read8(ref)  0u
#define ref_read16(ref) 0u
#define ref_read32(ref) 0u
#define ref_step(ref, offset) ((ref) + (uint32_t)(offset))
#define ref_link(base, link)  (((base) & 0xFFFF0000u) | (uint16_t)(link))

#endif
"""


class Piece:
	def __init__(self, name, address, file):
		self.name, self.address, self.file = name, address, file
		self.items, self.size, self.group = [], 0, None

	@property
	def end(self):
		return self.address + self.size


class Group:
	"""The pieces one array holds, by address"""

	@property
	def loaded(self):
		"""Whether the game loads them from its assets and the C holds no array of them (LOADED)"""
		kinds = {piece.file.split("_")[0] in LOADED for piece in self.pieces}
		if len(kinds) > 1:
			raise SystemExit(f"rom_arrays: {self.name}: pieces the game loads in one array with pieces the C holds")
		return kinds == {True}

	def __init__(self, pieces):
		self.pieces = sorted(pieces, key=lambda piece: piece.address)
		self.head = self.pieces[0]
		self.name = self.head.name
		self.size = self.pieces[-1].end - self.head.address
		self.element = 1                  # the width of what the array holds (1, 2 or 4)
		self.references = False           # a typed table that holds references

	@property
	def elements(self):
		"""How many elements the array has (a typed table's last one can be a byte short: the program's byte past it)"""
		return -(-self.size // self.element)


def load(folder):
	"""({name: Piece}, {code name: address}, [(second, first)]) of assets/pieces"""
	folder = Path(folder)
	pieces, order = {}, []
	for line in (folder / "pieces.txt").read_text(encoding="ascii").splitlines():
		if line.strip() and not line.startswith("#"):
			name, address, file = line.split()
			pieces[name] = Piece(name, int(address, 16), file)
			order.append(name)
	for file in sorted({piece.file for piece in pieces.values()}):
		piece = None
		for line in (folder / f"{file}.txt").read_text(encoding="ascii").splitlines():
			if not line.strip() or line.startswith("#"):
				continue
			if line.startswith("["):
				piece = pieces[line[1:-1]]
				continue
			word, *rest = line.split()
			if word == "hex":
				piece.items.append(("hex", bytes.fromhex(rest[0])))
				piece.size += len(rest[0]) // 2
			elif word in ("ref", "ref24", "ref16"):
				piece.items.append((word, *split_target(rest[0])))
				piece.size += SIZES[word]
			elif word == "dist16":
				piece.items.append((word, *split_target(rest[0]), *split_target(rest[1])))
				piece.size += 2
			else:
				raise SystemExit(f"rom_arrays: {file}.txt: {line!r}")
	code = {}
	for line in (folder / "code.txt").read_text(encoding="ascii").splitlines():
		if line.strip() and not line.startswith("#"):
			name, address = line.split()
			code[name] = int(address, 16)
	follows = [tuple(line.split()) for line in (folder / "follows.txt").read_text(encoding="ascii").splitlines()
	           if line.strip() and not line.startswith("#")]
	return pieces, code, follows


def split_target(text):
	"""(name, offset) of NAME or NAME+0xNN"""
	name, _, offset = text.partition("+")
	return name, int(offset, 16) if offset else 0


def groups_of(pieces, follows):
	"""The groups: what follows (follows.txt), what a dist16 spans, and the sprites' block"""
	parent = {name: name for name in pieces}

	def find(name):
		while parent[name] != name:
			parent[name] = parent[parent[name]]
			name = parent[name]
		return name

	def join(first, second):
		parent[find(first)] = find(second)

	by_address = sorted(pieces.values(), key=lambda piece: piece.address)
	for second, first in follows:
		if pieces[first].end != pieces[second].address:
			raise SystemExit(f"rom_arrays: follows.txt: {second} is not right after {first}")
		join(first, second)
	position = {piece.name: place for place, piece in enumerate(by_address)}
	for piece in pieces.values():
		for item in piece.items:
			if item[0] == "dist16":
				low, high = sorted((position[item[1]], position[item[3]]))
				for place in range(low, high):
					if by_address[place].end != by_address[place + 1].address:
						raise SystemExit(f"rom_arrays: {piece.name}: a distance spans a gap at {by_address[place].name}")
					join(by_address[place].name, by_address[place + 1].name)
	block = [piece for piece in by_address if BLOCK[0] <= piece.address and piece.end <= BLOCK[1]]
	for piece in block[1:]:
		join(block[0].name, piece.name)
	members = defaultdict(list)
	for name, piece in pieces.items():
		members[find(name)].append(piece)
	groups = []
	for found in members.values():
		group = Group(found)
		if len(found) > 1 and group.pieces[0] not in block:
			for first, second in zip(group.pieces, group.pieces[1:]):
				if first.end != second.address:
					raise SystemExit(f"rom_arrays: a gap between {first.name} and {second.name} in one array")
		for piece in found:
			piece.group = group
		groups.append(group)
	return sorted(groups, key=lambda group: group.head.address)


class Types:
	"""The types of what an index can be made of: program.h's variables and fields, a function's locals"""

	def __init__(self, header):
		self.globals, self.fields = {}, defaultdict(list)
		for name, width, signed in re.findall(r"^#define (\w+) RAM(8|16|32)(S?)\(", header, re.M):
			self.globals[name] = RAM_WIDTH[width] if not signed else RAM_WIDTH[width].replace("u", "")
		for kind, name in re.findall(r"^extern (u?int(?:8|16|32)_t|RomRef) (\w+);", header, re.M):
			self.globals[name] = kind
		for kind, name in re.findall(r"\b(u?int(?:8|16|32)_t|RomRef)\s+(\w+)(?:\s*:\s*\d+)?\s*;", header):
			self.fields[name].append(kind)
		self.locals = {}

	def of_function(self, function):
		"""{name: [types]} of a function's parameters and locals ('' for a pointer)"""
		found = defaultdict(list)
		for type_, stars, name in function.params:
			found[name].append("" if stars else type_.split()[-1])
		for what, item in function.body:
			if what == "declaration":
				for stars, name, _, _ in item[1]:
					found[name].append("" if stars else item[0].split()[-1])
		return found

	def ranges(self, kinds):
		"""The hull of the ranges of types, None if one has no range"""
		low, high = None, None
		for kind in kinds:
			if kind not in TYPE_RANGE:
				return None
			first, last = TYPE_RANGE[kind]
			low = first if low is None else min(low, first)
			high = last if high is None else max(high, last)
		return None if low is None else (low, high)


def hull(first, second):
	return None if first is None or second is None else (min(first[0], second[0]), max(first[1], second[1]))


def range_of(node, types, scope):
	"""(lowest, highest) of what an expression can be, or None: from a number, a mask, the type of a variable or field.
	Arithmetic that could wrap is left to the ones that are exact (a range with a negative end proves nothing)"""
	kind = node.kind
	if kind == "num":
		value = number_of(node)
		return None if value is None else (value, value)
	if kind == "paren":
		return range_of(node.kids[0], types, scope)
	if kind == "id":
		if node.op in scope:
			return types.ranges(scope[node.op])
		return types.ranges([types.globals[node.op]]) if node.op in types.globals else None
	if kind == "member":
		return types.ranges(types.fields.get(node.op, ["?"]))
	if kind == "cast":
		inner = range_of(node.kids[0], types, scope)
		if node.op in TYPE_RANGE:
			low, high = TYPE_RANGE[node.op]
			return inner if inner and low <= inner[0] and inner[1] <= high else (low, high)
		if node.op in ("uint32_t", "int32_t"):
			return inner if inner and inner[0] >= 0 else None
		return None
	if kind == "choose":
		return hull(range_of(node.kids[1], types, scope), range_of(node.kids[2], types, scope))
	if kind == "call":
		name = node.kids[0].op
		if name in ("ref_read8", "DATA8", "TABLE8"):
			return (0, 0xFF)
		if name in ("ref_read16", "DATA16", "TABLE16"):
			return (0, 0xFFFF)
		return None
	if kind == "binary":
		left, right = node.kids
		first, second = range_of(left, types, scope), range_of(right, types, scope)
		literal = number_of(right)
		if node.op == "&":
			masks = [mask for mask in (number_of(left), literal) if mask is not None and mask >= 0]
			if masks:
				bound = min(masks)
				other = second if number_of(left) is not None else first
				return (0, min(bound, other[1]) if other and other[0] >= 0 else bound)
			return None
		if first is None:
			return None
		if node.op in (">>", "<<", "%", "/") and literal is not None and first[0] >= 0:
			if node.op == ">>":
				return (first[0] >> literal, first[1] >> literal)
			if node.op == "<<":
				return (first[0] << literal, first[1] << literal) if first[1] << literal < 1 << 32 else None
			if literal > 0:
				return (0, literal - 1) if node.op == "%" else (first[0] // literal, first[1] // literal)
		if second is None:
			return None
		if node.op == "+":
			return (first[0] + second[0], first[1] + second[1])
		if node.op == "-":
			return (first[0] - second[1], first[1] - second[0])
		if node.op == "*" and first[0] >= 0 and second[0] >= 0 and first[1] * second[1] < 1 << 32:
			return (first[0] * second[0], first[1] * second[1])
	return None


def scaled(node):
	"""(the index, the factor it is scaled by, the largest the casts around the product keep) of an offset: the
	index of an offset X * k, X << n or X * k * j, or the offset itself"""
	limit = 0xFFFFFFFF
	while node.kind == "paren" or node.kind == "cast":
		if node.kind == "cast":
			limit = min(limit, CAST_LIMIT.get(node.op, limit))
		node = node.kids[0]
	index, factor = product(node)
	return index, factor, limit


def product(node):
	"""(X, k) of X * k, X << n, X * k * j (the factors are numbers); (the node, 1) of anything else"""
	while node.kind == "paren":
		node = node.kids[0]
	if node.kind == "binary" and node.op in ("*", "<<"):
		left, right = node.kids
		value = number_of(right)
		if value is None and node.op == "*":
			left, right = right, left
			value = number_of(right)
		if value is not None and value >= 0:
			inner, more = product(left)
			return inner, more * (value if node.op == "*" else 1 << value)
	return node, 1


def index_text(text, node):
	"""An index as the C writes it: the number or expression with the casts to a wider type taken off"""
	while node.kind == "paren" or node.kind == "cast" and node.op in ("uint32_t", "int32_t"):
		node = node.kids[0]
	return text[node.start:node.end]


def table_reads(functions):
	"""[(function, call node)] of the reads of a table by its name"""
	reads = []
	for function in functions:
		for what, item in function.body:
			tops = [init for _, _, init, _ in item[1] if init is not None] if what == "declaration" else [item]
			for top in tops:
				for node in top.walk():
					if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in TABLE_CALLS:
						reads.append((function, node))
	return reads


def table_values(pieces):
	"""A function (name, width, first offset, last offset) -> (lowest, highest) of the entries of that table that an
	offset in the range can read, None where the table's bytes are not all plain data or the range leaves it"""
	cache = {}

	def values(name, width, first, last):
		piece = pieces.get(name)
		if piece is None or first < 0:
			return None
		if name not in cache:
			cache[name] = (b"".join(item[1] for item in piece.items) if all(item[0] == "hex" for item in piece.items)
			               else None)
		data = cache[name]
		if data is None or last + width > len(data):
			return None
		found = [int.from_bytes(data[at:at + width], "little") for at in range(first, last + 1)]
		return min(found), max(found)
	return values


def words_of(text):
	"""The words of a C text, with its comments out"""
	return set(re.findall(r"\b\w+\b", re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"', "", text, flags=re.S)))


def apply(out, pieces_folder, rom=None):
	"""Writes OUT's C again with the data as arrays; a line of what it did. rom: the folder with the cartridge's file
	(the bytes the program reads past a table's end), the repository's rom/ where there is none"""
	out = Path(out)
	image = Path(find_rom(rom or Path(__file__).resolve().parents[1] / "rom")).read_bytes()
	counts = Counter()
	pieces, code, follows = load(pieces_folder)
	assert pieces["ObjectPtrList"].address == OBJECT_PTR_LIST, "ObjectPtrList is not where object_past reads"
	groups = groups_of(pieces, follows)
	by_address = sorted(pieces.values(), key=lambda piece: piece.address)
	starts = [piece.address for piece in by_address]
	header_path = out / "program.h"
	header = header_path.read_text(encoding="ascii")
	routines = routine_refs.listed(header)
	refs_path = out / "rom_refs.h"
	refs_text = refs_path.read_text(encoding="ascii")
	named = {name: int(value, 16) for name, value in re.findall(r"^#define (\w+)_ADDRESS (0x[0-9A-Fa-f]+)u\b",
	                                                           refs_text, re.M)}

	def place(address):
		"""(the piece, the offset in it) that holds an address"""
		at = bisect.bisect_right(starts, address) - 1
		if at >= 0 and address < by_address[at].end:
			return by_address[at], address - by_address[at].address
		return None, 0

	paths = sorted(out.glob("*.c"))
	texts, functions = {}, []
	for path in paths:
		texts[path], found = parse_file(path)
		functions += found
	types = Types(header)
	scopes = {function.name: types.of_function(function) for function in functions}

	views = dict(re.findall(r"^#define (\w+) \(\(const (\w+) \*\)\1_data\)$", header, re.M))
	by_name = {name: {"uint8_t": 1, "int8_t": 1, "uint16_t": 2, "int16_t": 2, "uint32_t": 4, "int32_t": 4}[kind]
	           for name, kind in views.items() if any(
	               re.search(rf"(?<![\w\"]){name}\b(?!\w)", re.sub(rf"\bTABLE\d+\({name},", "", text))
	               for path, text in texts.items() if path.name != "table.c")}

	# the tables the C reads, and how: typed where every read is scaled by the element's width
	by_table = defaultdict(list)
	reads = table_reads(functions)
	for function, node in reads:
		by_table[node.kids[1].op if node.kids[1].kind == "id" else ""].append((function, node))
	ranges = value_ranges.analyse(functions, header, routines, table_values(pieces), {
		id(scaled(node.kids[2])[0]) for _, node in reads})
	counts["sweeps of the value ranges"] = ranges.sweeps
	rest = []                                   # (function, node, why, whether it is written as ROM_AT)
	edits = defaultdict(list)
	plan = {}
	for name, calls in sorted(by_table.items()):
		piece = pieces.get(name)
		if piece is None:
			rest += [(function, node, "a table of the BIOS (table.c's ngp_code_tables), not of the cartridge", False)
			         for function, node in calls]
			continue
		group = piece.group
		if group.loaded:
			rest += [(function, node, "the game loads it from its assets: the C holds no array of it", False)
			         for function, node in calls]
			continue
		offset = piece.address - group.head.address
		matched, loose = [], []
		for function, node in calls:
			width = TABLE_CALLS[node.kids[0].op]
			index, factor, limit = scaled(node.kids[2])
			literal = number_of(index)
			if (literal is not None and literal * factor % width == 0) or (literal is None and factor == width):
				matched.append((function, node, index, factor, limit, width))
			else:
				loose.append((function, node, width))
		widths = {TABLE_CALLS[node.kids[0].op] for _, node in calls}
		element, why = 1, ""
		if name in by_name:
			widths = widths | {by_name[name]}
		if len(widths) == 1 and (width := next(iter(widths))) > 1:
			if loose:
				why = "some of its reads are no index scaled by its width"
			elif len(group.pieces) > 1:
				why = "the piece is in an array with others"
			elif not typable(piece, width):
				why = "its bytes are no whole elements"
			else:
				element = width
				group.element = width
				group.references = any(item[0] in ("ref", "ref24") for item in piece.items)
		elif len(widths) > 1:
			why = "it is read at more than one width"
		plan[name] = (group.size - offset, element, why)
		for function, node, index, factor, limit, width in matched:
			if width != element:
				rest.append((function, node, f"a {width * 8}-bit read of a table kept as bytes: {why}", False))
				continue
			count = -(-(group.size - offset) // element)
			literal = number_of(index)
			if literal is not None:
				value, bounds = literal * factor // width, None
				proved = value < count and literal * factor <= limit
				shown = str(value)
			else:
				shown = index_text(texts[function.path], index)
				bounds = range_of(index, types, scopes[function.name])
				found = ranges.range_of(index)
				if found is not None:
					bounds = found if bounds is None else value_ranges.meet(bounds, found) or found
				proved = bool(bounds) and bounds[0] >= 0 and bounds[1] < count and bounds[1] * factor <= limit
			if proved:
				counts["TABLE -> NAME[index], proved"] += 1
				new = f"{name}[ROM_IDX({name}, {shown})]" if CHECK_PROVED else f"{name}[{shown}]"
			elif name in PAST_READS and literal is None and index.kind == "binary" and index.op == "-" \
					and number_of(index.kids[1]) == 1 and factor == 4 and element == 4:
				# (the type of a level object, minus one: type 0 reads the bytes past the table, so it is a call
				# that says what they are, rom_data.h's object_def)
				counts["TABLE -> object_def(type), the bytes past the end named"] += 1
				new = f"{PAST_READS[name]}({texts[function.path][index.kids[0].start:index.kids[0].end]})"
				rest.append((function, node, f"index {shown} of {count} elements: type 0 reads the bytes past the table "
				             f"(object_def says what they are)", "named"))
			else:
				counts["TABLE -> ROM_AT(NAME, index), not proved"] += 1
				if limit < 0xFFFFFFFF and (literal is None or literal * factor > limit):
					# the cast keeps part of the offset, as the Pocket's program read it
					shown = f"({CAST_OF[limit]})(({shown}) * {factor}u)" + (f" / {factor}u" if factor > 1 else "")
				new = f"ROM_AT{element * 8}({name}, {shown})"
				reason = ("its range is not known" if bounds is None else f"its range {bounds[0]}..{bounds[1]} reaches past the table"
				          if bounds[1] >= count else f"its range {bounds[0]}..{bounds[1]} goes below 0 or past what the cast keeps")
				rest.append((function, node, f"index {shown} of {count} elements: {reason}", True))
			edits[function.path].append((node.start, node.end, new))
		for function, node, width in loose:
			rest.append((function, node, "the offset is no index scaled by the width of the read: "
			             + texts[function.path][node.kids[2].start:node.kids[2].end], False))

	# DATAn: a read at an address that is a reference
	for function in functions:
		for what, item in function.body:
			tops = [init for _, _, init, _ in item[1] if init is not None] if what == "declaration" else [item]
			for top in tops:
				for node in top.walk():
					if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in DATA_CALLS:
						new, cast = DATA_CALLS[node.kids[0].op]
						edits[function.path].append((node.kids[0].start, node.kids[0].end, new))
						if cast:
							edits[function.path].append((node.start, node.start, f"(({cast})"))
							edits[function.path].append((node.end, node.end, ")"))
						counts["DATAn -> ref_readN"] += 1
	new_texts = {path: edited(texts[path], edits[path]) if path in edits else texts[path] for path in paths}

	# the arrays' names are nobody else's
	scalars = dict(re.findall(r"^#define (\w+) \(\*\(const (\w+) \*\)\1_data\)$", header, re.M))
	registry = set(views) | set(scalars)
	header, found = re.subn(r"^extern const void \*(\w+)_data;\n#define \1 \((?:\(const \w+ \*\)|\*\(const \w+ \*\))\1_data\)\n",
	                        "", header, flags=re.M)
	counts["registry views taken out"] = found
	# what the C reads of them by name: a scalar is the first bytes of its array, an array's elements are bytes
	for path in paths:
		if path.name == "table.c":
			continue
		text = new_texts[path]
		for name, kind in scalars.items():
			width = {"uint8_t": 1, "uint16_t": 2, "uint32_t": 4}[kind]
			value = f"{name}[0]" if width == 1 else "(" + " | ".join(
				f"{name}[{at}]" if not at else f"((uint32_t){name}[{at}] << {8 * at})" for at in range(width)) + ")"
			text, found = re.subn(rf"(?<![\w\"]){name}\b(?!\w)", value, text)
			counts["scalar data read by name"] += found
		new_texts[path] = text
	for name, width in by_name.items():
		if plan.get(name, (0, 1))[1] != width:
			raise SystemExit(f"rom_arrays: {name} is read by name as {width}-byte elements, its array has "
			                 f"{plan.get(name, (0, 1))[1]}")
	words = words_of(header)
	for text in texts.values():
		words |= words_of(re.sub(r"\bTABLE(8|16|32)\(\w+,", r"TABLE\1(", text))
	heads = {group.name for group in groups}
	own = heads | {name for name in named if name in pieces}
	if clash := sorted((own & words) - registry):
		raise SystemExit(f"rom_arrays: names of the data that the C uses for something else: {', '.join(clash[:20])}")
	include = '#include "rom_refs.h"\n'
	if include not in header:
		raise SystemExit("rom_arrays: program.h does not include rom_refs.h")

	def spot(piece, offset):
		"""(array, offset in the array) of a place in a piece"""
		return piece.group.name, piece.address - piece.group.head.address + offset

	# rom_refs.h: each datum as a place in an array
	lines = []
	for line in refs_text.splitlines():
		match = re.fullmatch(r"#define (\w+)_ADDRESS (0x[0-9A-Fa-f]+)u(.*)", line)
		if match and match.group(1) in named:
			piece, offset = place(int(match.group(2), 16))
			if piece is None:
				counts["data outside the pieces"] += 1
			else:
				array, where = spot(piece, offset)
				line = f"#define {match.group(1)}_ADDRESS ROM_DATA({array}, 0x{where:X}u, {match.group(2)}u){match.group(3)}"
		lines.append(line)
	lines.append(f"#define ObjectDef_None_ADDRESS ROM_DATA(ObjectDef_None, 0x0u, 0x{OBJECT_DEF_NONE_AT:06X}u)")
	rest_lines = write_data(out, pieces, groups, code, routines, named, spot, plan, counts, image)
	# the game's references by the name of the data: ROM_REF(NAME) (rom_data.h), no address in the game's C
	data_names = {match.group(1) for line in lines for match in [re.fullmatch(r"#define (\w+)_ADDRESS ROM_DATA\(.*", line)] if match}
	reference = re.compile(r"\b(\w+)_ADDRESS\b")
	for path in paths:
		if path.name == "table.c":
			continue                                 # (the registry of the runtime keeps the addresses)
		text = new_texts[path]
		text, found = reference.subn(lambda m: f"ROM_REF({m.group(1)})" if m.group(1) in data_names else m.group(0), text)
		counts["_ADDRESS -> ROM_REF(NAME)"] += found
		new_texts[path] = text

	for path, text in new_texts.items():
		if text != texts[path]:
			path.write_text(text, encoding="ascii", newline="\n")
	header_path.write_text(header.replace(include, include + '#include "rom_data.h"\n', 1), encoding="ascii",
	                       newline="\n")
	refs_path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
	listed = []
	for function, node, why, checked in sorted(rest, key=lambda entry: (entry[0].path.name, entry[1].start)):
		text = new_texts[function.path] if False else texts[function.path]
		line = text.count("\n", 0, node.start) + 1
		listed.append(f"{function.path.name}:{line}: {'ROM_AT ' if checked is True else 'NAMED  ' if checked else 'TABLE  '}{text[node.start:node.end]}: {why}")
	(out / "rom_data" / "rest.txt").write_text("\n".join(listed) + "\n", encoding="ascii", newline="\n")
	counts["reads left as TABLE"] = sum(1 for entry in rest if entry[3] is False)
	return ", ".join(f"{count} {what}" for what, count in sorted(counts.items()))


def typable(piece, width):
	"""Whether a piece's bytes are whole elements of 'width' bytes (the last may be short)"""
	offset = 0
	for place, item in enumerate(piece.items):
		if item[0] == "hex":
			offset += len(item[1])
		elif item[0] in ("dist16", "ref16") and width == 2 or item[0] == "ref" and width == 4:
			if offset % width:
				return False
			offset += SIZES[item[0]]
		else:
			return False
	return True


def write_data(out, pieces, groups, code, routines, named, spot, plan, counts, image):
	"""rom_data.h, rom_data/rom_*.c and rom_map.c"""
	folder = out / "rom_data"
	folder.mkdir(exist_ok=True)
	for old in folder.glob("*.c"):
		old.unlink()

	def address_of(name, offset):
		return (pieces[name].address if name in pieces else code[name]) + offset

	def pointer(item, value):
		"""The text of a pointer item: its bytes, or (value) what a table of 16 or 32-bit values holds"""
		kind = item[0]
		if kind == "dist16":
			distance = address_of(item[1], item[2]) - address_of(item[3], item[4])
			if not 0 <= distance <= 0xFFFF:
				raise SystemExit(f"rom_arrays: {item[1]} is {distance} bytes from {item[3]}: not 16 bits")
			return f"0x{distance:04X}u" if value else f"0x{distance & 0xFF:02X}, 0x{distance >> 8:02X}"
		target, offset = item[1], item[2]
		address = address_of(target, offset)
		if target in pieces:
			array, where = spot(pieces[target], offset)
			arguments = f"{array}, 0x{where:X}u, 0x{address:06X}u"
			if kind == "ref16":
				return f"LINKV({arguments})" if value else f"LINK2({arguments})"
			return f"PTRV({arguments})" if value else f"{'PTR4' if kind == 'ref' else 'PTR3'}({arguments})"
		counts["pointers to code"] += 1
		if target in routines and not offset and routines[target] == address:
			return (f"CODEV({target}, 0x{address:06X}u)" if value
			        else f"{'CODE4' if kind == 'ref' else 'CODE3'}({target}, 0x{address:06X}u)")
		counts["pointers to code with no number"] += 1
		return f"0x{address:06X}u" if value else f"{'CODEA' if kind == 'ref' else 'CODEA3'}(0x{address:06X}u)"

	by_file = defaultdict(list)
	for group in groups:
		if group.loaded:
			counts["pieces the game loads, no array"] += len(group.pieces)
			continue
		by_file[group.head.file].append(group)
	rows = []
	for file, members in sorted(by_file.items()):
		lines = ["#include <stdint.h>", "", '#include "program.h"', ""]
		for group in members:
			kind = "RomRef" if group.references else ELEMENTS[group.element]
			lines += [f"const {kind} {group.name}[0x{group.elements:X}] =", "{"]
			cursor = group.head.address
			for piece in group.pieces:
				if piece.address > cursor:
					lines += [f"\t/* the program's code, {piece.address - cursor:#x} bytes */"] + zeros(piece.address - cursor)
				if len(group.pieces) > 1:
					lines.append(f"\t/* {piece.name} {piece.address:06X} */")
				if group.element > 1:
					values = []
					for item in piece.items:
						if item[0] == "hex":
							data = item[1]
							values += [f"0x{int.from_bytes(data[first:first + group.element], 'little'):0{group.element * 2}X}u"
							           for first in range(0, len(data), group.element)]
						else:
							values.append(pointer(item, True))
					lines += ["\t" + ", ".join(values[first:first + 8]) + "," for first in range(0, len(values), 8)]
				else:
					for item in piece.items:
						if item[0] == "hex":
							data = item[1]
							lines += ["\t" + ",".join(f"0x{byte:02X}" for byte in data[first:first + PER_LINE]) + ","
							          for first in range(0, len(data), PER_LINE)]
						else:
							lines.append("\t" + pointer(item, False) + ",")
				cursor = piece.end
				rows.append((piece, group))
			lines += ["};", ""]
		(folder / f"rom_{file}.c").write_text("\n".join(lines), encoding="ascii", newline="\n")

	declarations = ["/* The cartridge's data as C arrays (tools/rom_arrays.py) */", "#ifndef ROM_DATA_H", "#define ROM_DATA_H", "",
	                "#include <stdint.h>", "", MACROS]
	for group in groups:
		if group.loaded:
			continue
		kind = "RomRef" if group.references else ELEMENTS[group.element]
		declarations.append(f"extern const {kind} {group.name}[0x{group.elements:X}];")
	declarations.append("")
	counted = set()
	for name in sorted(named, key=lambda name: (pieces[name].address if name in pieces else 0, name)):
		piece = pieces.get(name)
		if piece is None or piece.group.loaded:
			continue
		group = piece.group
		offset = piece.address - group.head.address
		if offset:
			declarations.append(f"#define {name} (&{group.name}[0x{offset // group.element:X}])")
		declarations.append(f"#define {name}_COUNT 0x{-(-(group.size - offset) // group.element):X}u")
		counted.add(name)
	declarations += ["", AFTER_COUNTS]
	if CHECK_PROVED:
		declarations += ["", CHECK_MACROS]
	(out / "rom_data.h").write_text("\n".join(declarations + ["", "#endif", ""]), encoding="ascii", newline="\n")

	(folder / "rom_extra.c").write_text("\n".join(EXTRA + object_past(image)), encoding="ascii", newline="\n")
	table = ['#include <stdint.h>', '#include <stdio.h>', '#include <stdlib.h>', '', '#include "program.h"', '',
	         "typedef struct { uint32_t address, size; const void *array; uint32_t offset; unsigned width; } rom_piece;",
	         "", "extern const rom_piece rom_pieces[];", "extern const unsigned rom_piece_count;", "",
	         "const rom_piece rom_pieces[] =", "{"]
	for piece, group in sorted(rows, key=lambda row: row[0].address):
		table.append(f"\t{{ 0x{piece.address:06X}u, 0x{piece.size:X}u, {group.name}, "
		             f"0x{piece.address - group.head.address:X}u, {group.element} }},")
	table += ["};", "", f"const unsigned rom_piece_count = {len(rows)};", ""] + PAST_NOTE
	(folder / "rom_map.c").write_text("\n".join(table) + "\n", encoding="ascii", newline="\n")
	# a port's side as the check has it (tools/rom_data_check.c): the arrays laid out one after the other from 10000h
	# (so every reference is over 10000h, and the sprites' block starts at a multiple of 64 KB), a reference its
	# array's place and the place in it: 24 bits, which a 3-byte pointer holds. What a port with its own layout replaces
	port = folder / "port_test"
	port.mkdir(exist_ok=True)
	base, bases = 0x10000, []
	for group in groups:
		bases.append(f"#define ROM_BASE_{group.name} 0x{base:X}u\n")
		base += (group.size + 15) & ~15
	bases.append(f"#define ROM_BASE_ObjectDef_None 0x{base:X}u\n")
	base += 16
	if base > 0xFFFFFF:
		raise SystemExit("rom_arrays: the arrays do not fit the 24 bits of a 3-byte pointer")
	(port / "rom_ids.h").write_text("/* where the check's port has each array (tools/rom_arrays.py) */\n" + "".join(bases),
	                                encoding="ascii", newline="\n")
	(port / "ref_port.h").write_text(PORT_TEST, encoding="ascii", newline="\n")
	counts["arrays"] = sum(not group.loaded for group in groups)
	counts["pieces"] = len(rows)
	return []


EXTRA = ["#include <stdint.h>", "", '#include "program.h"', "",
         "/* the definition of a level object of type 0: zeros, as every read through the reference the program has gives */",
         "const uint8_t ObjectDef_None[0x10] = { 0 };", ""]
PAST_FIRST, PAST_LAST = 0x7A, 0xFE          # the indices of ObjectPtrList the program reads past its end (type 7Bh to FFh)


def object_past(image):
	"""The C of ObjectPtrList_Past: the cartridge's words after ObjectPtrList, as the program reads them"""
	start = OBJECT_PTR_LIST - 0x200000
	words = [int.from_bytes(image[start + 4 * index:start + 4 * index + 4], "little") for index in range(PAST_FIRST, PAST_LAST + 1)]
	lines = ["/* what the program reads past the end of ObjectPtrList (rom_data.h's object_def): the cartridge's words after it */",
	         f"const RomRef ObjectPtrList_Past[0x{len(words):X}] =", "{"]
	lines += [f"\t0x{word:08X}u," for word in words]
	return lines + ["};", ""]
PAST_NOTE = [
	"/* a read past the end of a table (ROM_AT, ROM_PAST), in the PC's build: the file ROM_PAST_LOG names gets a line */",
	"void rom_past_note(const char *table, uint32_t index)",
	"{",
	"\tstatic FILE *log;",
	"\tstatic int tried;",
	"",
	"\tif (!tried)",
	"\t{",
	"\t\tconst char *name = getenv(\"ROM_PAST_LOG\");",
	"",
	"\t\ttried = 1;",
	"\t\tlog = name ? fopen(name, \"a\") : NULL;",
	"\t}",
	"\tif (log)",
	"\t{",
	"\t\tfprintf(log, \"%s %u\\n\", table, (unsigned)index);",
	"\t\tfflush(log);",
	"\t}",
	"}",
	"",
]


def zeros(count):
	"""The bytes of a hole between pieces (the sprites' block has the program's code there)"""
	return ["\t" + ",".join(["0x00"] * min(PER_LINE, count - first)) + "," for first in range(0, count, PER_LINE)]


if __name__ == "__main__":
	import sys
	print(apply(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
