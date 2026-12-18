"""
Name:        pairs.py
Description: the 32-bit values that are two values of 16 bits each, a register's halves that travel together and that
             the program never takes as one number, split into the two values, each with its own name
Version:     0.1.0
Created:     17-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) after tools/halves.py (round 10). The TLCS-900's registers are of 32 bits,
and its code keeps two values of 16 in one of them: BC and QBC handed down a chain of an object's states, a routine's
result in WA with what QWA held beside it, a sprite's X in the low half and its Y in the high one. Where the data flow
had the whole register go from one place to another, the C holds it in a uint32_t, and where it is used, takes it
apart: '(uint16_t)v', 'v >> 16'. Here such a storage is two:

  - a storage is a parameter or a local declared uint32_t, a member uint32_t of one of results.py's structs (one
    storage for every function that uses the struct), or one lifetime of by_part's temporaries (split32, passed32:
    a write and the reads up to the next one; a parameter whose name is a temporary's is a parameter);
  - a storage can be split when every read of it takes the bits of one half only: a cast to 16 or 8 bits, 'v >> 16', a
    mask of the low bits, a store to a storage, a field or a parameter of 16 or 8 bits (what C converts it to), or a
    sum, a difference or a bitwise operation whose result only such a read takes (its low bits come from the low bits
    of its terms); or is a copy of the whole to another storage (an edge between the two). Every write gives each half
    its own value: the halves of a join '(uint32_t)H << 16 | L', a number's halves, an unsigned value of 16 bits or
    less made wide (the high half 0; a signed one fills it with its sign, and pins the storage), a union's halves
    (halves.py's V.whole), or another storage;
  - the storages that can be split and the copies between them are components; a component is a pair only where the
    program takes its halves apart somewhere (reads the high half alone, writes two values side by side, a join of
    two or a number with both halves, or copies it to a union halves.py reads by halves): one that never does is one
    number of 32 bits (an address, a count, a time) and stays whole. A pair is split when what it takes out
    (its uint32_t variables, its temporaries' lifetimes) is more than what it costs: a join '(uint32_t)H << 16 | L'
    for each copy into a storage left whole (JOIN_COST), a read of the halves for each copy out of one (READ_COST).
    Then, the components that put in the most casts for what they take out are left whole until the casts taken out
    are CAST_MARGIN more than the ones put in (the casts of the C never go up);
  - nothing is split that is the whole of a number: a sum, a comparison, an address, a function's result by value (one
    value in C: the group stays whole), a value handed to the runtime or to a macro, a value a pointer or an index
    reaches, a write that is not a statement of its own.

Each storage v split becomes v (the low half, uint16_t, which keeps the name) and v_hi (the high half): a register's
name gives its halves', xbc0 -> bc0 and qbc0; tools/pair_names.txt, when there is one, gives two names by what each
half holds (v, function, name, low, high; m, struct, member, low, high). A parameter is two parameters, low then high,
in the function and its prototype; a member two members. A write is two statements (in braces where it was the body of
an if, else, while or for without them). The temporaries go: each read of one takes the halves of what it was given
where nothing in between writes them. OUT/pairs.txt lists every storage split, and every one left whole with why (for
tools/check_casts.py, and the round's census).

    py -I tools/pairs.py OUT
"""
import collections
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from object_pointers import parse_file  # noqa: E402

SMALL = {"uint8_t": (8, False), "int8_t": (8, True), "uint16_t": (16, False), "int16_t": (16, True),
         "ObjRef": (16, False)}
UNSIGNED_SMALL = {"uint8_t", "uint16_t", "ObjRef"}
TEMPS = re.compile(r"^(?:split|passed)32$")
REGISTER = re.compile(r"^(?:(saved|passed)_)?x(wa|bc|de|hl)(\d)((?:_in)?(?:_\d+)?)$")
# the operations whose result's low bits come from their terms' low bits alone (no product: on the PC two halves
# promoted to int may overflow it)
LOW_OPS = {"+", "-", "&", "|", "^"}
# what a bridge between a storage split and one left whole costs, against a variable of 32 bits taken out: a join of the
# halves where the split one is copied into the whole one, the halves read where a whole one is copied into it
JOIN_COST, READ_COST = 1.0, 0.25
# how many casts fewer than before the split has to leave
CAST_MARGIN = 10
MEMBER = re.compile(r"^(\t+)uint32_t (\w+);$", re.M)


def bare(node):
	while node.kind == "paren":
		node = node.kids[0]
	return node


def number(node):
	node = bare(node)
	if node.kind == "num" and node.op[:1].isdigit():
		try:
			return int(node.op.rstrip("uUlL"), 0)
		except ValueError:
			return None
	return None


def hex_number(value):
	return f"0x{value:X}u" if value > 9 else f"{value}u"


class Split:
	"""The storages, the copies between them (edges), and each one's reasons to stay whole"""

	def __init__(self):
		self.keys = set()
		self.edges = []           # (from, to): a copy of the whole of one into the other
		self.pins = collections.defaultdict(list)
		self.casts = collections.Counter()    # the casts splitting the storage takes out of the C
		# the storages whose halves the program takes apart: a read of the high half alone, a write of two values
		# side by side (a join of two, a number with both halves), halves.py's union read by halves
		self.apart = set()

	def find(self, key):
		self.keys.add(key)
		return key

	def join(self, source, target):
		self.keys.update((source, target))
		self.edges.append((source, target))

	def pin(self, key, why):
		self.keys.add(key)
		self.pins[key].append(why)


class Plan:
	"""A piece of the text that changes when its storages are split: 'span' (start, past the end) replaced by what
	'build(render, names)' gives; 'keys' are the storages that all must be split for it"""
	__slots__ = ("span", "keys", "build", "statement", "temp_write")

	def __init__(self, span, keys, build, statement=False, temp_write=False):
		self.span, self.keys, self.build, self.statement = span, keys, build, statement
		self.temp_write = temp_write


class FunctionScan:
	def __init__(self, program, path, text, function):
		self.program, self.path, self.text, self.function = program, path, text, function
		self.split = program.split
		self.types, self.structs, self.params = {}, {}, {}
		self.declared = {}        # local name -> (words, declaration node)
		self.roots = []           # (node, what, statement span or None, name for an initialiser)
		for words, stars, name in function.params:
			if not stars:
				self.types[name] = words
				self.params[name] = words
			elif words.startswith("struct ") and words.endswith("_Result"):
				self.structs[name] = words.split()[1]
		self.walk_tree(function.tree, statement_ok=True)
		self.parents = {}
		for node, *_ in self.roots:
			self.index(node, None)
		self.lives = self.temp_lives()

	def walk_tree(self, tree, statement_ok):
		for statement in tree:
			what = statement[0]
			if what == "block":
				self.walk_tree(statement[1], statement_ok)
			elif what == "if":
				self.roots.append((statement[1], "test", None, None))
				self.walk_tree(statement[2:], statement_ok)
			elif what in ("while", "switch"):
				self.roots.append((statement[1], "test", None, None))
				self.walk_tree([statement[2]], statement_ok)
			elif what == "do":
				self.walk_tree([statement[1]], statement_ok)
				self.roots.append((statement[2], "test", None, None))
			elif what == "for":
				for node in statement[1:4]:
					if node is not None:
						self.roots.append((node, "for", None, None))
				self.walk_tree([statement[4]], statement_ok)
			elif what == "return" and statement[1] is not None:
				self.roots.append((statement[1], "return", None, None))
			elif what == "case":
				self.roots.append((statement[1], "case", None, None))
			elif what == "expression":
				node = statement[1]
				end = self.text.index(";", node.end) + 1
				self.roots.append((node, "statement", (node.start, end), None))
			elif what == "declaration":
				words, declarators, start, end = statement[1]
				for stars, name, init, text in declarators:
					if stars or "[" in text.split("=")[0]:
						continue
					self.types[name] = words
					self.declared[name] = (words, statement[1])
					if words.startswith("struct ") and words.endswith("_Result"):
						self.structs[name] = words.split()[1]
					if init is not None:
						self.roots.append((init, "init", None, name))

	def index(self, node, parent):
		self.parents[id(node)] = parent
		for place, kid in enumerate(node.kids):
			self.index(kid, (node, place))

	def temp_lives(self):
		"""{id of an id node of a temporary: the start of the statement whose write it reads (or is)}"""
		found, order = {}, []
		for root, what, span, _ in self.roots:
			for node in root.walk():
				if node.kind == "id" and self.is_temp(node.op) and self.is_u32(node.op):
					parent = self.parents.get(id(node))
					writes = parent is not None and parent[0].kind == "assign" and parent[1] == 0
					order.append((node.start, node, writes, root.start))
		current = {}
		for start, node, writes, root_start in sorted(order, key=lambda each: each[0]):
			if writes:
				current[node.op] = root_start
				found[id(node)] = root_start
			else:
				found[id(node)] = current.get(node.op, -1)
		return found

	def is_temp(self, name):
		"""a temporary of by_part.py's, whose lifetimes are storages of their own (a parameter of that name is one
		value, the function's)"""
		return TEMPS.match(name) is not None and all(name != each for _, _, each in self.function.params)

	def is_u32(self, name):
		return self.types.get(name, "").split()[-1:] == ["uint32_t"] and "static" not in self.types.get(name, "")

	def key_of(self, node):
		"""the storage 'node' is (a variable, a temporary's lifetime, a result's member), or None"""
		node = bare(node)
		if node.kind == "id" and self.is_u32(node.op):
			if self.is_temp(node.op):
				return ("t", self.function.name, node.op, self.lives.get(id(node), -1))
			return ("v", self.function.name, node.op)
		if node.kind == "member" and node.kids and bare(node.kids[0]).kind == "id":
			struct = self.structs.get(bare(node.kids[0]).op)
			if struct and self.program.members.get((struct, node.op)) == "uint32_t":
				return ("m", struct, node.op)
		return None

	def climb(self, node):
		"""(the parent of node and node's place in it), past parentheses; and the outermost parentheses"""
		child = node
		parent = self.parents.get(id(node))
		while parent is not None and parent[0].kind == "paren":
			child = parent[0]
			parent = self.parents.get(id(child))
		return parent, child

	def small_storage(self, node):
		"""(bits, signed) of a plain small storage 'node' is, else None"""
		node = bare(node)
		if node.kind == "id" and self.types.get(node.op, "").split()[-1:]:
			return SMALL.get(self.types[node.op].split()[-1])
		if node.kind == "member":
			base = bare(node.kids[0])
			if base.kind == "id" and base.op in self.structs:
				return SMALL.get(self.program.members.get((self.structs[base.op], node.op), ""))
			if node.op in ("lo", "hi") and base.kind == "id" and self.types.get(base.op) == "word32":
				return (16, False)
			if node.op == "whole" and base.kind == "id" and self.types.get(base.op) == "word16":
				return (16, False)
			if node.op in ("b0", "b1", "b2", "b3") or node.op in ("lo", "hi") and self.types.get(base.op) == "word16":
				return (8, False) if base.kind == "id" and self.types.get(base.op) in ("word32", "word16") else None
			widths = self.program.fields.get(node.op)
			if widths and all(width in SMALL for width in widths):
				# (signed when any field of that name is: an int16_t widened to 32 bits fills its high half)
				return (max(SMALL[width][0] for width in widths), any(SMALL[width][1] for width in widths))
		if node.kind == "index":
			return None
		return None

	# ---- the values a write gives each half ----

	def halves_of(self, value):
		"""(lo, hi) builders of what 'value' gives each half, linking the storages it copies; None where it is a
		number of 32 bits"""
		value = bare(value)
		key = self.key_of(value)
		if key is not None:
			return key, ("occ", value, key, "lo"), ("occ", value, key, "hi")
		found = number(value)
		if found is not None and found >> 32 == 0:
			if value.op == "0":
				return None, ("text", "0"), ("text", "0")
			return None, ("text", hex_number(found & 0xFFFF)), ("text", hex_number(found >> 16))
		if value.kind == "member" and value.op == "whole" and bare(value.kids[0]).kind == "id" \
				and self.types.get(bare(value.kids[0]).op) == "word32":
			return None, ("render", value.kids[0], ".lo"), ("render", value.kids[0], ".hi")
		if value.kind == "cast" and value.op == "uint32_t":
			inner = bare(value.kids[0])
			kind = self.value_type(inner)
			if kind is not None and kind[0] <= 16 and not kind[1]:
				return None, ("render", inner, ""), ("text", "0u")
			if self.key_of(inner) is not None:
				return self.halves_of(inner)
			return None
		if value.kind == "binary" and value.op == "|":
			left, right = bare(value.kids[0]), bare(value.kids[1])
			if left.kind == "binary" and left.op == "<<" and number(left.kids[1]) == 16:
				high = bare(left.kids[0])
				while high.kind == "cast" and high.op == "uint32_t":
					high = bare(high.kids[0])
				kind = self.value_type(high)
				low = right
				while low.kind == "cast" and low.op == "uint32_t":
					low = bare(low.kids[0])
				low_kind = self.value_type(low)
				if kind is not None and kind[0] <= 16 and not kind[1] and low_kind is not None and low_kind[0] <= 16 \
						and not low_kind[1]:
					return None, ("render", low, ""), ("render", high, "")
				if kind is not None and kind[0] <= 16 and not kind[1] and low.kind == "cast" and low.op == "uint16_t":
					return None, ("render", low, ""), ("render", high, "")
			return None
		kind = self.value_type(value)
		if kind is not None and kind[0] <= 16 and not kind[1]:
			return None, ("render", value, ""), ("text", "0u")
		return None

	def value_type(self, node):
		"""(bits, signed) of a small unsigned value: a variable, a field, a cast, a member; else None"""
		node = bare(node)
		if node.kind == "cast":
			return SMALL.get(node.op)
		if node.kind in ("id", "member"):
			return self.small_storage(node)
		return None

	# ---- the scan ----

	def scan(self):
		for root, what, span, init_name in self.roots:
			if what == "init":
				key = ("v", self.function.name, init_name) if self.is_u32(init_name) else None
				if key is not None:
					if root.kind == "brace" or number(root) is None:
						self.split.pin(key, "initialised with a value")
				self.reads_in(root, what)
				continue
			if what == "statement":
				top = root
				if top.kind == "assign" and top.op == "=":
					key = self.key_of(top.kids[0])
					if key is not None:
						self.write(key, top, span)
						self.reads_in(top.kids[1], what, statement=(top, span))
						continue
					target = bare(top.kids[0])
					source = self.key_of(top.kids[1])
					if source is not None and target.kind == "member" and target.op == "whole" \
							and self.types.get(bare(target.kids[0]).op if bare(target.kids[0]).kind == "id" else "") == "word32":
						self.copy_to_union(source, top, span)
						self.reads_in(target, what)
						continue
			if what == "return" and self.function.returns.split()[-1:] == ["uint32_t"]:
				key = self.key_of(root)
				if key is not None:
					result = ("r", self.function.name)
					self.split.join(key, result)
					self.split.pin(result, "a function's result by value")

					def build(render, names, key=key, node=root):
						lo = self.program.occ(self, node, key, "lo", render, names)
						hi = self.program.occ(self, node, key, "hi", render, names)
						return f"(uint32_t){hi} << 16 | {lo}"
					self.program.add(self.path, Plan((root.start, root.end), (key, result), build))
					continue
			self.reads_in(root, what)
		for root, what, span, _ in self.roots:
			for node in root.walk():
				if node.kind == "call":
					self.call_args(node)
		self.check_temps()

	def call_args(self, call):
		"""a call's arguments at the parameters of 32 bits that are not storages: their halves, or the parameter
		stays whole"""
		callee = bare(call.kids[0])
		target = self.program.functions.get(callee.op) if callee.kind == "id" else None
		if target is None:
			return
		for place, argument in enumerate(call.kids[1:]):
			if place >= len(target.params):
				break
			words, stars, name = target.params[place]
			if stars or words != "uint32_t" or self.key_of(argument) is not None:
				continue
			param = ("v", target.name, name)
			found = self.halves_of(argument)
			if found is None:
				self.split.pin(param, f"given {self.text[argument.start:argument.end][:60]} by {self.function.name}")
				continue
			link, lo, hi = found
			if link is None and self.side_by_side(lo, hi):
				self.split.apart.add(param)
			self.split.casts[param] += self.text[argument.start:argument.end].count("(uint32_t)")

			def build(render, names, lo=lo, hi=hi):
				return f"{self.piece(lo, render, names)}, {self.piece(hi, render, names)}"
			self.program.add(self.path, Plan((argument.start, argument.end), (param,) + ((link,) if link else ()),
			                                 build))

	def check_temps(self):
		"""a temporary's lifetime goes only where its reads come in the statements right after its write, and none
		of them writes what the value reads"""
		reads = collections.defaultdict(list)
		for root, what, span, _ in self.roots:
			for node in root.walk():
				if node.kind == "id" and self.is_temp(node.op) and self.is_u32(node.op):
					parent = self.parents.get(id(node))
					if not (parent is not None and parent[0].kind == "assign" and parent[1] == 0):
						reads[("t", self.function.name, node.op, self.lives.get(id(node), -1))].append(
							(node, span, what))
		for key, found in reads.items():
			written = self.program.temp_writes.get(key)
			if written is None or written[0] is not self:
				self.split.pin(key, "read with no write of its own before it")
				continue
			_, top, _, _, span = written
			if any(node.kind == "call" and bare(node.kids[0]).kind == "id"
			       and bare(node.kids[0]).op in self.program.functions for node in top.kids[1].walk()):
				self.split.pin(key, "given a routine's result")
				continue
			if any(what != "statement" for _, _, what in found):
				self.split.pin(key, "read in a test or a loop's head")
				continue
			last = max(each[1] for _, each, _ in found)
			segment = self.text[span[1]:last]
			value = self.text[top.kids[1].start:top.kids[1].end]
			if "{" in segment or "}" in segment or "/*" in segment:
				self.split.pin(key, "read past a block")
				continue
			names_read = set(re.findall(r"\b[A-Za-z_]\w*\b", value))
			for statement in (each.strip() for each in segment.split(";")):
				if not statement:
					continue
				if not re.search(rf"\b{key[2]}\b", statement):
					self.split.pin(key, "a statement in between")
					break
				written_names = set(re.findall(r"\b[A-Za-z_]\w*\b", statement.split(" = ")[0]))
				if written_names & names_read:
					self.split.pin(key, "what it was given is written before its last read")
					break

	def write(self, key, top, span):
		"""a statement 'key = value;'"""
		self.split.find(key)
		found = self.halves_of(top.kids[1])
		if found is None:
			value = top.kids[1]
			self.split.pin(key, "written with " + self.text[value.start:value.end][:60])
			return
		link, lo, hi = found
		lone = self.lone_body(span[0])
		if lone and key[0] == "t":
			self.split.pin(key, "written as the body of a test or a loop without braces")
			return
		if link is not None:
			self.split.join(link, key)
		elif self.side_by_side(lo, hi):
			self.split.apart.add(key)
		value_text = self.text[top.kids[1].start:top.kids[1].end]
		self.split.casts[key] += value_text.count("(uint32_t)") - (1 if link is None and hi[0] == "text" else 0) * 0
		keys = (key,) + ((link,) if link else ())
		target = top.kids[0]

		def build(render, names, key=key, lo=lo, hi=hi, start=span[0], target=target):
			indent = self.indent(start)
			if key not in names:
				return (f"{render(target)} = (uint32_t){self.piece(hi, render, names)} << 16 | "
				        f"{self.piece(lo, render, names)};")
			lo_name = self.program.occ(self, target, key, "lo", render, names)
			hi_name = self.program.occ(self, target, key, "hi", render, names)
			lo_text, hi_text = self.piece(lo, render, names), self.piece(hi, render, names)
			lines = []
			reads_lo = re.search(rf"(?<![\w.>]){re.escape(lo_name)}(?!\w)", hi_text)
			reads_hi = re.search(rf"(?<![\w.>]){re.escape(hi_name)}(?!\w)", lo_text)
			first, second = (f"{lo_name} = {lo_text};", f"{hi_name} = {hi_text};")
			if hi_text == hi_name:
				second = None
			if lo_text == lo_name:
				first = None
			if reads_lo and reads_hi:
				raise ValueError("clash")
			if reads_lo:
				first, second = second, first
			lines = [each for each in (first, second) if each]
			return self.braced(lines, indent, lone)
		self.program.add(self.path, Plan(lone or span, keys, build, statement=True, temp_write=key[0] == "t"))
		if key[0] == "t":
			self.program.temp_writes[key] = (self, top, lo, hi, span)

	def copy_to_union(self, source, top, span):
		target = bare(top.kids[0])
		lone = self.lone_body(span[0])
		self.split.find(source)
		self.split.apart.add(source)

		def build(render, names, source=source, start=span[0], base=target.kids[0], node=top.kids[1]):
			indent = self.indent(start)
			lo_name = self.program.occ(self, node, source, "lo", render, names)
			hi_name = self.program.occ(self, node, source, "hi", render, names)
			union = render(base)
			return self.braced([f"{union}.lo = {lo_name};", f"{union}.hi = {hi_name};"], indent, lone)
		self.program.add(self.path, Plan(lone or span, (source,), build, statement=True))

	@staticmethod
	def side_by_side(lo, hi):
		"""a write's halves are two values: two of the program's values joined, or a number with both halves"""
		if lo[0] == "render" and hi[0] == "render":
			return True
		return lo[0] == "text" and hi[0] == "text" and lo[1] not in ("0", "0u", "0x0u") and hi[1] not in ("0", "0u", "0x0u")

	def lone_body(self, start):
		"""(the start of its line, its end) when the statement at 'start' is the body of an if, else, while or for
		without braces (two statements there would leave the second out of it), else None"""
		before = self.text[:start].rstrip()
		if before.endswith(")") or re.search(r"\belse$", before):
			line_start = self.text.rfind("\n", 0, start) + 1
			if self.text[line_start:start].strip():
				raise SystemExit(f"pairs: {self.function.name}: a body without braces on its test's line")
			return (line_start, self.text.index(";", start) + 1)
		return None

	@staticmethod
	def braced(lines, indent, lone):
		"""the statements in the place of one: in braces when that one was the body of a test or a loop without them
		(the line's indentation is then the plan's)"""
		if not lone:
			return ("\n" + indent).join(lines) if lines else ";"
		if len(lines) < 2:
			return indent + (lines[0] if lines else ";")
		outer = indent[:-1]
		return f"{outer}{{\n{indent}" + ("\n" + indent).join(lines) + f"\n{outer}}}"

	def indent(self, start):
		line_start = self.text.rfind("\n", 0, start) + 1
		line = self.text[line_start:start]
		return line[:len(line) - len(line.lstrip())]

	def piece(self, piece, render, names):
		if piece[0] == "text":
			return piece[1]
		if piece[0] == "occ":
			return self.program.occ(self, piece[1], piece[2], piece[3], render, names)
		return render(piece[1]) + piece[2]

	def reads_in(self, root, what, statement=None):
		for node in root.walk():
			key = self.key_of(node)
			if key is None:
				continue
			if node.kind == "member" and self.key_of(node.kids[0]) is not None:
				continue
			self.read(key, node, what)

	def read(self, key, node, what):
		parent, child = self.climb(node)
		if parent is None:
			bits = self.demand(child)
			if bits is not None and bits <= 16:
				self.low(key, child)
				return
			self.split.pin(key, f"{what} reads it whole")
			return
		p, place = parent
		if p.kind == "assign" and place == 0:
			self.split.pin(key, "written with " + p.op if p.op != "=" else "written in an expression")
			return
		if p.kind == "binary" and place == 0 and p.op == ">>" and number(p.kids[1]) is not None:
			shift = number(p.kids[1])
			if 16 <= shift < 32:
				self.split.apart.add(key)

				def build(render, names, key=key, shift=shift, node=node):
					high = self.program.occ(self, node, key, "hi", render, names)
					return high if shift == 16 else f"({high} >> {shift - 16})"
				self.program.add(self.path, Plan((p.start, p.end), (key,), build))
				return
			bits = self.demand(p)
			if bits is not None and bits + shift <= 16:
				self.low(key, child)
				return
			self.split.pin(key, f"shifted by {shift}")
			return
		if p.kind == "cast" and p.op == "uint16_t":
			self.low(key, child, cast=p)
			return
		bits = self.demand(child)
		if bits is not None and bits <= 16:
			self.low(key, child)
			return
		if p.kind == "assign" and place == 1 and p.op == "=":
			target = bare(p.kids[0])
			if self.key_of(target) is not None:
				return      # (the write's own)
			self.split.pin(key, "stored to " + self.text[target.start:target.end][:40])
			return
		if p.kind == "call" and place > 0:
			callee = bare(p.kids[0])
			target = self.program.functions.get(callee.op) if callee.kind == "id" else None
			if target is None or place - 1 >= len(target.params):
				self.split.pin(key, "handed to " + (callee.op if callee.kind == "id" else "a pointer"))
				return
			words, stars, name = target.params[place - 1]
			if not stars and words == "uint32_t" and target.name not in self.program.by_address:
				other = ("v", target.name, name)
				self.split.join(key, other)

				def build(render, names, key=key, other=other, node=node):
					lo = self.program.occ(self, node, key, "lo", render, names)
					hi = self.program.occ(self, node, key, "hi", render, names)
					if other not in names:
						return f"(uint32_t){hi} << 16 | {lo}"
					return f"{lo}, {hi}"
				self.program.add(self.path, Plan((child.start, child.end), (key, other), build))
				return
			self.split.pin(key, "handed to " + target.name + " as " + words + stars)
			return
		self.split.pin(key, f"{p.kind} {p.op or ''}".strip())

	def demand(self, node):
		"""how many of the low bits of node's value its use takes (a cast to 16 or 8 bits, a store to such a storage,
		an argument to such a parameter, a small function's result; through sums, differences, bitwise operations and
		right shifts), or None where it takes the whole"""
		parent, child = self.climb(node)
		if parent is None:
			if self.root_kind(child) == "return" and self.function.returns.split() \
					and self.function.returns.split()[-1] in SMALL:
				return SMALL[self.function.returns.split()[-1]][0]
			return None
		p, place = parent
		if p.kind == "cast":
			if p.op in SMALL:
				return SMALL[p.op][0]
			if p.op in ("uint32_t", "int32_t"):
				return self.demand(p)
			return None
		if p.kind == "binary" and p.op in LOW_OPS:
			return self.demand(p)
		if p.kind == "binary" and p.op == "&":
			mask = number(p.kids[1 - place])
			above = self.demand(p)
			if mask is not None:
				return min(mask.bit_length(), above) if above is not None else mask.bit_length()
			return above
		if p.kind == "binary" and p.op == ">>" and place == 0 and number(p.kids[1]) is not None:
			above = self.demand(p)
			return None if above is None else above + number(p.kids[1])
		if p.kind == "unary" and p.op in ("-", "~"):
			return self.demand(p)
		if p.kind == "assign" and place == 1 and p.op == "=":
			small = self.small_storage(p.kids[0])
			return small[0] if small is not None else None
		if p.kind == "call" and place > 0:
			callee = bare(p.kids[0])
			target = self.program.functions.get(callee.op) if callee.kind == "id" else None
			if target is None or place - 1 >= len(target.params):
				return None
			words, stars, _ = target.params[place - 1]
			return SMALL[words][0] if not stars and words in SMALL else None
		return None

	def root_kind(self, node):
		for root, what, _, _ in self.roots:
			if root is node:
				return what
		return None

	def low(self, key, child, cast=None):
		"""a read of the low half: the storage written as its low half"""
		node = child

		def build(render, names, key=key, cast=cast, node=node):
			text = self.program.occ(self, node, key, "lo", render, names)
			if cast is not None and key not in names and not (key[0] == "t" and key in self.program.chosen):
				return f"(uint16_t){text}"
			return text
		if cast is not None and cast.op == "uint16_t":
			self.split.casts[key] += 1
			self.program.add(self.path, Plan((cast.start, cast.end), (key,), build))
			return
		self.program.add(self.path, Plan((child.start, child.end), (key,), build))


class Program:
	def __init__(self, out):
		self.out = out
		self.split = Split()
		self.files = {}
		self.functions = {}
		self.plans = collections.defaultdict(list)
		self.temp_writes = {}
		header = (out / "program.h").read_text(encoding="ascii")
		self.header = header
		self.members = {}
		for found in re.finditer(r"^struct (\w+_Result)\n\{\n(.*?)\n\};", header, re.S | re.M):
			for line in found.group(2).split("\n"):
				declared = re.match(r"\s*(\w+(?: \w+)?)\s+(\w+);", line)
				if declared:
					self.members[(found.group(1), declared.group(2))] = declared.group(1)
		self.fields = collections.defaultdict(set)
		for found in re.finditer(r"^\t+((?:u?int(?:8|16|32)_t)|ObjRef|RomRef|bool|struct \w+ \*) (\w+)(?:\[[^]]*\])?;",
		                         header, re.M):
			self.fields[found.group(2)].add(found.group(1))
		for path in sorted(out.glob("*.c")):
			if path.name == "ram_image.c":
				continue
			text, functions = parse_file(path)
			self.files[path] = (text, functions)
			for function in functions:
				self.functions[function.name] = function
		# (a function whose name is a value, not a call: called by address, its parameters stay)
		self.by_address = set()
		names = set(self.functions)
		for path, (text, functions) in self.files.items():
			text = re.sub(r"/\*.*?\*/", lambda found: " " * len(found.group(0)), text, flags=re.S)
			for found in re.finditer(r"(?<![\w.>])([A-Za-z_]\w*)\b(?!\s*\()", text):
				if found.group(1) in names:
					before = text[max(0, found.start() - 9):found.start()]
					if not before.endswith("ROUTINE(") and not before.endswith("CODE_AT("):
						self.by_address.add(found.group(1))
		for found in re.finditer(r"(?<![\w.>])([A-Za-z_]\w*)\b(?!\s*\()", header):
			if found.group(1) in names and not header[max(0, found.start() - 8):found.start()].endswith("ROUTINE("):
				pass

	def occ(self, scan, node, key, half, render, names):
		"""the text of 'node', an occurrence of storage 'key', for its half"""
		node = bare(node)
		if key[0] == "t" and key in self.chosen:
			writer, top, lo, hi, span = self.temp_writes[key]
			text = writer.piece(lo if half == "lo" else hi, render, names)
			return text if re.fullmatch(r"[\w.>-]+|\(.*\)", text) else "(" + text + ")"
		if key not in names:
			text = render(node)
			if half == "lo":
				return text
			return f"({text} >> 16)"
		lo_name, hi_name = names[key]
		name = lo_name if half == "lo" else hi_name
		if key[0] == "m":
			base = node.kids[0]
			between = scan.text[base.end:node.end]
			return render(base) + between[:len(between) - len(node.op)] + name
		return name

	def add(self, path, plan):
		self.plans[path].append(plan)

	def scan(self):
		self.scans = []
		for path, (text, functions) in self.files.items():
			for function in functions:
				scan = FunctionScan(self, path, text, function)
				scan.scan()
				self.scans.append(scan)
				for words, stars, name in function.params:
					if not stars and words == "uint32_t" and function.name in self.by_address:
						self.split.pin(("v", function.name, name), "the function is called by address")
		# (a parameter of a function the C's own files do not define: its prototype is the runtime's)
		for key in list(self.split.keys):
			if key[0] == "v" and key[1] not in self.functions:
				self.split.pin(key, "not a function of the program")

	def groups(self):
		"""the storages split: each connected set of storages none of which must stay whole, where what it takes out
		(the variables of 32 bits, a temporary's share of its declaration) is more than its bridges cost: a copy from a
		whole storage into one split costs little (its halves are read where they are used), one from a split storage
		into a whole one is a join"""
		pinned = set(self.split.pins)
		free = {key for key in self.split.keys if key not in pinned and key[0] != "r"}
		near = collections.defaultdict(set)
		for source, target in self.split.edges:
			if source in free and target in free:
				near[source].add(target)
				near[target].add(source)
		lifetimes = collections.Counter((key[1], key[2]) for key in self.split.keys if key[0] == "t")
		chosen, seen, components = set(), set(), []
		self.one_number = set()
		for start in sorted(free, key=str):
			if start in seen:
				continue
			component, stack = set(), [start]
			while stack:
				key = stack.pop()
				if key in component:
					continue
				component.add(key)
				stack.extend(near[key] - component)
			seen |= component
			gain = sum(1 for key in component if key[0] == "v") + sum(
				1 / lifetimes[(key[1], key[2])] for key in component if key[0] == "t")
			cost = 0.0
			for source, target in self.split.edges:
				if source in component and target not in component:
					cost += JOIN_COST
				elif target in component and source not in component:
					cost += READ_COST
			# (a component none of whose storages the program takes apart is one number of 32 bits, an address or a
			# count, however its halves are read: it stays whole)
			if gain > cost and not component & self.split.apart:
				self.one_number |= component
			if gain > cost and component & self.split.apart:
				joins = sum(1 for source, target in self.split.edges if source in component and target not in component)
				components.append((joins - sum(self.split.casts[key] for key in component), gain, component))
		# (no more casts than before: the components that add the most casts for what they take out are left whole
		# until the casts taken out are CAST_MARGIN more than the ones put in)
		components.sort(key=lambda each: (each[0] / each[1], str(sorted(each[2], key=str)[0])))
		total = sum(each[0] for each in components)
		while components and total > -CAST_MARGIN and components[-1][0] > 0:
			total -= components.pop()[0]
		for _, _, component in components:
			chosen |= component
		self.chosen = chosen
		return chosen


def read_names(path):
	"""tools/pair_names.txt: {key: (the low half's name, the high half's)}, the names of the halves by what each
	holds (a line: v, function, variable or parameter, low, high; or m, result struct, member, low, high)"""
	found = {}
	if path.exists():
		for line in path.read_text(encoding="ascii").splitlines():
			if line.startswith("#") or not line.strip():
				continue
			kind, owner, name, lo, hi = line.split("\t")
			found[(kind, owner, name)] = (lo, hi)
	return found


def half_names(name, taken):
	found = REGISTER.match(name)
	if found:
		prefix = f"{found.group(1)}_" if found.group(1) else ""
		lo = f"{prefix}{found.group(2)}{found.group(3)}{found.group(4)}"
		hi = f"{prefix}q{found.group(2)}{found.group(3)}{found.group(4)}"
	elif name.endswith("_lo"):
		lo, hi = name, name[:-3] + "_hi"
	else:
		lo, hi = name, name + "_hi"
	return unique(lo, taken, keep=name), unique(hi, taken)


def unique(name, taken, keep=None):
	if name == keep or name not in taken:
		return name
	at = 2
	while f"{name}_{at}" in taken:
		at += 1
	return f"{name}_{at}"


DELETE = "\x00"


def render_text(text, plans, start, end, names, skip=None):
	"""text[start:end] with the plans inside it applied (the outermost of each nest, which renders what is inside;
	'skip' the plan that asks, which does not render itself)"""
	inside = sorted((plan for plan in plans if start <= plan.span[0] and plan.span[1] <= end and plan is not skip),
	                key=lambda plan: (plan.span[0], -plan.span[1]))
	pieces, at = [], start
	for plan in inside:
		if plan.span[0] < at:
			continue      # (inside one already written)
		pieces.append(text[at:plan.span[0]])
		pieces.append(plan.build(lambda node, plan=plan: render_text(text, plans, node.start, node.end, names, plan),
		                         names))
		at = plan.span[1]
	pieces.append(text[at:end])
	return "".join(pieces)


def apply(out):
	out = Path(out)
	program = Program(out)
	program.scan()
	chosen = program.groups()
	# the names: per function for variables, per struct for members (the temporaries go)
	names = {}
	taken_by_function = {}
	for scan in program.scans:
		body_end = scan.text.find("\n}", scan.function.body_start)
		taken_by_function[scan.function.name] = set(re.findall(r"\b[A-Za-z_]\w*\b",
		                                                       scan.text[scan.function.header[0]:body_end]))
	table = read_names(Path(__file__).resolve().parent / "pair_names.txt")
	used = set()
	for key in sorted(chosen, key=str):
		if key[0] == "v":
			taken = taken_by_function[key[1]]
		elif key[0] == "m":
			taken = {member for (struct, member) in program.members if struct == key[1]}
		else:
			continue
		given = table.get(key)
		if given and all(name == key[2] or name not in taken for name in given):
			names[key] = given
			used.add(key)
		else:
			names[key] = half_names(key[2], taken)
		taken.update(names[key])
	counts = collections.Counter()
	for path, (text, functions) in program.files.items():
		plans = [plan for plan in program.plans.get(path, []) if any(key in chosen for key in plan.keys)]
		for plan in plans:
			if plan.temp_write and plan.keys[0] in chosen:
				plan.build = lambda render, names: DELETE
		new = render_text(text, plans, 0, len(text), names)
		if DELETE in new:
			new = re.sub(r"^[ \t]*\x00\n", "", new, flags=re.M)
			if DELETE in new:
				raise SystemExit(f"pairs: {path.name}: a temporary's write that is not a line of its own")
		if new != text:
			counts["files"] += 1
		new = rewrite_declarations(new, path, program, chosen, names)
		path.write_text(new, encoding="ascii", newline="\n")
	header = rewrite_header(program.header, program, chosen, names)
	(out / "program.h").write_text(header, encoding="ascii", newline="\n")
	# the list
	lines = []
	for key in sorted(program.split.keys, key=str):
		if key[0] == "r":
			continue
		if key in chosen:
			got = names.get(key)
			lines.append("\t".join(map(str, key)) + "\tsplit\t" + ("\t".join(got) if got else "-") + "\n")
			counts["split_" + key[0]] += 1
		else:
			why = program.split.pins.get(key) or (["its halves are never taken apart: one number of 32 bits"]
			                                      if key in program.one_number else
			                                      ["the copies it is in cost more than it takes out"])
			lines.append("\t".join(map(str, key)) + "\twhole\t" + why[0] + "\n")
			counts["whole_" + key[0]] += 1
	(out / "pairs.txt").write_text("# tools/pairs.py: each 32-bit storage, split in two or left whole and why\n"
	                               + "".join(lines), encoding="ascii", newline="\n")
	return (f"{counts['split_v']} variables and parameters split, {counts['split_m']} members, "
	        f"{counts['split_t']} temporaries' lifetimes taken apart; {counts['whole_v']} variables left whole; "
	        f"{len(used)} named by pair_names.txt ({len(table) - len(used)} of its lines not used)")


def rewrite_declarations(text, path, program, chosen, names):
	_, functions = parse_file_text(text, path)
	edits = []
	for function in functions:
		# parameters
		head = text[function.header[0]:function.header[1]]
		new = head
		for words, stars, name in function.params:
			key = ("v", function.name, name)
			if key in chosen and not stars:
				lo, hi = names[key]
				new = re.sub(rf"\buint32_t {re.escape(name)}\b", f"uint16_t {lo}, uint16_t {hi}", new, count=1)
		if new != head:
			edits.append((function.header[0], function.header[1], new))
		# locals
		temps_gone = {key[2] for key in chosen if key[0] == "t" and key[1] == function.name}
		for statement in walk_declarations(function.tree):
			words, declarators, start, end = statement
			if words.split()[-1:] != ["uint32_t"]:
				continue
			kept, added = [], []
			for stars, name, init, dtext in declarators:
				key = ("v", function.name, name)
				if not stars and key in chosen:
					lo, hi = names[key]
					value = number(init) if init is not None else None
					if init is not None and value is None:
						raise SystemExit(f"pairs: {function.name}: {name} declared with a value")
					if init is None:
						added.extend([lo, hi])
					else:
						added.extend([f"{lo} = {hex_number(value & 0xFFFF)}", f"{hi} = {hex_number(value >> 16)}"])
				elif not stars and name in temps_gone and not any(
						key[0] == "t" and key[1] == function.name and key[2] == name and key not in chosen
						for key in program.split.keys):
					continue
				else:
					kept.append(dtext)
			if not added and len(kept) == len(declarators):
				continue
			line_start = text.rfind("\n", 0, start) + 1
			indent = text[line_start:start]
			lines = []
			if kept:
				lines.append(f"{indent}{words} {', '.join(kept)};")
			if added:
				lines.append(f"{indent}uint16_t {', '.join(added)};")
			line_end = end + 1 if text[end:end + 1] == "\n" else end
			edits.append((line_start, line_end, "".join(each + "\n" for each in lines)))
	edits.sort(reverse=True)
	for start, end, new in edits:
		text = text[:start] + new + text[end:]
	return text


def walk_declarations(tree):
	for statement in tree:
		what = statement[0]
		if what == "declaration":
			yield statement[1]
		elif what == "block":
			yield from walk_declarations(statement[1])
		elif what == "if":
			yield from walk_declarations(statement[2:])
		elif what in ("while", "switch"):
			yield from walk_declarations([statement[2]])
		elif what == "do":
			yield from walk_declarations([statement[1]])
		elif what == "for":
			yield from walk_declarations([statement[4]])


def parse_file_text(text, path):
	scratch = path.with_suffix(".pairs.tmp")
	scratch.write_text(text, encoding="ascii", newline="\n")
	try:
		return parse_file(scratch)
	finally:
		scratch.unlink()


def rewrite_header(header, program, chosen, names):
	# prototypes
	for key in sorted(chosen, key=str):
		if key[0] != "v" or key[1] not in program.functions:
			continue
		function = program.functions[key[1]]
		if not any(name == key[2] and not stars for words, stars, name in function.params):
			continue
		lo, hi = names[key]
		pattern = re.compile(rf"^([^\n;]*\b{re.escape(key[1])}\([^\n;]*?)\buint32_t {re.escape(key[2])}\b", re.M)
		header, count = pattern.subn(lambda found: f"{found.group(1)}uint16_t {lo}, uint16_t {hi}", header, count=1)
		if not count:
			raise SystemExit(f"pairs: no prototype of {key[1]} with {key[2]}")
	# members
	for key in sorted(chosen, key=str):
		if key[0] != "m":
			continue
		lo, hi = names[key]
		struct = re.compile(rf"^struct {re.escape(key[1])}\n\{{\n.*?\n\}};", re.S | re.M)
		found = struct.search(header)
		body = found.group(0)
		new = re.sub(rf"^(\t+)uint32_t {re.escape(key[2])};$", rf"\1uint16_t {lo};\n\1uint16_t {hi};", body,
		             count=1, flags=re.M)
		header = header[:found.start()] + new + header[found.end():]
	return header


if __name__ == "__main__":
	if len(sys.argv) != 2:
		raise SystemExit(__doc__)
	print(apply(sys.argv[1]))
