"""
Name:        halves.py
Description: the values the C writes by parts and reads whole held in a union (word32, word16): a part written as
             the part (v.lo = e), the whole read as the whole (v.whole), with no join of halves and no mask
Version:     0.1.1
Created:     16-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) after tools/plain_casts.py, last of all. by_part cuts a register into the
parts the code writes apart, and where the whole is read again the C joins them: '(uint32_t)H << 16 | L', or with the
low half in bytes '(uint32_t)H << 16 | (uint16_t)(B1 << 8 | B0)'; where it keeps a value whole, a write of one part
is a mask: '(v & ~0xFFu) | e'. Here each such value, local to a function (no parameter: a port's prototypes stay),
is one union:

  - the parts that are joined with each other only (each variable in one join's parts, the same everywhere): a word32
    V whose members are the parts (H V.hi, L V.lo, B1 V.b1, B0 V.b0), each join V.whole, each '(uint16_t)(B1 << 8 |
    B0)' V.lo; a write of one byte of L in a mask is a write of that byte, V.b0 = e;
  - a 16- or 32-bit local v written in part: a word16 or word32, each such write the part (v.lo = e, v.hi = e, v.b2 =
    e...), each other place of it v.whole.

A union lays its members out from its first byte, and both compilers the C is for are little endian (the PC's, and
SDCC's Z80), so the low part comes first on both: V.whole is the join, V.lo = e the write of the low half.
OUT/halves.txt lists each union and the variables it holds, for tools/check_casts.py, which works each statement out
with V's members read from (and written to) the variables they replace.

    py -I tools/halves.py OUT
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from object_pointers import flat, parse_file  # noqa: E402
from plain_casts import Header, Unit, fits, join_halves, literal, signatures  # noqa: E402

# the unions: their members as (first bit, bits), the whole first
# what the pass does: the values read joined (GROUPS), the values written in part (SINGLES), the casts to a part
# written as the part (CUTS)
GROUPS, SINGLES, CUTS = True, True, True
MEMBERS = {
	"word32": {"whole": (0, 32), "lo": (0, 16), "hi": (16, 16), "b0": (0, 8), "b1": (8, 8), "b2": (16, 8), "b3": (24, 8)},
	"word16": {"whole": (0, 16), "lo": (0, 8), "hi": (8, 8)},
}
WORDS = {8: "uint8_t", 16: "uint16_t", 32: "uint32_t"}
TYPEDEFS = """
/* A value the C writes or reads by parts as well as whole (tools/halves.py): .whole, its halves .lo and .hi, and in
   a word32 its bytes .b0 (the lowest) to .b3. A union lays its members out from its first byte, and the PC and the
   Z80 are both little endian, so the low part comes first on both compilers. */
typedef union word32
{
	uint32_t whole;
	struct
	{
		uint16_t lo;
		uint16_t hi;
	};
	struct
	{
		uint8_t b0;
		uint8_t b1;
		uint8_t b2;
		uint8_t b3;
	};
} word32;

typedef union word16
{
	uint16_t whole;
	struct
	{
		uint8_t lo;
		uint8_t hi;
	};
} word16;
"""


def member_at(word, first, bits):
	for name, place in MEMBERS[word].items():
		if place == (first, bits):
			return name
	return None


def bare(node):
	while node.kind == "paren":
		node = node.kids[0]
	return node


def number(node):
	node = bare(node)
	if node.kind == "num":
		found = literal(node.op, 32)
		return found[0] if found else None
	return None


def zero_init(init):
	return init is None or number(init) == 0


def locals_of(function):
	"""{name: (type, declaration statement, init)} of the function's plain locals"""
	found = {}
	for what, node in flat(function.tree):
		if what == "declaration":
			words = node[0]
			if "static" in words.split() or "struct" in words.split():
				continue
			for stars, name, init, text in node[1]:
				if not stars and "[" not in text.split("=")[0]:
					found[name] = (words, node, init)
	return found


def parents_of(function):
	parents, roots = {}, []

	def index(node, parent):
		parents[id(node)] = parent
		for place, kid in enumerate(node.kids):
			index(kid, (node, place))
	for what, node in flat(function.tree):
		if what == "declaration":
			for stars, name, init, text in node[1]:
				if init is not None:
					roots.append(init)
		elif node is not None:
			roots.append(node)
	for root in roots:
		index(root, None)
	return roots, parents


def outer_paren(node, parents):
	"""the outermost parentheses round 'node' (or node)"""
	parent = parents.get(id(node))
	while parent is not None and parent[0].kind == "paren":
		node = parent[0]
		parent = parents.get(id(node))
	return node


def bytes_of(node):
	"""(B1, B0) of a '(uint16_t)(B1 << 8 | B0)' of two variables, else None"""
	node = bare(node)
	if node.kind != "cast" or node.op != "uint16_t":
		return None
	inner = bare(node.kids[0])
	if inner.kind != "binary" or inner.op != "|":
		return None
	high, low = bare(inner.kids[0]), bare(inner.kids[1])
	if high.kind != "binary" or high.op != "<<" or number(high.kids[1]) != 8:
		return None
	high = bare(high.kids[0])
	if high.kind != "id" or low.kind != "id":
		return None
	return high.op, low.op


def partial(root, name, bits):
	"""(first bit, bits, the part's C node, its start and end in the text) of a statement 'name = (name & MASK) | e'
	that writes one byte or half of a value of 'bits' bits (e, or (e << first)), else None"""
	root = bare(root)
	if root.kind != "assign" or root.op != "=" or bare(root.kids[0]).kind != "id" or bare(root.kids[0]).op != name:
		return None
	value = bare(root.kids[1])
	if value.kind != "binary" or value.op != "|":
		return None
	left = bare(value.kids[0])
	if left.kind != "binary" or left.op != "&" or bare(left.kids[0]).kind != "id" or bare(left.kids[0]).op != name:
		return None
	mask = bare(left.kids[1])
	if mask.kind == "unary" and mask.op == "~" and number(mask.kids[0]) is not None:
		cleared = number(mask.kids[0]) & ((1 << bits) - 1)
	elif number(mask) is not None:
		cleared = ~number(mask) & ((1 << bits) - 1)
	else:
		return None
	if cleared == 0:
		return None
	first = (cleared & -cleared).bit_length() - 1
	width = (cleared >> first).bit_length()
	if cleared != ((1 << width) - 1) << first or width not in (8, 16) or first % 8:
		return None
	new = bare(value.kids[1])
	written = None      # (a number's part, written as a number)
	if first and number(new) is not None:
		if number(new) & ((1 << first) - 1) or number(new) >> first >= 1 << width:
			return None
		part = number(new) >> first
		written = f"0x{part:X}u" if part > 9 else f"{part}u"
	elif first:
		if new.kind != "binary" or new.op != "<<" or number(new.kids[1]) != first:
			return None
		new = bare(new.kids[0])
	return first, width, new, written


def fits_part(node, bits, unit, written=None):
	"""e's value has no more bits than the part on both compilers (by plain_casts' types and bounds)"""
	if written is not None:
		return True
	return all(fits(typer.value(bare(node)), (bits, False)) for typer in unit.typers)


class Function:
	def __init__(self, function, text, header=None, results=None):
		self.function, self.text = function, text
		self.unit = Unit(function, header, results) if header is not None else None
		self.params = {name: words for words, stars, name in function.params if not stars}
		self.locals = locals_of(function)
		self.roots, self.parents = parents_of(function)
		self.ids = defaultdict(list)       # name -> its id nodes
		for root in self.roots:
			for node in root.walk():
				if node.kind == "id":
					parent = self.parents.get(id(node))
					if parent is not None and parent[0].kind == "call" and parent[1] == 0:
						continue
					self.ids[node.op].append(node)
		self.types = {name: words for name, (words, _, _) in self.locals.items()}

	def usable(self, name, word):
		"""a local of the type, set to 0 where it is declared, or a parameter of the type"""
		if name in self.params:
			return self.params[name] == word
		return name in self.locals and self.types[name] == word and zero_init(self.locals[name][2])

	def groups(self):
		"""[(parts {variable: (first bit, bits)}, [join nodes], [byte pairs' nodes])] of the parts of one value joined
		with each other only"""
		joins = []
		for root in self.roots:
			for node in root.walk():
				found = join_halves(node)
				if found is None:
					continue
				hi, lo = bare(found[0].kids[0]), bare(found[1])
				parts = {hi.op: (16, 16)} if hi.kind == "id" else None
				if parts is not None and lo.kind == "id":
					parts[lo.op] = (0, 16)
				elif parts is not None and bytes_of(lo) is not None:
					b1, b0 = bytes_of(lo)
					parts.update({b1: (8, 8), b0: (0, 8)})
				else:
					parts = None
				joins.append((parts, node))
		signature = defaultdict(set)        # variable -> the parts of each join it is in
		for parts, node in joins:
			if parts is None or len(parts) != len({*parts}) or len(parts) < 2:
				continue
			for name in parts:
				signature[name].add(tuple(sorted(parts.items())))
		found = []
		for key in sorted({tuple(sorted(parts.items())) for parts, _ in joins if parts}):
			parts = dict(key)
			if len(parts) < 2 or any(signature[name] != {key} for name in parts):
				continue
			if not all(self.usable(name, WORDS[bits]) for name, (_, bits) in parts.items()):
				continue
			nodes = [node for each, node in joins if each and tuple(sorted(each.items())) == key]
			found.append((parts, nodes))
		return found

	def partial_writes(self, name, bits, first_bit=0):
		"""[(root, first bit, bits, e)] of the statements that write a part of 'name' (a value of 'bits' bits, at
		first_bit of its union) in a mask"""
		writes = []
		for root in self.roots:
			got = partial(root, name, bits)
			if got is not None and fits_part(got[2], got[1], self.unit, got[3]):
				writes.append((root, got[0] + first_bit, got[1], got[2], got[3]))
		return writes


def union_name(parts, names):
	"""the union's name: the low part's or high part's less its '_lo', '_hi', '_b0' (keeping a '_2'), where nothing
	else in the file has that name; else the low part's own"""
	by_place = {place: name for name, place in parts.items()}
	tries = []
	for place, suffix in (((0, 16), "lo"), ((0, 16), "low"), ((16, 16), "hi"), ((0, 8), "b0")):
		name = by_place.get(place)
		if name is None:
			continue
		found = re.fullmatch(rf"(\w+?)_{suffix}(_\d+)?", name)
		if found:
			tries.append(found.group(1) + (found.group(2) or ""))
	for name in tries:
		if name not in names:
			return name
	return by_place.get((0, 16)) or by_place.get((0, 8))


def declaration_edits(text, unit, removed, added):
	"""the edits of the function's declarations: each local of 'removed' taken out of its own (the others and their
	initialisers as they are), each union of 'added' (name -> type) declared on a line before the first declaration"""
	edits = []
	statements = {}
	for name in removed:
		statement = unit.locals[name][1]
		statements[id(statement)] = statement
	first = None
	for what, node in flat(unit.function.tree):
		if what == "declaration":
			first = node
			break
	for statement in statements.values():
		words, declarators, start, end = statement
		if all(each in removed for _, each, _, _ in declarators):
			line_start = text.rfind("\n", 0, start) + 1
			edits.append((line_start, end + 1 if text[end:end + 1] == "\n" else end, ""))
			continue
		at = start + len(words)
		spans = []
		for _, each, _, decl in declarators:
			found = re.compile(r"(?<!\w)" + re.escape(decl) + r"(?!\w)").search(text, at, end).start()
			spans.append((each, found, found + len(decl)))
			at = found + len(decl)
		last_kept = max(place for place, (each, _, _) in enumerate(spans) if each not in removed)
		for place, (each, first_char, past) in enumerate(spans[:last_kept]):
			if each in removed:
				edits.append((first_char, spans[place + 1][1], ""))       # ("x = 0, " up to the next one)
		if last_kept + 1 < len(spans):
			edits.append((spans[last_kept][2], spans[-1][2], ""))          # (", x = 0, y = 0" after the last kept one)
	if added:
		if first is not None:
			start = first[2]
			line_start = text.rfind("\n", 0, start) + 1
			indent, after = text[line_start:start], ""
		else:
			# (a function that declared nothing: the unions on the lines after its "{", then an empty one)
			line_start = text.index("\n", unit.function.body_start) + 1
			indent, after = "\t", "\n"
		lines = "".join(f"{indent}{word} {name} = {{ {start if start is not None else 0} }};\n"
		                for name, (word, start) in sorted(added.items(), key=lambda item: (item[1][0], item[0])))
		edits.append((line_start, line_start, lines + after))
	return edits


def statements_start(function, text):
	"""(line start, indent) of the function's first statement after its declarations, or None"""
	for statement in function.tree:
		if statement[0] != "declaration":
			first = statement_start(statement)
			if first is None:
				return None
			line_start = text.rfind("\n", 0, first) + 1
			line = text[line_start:first]
			return line_start, line[:len(line) - len(line.lstrip())]
	return None


def statement_start(statement):
	"""the first character of a statement of the tree (of its first expression or statement), or None"""
	what = statement[0]
	if what in ("expression", "return", "if", "while", "switch") and statement[1] is not None:
		return statement[1].start       # (an if's or a loop's test is on the line of its keyword)
	if what == "for":
		found = [node.start for node in statement[1:4] if node is not None]
		return min(found) if found else None
	return None


def body_end(text, function):
	"""the character past the function's closing '}'"""
	found = re.compile(r"^\}", re.M).search(text, function.body_start)
	return found.end() if found else len(text)


def rewrite(path, header, results, program_names=frozenset()):
	"""the file with its unions; [(function, union, type, [(variable, first bit, bits, how it comes in)])] of them,
	and {function: {parameter: its new name}}"""
	text, functions = parse_file(path)
	edits, done, renamed = [], [], {}
	file_names = set(re.findall(r"\b[A-Za-z_]\w*\b", text))
	for function in functions:
		unit = Function(function, text, header, results)
		# (what a union may not be named: what this function names, and what the program names outside functions)
		own_names = set(re.findall(r"\b[A-Za-z_]\w*\b", text[function.header[0]:body_end(text, function)])) | program_names
		added, removed, taken = {}, set(), set()
		unions = []         # (name, type, parts, joins, how each part comes in, initial value's text)
		entry_at = statements_start(function, text)
		for parts, joins in (unit.groups() if GROUPS else ()):
			name = union_name(parts, own_names - set(parts))
			if name in taken or name in unit.locals and name not in parts:
				continue
			came = {var: "entry" if var in unit.params else "zero" for var in parts}
			if name in unit.params:
				if f"{name}_in" in own_names:
					continue
				came[name] = "param"        # (the parameter is name_in, the union takes its name)
			if any(how in ("entry", "param") for how in came.values()) and entry_at is None:
				continue
			unions.append((name, "word32", parts, joins, came, None))
			taken |= set(parts) | {name}
		singles = [(name, words, "zero" if zero_init(init) else "init", init) for name, (words, _, init) in unit.locals.items()]
		singles += [(name, words, "param", None) for name, words in unit.params.items()]
		# (those with an initial value last: it may read only parameters no union has taken)
		for name, words, came, init in sorted(singles, key=lambda each: (each[2] == "init", each[0])):
			if not SINGLES or name in taken or words not in ("uint16_t", "uint32_t"):
				continue
			if came == "init" and any(node.kind == "id" and (node.op not in unit.params or node.op in taken)
			                          or node.kind not in ("id", "num", "paren", "cast", "binary", "unary")
			                          or node.kind == "unary" and node.op in ("&", "*", "++", "--")
			                          for node in init.walk()):
				continue        # (the union is declared before the other locals: only a value of the parameters, which
				                # no initialiser changes, keeps its place among them)
			if came == "param" and f"{name}_in" in own_names:
				continue
			bits = 16 if words == "uint16_t" else 32
			if unit.partial_writes(name, bits):
				start = text[init.start:init.end] if came == "init" else f"{name}_in" if came == "param" else None
				unions.append((name, "word16" if bits == 16 else "word32", {name: (0, bits)}, [], {name: came}, start))
				taken.add(name)
		entries = []
		for name, word, parts, joins, came, start in unions:
			members = {var: member_at(word, *place) for var, place in parts.items()}
			spans = []      # (first, past) of the text whose variables are not written as members
			for join in joins:
				outer = outer_paren(join, unit.parents)
				edits.append((outer.start, outer.end, f"{name}.whole"))
				spans.append((join.start, join.end))
			by_place = {place: var for var, place in parts.items()}
			if (8, 8) in by_place:
				for root in unit.roots:
					for node in root.walk():
						if bytes_of(node) == (by_place[8, 8], by_place[0, 8]) \
								and not any(first <= node.start and node.end <= past for first, past in spans):
							outer = outer_paren(node, unit.parents)
							edits.append((outer.start, outer.end, f"{name}.lo"))
							spans.append((node.start, node.end))
			for var, (first_bit, bits) in parts.items():
				if bits < 16:
					continue
				for root, first, width, new, written in unit.partial_writes(var, bits, first_bit):
					if any(first_char <= root.start and root.end <= past for first_char, past in spans):
						continue
					root = bare(root)
					new = bare(new)
					member = member_at(word, first, width)
					if written is not None:
						edits.append((root.start, root.end, f"{name}.{member} = {written}"))
						spans.append((root.start, root.end))
						continue
					# (what comes before the part's C and after it goes; the part's C stays, with its own edits)
					edits.append((root.start, new.start, f"{name}.{member} = "))
					edits.append((new.end, root.end, ""))
					spans += [(root.start, new.start), (new.end, root.end)]
			for var in parts:
				for node in unit.ids[var]:
					if any(first <= node.start and node.end <= past for first, past in spans):
						continue
					edits.append((node.start, node.end, f"{name}.{members[var]}"))
				if came[var] == "entry":
					entries.append(f"{name}.{members[var]} = {var};")
				elif came[var] == "param":
					renamed.setdefault(function.name, {})[var] = f"{var}_in"
					if len(parts) > 1:
						entries.append(f"{name}.{members[var]} = {var}_in;")
			added[name] = (word, start)
			removed |= {var for var in parts if var in unit.locals}
			done.append((function.name, name, word, [(var, *parts[var], came[var]) for var in sorted(parts)]))
		if added:
			edits.extend(declaration_edits(text, unit, removed, added))
		if entries:
			line_start, indent = entry_at
			# (an initialiser that reads a union the parameters are copied into: the copies right after the unions'
			# declarations, before the declarations that read them)
			copied = {var for name, _, parts, _, came, _ in unions if {"entry", "param"} & set(came.values())
			          for var in parts} | {name for name, _, _, _, came, _ in unions if "param" in came.values()}
			first = next((node for what, node in flat(function.tree) if what == "declaration"), None)
			if first is not None and any(node.kind == "id" and node.op in copied
			                             for name, (_, _, init) in unit.locals.items() if name not in removed and init
			                             for node in init.walk()):
				line_start = text.rfind("\n", 0, first[2]) + 1
				indent = text[line_start:first[2]]
			edits.append((line_start, line_start, "".join(f"{indent}{line}\n" for line in entries)))
		for old, new in renamed.get(function.name, {}).items():
			first, past = function.header
			found = re.compile(rf"\b{old}\b(?=\s*[,)])").search(text, first, past)
			edits.append((found.start(), found.end(), new))
	if edits:
		# (from the end; of two insertions at one place, the copies into the unions go in first, so that the unions'
		# declarations come before them, and the rest by their text, the same on every run)
		order = lambda each: (each[0], each[1], bool(re.match(r"\s*\w+\.\w+ = ", each[2])), each[2])
		for first, past, written in sorted(set(edits), key=order, reverse=True):
			text = text[:first] + written + text[past:]
		path.write_text(text, encoding="ascii", newline="\n")
	return done, renamed


# a cast that keeps a part of a union's value, written as that part (the union's members lay the parts out from the low
# byte on both compilers): (cast, member read, shift) -> the member
CUT_TO_PART = {
	"word16": {("uint8_t", "whole", 0): "lo", ("uint8_t", "whole", 8): "hi", ("int8_t", "whole", 0): "(int8_t)lo",
	           ("int8_t", "whole", 8): "(int8_t)hi"},
	"word32": {("uint16_t", "whole", 0): "lo", ("uint16_t", "whole", 16): "hi", ("uint8_t", "whole", 0): "b0",
	           ("uint8_t", "whole", 8): "b1", ("uint8_t", "whole", 16): "b2", ("uint8_t", "whole", 24): "b3",
	           ("uint8_t", "lo", 0): "b0", ("uint8_t", "lo", 8): "b1", ("uint8_t", "hi", 0): "b2", ("uint8_t", "hi", 8): "b3",
	           ("int16_t", "whole", 0): "(int16_t)lo", ("int16_t", "whole", 16): "(int16_t)hi",
	           ("int8_t", "whole", 0): "(int8_t)b0", ("int8_t", "lo", 0): "(int8_t)b0", ("int8_t", "hi", 0): "(int8_t)b2"},
}


def parts_by_name(text, words):
	"""(text, count): (uint8_t)v.whole, (uint8_t)(v.whole >> 8)... of the unions 'words' names ({name: {word}}, one word
	for the name in the file) written as the member that holds those bits"""
	count = 0

	def part(match):
		nonlocal count
		cast, name, member, shift = match.group("cast"), match.group("name"), match.group("member"), match.group("shift")
		found = words.get(name)
		if not found or len(found) != 1:
			return match.group(0)
		written = CUT_TO_PART[next(iter(found))].get((cast, member, int(shift, 0) if shift else 0))
		if written is None:
			return match.group(0)
		count += 1
		if written.startswith("("):
			cast_to, member_to = written[1:].split(")")
			return f"({cast_to}){name}.{member_to}"
		return f"{name}.{written}"

	pattern = re.compile(r"\((?P<cast>u?int(?:8|16)_t)\)(?P<open>\()?(?P<name>[A-Za-z_]\w*)\.(?P<member>whole|lo|hi)\b"
	                     r"(?(open)\s*>>\s*(?P<shift>\d+|0x[0-9A-Fa-f]+)u?\))(?![\w\[(.]|\s*(?:\+\+|--|->))")
	return pattern.sub(part, text), count


def global_names(out, root):
	"""the names a local may not take: program.h's functions, macros, types, globals and enum constants (its parameters'
	and fields' names are no one's), and every word of the other headers the C includes"""
	text = (out / "program.h").read_text(encoding="ascii")
	found = set(re.findall(r"\b([A-Za-z_]\w*)\s*\(", text))
	found |= set(re.findall(r"^#\s*define\s+([A-Za-z_]\w*)", text, re.M))
	found |= set(re.findall(r"\b([A-Za-z_]\w*)\s*;", re.sub(r"^(?!typedef|extern|\}).*$", "", text, flags=re.M)))
	for block in re.findall(r"^enum[^{]*\{(.*?)\}", text, re.M | re.S):
		found |= set(re.findall(r"^\s*([A-Za-z_]\w*)", block, re.M))
	for line in re.findall(r"^extern\b.*$", text, re.M):
		found |= set(re.findall(r"\b([A-Za-z_]\w*)\s*(?:\[[^\]]*\]\s*)*[;,=]", line))
	# (not enums.h: enums.py writes it after this pass, so the one in OUT is a past generation's, and its comments name
	# parameters as that generation printed them, LoadSoundGroup(wa0_in): read, they made a second generation into the
	# same folder print those parameters whole, round 9's two forms of LoadSoundGroup and DoSomethingVDP, 0.1.1)
	headers = [path for path in out.glob("*.h") if path.name not in ("program.h", "enums.h")]
	headers += sorted((root / "tools/console/ngp/runtime/include").rglob("*.h"))
	for path in headers:
		found |= set(re.findall(r"\b[A-Za-z_]\w*\b", path.read_text(encoding="utf-8", errors="replace")))
	return found


def apply(out, root=None):
	out = Path(out)
	root = Path(root) if root else Path(__file__).resolve().parent.parent
	paths = [path for path in sorted(out.glob("*.c")) if path.name not in ("ram.c", "ram_image.c")]
	header = Header(out, root)
	results, _ = signatures(paths)
	done, renamed = [], {}
	program_names = global_names(out, root)
	parts_read = 0
	for path in paths:
		found, names = rewrite(path, header, results, program_names)
		done.extend(found)
		renamed.update(names)
		words = defaultdict(set)
		for _, name, word, _ in found:
			words[name].add(word)
		if words and CUTS:
			text, count = parts_by_name(path.read_text(encoding="ascii"), words)
			path.write_text(text, encoding="ascii", newline="\n")
			parts_read += count
		if found:
			parse_file(path)        # (the C it wrote parses: object_pointers stops the generation where it does not)
	lines = [f"{function} {name} {word} " + " ".join(f"{var}:{first}:{bits}:{came}" for var, first, bits, came in parts)
	         for function, name, word, parts in done]
	(out / "halves.txt").write_text("".join(line + "\n" for line in lines), encoding="ascii", newline="\n")
	if done:
		header_path = out / "program.h"
		text = header_path.read_text(encoding="ascii")
		anchor = '#include "ngp/game.h"\n'
		if "typedef union word32" not in text:
			text = text.replace(anchor, anchor + TYPEDEFS, 1)
		for function, names in renamed.items():
			# (the parameter's new name in its prototype too)
			def prototype(match, names=names):
				line = match.group(0)
				for old, new in names.items():
					line = re.sub(rf"\b{old}\b(?=\s*[,)])", new, line)
				return line
			text = re.sub(rf"^[^\n(]*\b{function}\([^\n]*\);$", prototype, text, flags=re.M)
		header_path.write_text(text, encoding="ascii", newline="\n")
	joined = sum(1 for each in done if len(each[3]) > 1)
	return f"{joined} values joined from their parts and {len(done) - joined} written in part held in unions"


if __name__ == "__main__":
	print(apply(sys.argv[1]))
