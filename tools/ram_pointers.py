"""
Name:        ram_pointers.py
Description: the last pass of the C's writer (round 9 of the typed C, docs/notes-typed-c.md): the 32-bit values that
             are the address of an object or of a record of the work RAM, or a place a fixed distance from one, as the
             pointer they are
Version:     0.1.0
Created:     17-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) last of all, once the names, the casts, the halves and the comments are
written. tools/object_pointers.py types what holds an object as the C was first written; what it leaves is a number
the program works out from an object and reads back as one: the animation code hands the address of an object's
AniScript (object + 1Eh) from routine to routine and reads the object as OBJECT(x - 1Eh), a collision routine is
given obj_addr(self) and reads OBJECT(object). Such a value is the object's pointer moved by a distance known where
it is written: a variable, a parameter or a result that the C reads as OBJECT(v - K) (K = 0 for OBJECT(v)), and that
is only ever given obj_addr(p) + K, another such value of the same K, a call that hands one back, or 0 (K = 0), is a
"struct Object *" that holds p.

The records of the RAM's other macros are typed alike (DEBRIS(piece), HITSLOT(dest), BCDDIGITS(digits)...): a value
the C reads as M(v - d) and is only given what holds such a record (another such value, a pointer of its type as
rec_addr(q) + d, 0) is a "struct S *". Where it is given a place inside an object, obj_addr(p) + n (an object's debris
pieces, its hitboxes, its digits' buffer), the pointer is IN_OBJECT(p, S, n - d): the record that far into the object.
That is the same byte M(obj_addr(p) + n - d) reaches: spa_rec gives the RAM's byte for an object's address (the objects
stay at their Pocket addresses), and that byte is the object's own n - d bytes on.

It decides nothing about what the code does. OBJECT(v - K) is v; obj_addr(p) + K given to it is p; where the program
takes the value as a number (a mask, a comparison, a field it is stored in, a callee that is not typed) it is
obj_addr(v) + K, which is the number it was: obj_addr(OBJECT(a)) is a for every address of the work RAM, and the
objects are there. That is the convention tools/object_pointers.py already keeps (a number read where a pointer is
wanted is OBJECT(number), a pointer read where a number is wanted is obj_addr(pointer)).

What stays a number, and why, is in OUT/ram_pointers.txt.
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import object_pointers as op  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OWN_FILES = ("ram.c", "ram_image.c")
OBJECT = "Object"
TYPE = "uint32_t"
# the plain records (a byte, a word, a long of the RAM) are what the bus's walks are: they never type a value
PLAIN = ("RAMBYTE", "RAMWORD", "RAMLONG")
MACRO_RE = re.compile(r"^#define ([A-Z0-9]+)\(address\) \(\(struct (\w+) \*\)(?:ram_at|spa_rec)\(address\)\)$", re.M)
SIZE_RE = re.compile(r"^_Static_assert\(sizeof\(struct (\w+)\) == 0x([0-9A-F]+),", re.M)
OBJECT_SIZE = op.OBJECT_SIZE
# the record a fixed distance into an object, as a pointer of its type (program.h)
IN_OBJECT = """/* A record a fixed distance into an object, as a pointer of its type: the same bytes the record's macro reaches at
   the object's address plus the distance (tools/ram_pointers.py) */
#define IN_OBJECT(object, type, offset) ((struct type *)(void *)((uint8_t *)(object) + (offset)))
"""
# the functions spa-gg writes by hand (src/spa_hand.c) and the console's runtime names: their prototypes stay as they
# are, so a port's own C that calls them or stands in for them needs no change
KEPT_PROTOTYPES = frozenset({"RefreshPalettes", "GetLevelTileXY", "GetCollValue", "GetCollDataPtr", "CopySprites",
                             "AddSpriteObject", "WaitSomeFrames", "BGCollChk1", "BGCollChk2", "BGCollChk3",
                             "BGCollChk4"})


def bare(node):
	"""The node inside parentheses and casts to 32 bits (a cast to fewer bits cuts the address: it is kept)"""
	while node.kind == "paren" or node.kind == "cast" and node.op == "uint32_t":
		node = node.kids[0]
	return node


def displacement(node):
	"""(the node a number is added to or taken from, the number added) of 'a + n' or 'a - n', or (node, 0)"""
	node = bare(node)
	if node.kind == "binary" and node.op in ("+", "-"):
		number = op.number_of(bare(node.kids[1]))
		if number is not None:
			return bare(node.kids[0]), number if node.op == "+" else -number
	return node, 0


def is_obj_addr(node):
	node = bare(node)
	return node.kind == "call" and node.kids[0].op == "obj_addr" and len(node.kids) == 2


def is_rec_addr(node):
	node = bare(node)
	return node.kind == "call" and node.kids[0].op == "rec_addr" and len(node.kids) == 2


def address_of(struct):
	return "obj_addr" if struct == OBJECT else "rec_addr"


class Program:
	def __init__(self, functions, prototypes, macros):
		self.functions, self.prototypes = functions, prototypes
		self.macros = macros                  # {macro: struct}, OBJECT's too
		self.types = {}                       # {(function, name): declared type} of the parameters and locals
		self.defs = defaultdict(list)         # {key: [(function, node)]}
		self.links = defaultdict(set)
		self.seeds = defaultdict(set)         # {key: {(struct, K)}}: read as M(v - K)
		self.never = defaultdict(list)        # {key: [why]}
		self.number_uses = Counter()          # {key: places it is read as a number}
		self.reads, self.webs, self.dead, self.unread = {}, {}, {}, {}
		self.typed = {}                       # {key: (struct, K)}: the number is obj_addr/rec_addr(pointer) + K
		self.why = {}

	scope = op.Program.scope
	web = op.Program.web

	def read_by(self, callee):
		if callee.name not in self.reads:
			self.reads[callee.name] = op.read_first(callee)
		return self.reads[callee.name]

	def variable(self, function, node, names):
		node = bare(node)
		if node.kind == "id" and names.get(node.op) == "" and self.types.get((function.name, node.op)) == TYPE:
			return self.web(function, node.start, node.op)
		return None

	# ---- what an expression is ----

	def struct_of(self, function, node, names):
		"""The struct of the pointer a node is, where the C says: a local or parameter declared so, the running
		object, a record's macro"""
		node = bare(node)
		if node.kind == "id":
			if node.op == "self" or node.op.endswith("_OBJECT"):
				return OBJECT
			declared = self.types.get((function.name, node.op), "") if node.op in names else ""
			found = re.fullmatch(r"struct (\w+) \*", declared)
			return found.group(1) if found else None
		if node.kind == "call" and node.kids[0].op in self.macros:
			return self.macros[node.kids[0].op]
		return None

	def value_of(self, function, node, names):
		"""What a node gives, as ('object', K) for obj_addr(p) + K, ('rec', struct, K) for rec_addr(q) + K,
		('key', key, n) for a variable or a call's result plus n, ('zero',), or None"""
		inner, number = displacement(node)
		if is_obj_addr(inner):
			return "object", number
		if is_rec_addr(inner):
			return "rec", self.struct_of(function, inner.kids[1], names), number
		if (key := self.variable(function, inner, names)) is not None:
			return "key", key, number
		if inner.kind == "call" and inner.kids[0].op in self.prototypes:
			return "key", (inner.kids[0].op, "return"), number
		if op.number_of(inner) == 0 and number == 0:
			return ("zero",)
		return None

	def holds(self, function, node, names, kind):
		"""Whether the node gives what a pointer of 'kind' (struct, K) holds, with the keys typed so far"""
		struct, displaced = kind
		if isinstance(node, tuple):
			return self.typed.get(node) == kind
		value = self.value_of(function, node, names)
		if value is None:
			return False
		if value[0] == "object":
			return value[1] == displaced if struct == OBJECT else 0 <= value[1] - displaced < OBJECT_SIZE
		if value[0] == "rec":
			return value[1] == struct and struct != OBJECT and value[2] == displaced
		if value[0] == "zero":
			return displaced == 0
		other = self.typed.get(value[1])
		return other is not None and other[0] == struct and other[1] + value[2] == displaced

	# ---- the facts of each function ----

	def define(self, key, function, node, names):
		self.defs[key].append((function, node))
		value = node if isinstance(node, tuple) else self.value_of(function, node, names)
		if isinstance(node, tuple):
			self.links[key].add(node)
		elif value is not None and value[0] == "key":
			self.links[key].add(value[1])

	def collect(self, function):
		names = self.scope(function)
		returns = (function.name, "return")
		for what, item in function.body:
			if what == "declaration":
				for stars, name, init, _ in item[1]:
					if init is not None and not stars:
						key = self.web(function, ("declared", name), name)
						if self.types.get((function.name, name)) == TYPE:
							self.define(key, function, init, names)
						self.visit(function, init, names)
				continue
			if what == "return":
				self.define(returns, function, item, names)
			self.visit(function, item, names)

	def visit(self, function, expression, names):
		for node in expression.walk():
			if node.kind == "assign":
				target, value = node.kids
				key = self.variable(function, target, names)
				if key is not None:
					if node.op == "=":
						self.define(key, function, value, names)
					else:
						self.never[key].append(f"{function.name}: written with {node.op}")
			elif node.kind == "step" or node.kind == "unary" and node.op in ("++", "--"):
				if (key := self.variable(function, node.kids[0], names)) is not None:
					self.never[key].append(f"{function.name}: stepped")
			elif node.kind == "unary" and node.op == "&":
				if (key := self.variable(function, node.kids[0], names)) is not None:
					self.never[key].append(f"{function.name}: its address taken")
			elif node.kind == "call":
				self.visit_call(function, node, names)

	def visit_call(self, function, node, names):
		name, args = node.kids[0].op, node.kids[1:]
		if name in self.macros and name not in PLAIN and len(args) == 1:
			inner, number = displacement(args[0])
			if (key := self.variable(function, inner, names)) is not None:
				self.seeds[key].add((self.macros[name], -number))
			return
		callee = self.prototypes.get(name)
		if callee is None:
			return
		if len(callee.params) != len(args):
			raise SystemExit(f"ram_pointers: {function.name}: {name} takes {len(callee.params)}, given {len(args)}")
		for (_, stars, param), arg in zip(callee.params, args):
			if not stars and self.types.get((name, param)) == TYPE:
				self.define((name, param), function, arg, names)

	def solve(self):
		for function in self.functions:
			for kind, stars, name in function.params:
				self.types[(function.name, name)] = kind if not stars else kind + " *"
			for what, item in function.body:
				if what == "declaration":
					for stars, name, _, _ in item[1]:
						self.types[(function.name, name)] = item[0] if not stars else item[0] + " *"
			self.types[(function.name, "return")] = function.returns
		for function in self.functions:
			webs = op.Webs(function, self.scope(function), self)
			self.webs[function.name] = webs.keys()
			self.dead[function.name] = webs.dead
			# (the lifetimes only the declaration writes and nothing reads: "= 0" there is a pointer's 0 as well)
			places = defaultdict(set)
			for place, key in self.webs[function.name].items():
				places[key].add(place)
			self.unread[function.name] = {key for key, held in places.items()
			                              if all(isinstance(place, tuple) and place[0] == "declared" for place in held)}
		for function in self.functions:
			self.collect(function)
		# the parameters of what is called by address or written by hand stay numbers
		for function in self.functions:
			if function.name in KEPT_PROTOTYPES:
				for _, stars, param in function.params:
					self.never[(function.name, param)].append("a prototype spa-gg's own C keeps")
				self.never[(function.name, "return")].append("a prototype spa-gg's own C keeps")
		edges = defaultdict(set)
		for key, others in self.links.items():
			for other in others:
				edges[key].add(other)
				edges[other].add(key)
		# (each seed gives its K to what is linked to it, moved by the number added on the way; two Ks are a conflict)
		displaced, conflict, pending = {}, set(), []
		for key, ks in self.seeds.items():
			if len(ks) > 1:
				conflict.add(key)
				self.why[key] = f"read as records of two kinds: {sorted(ks)}"
			else:
				displaced[key] = next(iter(ks))
				pending.append(key)
		while pending:
			key = pending.pop()
			for other in edges[key]:
				wanted = self.offset(key, other, displaced[key])
				if wanted is None:
					continue
				if other in conflict:
					continue
				if other not in displaced:
					displaced[other] = wanted
					pending.append(other)
				elif displaced[other] != wanted and not (other in self.seeds and len(self.seeds[other]) == 1):
					# (a seed keeps its own K: what links two of them stays a number, and the check below drops what
					# it fed)
					conflict.add(other)
		self.typed = {key: k for key, k in displaced.items()
		              if key not in conflict and key not in self.never
		              and (key[1] == "return" and self.types.get(key) == TYPE or key[1] != "return")}
		names = {function.name: self.scope(function) for function in self.functions}
		while True:
			wrong = {}
			for key, k in self.typed.items():
				bad = [(function, node) for function, node in self.defs.get(key, ())
				       if not self.holds(function, node, names[function.name], k)]
				if bad:
					wrong[key] = bad
			if not wrong:
				break
			for key, bad in wrong.items():
				function, node = bad[0]
				self.why.setdefault(key, f"given {function.name}'s "
				                         f"{function.text[node.start:node.end] if not isinstance(node, tuple) else node}")
				del self.typed[key]
		# (a name with lifetimes of two kinds in one function stays a number in all of them: one declaration)
		while True:
			split = set()
			for function in self.functions:
				by_name = defaultdict(set)
				for key in self.webs[function.name].values():
					if key not in self.typed and key in self.unread[function.name]:
						continue
					by_name[key[1]].add(self.typed[key][0] if key in self.typed else None)
				for name, kinds in by_name.items():
					if len(kinds) > 1:
						split |= {key for key in self.webs[function.name].values() if key[1] == name}
						split.add((function.name, name))
			split &= set(self.typed)
			if not split:
				break
			for key in split:
				self.why.setdefault(key, "the same name holds a number elsewhere in the function")
				del self.typed[key]
			# (and what a dropped one fed is checked again)
			while True:
				wrong = {key for key, k in self.typed.items()
				         if not all(self.holds(function, node, names[function.name], k)
				                    for function, node in self.defs.get(key, ()))}
				if not wrong:
					break
				for key in wrong:
					self.why.setdefault(key, "given a value that stayed a number")
					del self.typed[key]
		# (only what reaches a seed: a pointer the C never reads as an object is no gain)
		kept, pending = {}, [key for key in self.seeds if key in self.typed]
		while pending:
			key = pending.pop()
			if key not in kept:
				kept[key] = self.typed[key]
				pending.extend(other for other in edges[key] if other in self.typed)
		self.typed = kept
		while True:
			wrong = {key for key, k in self.typed.items()
			         if not all(self.holds(function, node, names[function.name], k)
			                    for function, node in self.defs.get(key, ()))}
			if not wrong:
				break
			for key in wrong:
				del self.typed[key]

	def offset(self, key, other, kind):
		"""The kind 'other' has where 'key' has 'kind' and they are linked by an assignment (either way)"""
		struct, k = kind
		for function, node in self.defs.get(other, ()):
			if isinstance(node, tuple):
				if node == key:
					return kind
				continue
			value = self.value_of(function, node, self.scope(function))
			if value and value[0] == "key" and value[1] == key:
				return struct, k + value[2]
		for function, node in self.defs.get(key, ()):
			if isinstance(node, tuple):
				if node == other:
					return kind
				continue
			value = self.value_of(function, node, self.scope(function))
			if value and value[0] == "key" and value[1] == other:
				return struct, k - value[2]
		return None


class Writer:
	"""One function's text with its pointers: the edits (first, past, text)"""

	def __init__(self, program, function, counts):
		self.program, self.function, self.counts = program, function, counts
		self.text = function.text
		self.names = program.scope(function)
		self.lifetimes = program.webs[function.name]
		self.edits = []

	def plain(self, node):
		return self.text[node.start:node.end]

	def key_of(self, node):
		return self.program.variable(self.function, node, self.names)

	def held(self, node):
		"""The kind (struct, K) of what the node, as written, holds as a pointer: a typed variable or a typed call; or
		None"""
		node = bare(node)
		if (key := self.key_of(node)) is not None:
			return self.program.typed.get(key)
		if node.kind == "call" and node.kids[0].op in self.program.prototypes:
			return self.program.typed.get((node.kids[0].op, "return"))
		return None

	def rebuilt(self, node, parts):
		out, at = [], node.start
		for kid, new in parts:
			out.append(self.text[at:kid.start])
			out.append(new)
			at = kid.end
		out.append(self.text[at:node.end])
		return "".join(out)

	@staticmethod
	def address(pointer, kind, parens=True):
		"""The number a pointer of 'kind' (struct, K) is: obj_addr/rec_addr(pointer) + K"""
		struct, k = kind
		if not k:
			return f"{address_of(struct)}({pointer})"
		text = f"{address_of(struct)}({pointer}) {'+' if k > 0 else '-'} 0x{abs(k):X}u"
		return f"({text})" if parens else text

	def record(self, node, kind):
		"""The node where a pointer of 'kind' is wanted (the program checked it gives one)"""
		struct, k = kind
		inner, number = displacement(node)
		if is_obj_addr(inner):
			pointer = self.natural(inner.kids[1])
			if struct == OBJECT and number == k:
				self.counts["objects' addresses given as the object"] += 1
				return pointer
			if struct != OBJECT and 0 <= number - k < OBJECT_SIZE:
				self.counts["records inside an object"] += 1
				return f"IN_OBJECT({pointer}, {struct}, 0x{number - k:X}u)"
		if is_rec_addr(inner) and number == k:
			self.counts["records' addresses given as the record"] += 1
			return self.natural(inner.kids[1])
		held = self.held(inner)
		if held is not None and held[0] == struct and held[1] + number == k:
			return self.natural(inner)
		if op.number_of(inner) == 0 and number == 0 and k == 0:
			return "0"
		raise SystemExit(f"ram_pointers: {self.function.name}: {self.plain(node)!r} is no {struct} at {k:X}")

	def number(self, node):
		"""The node where a number is wanted"""
		if node.kind == "cast" and node.op != "uint32_t":
			# (a cast to fewer bits: what it cuts is the number as it was)
			return self.rebuilt(node, [(node.kids[0], self.number(node.kids[0]))])
		inner, number = displacement(node)
		held = self.held(inner)
		if held is not None and inner is not bare(node):
			# (v + n where v holds addr(p) + k: addr(p) + k + n)
			self.counts["pointers read as numbers"] += 1
			return self.address(self.natural(inner), (held[0], held[1] + number))
		held = self.held(node)
		if held is not None:
			self.counts["pointers read as numbers"] += 1
			return self.address(self.natural(bare(node)), held)
		return self.natural(node)

	def natural(self, node):
		kind = node.kind
		if kind in ("id", "num"):
			return self.plain(node)
		if kind == "assign":
			target, value = node.kids
			key = self.key_of(target)
			k = self.program.typed.get(key) if key is not None else None
			new = self.record(value, k) if k is not None else self.number(value)
			return self.rebuilt(node, [(target, self.natural(target)), (value, new)])
		if kind == "call":
			return self.call(node)
		if kind == "member":
			return self.rebuilt(node, [(node.kids[0], self.natural(node.kids[0]))])
		if kind == "unary" and node.op == "&":
			return self.rebuilt(node, [(node.kids[0], self.natural(node.kids[0]))])
		if kind == "paren":
			if self.held(node.kids[0]) is not None and bare(node.kids[0]).kind == "id":
				return self.number(node)
			return self.rebuilt(node, [(node.kids[0], self.natural(node.kids[0]))])
		return self.rebuilt(node, [(kid, self.number(kid)) for kid in node.kids])

	def call(self, node):
		callee, args = node.kids[0], node.kids[1:]
		name = callee.op
		if name in self.program.macros and len(args) == 1:
			inner, number = displacement(args[0])
			held = self.held(inner)
			if held is not None and held[0] == self.program.macros[name] and held[1] + number == 0:
				self.counts["records by number as the pointer"] += 1
				return self.natural(inner)
			return self.rebuilt(node, [(args[0], self.number(args[0]))])
		if name in self.program.prototypes:
			parts = []
			for (_, stars, param), arg in zip(self.program.prototypes[name].params, args):
				k = self.program.typed.get((name, param)) if not stars else None
				parts.append((arg, self.record(arg, k) if k is not None else
				              self.natural(arg) if stars else self.number(arg)))
			return self.rebuilt(node, parts)
		return self.rebuilt(node, [(arg, self.number(arg)) for arg in args])

	def replace(self, first, past, new):
		if new != self.text[first:past]:
			self.edits.append((first, past, new))

	def header(self, count=True):
		function = self.function
		params, changed = [], False
		for kind, stars, name in function.params:
			if not stars and (function.name, name) in self.program.typed:
				params.append(f"struct {self.program.typed[(function.name, name)][0]} *{name}")
				self.counts["pointer parameters"] += count
				changed = True
			else:
				params.append(f"{kind} {stars}{name}")
		result = (function.name, "return") in self.program.typed
		old = self.text[function.header[0]:function.header[1]]
		if not changed and not result:
			return old
		if result:
			self.counts["pointer results"] += count
		returns = f"struct {self.program.typed[(function.name, 'return')][0]} *" if result else function.returns + " "
		static = "static " if old.startswith("static ") else ""
		return f"{static}{returns}{function.name}({', '.join(params) or 'void'})"

	def run(self):
		function = self.function
		self.replace(*function.header, self.header())
		result = self.program.typed.get((function.name, "return"))
		for what, item in function.body:
			if what == "declaration":
				self.declaration(item)
			elif what == "return":
				self.replace(item.start, item.end, self.record(item, result) if result is not None else self.number(item))
			elif what == "test":
				self.replace(item.start, item.end, self.number(item) if self.held(item) is not None else self.natural(item))
			else:
				self.replace(item.start, item.end, self.natural(item))

	def declaration(self, item):
		kind, declarators, first, past = item
		keep, pointers, changed = [], defaultdict(list), False
		for stars, name, init, text in declarators:
			key = self.lifetimes.get(("declared", name))
			structs = {self.program.typed[key_][0] for key_ in set(self.lifetimes.values()) | {(self.function.name, name)}
			           if key_[1] == name and key_ in self.program.typed} if not stars and kind == TYPE else set()
			if len(structs) > 1:
				raise SystemExit(f"ram_pointers: {self.function.name}: {name} holds {sorted(structs)}")
			typed = bool(structs)
			new = text
			if init is not None:
				k = self.program.typed.get(key) if key is not None else None
				if typed and k is None:
					value = "0"         # (a value nothing reads: the declaration's)
				else:
					value = self.record(init, k) if k is not None else self.number(init)
				new = text[:len(text) - (init.end - init.start)] + value
			if typed:
				pointers[next(iter(structs))].append("*" + new)
				self.counts["pointer locals"] += 1
				changed = True
			else:
				keep.append(new)
				changed = changed or new != text
		if not changed:
			return
		lines = [f"{kind} {', '.join(keep)};"] if keep else []
		for struct, items in pointers.items():
			lines.append(f"struct {struct} {', '.join(items)};")
		self.replace(first, past, "\n\t".join(lines))


def analyse(out):
	out = Path(out)
	paths = [path for path in sorted(out.glob("*.c")) if path.name not in OWN_FILES]
	texts, functions = {}, []
	for path in paths:
		texts[path], found = op.parse_file(path)
		for function in found:
			function.text = texts[path]
		functions += found
	prototypes = {function.name: function for function in functions}
	header = (out / "program.h").read_text(encoding="ascii")
	macros = {macro: struct for macro, struct in MACRO_RE.findall(header)}
	program = Program(functions, prototypes, macros)
	program.solve()
	return program, texts, paths


def apply(out):
	"""Writes OUT's C and program.h with the pointers, and OUT/ram_pointers.txt; gives a line of counts"""
	out = Path(out)
	program, texts, paths = analyse(out)
	counts = Counter()
	signatures = {}
	for path in paths:
		edits = []
		for function in program.functions:
			if function.path != path:
				continue
			writer = Writer(program, function, counts)
			signatures[function.name] = writer.header(count=False)    # (run counts the definition's)
			writer.run()
			edits += writer.edits
		if edits:
			texts[path] = op.edited(texts[path], edits)
			path.write_text(texts[path], encoding="ascii", newline="\n")
	header_path = out / "program.h"
	header = header_path.read_text(encoding="ascii")

	def prototype(match):
		new = signatures.get(match.group(2))
		if new is None or new == match.group()[:-1]:
			return match.group()
		return new + ";"

	header = re.sub(r"^(?!typedef|extern|static)([A-Za-z_][\w ]*[ *])(\w+)\(([^;{}]*)\);", prototype, header, flags=re.M)
	if counts["records inside an object"]:
		anchor = "/* the object running (XIZ) */\n"
		if header.count(anchor) != 1:
			raise SystemExit("ram_pointers: program.h has no line for the object running to put IN_OBJECT before")
		header = header.replace(anchor, IN_OBJECT + "\n" + anchor, 1)
	header_path.write_text(header, encoding="ascii", newline="\n")
	# what was typed, and what was read as OBJECT(v - K) and stayed a number, with why
	lines = ["# tools/ram_pointers.py: the values that hold an object or a record of the RAM moved by K (obj_addr(p) + K,",
	         "# rec_addr(p) + K) typed as its pointer. typed: function name[#lifetime] struct K; number: what stayed one, and why",
	         ""]
	for key in sorted(program.typed, key=repr):
		struct, k = program.typed[key]
		lines.append(f"typed {key[0]} {key[1]}{'' if len(key) == 2 else f'#{key[2]}'} {struct} {k:X}")
	for key in sorted(set(program.seeds) - set(program.typed), key=repr):
		why = program.why.get(key) or "; ".join(program.never.get(key, ())) or "linked to a value of another kind"
		lines.append(f"number {key[0]} {key[1]}{'' if len(key) == 2 else f'#{key[2]}'}: {why}")
	(out / "ram_pointers.txt").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
	names = {(key[0], key[1]) for key in program.typed}
	structs = Counter(kind[0] for kind in program.typed.values())
	return (f"{len(names)} values of an object or a record as its pointer ({len(program.typed)} lifetimes: "
	        + ", ".join(f"{count} {struct}" for struct, count in structs.most_common()) + "); "
	        + ", ".join(f"{count} {what}" for what, count in sorted(counts.items())))


if __name__ == "__main__":
	if len(sys.argv) > 2 and sys.argv[2] == "--apply":
		print(apply(sys.argv[1]))
		sys.exit(0)
	program, texts, paths = analyse(sys.argv[1])
	typed = program.typed
	print(len(typed), "keys typed;", Counter(typed.values()).most_common(10))
	for key in sorted(typed, key=repr):
		print(" ", key, typed[key])
