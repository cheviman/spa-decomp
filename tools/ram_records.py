"""
Name:        ram_records.py
Description: the last pass of the C's writer (the rest of batch 10 of the typed C, docs/notes-typed-c.md): the work
             RAM's records that are not objects (the joypads, the cameras, the palette slots, the scroll bands...) and
             its arrays, as C pointers, and the ones nothing else reaches as C storage in ram.c
Version:     0.1.0
Created:     15-12-2026
Modified:    15-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) once the C is written and the other passes have run. The records are the
macros of program.h that are a struct over a computed address (JOYPAD(joypad), PLANECAM(camera), PALSLOT(slot): not
OBJECT, which tools/object_pointers.py has). Two steps:

1. The typing, as the objects' (object_pointers.py, whose parser and lifetimes it uses). A variable, parameter or
   result that is the argument of a record's macro, and what only ever has a record's address put in it (a constant of
   the RAM, 0, another such variable, a step of the record's size, a field that keeps one), is a "struct X *". A value
   taken the other way (a number where a pointer is wanted, a pointer where a number is) goes through the macro (which
   now looks the address up in the C's storage, spa_rec) and through rec_addr(), so one taken either way gives the same
   program.
2. The storage. A record's constant and the bytes after it up to the next name of the RAM are a region; one that
   nothing else reaches is a C array in ram.c (struct X Name[n]) and the RAM's names in it are macros over it. What
   reaches it other than by a record's macro (the bus, the BIOS, a number that is used as an address, a copy loop)
   keeps it in the RAM, and ram_variables.txt says which. The check's RAM image writes each region back at its
   Pocket address, so the state's hash is the same.

Usage: py -B tools/ram_records.py C_DIR [--symbols symbols.txt] [--reached tools/ram_reached.txt] [--list FILE]
"""
import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import object_pointers as op  # noqa: E402
import ram_literals  # noqa: E402
import ram_variables  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OWN_FILES = ("ram.c", "ram_image.c")
RAM_FIRST, RAM_END = 0x4000, 0x8000
MACRO_RE = re.compile(r"^#define ([A-Z0-9]+)\(address\) \(\(struct (\w+) \*\)(?:ram_at|spa_rec)\(address\)\)$", re.M)
SIZE_RE = re.compile(r"^_Static_assert\(sizeof\(struct (\w+)\) == 0x([0-9A-F]+),", re.M)
ADDRESS_RE = re.compile(r"^#define (\w+)_ADDRESS 0x([0-9A-F]+)u$", re.M)
# the records of a plain byte, word or long (what the bus's access of the RAM is): a variable that is the argument of
# one of these and of another record's macro is a pointer to the other; the plain one reads or writes its first bytes
PLAIN = ("RAMBYTE", "RAMWORD", "RAMLONG")


class Kind:
	def __init__(self, macro, struct, size):
		self.macro, self.struct, self.size = macro, struct, size
		self.pointer = f"struct {struct} *"


def kinds_of(header):
	sizes = {name: int(value, 16) for name, value in SIZE_RE.findall(header)}
	found = {}
	for macro, struct in MACRO_RE.findall(header):
		if macro != "OBJECT" and struct in sizes:
			found[macro] = Kind(macro, struct, sizes[struct])
	return found


def in_ram(number):
	return RAM_FIRST <= number < RAM_END


def field_path(node):
	"""'NameEnt.NamePtr' of self->NameEnt.NamePtr: the chain of fields after the base, or None"""
	names = []
	while node.kind == "member":
		names.append(node.op)
		node = node.kids[0]
	return ".".join(reversed(names)) if names else None


def balanced_call(text):
	"""Whether the text is one name and one call, NAME(...)"""
	match = re.match(r"\w+\(", text)
	if not match or not text.endswith(")"):
		return False
	depth = 0
	for at in range(match.end() - 1, len(text)):
		depth += {"(": 1, ")": -1}.get(text[at], 0)
		if depth == 0 and at != len(text) - 1:
			return False
	return True


def fully_wrapped(text):
	"""Whether the text is one parenthesis opened at its start and closed at its end"""
	if not text.startswith("("):
		return False
	depth = 0
	for at, char in enumerate(text):
		depth += {"(": 1, ")": -1}.get(char, 0)
		if depth == 0 and at != len(text) - 1:
			return False
	return depth == 0


class Program:
	def __init__(self, functions, prototypes, kinds, addresses):
		self.functions, self.prototypes, self.kinds, self.addresses = functions, prototypes, kinds, addresses
		self.defs = defaultdict(list)
		self.links = defaultdict(set)
		self.seeds = defaultdict(set)         # {key: {macros it is the argument of}}
		self.never = defaultdict(list)    # {key: the nodes that make it a number}
		self.field_kinds = {}                 # {'NameEnt.NamePtr': macro}: the fields that keep a record's address
		self.link_fields = set()              # {(macro, field)}: the fields of a record that keep another's address
		self.typed = {}                       # {key: macro}
		self.reads, self.webs, self.dead = {}, {}, {}

	# ---- the variables (as object_pointers') ----

	scope = op.Program.scope
	web = op.Program.web

	def read_by(self, callee):
		if callee.name not in self.reads:
			self.reads[callee.name] = op.read_first(callee)
		return self.reads[callee.name]

	def variable(self, function, node, names):
		node = op.unwrap(node)
		if node.kind == "id" and names.get(node.op) == "":
			return self.web(function, node.start, node.op)
		return None

	# ---- what an expression is ----

	def constant(self, node):
		"""The RAM address a node is, when it is the name of one, a number, or one of them plus a number"""
		node = op.unwrap(node)
		number = op.number_of(node)
		if number is not None:
			return number
		if node.kind == "id" and node.op.endswith("_ADDRESS") and node.op[:-8] in self.addresses:
			return self.addresses[node.op[:-8]]
		if node.kind == "binary" and node.op == "+":
			base, offset = self.constant(node.kids[0]), op.number_of(op.unwrap(node.kids[1]))
			if base is not None and offset is not None:
				return base + offset
		return None

	def is_value(self, function, node, names, macro):
		"""Whether what 'node' gives is the address of a record of 'macro', with the variables taken as pointers so far"""
		if isinstance(node, tuple):
			return self.typed.get(node) == macro
		node = op.unwrap(node)
		if (key := self.variable(function, node, names)) is not None:
			return self.typed.get(key) == macro
		number = self.constant(node)
		if number is not None:
			return number == 0 or in_ram(number)
		if node.kind == "call":
			name = node.kids[0].op
			if name == "LINKED":
				return self.is_value(function, node.kids[1], names, macro) and self.variable(function, node.kids[1], names) is not None
			return name in self.prototypes and self.typed.get((name, "return")) == macro
		if node.kind == "member":
			base = node.kids[0]
			if base.kind == "call" and base.kids[0].op == macro and (macro, node.op) in self.link_fields:
				return True
			return self.field_kinds.get(field_path(node)) == macro
		if node.kind == "binary" and node.op in ("+", "-"):
			left, right = op.unwrap(node.kids[0]), op.unwrap(node.kids[1])
			if self.variable(function, left, names) is not None and self.is_value(function, left, names, macro):
				return True
			if node.op == "+" and self.variable(function, right, names) is not None \
					and self.is_value(function, right, names, macro):
				return True
			if node.op == "+":
				for base, other in ((left, right), (right, left)):
					number = self.constant(base)
					if number is not None and in_ram(number) and op.number_of(other) is None:
						return True
		return False

	# ---- the facts of each function ----

	def define(self, key, function, node, names):
		self.defs[key].append((function, node))
		if (other := self.variable(function, node, names)) is not None:
			self.links[key].add(other)

	def collect(self, function):
		names = self.scope(function)
		returns = (function.name, "return")
		for what, item in function.body:
			if what == "declaration":
				for stars, name, init, _ in item[1]:
					if init is not None and not stars:
						self.define(self.web(function, ("declared", name), name), function, init, names)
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
					elif not (node.op in ("+=", "-=") and op.number_of(op.unwrap(value)) is not None):
						self.never[key].append((function, node))
				elif node.op == "=" and target.kind == "member" and (path := field_path(target)) in self.field_kinds:
					if (source := self.variable(function, value, names)) is not None:
						self.seeds[source].add(self.field_kinds[path])
			elif node.kind == "unary" and node.op == "&":
				if (key := self.variable(function, node.kids[0], names)) is not None:
					self.never[key].append((function, node))
			elif node.kind == "binary" and node.op in ("==", "!=", "<", ">", "<=", ">="):
				# (a number that is not a RAM address, the 0xFFFF that ends a list: what is compared with it can be one too)
				for side, other in (node.kids, node.kids[::-1]):
					if (key := self.variable(function, side, names)) is not None:
						number = self.constant(other)
						if number is not None and number != 0 and not in_ram(number):
							self.never[key].append((function, node))
			elif node.kind == "call":
				self.visit_call(function, node, names)

	def visit_call(self, function, node, names):
		name, args = node.kids[0].op, node.kids[1:]
		if name in self.kinds:
			# (the plain accesses never type a variable: a walk over bytes crosses the variables, so it stays a number
			# that spa_rec looks up each time; a pointer that was walked would leave its variable's storage)
			if name not in PLAIN and (key := self.variable(function, args[0], names)) is not None:
				self.seeds[key].add(name)
			return
		callee = self.prototypes.get(name)
		if callee is None:
			return
		if len(callee.params) != len(args):
			raise SystemExit(f"ram_records: {function.name}: {name} takes {len(callee.params)}, given {len(args)}")
		for (_, stars, param), arg in zip(callee.params, args):
			if not stars:
				self.define((name, param), function, arg, names)
			elif arg.kind == "unary" and arg.op == "&" and (key := self.variable(function, arg.kids[0], names)):
				self.never[key].append((function, node))

	def field_seeds(self):
		"""The fields that are the argument of a record's macro keep a record's address"""
		for function in self.functions:
			for what, item in function.body:
				nodes = [i for _, _, i, _ in item[1] if i is not None] if what == "declaration" else [item]
				for node in nodes:
					for inner in node.walk():
						if inner.kind == "call" and inner.kids[0].op in self.kinds and len(inner.kids) == 2:
							arg = op.unwrap(inner.kids[1])
							if arg.kind == "member" and (path := field_path(arg)):
								macro = inner.kids[0].op
								if self.field_kinds.setdefault(path, macro) != macro:
									self.field_kinds[path] = None

	def solve(self):
		for function in self.functions:
			webs = op.Webs(function, self.scope(function), self)
			self.webs[function.name] = webs.keys()
			self.dead[function.name] = webs.dead
		self.field_seeds()
		self.field_kinds = {path: macro for path, macro in self.field_kinds.items() if macro}
		for function in self.functions:
			self.collect(function)
		# (a variable of a record that is given a field of the same record's macro: that field keeps one of its kind)
		for key, macros in self.seeds.items():
			for function, node in self.defs.get(key, ()):
				if isinstance(node, tuple):
					continue
				node = op.unwrap(node)
				if node.kind == "member" and node.kids[0].kind == "call" and node.kids[0].kids[0].op in macros:
					self.link_fields.add((node.kids[0].kids[0].op, node.op))
		edges = defaultdict(set, {key: set(others) for key, others in self.links.items()})
		for key, values in self.defs.items():
			for function, node in values:
				node = op.unwrap(node)
				if node.kind == "call" and node.kids[0].op in self.prototypes:
					edges[key].add((node.kids[0].op, "return"))
		# (a seed gives its macro to what flows into it; a key two macros reach is neither)
		kind_of, conflict, pending = {}, set(), []
		for key, macros in self.seeds.items():
			strong = macros - set(PLAIN)
			if len(strong or macros) > 1:
				conflict.add(key)
			else:
				kind_of[key] = next(iter(strong or macros))
				pending.append(key)
		while pending:
			key = pending.pop()
			for other in edges[key]:
				if other not in kind_of:
					kind_of[other] = kind_of[key]
					pending.append(other)
				elif kind_of[other] != kind_of[key]:
					conflict.add(other)
		self.typed = {key: macro for key, macro in kind_of.items() if key not in self.never and key not in conflict}
		names = {function.name: self.scope(function) for function in self.functions}
		self.candidates = dict(self.typed)
		self.names = names
		self.why = {}
		while True:
			wrong = {key for key, macro in self.typed.items()
			         if not all(self.is_value(function, node, names[function.name], macro)
			                    for function, node in self.defs.get(key, ()))}
			if not wrong:
				break
			for key in wrong:
				macro = self.typed[key]
				self.why.setdefault(key, [(function, node) for function, node in self.defs.get(key, ())
				                          if not self.is_value(function, node, names[function.name], macro)])
				del self.typed[key]
		# (what only fed a variable that turned out to be a number is one too: only what reaches a seed that is kept)
		kept, pending = {}, [key for key in self.seeds if key in self.typed]
		while pending:
			key = pending.pop()
			if key not in kept:
				kept[key] = self.typed[key]
				pending.extend(other for other in edges[key] if other in self.typed)
		self.typed = kept
		# (and what the kept ones put in is all of their kind: the loop again, since some went)
		while True:
			wrong = {key for key, macro in self.typed.items()
			         if not all(self.is_value(function, node, names[function.name], macro)
			                    for function, node in self.defs.get(key, ()))}
			if not wrong:
				break
			for key in wrong:
				del self.typed[key]


def snake(struct):
	return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", struct).lower()


class Writer:
	"""One function's text with its pointers: what differs from the C as written, as (first, past, text)"""

	def __init__(self, program, function, text, counts):
		self.program, self.function, self.text, self.counts = program, function, text, counts
		self.kinds = program.kinds
		self.names = program.scope(function)
		self.edits = []
		self.lifetimes = program.webs[function.name]
		self.name_of, self.declared_names = self.naming()

	def kind_of(self, key):
		return self.program.typed.get(key)

	def naming(self):
		"""{lifetime's key: its name in the C}, and {name as written: [(name, macro or None)]}: a name whose lifetimes
		are of one type keeps it; one that holds a record in some and a number in others is two variables"""
		keys = defaultdict(list)
		for place, key in self.lifetimes.items():
			if isinstance(place, int) and key not in keys[key[1]]:
				keys[key[1]].append(key)
		taken = set(self.names)
		name_of, declared = {}, {}
		params = {name for _, stars, name in self.function.params if not stars}
		for name, of_name in keys.items():
			variants = sorted({self.kind_of(key) for key in of_name}, key=lambda macro: (macro is not None, macro or ""))
			if name in params:
				kept = self.kind_of((self.function.name, name))
			else:
				kept = None if None in variants else variants[0]
			given = {kept: name}
			for variant in variants:
				if variant in given:
					continue
				if variant is None:
					wanted = f"{name}_value"
				else:
					register = re.fullmatch(r"(?:xwa|xbc|xde|xhl|xix|xiy|xiz)\d*(?:_\d+)?|ignored(?:_\d+)?", name)
					wanted = snake(self.kinds[variant].struct) if register else f"{name}_{snake(self.kinds[variant].struct)}"
				other, number = wanted, 2
				while other in taken or other in self.program.prototypes:
					other, number = f"{wanted}_{number}", number + 1
				taken.add(other)
				given[variant] = other
			for key in self.lifetimes.values():
				if key[1] == name:
					name_of[key] = given.get(self.kind_of(key), name)
			declared[name] = [(given[variant], variant) for variant in [kept] + [v for v in variants if v != kept]]
		return name_of, declared

	def named(self, place, name):
		key = self.lifetimes.get(place)
		return name if key is None else self.name_of[key]

	def pointer(self, node):
		"""The macro of the record the node, as written here, is a pointer to, or None"""
		if node.kind == "paren":
			return self.pointer(node.kids[0])
		if node.kind == "cast":
			return None
		key = self.program.variable(self.function, node, self.names)
		if key is not None:
			return self.program.typed.get(key)
		if node.kind == "assign":
			return self.pointer(node.kids[0])
		if node.kind == "call" and node.kids[0].op in self.program.prototypes:
			return self.program.typed.get((node.kids[0].op, "return"))
		return None

	def plain(self, node):
		return self.text[node.start:node.end]

	def rebuilt(self, node, parts):
		out, at = [], node.start
		for kid, new in parts:
			out.append(self.text[at:kid.start])
			out.append(new)
			at = kid.end
		out.append(self.text[at:node.end])
		return "".join(out)

	def number(self, node):
		"""The node where a number is wanted"""
		if self.pointer(node):
			self.counts["pointers read as numbers"] += 1
			return f"rec_addr({self.natural(op.unwrap(node) if node.kind == 'paren' else node)})"
		return self.natural(node)

	def step(self, macro, node):
		"""'pointer +- n' of the record's size as the pointer moved, or None"""
		inner = op.unwrap(node)
		if inner.kind == "call" and inner.kids[0].op == "LINKED" and self.pointer(inner.kids[1]) == macro:
			second = op.unwrap(inner.kids[2])
			if second.kind == "binary" and second.op in ("+", "-") and self.pointer(second.kids[0]) == macro \
					and self.natural(op.unwrap(second.kids[0])) == self.natural(op.unwrap(inner.kids[1])):
				inner = second
			else:
				return None
		if inner.kind != "binary" or inner.op not in ("+", "-") or self.pointer(inner.kids[0]) != macro:
			return None
		count = op.number_of(op.unwrap(inner.kids[1]))
		size = self.kinds[macro].size
		if count is None or count % size:
			return None
		self.counts["pointers stepped"] += 1
		return f"{self.natural(op.unwrap(inner.kids[0]))} {inner.op} {count // size}"

	def record(self, macro, node):
		"""The node where a pointer to a record of 'macro' is wanted"""
		inner = op.unwrap(node)
		if self.pointer(node) == macro:
			return self.natural(node)
		if self.pointer(inner) == macro:
			return self.natural(inner)
		if op.number_of(inner) == 0:
			return "0"
		if (stepped := self.step(macro, inner)) is not None:
			return stepped
		self.counts["numbers made pointers"] += 1
		return f"{macro}({self.number(inner)})"

	def natural(self, node):
		kind = node.kind
		if kind == "id":
			if self.names.get(node.op) == "":
				return self.named(node.start, node.op)
			return node.op
		if kind == "num":
			return self.plain(node)
		if kind == "assign" and node.op != "=" and node.kids[0].kind == "id" and self.names.get(node.kids[0].op) == "":
			# (what is read and what is left are two lifetimes, and may be of two types)
			target, value = node.kids
			read, left = self.lifetimes.get(node.end), self.lifetimes.get(target.start)
			read_macro, left_macro = self.kind_of(read), self.kind_of(left)
			before, name = self.named(node.end, target.op), self.natural(target)
			count = op.number_of(op.unwrap(value))
			if left_macro and read_macro == left_macro and before == name:
				size = self.kinds[left_macro].size
				if node.op in ("+=", "-=") and count is not None and count % size == 0:
					self.counts["pointers stepped"] += 1
					return f"{name} {node.op} {count // size}"
			if left_macro or read_macro or before != name:
				read_text = f"rec_addr({before})" if read_macro else before
				result = f"{read_text} {node.op[:-1]} {self.number(value)}"
				if left_macro:
					self.counts["numbers made pointers"] += 1
					result = f"{left_macro}({result})"
				return f"{name} = {result}"
		if kind == "assign":
			target, value = node.kids
			key = self.program.variable(self.function, target, self.names)
			macro = self.program.typed.get(key) if key is not None else None
			new = self.record(macro, value) if macro else self.number(value)
			return self.rebuilt(node, [(target, self.natural(target)), (value, new)])
		if kind == "step" and node.kids[0].kind == "id" and self.names.get(node.kids[0].op) == "":
			target = node.kids[0]
			read, left = self.lifetimes.get(node.end), self.lifetimes.get(target.start)
			read_macro, left_macro = self.kind_of(read), self.kind_of(left)
			before, name = self.named(node.end, target.op), self.natural(target)
			if left_macro and read_macro == left_macro and before == name and self.kinds[left_macro].size == 1:
				return f"{name}{node.op}"
			if left_macro or read_macro or before != name:
				read_text = f"rec_addr({before})" if read_macro else before
				result = f"{read_text} {node.op[0]} 1"
				if left_macro:
					self.counts["numbers made pointers"] += 1
					result = f"{left_macro}({result})"
				return f"{name} = {result}"
		if kind == "binary" and node.op in ("==", "!="):
			left, right = node.kids
			both = self.pointer(left) and self.pointer(right)
			write = self.natural if both else self.number
			return self.rebuilt(node, [(left, write(left)), (right, write(right))])
		if kind == "call":
			return self.call(node)
		if kind == "member":
			base = node.kids[0]
			written = self.natural(base)
			if base.kind == "call" and not (re.fullmatch(r"[\w.]+", written) or balanced_call(written)
			                                or fully_wrapped(written)):
				written = f"({written})"
			return self.rebuilt(node, [(base, written)])
		if kind == "unary" and node.op == "&":
			return self.rebuilt(node, [(node.kids[0], self.natural(node.kids[0]))])
		if kind == "paren":
			return self.rebuilt(node, [(node.kids[0], self.natural(node.kids[0]))])
		return self.rebuilt(node, [(kid, self.number(kid)) for kid in node.kids])

	def changes_name(self, node):
		target = node.kids[0]
		return target.kind == "id" and self.names.get(target.op) == "" \
			and self.named(node.end, target.op) != self.named(target.start, target.op)

	def call(self, node):
		callee, args = node.kids[0], node.kids[1:]
		name = callee.op
		if name in self.kinds:
			arg = args[0]
			if self.pointer(arg) == name or self.pointer(op.unwrap(arg)) == name:
				return self.natural(op.unwrap(arg))
			if name in PLAIN and (other := self.pointer(op.unwrap(arg))):
				# (the first bytes of another record, where the plain one is wanted: the pointer, cast)
				self.counts["plain accesses of a record's pointer"] += 1
				return f"(({self.kinds[name].pointer})(void *){self.natural(op.unwrap(arg))})"
			self.counts["plain accesses by number" if name in PLAIN else "records still by number"] += 1
			return self.rebuilt(node, [(arg, self.number(arg))])
		if name in self.program.prototypes:
			parts = []
			for (_, stars, param), arg in zip(self.program.prototypes[name].params, args):
				macro = self.program.typed.get((name, param)) if not stars else None
				if macro:
					parts.append((arg, self.record(macro, arg)))
				elif stars:
					parts.append((arg, self.natural(arg)))
				else:
					parts.append((arg, self.number(arg)))
			return self.rebuilt(node, parts)
		return self.rebuilt(node, [(arg, self.number(arg)) for arg in args])

	def replace(self, first, past, new):
		if new != self.text[first:past]:
			self.edits.append((first, past, new))

	def header(self):
		function = self.function
		params, changed = [], False
		for kind, stars, name in function.params:
			macro = None if stars else self.program.typed.get((function.name, name))
			if macro:
				params.append(f"{self.kinds[macro].pointer}{name}")
				self.counts["pointer parameters and results"] += 1
				changed = True
			else:
				params.append(f"{kind} {stars}{name}")
		result = self.program.typed.get((function.name, "return"))
		old = self.text[function.header[0]:function.header[1]]
		if not changed and not result:
			return old
		returns = self.kinds[result].pointer if result else function.returns + " "
		static = "static " if old.startswith("static ") else ""
		if result:
			self.counts["pointer parameters and results"] += 1
		return f"{static}{returns}{function.name}({', '.join(params) or 'void'})"

	def run(self):
		function = self.function
		self.replace(*function.header, self.header())
		# (a parameter that is also another variable later: that one is declared at the start)
		extra = []
		for _, stars, name in function.params:
			for new_name, macro in ([] if stars else self.declared_names.get(name, [])[1:]):
				extra.append(f"struct {self.kinds[macro].struct} *{new_name} = 0;" if macro else f"uint32_t {new_name} = 0;")
		if extra:
			self.edits.append((function.body_start, function.body_start, "\n\t" + "\n\t".join(extra)))
		for what, item in function.body:
			if what == "declaration":
				self.declaration(item)
			elif what == "return":
				result = self.program.typed.get((function.name, "return"))
				self.replace(item.start, item.end, self.record(result, item) if result else self.number(item))
			elif what == "test":
				self.replace(item.start, item.end, self.number(item) if self.pointer(item) else self.natural(item))
			else:
				self.replace(item.start, item.end, self.natural(item))

	def declaration(self, item):
		kind, declarators, first, past = item
		keep, pointers, changed = [], defaultdict(list), False
		for stars, name, init, text in declarators:
			if stars:
				keep.append(text)
				continue
			key = self.lifetimes.get(("declared", name))
			held = self.kind_of(key) if key is not None else None
			for new_name, macro in self.declared_names.get(name, [(name, None)]):
				new = new_name + text[len(name):]
				if init is not None and (key is None or macro == held):
					value = self.record(macro, init) if macro else self.number(init)
					new = new[:len(new) - (init.end - init.start)] + value
				elif init is not None:
					# (the declared value is the other kind's lifetime's: this one starts when it is first given one)
					new = new_name + " = 0"
					changed = True
				changed = changed or macro is not None or new != text
				if macro:
					pointers[macro].append("*" + new)
					self.counts["pointer locals"] += 1
				else:
					keep.append(new)
		if not changed:
			return
		lines = [f"{kind} {', '.join(keep)};"] if keep else []
		for macro, items in pointers.items():
			lines.append(f"struct {self.kinds[macro].struct} {', '.join(items)};")
		self.replace(first, past, "\n\t".join(lines))


HELPERS = """/* The work RAM's records that are not objects, by their address: where the address is a region the C keeps (ram.c),
   its storage; any other, the RAM. rec_addr is the Pocket's address of a pointer spa_rec gave. A record in a variable
   is a pointer, and one in the RAM (a field, a list) is its address, as the original had it. */
void *spa_rec(uint32_t address);
uint32_t spa_rec_addr(const void *record);
#define rec_addr(pointer) spa_rec_addr(pointer)
"""

REGIONS_C = """/* The records of the work RAM that are C's: where each is in the Pocket's RAM, and where it is here */
struct SpaRegion
{
	uint32_t first, end;
	uint8_t *at;
	uint32_t past;   /* 1 where the storage has a byte more than the region, for a pointer one past its end */
};

static const struct SpaRegion spa_regions[] = {
{regions}};

/* The first region that reaches each {page}-byte page of 4000-6FFF (the regions are in the order of their addresses), so that
   a lookup looks at the regions of its page and no others: {worst} at the most, whatever the address */
static const uint8_t spa_page[{pages}] = {
{pagetable}};

/* A record of the work RAM by its Pocket address: the C's storage where the address is of a run that is the C's, the RAM's
   byte (ram_at) where it is not. No search: the page says where to start, and a region that starts past the address ends it */
void *spa_rec(uint32_t address)
{
	unsigned int each;

	if (address - 0x4000u < 0x3000u)
		for (each = spa_page[(address - 0x4000u) >> {shift}]; each < sizeof(spa_regions) / sizeof(spa_regions[0]) && spa_regions[each].first <= address; each++)
			if (address < spa_regions[each].end)
				return spa_regions[each].at + (address - spa_regions[each].first);
	return ram_at(address);
}

/* Reads a byte of the work RAM by its address (a reference into it, a buffer the game walks): the variable's own storage
   where the C keeps it, as spa_rec finds it; the bus's byte (the cartridge's) where the address is not the RAM's. */
uint32_t spa_read8(uint32_t address)
{
	return address - 0x4000u < 0x3000u ? *(const uint8_t *)spa_rec(address) : ngp_read8(address);
}

/* Reads two bytes by address, one at a time, so a variable boundary between them makes no difference. */
uint32_t spa_read16(uint32_t address)
{
	return address - 0x4000u < 0x3000u ? spa_read8(address) | spa_read8(address + 1u) << 8 : ngp_read16(address);
}

/* Reads four bytes by address, one at a time. */
uint32_t spa_read32(uint32_t address)
{
	return address - 0x4000u < 0x3000u ? spa_read16(address) | spa_read16(address + 2u) << 16 : ngp_read32(address);
}

/* Writes a byte of the work RAM by its address, where the variable is: its storage, or the RAM's byte; the bus's write
   where the address is not the RAM's (the cartridge's: the demo's recording writes there, and nothing changes). */
void spa_write8(uint32_t address, uint32_t value)
{
	if (address - 0x4000u < 0x3000u)
		*(uint8_t *)spa_rec(address) = value & 0xFFu;
	else
		ngp_write8(address, value);
}

/* Writes two bytes by address, one at a time. */
void spa_write16(uint32_t address, uint32_t value)
{
	if (address - 0x4000u < 0x3000u)
	{
		spa_write8(address, value);
		spa_write8(address + 1u, value >> 8);
	}
	else
		ngp_write16(address, value);
}

/* Writes four bytes by address, one at a time. */
void spa_write32(uint32_t address, uint32_t value)
{
	if (address - 0x4000u < 0x3000u)
	{
		spa_write16(address, value);
		spa_write16(address + 2u, value >> 16);
	}
	else
		ngp_write32(address, value);
}

/* The Pocket address of a record that spa_rec gave: what a link field or a number holds of it */
uint32_t spa_rec_addr(const void *record)
{
	const uint8_t *at = (const uint8_t *)record;
	unsigned int each;

	if (!at)
		return 0u;
	if ((uintptr_t)(at - ram_at(0x4000u)) < 0x3000u)
		return (uint32_t)(at - ram_at(0x4000u)) + 0x4000u;
	for (each = 0; each < sizeof(spa_regions) / sizeof(spa_regions[0]); each++)
		if ((uintptr_t)(at - spa_regions[each].at) < spa_regions[each].end - spa_regions[each].first + spa_regions[each].past)
			return spa_regions[each].first + (uint32_t)(at - spa_regions[each].at);
	return (uint32_t)(at - ram_at(0x4000u)) + 0x4000u;
}
"""


PAGE, PAGES = 64, 0x3000 // 64


def regions_table(entries):
	"""(the regions' lines in the order of their addresses, the page table's lines, the most regions one page reaches)
	of [(first, end, storage expression, past)]"""
	entries = sorted(entries)
	for before, after in zip(entries, entries[1:]):
		if before[1] > after[0]:
			raise SystemExit(f"ram_records: the storage of {before[0]:04X} and {after[0]:04X} overlap")
	if len(entries) > 255:
		raise SystemExit("ram_records: more than 255 regions, spa_page needs 16 bits")
	table = "".join(f"\t{{0x{first:04X}u, 0x{end:04X}u, {at}, {past}u}},\n" for first, end, at, past in entries) \
		or "\t{0u, 0u, 0, 0u}\n"
	pages, worst = [], 0
	for page in range(PAGES):
		low, high = 0x4000 + page * PAGE, 0x4000 + (page + 1) * PAGE
		reach = [index for index, (first, end, _, _) in enumerate(entries) if first < high and low < end]
		pages.append(reach[0] if reach else sum(1 for e in entries if e[1] <= low))
		worst = max(worst, len(reach))
	rows = ["\t" + ", ".join(str(n) for n in pages[at:at + 16]) + ",\n" for at in range(0, len(pages), 16)]
	return table, "".join(rows), worst


class Region:
	"""A run of the same record in the work RAM, which becomes the C array NAME_rec where nothing else reaches it"""

	def __init__(self, name, first, kind, count, flags=()):
		self.name, self.first, self.kind, self.count, self.flags = name, first, kind, count, set(flags)
		self.size = (kind.size if kind else 1) * count
		self.end = first + self.size
		self.storage = f"{name}_rec"
		self.type = f"struct {kind.struct}" if kind else "uint8_t"
		self.why = []

	@property
	def moved(self):
		return not self.why


def read_regions(path, addresses, kinds):
	"""[Region] of tools/ram_records.txt: NAME STRUCT[COUNT], or NAME u8[COUNT], and what is there"""
	by_struct = {kind.struct: kind for kind in kinds.values()}
	found = []
	for line in Path(path).read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if not words:
			continue
		match = re.fullmatch(r"(\w+)\[(\d+)\]", words[1]) if len(words) > 1 else None
		if not match or words[0] not in addresses:
			raise SystemExit(f"ram_records: {path}: cannot read {line!r}")
		name, struct, count = words[0], match[1], int(match[2])
		if struct != "u8" and struct not in by_struct:
			raise SystemExit(f"ram_records: {path}: no record {struct} in program.h")
		flags = [word for word in words[2:] if word == "numbers-ok"]   # (the rest of the line is what is there)
		found.append(Region(name, addresses[name], by_struct.get(struct), count, flags))
	found.sort(key=lambda region: region.first)
	for before, after in zip(found, found[1:]):
		if before.end > after.first:
			raise SystemExit(f"ram_records: the regions {before.name} and {after.name} overlap")
	return found


def neutral(text, macros):
	"""The text with each record macro's argument taken out: what goes through them reaches the storage by spa_rec"""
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


def decide(regions, sources, kinds, header, symbols, reached, addresses):
	"""Sets each region's why: what keeps it in the RAM, from the C as the typing left it"""
	variables = ram_variables.layout(header, symbols)
	fills = [copy.fill for path, text in sources.items() for copy in ram_variables.copies(path, text, addresses)
	         if copy.fill]
	texts = {path: re.sub(r"/\*.*?\*/", " ", neutral(text, list(kinds)), flags=re.S) for path, text in sources.items()}
	by_name = {v.name: v for v in variables}

	def inside(first, end):
		return [region for region in regions if region.first < end and first < region.end]

	for region in regions:
		if region.end > ram_variables.BIOS_AREA:
			region.why.append("in the BIOS's work area")
		for variable in variables:
			end = variable.address + variable.size
			if variable.address < region.first < end or variable.address < region.end < end:
				region.why.append(f"the name {variable.name} is partly in it")
		for first, end in fills:
			if region.first < end and first < region.end \
					and not (region.first <= first and end <= region.end) and not (first <= region.first and region.end <= end):
				region.why.append(f"a fill of the RAM from {first:04X} reaches it")
	for byte, kinds_there in reached.items():
		for region in inside(byte, byte + 1):
			left = sorted(kinds_there - {"record"})
			if left and f"reached by address ({' '.join(left)})" not in region.why:
				region.why.append(f"reached by address ({' '.join(left)})")
	def numbered(first, end):
		"""The regions a number of the C can walk in, but those whose numbers were checked (numbers-ok: by the scenarios)"""
		return [region for region in inside(first, end) if "numbers-ok" not in region.flags]

	for path, text in texts.items():
		for name in set(re.findall(r"\b(\w+)_ADDRESS\b", text)):
			for region in numbered(addresses.get(name, 0), addresses.get(name, 0) + 1):
				if not any(why.startswith(f"{name}_ADDRESS") for why in region.why):
					region.why.append(f"{name}_ADDRESS is a number in {path.name}")
		# (a name's address by rec_addr is the number as it was: whatever has it can walk past the array's end)
		for name in set(re.findall(r"\brec_addr\(&?(\w+)\)", text)):
			if name in by_name:
				for region in numbered(by_name[name].address, by_name[name].address + 1):
					if not any(why.startswith(f"{name}_ADDRESS") for why in region.why):
						region.why.append(f"{name}_ADDRESS is a number in {path.name}")
		for match in re.finditer(r"&\s*\(?\s*([A-Za-z_]\w*)", text):
			before = text[max(0, match.start() - 40):match.start()].rstrip()
			if match[1] in by_name and (not before or not (before[-1].isalnum() or before[-1] in "_)]&")) \
					and not before.endswith("rec_addr("):
				for region in inside(by_name[match[1]].address, by_name[match[1]].address + 1):
					region.why.append(f"&{match[1]} in {path.name}")
		for groups in ram_variables.NUMBER_RE.findall(NOT_ADDRESS.sub("", ram_literals.blank(path.name, text))):
			number = int(groups[0] or groups[1], 16)
			for region in numbered(number, number + 1):
				region.why.append(f"the number {number:04X} in {path.name}")


# a sprite's number (the ROM's sprite table, 2xxxxx and four digits after it) is not a RAM address, whatever it looks like
NOT_ADDRESS = re.compile(r"\bsprite\w*\s*=\s*0x[0-9A-Fa-f]+u?;")


def name_macro(variable, storage, first):
	"""program.h's line for a RAM name that is now a part of C's storage"""
	offset = variable.address - first
	width = ram_variables.SIZES[variable.type] * 8
	if variable.count:
		return f"#define {variable.name} (({variable.type} *)&AT8({storage}, {offset}))"
	if variable.type.startswith("int"):
		return f"#define {variable.name} (*(int{width}_t *)&AT{width}({storage}, {offset}))"
	return f"#define {variable.name} AT{width}({storage}, {offset})"


CONSTANT = r"([A-Za-z_]\w*_ADDRESS|0x[0-9A-F]+u|rec_addr\(&?[A-Za-z_]\w*\))(?: \+ (0x[0-9A-F]+u?|\d+u?))?"


def pointers_in(text, regions, kinds, addresses):
	"""The record macros of a constant address inside a region of C's storage, as pointers into it"""
	count = [0]

	def one(match):
		macro, name, extra = match[1], match[2], match[3]
		if name.startswith("rec_addr("):
			address = addresses.get(name[9:-1].lstrip("&"))
			if address is None:
				return match[0]
		else:
			address = addresses[name[:-8]] if name.endswith("_ADDRESS") else int(name[2:-1], 16)
		address += int(extra.rstrip("u"), 0) if extra else 0
		region = next((r for r in regions if r.moved and r.first <= address < r.end), None)
		if region is None:
			return match[0]
		kind, offset = kinds[macro], address - region.first
		count[0] += 1
		whole = kind.struct == region.type[7:] and offset % kind.size == 0
		if whole and match[4] == "->":
			return f"{region.storage}[{offset // kind.size}]."
		if whole:
			return f"&{region.storage}[{offset // kind.size}]"
		pointer = f"(({kind.pointer})((uint8_t *){region.storage} + {offset}))"
		return pointer + ("->" if match[4] == "->" else "")

	pattern = re.compile(r"\b(%s)\(%s\)(->)?" % ("|".join(kinds), CONSTANT))
	return pattern.sub(one, text), count[0]


def edit_image(text, moved):
	"""ram_image.c with the regions: loaded, written back, poisoned and poked"""
	def put(text, anchor, lines, after=True):
		at = text.index(anchor)
		at = at + len(anchor) if after else at
		return text[:at] + "".join(lines) + text[at:]

	load = [f"\tmemcpy({r.storage}, ram_at(0x{r.first:04X}u), {r.size});\n" for r in moved]
	write = [f"\tmemmove(ram_at(0x{r.first:04X}u), {r.storage}, {r.size});\n" for r in moved]
	poison = [f"\tmemset(ram_at(0x{r.first:04X}u), 0xA5, {r.size});\n" for r in moved]
	poke = [f"\tif (address >= 0x{r.first:04X}u && address < 0x{r.end:04X}u)\n\t\tAT8({r.storage}, address - 0x{r.first:04X}u) = value;\n"
	        for r in moved]
	text = put(text, "\tloaded = 1;\n", load, after=False)
	text = put(text, "void ngp_ram_image_write(void)\n{\n\tif (!loaded)\n\t\treturn;\n", write)
	text = put(text, "void ngp_ram_image_poison(void)\n{\n\tif (!loaded)\n\t\treturn;\n", poison)
	end = text.rindex("}")
	return text[:end] + "".join(poke) + text[end:]


def skip_ranges(out, regions_path=ROOT / "tools" / "ram_records.txt"):
	"""[(first, end)] of the regions: what tools/ram_variables.py leaves alone"""
	header = (Path(out) / "program.h").read_text(encoding="ascii")
	addresses = {name: int(value, 16) for name, value in ADDRESS_RE.findall(header)}
	return [(region.first, region.end) for region in read_regions(regions_path, addresses, kinds_of(header))]


def typing(out):
	"""The first half of apply: the records as pointers. Writes OUT's C and program.h; (the counts, the variables typed)"""
	out = Path(out)
	header_path = out / "program.h"
	header = header_path.read_text(encoding="ascii")
	kinds = kinds_of(header)
	addresses = {name: int(value, 16) for name, value in ADDRESS_RE.findall(header)}
	paths = [path for path in sorted(out.glob("*.c")) if path.name not in OWN_FILES]
	texts, functions = {}, []
	for path in paths:
		texts[path], found = op.parse_file(path)
		functions += found
	prototypes = {function.name: function for function in functions}
	program = Program(functions, prototypes, kinds, addresses)
	program.solve()
	counts = Counter()
	signatures = {}
	for path in paths:
		edits = []
		for function in functions:
			if function.path != path:
				continue
			writer = Writer(program, function, texts[path], counts)
			signatures[function.name] = writer.header()
			writer.run()
			edits += writer.edits
		texts[path] = op.edited(texts[path], edits)
		path.write_text(texts[path], encoding="ascii", newline="\n")
	# program.h: the macros look the address up, the prototypes take the pointers
	for macro, kind in kinds.items():
		header, found = re.subn(rf"^(#define {macro}\(address\) \(\(struct {kind.struct} \*\))ram_at\(address\)\)$",
		                        r"\1spa_rec(address))", header, flags=re.M)
		if found != 1:
			raise SystemExit(f"ram_records: program.h has no macro {macro}")

	def prototype(match):
		new = signatures.get(match.group(2))
		if new is None or not any(kind.pointer in new for kind in kinds.values()):
			return match.group()
		return new + ";"

	header = re.sub(r"^(?!typedef|extern|static)([A-Za-z_][\w ]*[ *])(\w+)\(([^;{}]*)\);", prototype, header, flags=re.M)
	include = '#include "ngp/game.h"\n'
	if header.count(include) != 1:
		raise SystemExit("ram_records: program.h has no include of ngp/game.h to declare after")
	header = header.replace(include, include + "\n" + HELPERS, 1)
	header_path.write_text(header, encoding="ascii", newline="\n")
	return counts, len(program.typed)


def storage(out, counts, typed, symbols_path=ROOT / "symbols.txt", reached_path=ROOT / "tools" / "ram_reached.txt",
            listing=None, regions_path=ROOT / "tools" / "ram_records.txt", game_bus_done=False):
	"""The second half of apply: the runs nothing reaches as C's storage, over the C typing left. 'game_bus_done': the
	game's bus accesses are record accesses by address (tools/ram_addresses.py), which find the storage"""
	out = Path(out)
	header_path = out / "program.h"
	header = header_path.read_text(encoding="ascii")
	kinds = kinds_of(header)
	addresses = {name: int(value, 16) for name, value in ADDRESS_RE.findall(header)}
	paths = [path for path in sorted(out.glob("*.c")) if path.name not in OWN_FILES]
	texts = {path: path.read_text(encoding="ascii") for path in paths}
	symbols = Path(symbols_path).read_text(encoding="utf-8")
	regions = read_regions(regions_path, addresses, kinds)
	skip_less = ram_variables.reached_bytes(Path(reached_path).read_text(encoding="utf-8"), split=game_bus_done)
	if game_bus_done:
		skip_less = {byte: there - {"bus", "field"} for byte, there in skip_less.items()}
	decide(regions, texts, kinds, header, symbols, skip_less, addresses)
	moved = [region for region in regions if region.moved]
	made = 0
	for path in paths:
		texts[path], found = pointers_in(texts[path], regions, kinds, addresses)
		made += found
		path.write_text(texts[path], encoding="ascii", newline="\n")
	# program.h: the names of a region are macros over its storage
	names, region_names = {}, defaultdict(list)
	for variable in ram_variables.layout(header, symbols):
		for region in regions:
			if region.first <= variable.address and variable.address + variable.size <= region.end:
				region_names[region.name].append(variable)
				if not region.moved:
					continue
				names[variable.name] = (variable, region)
				header, found = re.subn(
					rf"^#define {variable.name} (?:RAM(?:8|16|32)S?\({variable.name}_ADDRESS\)|\(\(u?int\d+_t \*\)ram_at\("
					rf"{variable.name}_ADDRESS\)\))$", lambda _: name_macro(variable, region.storage, region.first),
					header, flags=re.M)
				if found != 1:
					raise SystemExit(f"ram_records: program.h has {found} lines for {variable.name}")
	if moved:
		externs = "".join(f"extern {r.type} {r.storage}[{r.count + 1}];\n" for r in moved)
		header = header.replace("\n#endif\n", "\n/* the work RAM's records that are C's (ram.c) */\n" + externs + "\n#endif\n", 1)
	header_path.write_text(header, encoding="ascii", newline="\n")
	# ram.c: the storage, the lookup and the clears; ram_image.c: the check's image
	ram_c = out / "ram.c"
	text = ram_c.read_text(encoding="ascii")
	# (an element more than the run has: a pointer that stepped past the last is not the next array's first)
	defs = "".join(f"{r.type} {r.storage}[{r.count + 1}];\n" for r in moved)
	entries = [(r.first, r.end, f"(uint8_t *){r.storage}", 1) for r in moved]
	# (the variables the second run of tools/ram_variables.py moved: a handle of one, and a record's constant at one,
	# find it here)
	for s in ram_variables.PRIOR.get("second", []):
		entries.append((s.first, s.end, f"(uint8_t *){'' if s.block or s.whole.count else '&'}{s.object}", 0))
	table, page_table, worst = regions_table(entries)
	fills = [(int(first, 16), int(last, 16) + 1) for first, last in re.findall(
		r"/\* the program's fill of ([0-9A-F]{4})-([0-9A-F]{4}) ", text)]
	if not fills and moved:
		raise SystemExit("ram_records: no fill of the RAM to clear the regions in")
	for first, end in fills:
		clears = "".join(f"\tmemset({r.storage}, 0, {r.size});\n" for r in moved if first <= r.first and r.end <= end)
		if clears:
			at = text.index("}", text.index(f"void spa_ram_fill_{first:04X}(void)"))
			text = text[:at] + clears + text[at:]
	if moved and "#include <string.h>" not in text:
		text = text.replace('#include "program.h"', '#include <string.h>\n#include "program.h"', 1)
	ram_c.write_text(text.rstrip("\n") + "\n\n" + (defs + "\n" if defs else "") + REGIONS_C.replace("{regions}", table).replace("{pagetable}", page_table).replace("{pages}", str(PAGES))
		                 .replace("{page}", str(PAGE)).replace("{shift}", str(PAGE.bit_length() - 1)).replace("{worst}", str(worst)),
	                 encoding="ascii", newline="\n")
	image_c = out / "ram_image.c"
	if moved:
		image_c.write_text(edit_image(image_c.read_text(encoding="ascii"), moved), encoding="ascii", newline="\n")
	if listing:
		names = {variable.name for region in regions for variable in region_names[region.name]}
		lines = "".join(line for line in Path(listing).read_text(encoding="utf-8").splitlines(True)
		                if line.split()[1:2] and line.split()[1] not in names)
		for region in regions:
			for variable in region_names[region.name]:
				lines += f"{variable.address:04X} {variable.name} {variable.size} " + (
					f"moved (region {region.storage})" if region.moved else "kept: " + "; ".join(region.why[:4])) + "\n"
		Path(listing).write_text(lines, encoding="utf-8", newline="\n")
	for region in regions:
		if not region.moved:
			print(f"ram_records: {region.name} ({region.type}[{region.count}]) stays in the RAM: " + "; ".join(region.why[:3]))
	return (f"{typed} variables are records; "
	        + ", ".join(f"{count} {what}" for what, count in sorted(counts.items()))
	        + f"; {len(moved)} of {len(regions)} regions are C's ({sum(r.size for r in moved)} bytes, {len(names)} names), "
	        f"{made} constants as storage")


def apply(out, symbols_path=ROOT / "symbols.txt", reached_path=ROOT / "tools" / "ram_reached.txt", listing=None,
          regions_path=ROOT / "tools" / "ram_records.txt", game_bus_done=False):
	"""Writes OUT's C again with the records as pointers and the ones nothing reaches as C's storage; a line of what it did"""
	counts, typed = typing(out)
	return storage(out, counts, typed, symbols_path, reached_path, listing, regions_path, game_bus_done)


def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("out")
	parser.add_argument("--symbols", default=str(ROOT / "symbols.txt"))
	parser.add_argument("--reached", default=str(ROOT / "tools" / "ram_reached.txt"))
	parser.add_argument("--list")
	parser.add_argument("--regions", default=str(ROOT / "tools" / "ram_records.txt"))
	args = parser.parse_args()
	print(apply(args.out, args.symbols, args.reached, args.list, args.regions))


if __name__ == "__main__":
	main()
