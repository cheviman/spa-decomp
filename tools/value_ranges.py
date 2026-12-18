"""
Name:        value_ranges.py
Description: the ranges of the values the game's C can hold, worked out over the whole program (the ROM's reads of
             batch 13, docs/notes-typed-c.md): what a RAM variable, a field of an object, a parameter, a result or a
             byte of a table can be, from everything the game puts in it
Version:     0.2.0
Created:     16-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/rom_arrays.py asks it for the range of the index of each read of a table, to write NAME[index] where the game's
own data keeps the index inside the table. It is an interval analysis of the C as the writer prints it:

  - a value is (lowest, highest, C type), the C's types and conversions (the promotion to int, the wrapping of an
    unsigned 32-bit sum, the cast to 8 and 16 bits) taken exactly; a range that could wrap is the type's whole range.
    (1, 0) is no value at all: what nothing has put in yet, which the facts start from
  - a local variable is followed through the function (an if narrows what its test says, a loop is iterated until the
    ranges stop growing, widened to the numbers the program writes, then to the type)
  - a RAM variable or a field of an object is what everything stored in it can be, over the whole program (the
    functions are followed until the facts stop changing). A field's value is published to the others where a function
    ends or calls another (what a function does in between is its own), a RAM variable's at every store (an
    interrupt can read it). A RAM variable starts as 0 (the C's storage), a field of an object does not: the game
    writes a field of an object before it reads it (a record that goes back to the free list is not cleared), and the
    scenarios check that (rom_arrays.py's `--probe`)
  - a field or a variable nothing stores in, or whose address is taken, is its type's whole range
  - a parameter is what every call gives it (the routines reached by address, whose callers are not in the C, have the
    parameter's whole type), a result what the function returns, a number a function leaves in a variable its caller
    lends it (&x) what it stores through the pointer
  - a byte of a table is what the cartridge holds in the entries the index can reach

Round 10 (docs/notes-typed-c.md) added:

  - a loop whose test the ranges decide every turn is unrolled turn by turn (up to UNROLL turns in all for one
    outermost loop), so a counter of N turns that advances a pointer by K gives the pointer's start + N * K, not the
    type's range; a loop whose test is not decided is iterated as before
  - a call of a small function (LEAF statements, no loop, no call but pure ones) is followed with the ranges of its
    arguments, and its result is what it returns for those (GetGameMode's mode byte, not the whole word)
  - the work RAM ram_image.c copies to and from the Pocket's image (4000h-6BFFh, which the game's entry clears before
    any read) is not taken as escaped by that copy: its variables keep their facts
  - &, | and ^ of numbers are exact, x | 0 and x ^ 0 are x, and x & m is at most m and the power of 2 above x

Anything it does not follow is the type's whole range, so a proof here is one where every value that can get to the
index is accounted for. The same name of a field in two structs (a name two views of an object share) is one field.
"""
import os
import re
import time
from collections import defaultdict

from object_pointers import number_of

TY = {"uint8_t": (8, False), "int8_t": (8, True), "uint16_t": (16, False), "int16_t": (16, True),
      "uint32_t": (32, False), "int32_t": (32, True)}
ALIAS = {"RomRef": "uint32_t", "ObjRef": "uint16_t", "bool": "uint8_t", "unsigned": "uint32_t", "int": "int32_t"}
COMPARE = {"==", "!=", "<", ">", "<=", ">="}
FLIP = {"<": ">=", ">": "<=", "<=": ">", ">=": "<", "==": "!=", "!=": "=="}
SWAP = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "==": "==", "!=": "!="}
DIRTY = "\0dirty"
PURE_CALLS = frozenset("""ref_read8 ref_read16 ref_read32 ref_step ref_link ref_at obj_from_ref obj_ref obj_addr routine_of
tl_lifted_div8 tl_lifted_div16 tl_lifted_mod8 tl_lifted_mod16 rec_addr""".split())
# (the page links' rules, Program(pages=True)) the calls whose value is an address of the work RAM in every port, by
# their definition: an object's ObjRef (program.h's obj_ref, a port's own too), the Pocket's address of a record
# spa_rec gave (rec_addr)
PAGE_CALLS = {"obj_addr": (0, 0xFFFF, "uint32_t"), "obj_ref": (0, 0xFFFF, "uint16_t"), "rec_addr": (0, 0xFFFF, "uint32_t")}
SWEEPS = 60
RERUNS = 400            # the times a function is followed again while what it stores is still growing
SLOW = 40               # the growths of a fact that widen it to the numbers the program writes; past FAST, to the type
FAST = 600
TRACE = set(os.environ.get("VR_TRACE", "").split())
NONE = (1, 0)            # no value
# The check's bridge, which copies every RAM variable to and from the Pocket's RAM by its address (at the hand-over, for
# the state's hash and for a scenario's poke): the game's code has none of it. The game's entry clears the work RAM
# (EntryPoint's LDIR at 20006E: 4000h-6BFFh) before it reads any of it, so a variable there starts as 0 whatever the
# BIOS left, and the bridge's address of it is no escape. The BIOS's area past it (6C00h on) is what the BIOS keeps.
BRIDGE = "ram_image.c"
WORK_RAM = range(0x4000, 0x6C00)
LEAF = 12               # the statements of a function followed with each call's own arguments (Program.leaf)
UNROLL = 4096            # the turns of its loops a function's walk follows one by one (Walk.unrolled)
INFINITE = 1 << 40


def kind_of(name):
	"""The C type a name stands for ('uint8_t'...), None where it is no number"""
	name = name.replace("const", "").strip()
	name = ALIAS.get(name, name)
	return name if name in TY else None


def span(ty):
	bits, signed = TY[ty]
	return (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)


def empty(value):
	return value[0] > value[1]


def wrap(low, high, ty):
	"""The range of a value of the whole numbers low..high once it is held in 'ty'"""
	if low > high:
		return NONE
	first, last = span(ty)
	if first <= low and high <= last:
		return low, high
	size = last - first + 1
	if high - low >= size:
		return first, last
	shift = ((low - first) // size) * size
	if high - shift <= last:
		return low - shift, high - shift
	return first, last


def promoted(ty):
	return "int32_t" if TY[ty][0] < 32 else ty


def common(first, second):
	"""The type of an operation between two values (the usual conversions)"""
	return "uint32_t" if "uint32_t" in (promoted(first), promoted(second)) else "int32_t"


def power_above(value):
	return (1 << max(value, 0).bit_length()) - 1


def hull(first, second):
	if empty(first):
		return second
	if empty(second):
		return first
	return min(first[0], second[0]), max(first[1], second[1])


def meet(first, second):
	low, high = max(first[0], second[0]), min(first[1], second[1])
	return (low, high) if low <= high else None


def preimage(ty, inside, wanted):
	"""The values of 'inside' (low, high) that held in 'ty' land in 'wanted' (low, high): None for none"""
	first, last = span(ty)
	size = last - first + 1
	low, high = max(wanted[0], first), min(wanted[1], last)
	if low > high or empty(inside):
		return None
	if inside[1] - inside[0] >= 1 << 33:
		return inside
	found = None
	start, end = (inside[0] - first) // size, (inside[1] - first) // size
	for period in sorted({start, start + 1, end - 1, end}) if end - start > 3 \
			else range(start, end + 1):
		part = (max(low + period * size, inside[0]), min(high + period * size, inside[1]))
		if part[0] <= part[1]:
			found = part if found is None else (min(found[0], part[0]), max(found[1], part[1]))
	return found


def unparen(node):
	while node.kind == "paren":
		node = node.kids[0]
	return node


def tops_of(what, item):
	return [init for _, _, init, _ in item[1] if init is not None] if what == "declaration" else [item]


def walk_statements(tree):
	"""Every statement of a tree, the inner ones too"""
	for statement in tree:
		yield statement
		for part in statement[1:]:
			if isinstance(part, tuple) and part and isinstance(part[0], str):
				yield from walk_statements([part])
			elif isinstance(part, list):
				yield from walk_statements([inner for inner in part if isinstance(inner, tuple)])


def bridged(functions):
	"""{name} of the RAM variables the check's bridge (BRIDGE, ram_variables.py's) copies by their address that the
	game clears before it runs (WORK_RAM)"""
	found = set()
	for path in {function.path for function in functions if function.path.name == BRIDGE}:
		for name, address in re.findall(r"memcpy\(&(\w+), ram_at\(0x([0-9A-Fa-f]+)u\)", path.read_text(encoding="ascii")):
			if int(address, 16) in WORK_RAM:
				found.add(name)
	return found


class Facts:
	"""What the whole program can put in each place: {key: (low, high)}, grown until nothing changes"""

	def __init__(self, thresholds):
		self.fast = FAST                 # (the growths past which a fact is its type's whole range)
		self.values, self.growth, self.thresholds = {}, defaultdict(int), thresholds
		self.current = ""
		self.changed = False
		self.version = 0

	def get(self, key):
		return self.values.get(key)

	def add(self, key, low, high, ty):
		"""Takes (low, high) in; what grew widens to the numbers the program writes where it keeps growing"""
		if low > high:
			return
		old = self.values.get(key)
		if TRACE and key[1] in TRACE and (old is None or low < old[0] or high > old[1]):
			print(f"value_ranges: {key} + {low}..{high} (was {old}) from {self.current}", flush=True)
		if old is None:
			self.values[key] = (low, high)
			self.changed = True
			self.version += 1
			return
		if old[0] <= low and high <= old[1]:
			return
		new = (min(old[0], low), max(old[1], high))
		self.growth[key] += 1
		first, last = span(ty)
		if self.growth[key] > self.fast:
			new = (first, last)
		elif self.growth[key] > SLOW:
			up = [number for number in self.thresholds if number >= new[1]]
			down = [number for number in self.thresholds if number <= new[0]]
			new = (max(down[-1], first) if down and new[0] < old[0] else new[0],
			       min(up[0], last) if up and new[1] > old[1] else new[1])
		self.values[key] = new
		self.changed = True
		self.version += 1


class Program:
	"""The analysis: the facts of the whole C, and the ranges it found at the nodes that were asked for"""

	def __init__(self, functions, header, routines, table_values, wanted, pages=False):
		self.functions = functions
		self.pages = pages                     # (the page links' rules: PAGE_CALLS, LINKED, PAGE_ADD)
		self.by_name = {function.name: function for function in functions}
		self.table_values = table_values       # (name, width, first, last offset) -> (low, high) or None
		self.wanted = wanted                   # {id(node)} whose range is kept
		self.found, self.lost = {}, set()
		self.unknown_callers = set(routines)
		self.globals, self.fields, self.bitfields = {}, defaultdict(set), set()
		for name, width, signed in re.findall(r"^#define (\w+) RAM(8|16|32)(S?)\(", header, re.M):
			self.globals[name] = f"{'int' if signed else 'uint'}{width}_t"
		for kind, name in re.findall(r"^extern (u?int(?:8|16|32)_t|RomRef|ObjRef) (\w+);", header, re.M):
			self.globals[name] = ALIAS.get(kind, kind)
		for body in re.findall(r"^struct \w+\n\{\n(.*?)^\};", header, re.M | re.S):
			for kind, name, bits in re.findall(r"\b(u?int(?:8|16|32)_t|RomRef|ObjRef)\s+(\w+)(?:\s*:\s*(\d+))?\s*"
			                                   r"(?:\[[^\]]*\])?\s*;", body):
				self.fields[name].add(ALIAS.get(kind, kind))
				if bits:
					self.bitfields.add(name)
		for name in list(self.globals):
			if name in self.fields:
				del self.globals[name]       # (the same name as a field: the global is not told apart from it)
		numbers = {0, 1, 0x7F, 0x80, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFFFF}
		self.stored = set()                    # the places the C stores in, ("field" | "global", name)
		self.escapes = set()                   # and the ones whose address it takes
		bridge = bridged(functions)
		for function in functions:
			for what, item in function.body:
				for top in tops_of(what, item):
					for node in top.walk():
						if node.kind == "num" and node.op[0].isdigit():
							value = number_of(node)
							if value is not None and 0 <= value <= 0x10000:
								numbers.update((value - 1, value, value + 1))
						target = None
						if node.kind == "assign" or node.kind == "step" or node.kind == "unary" and node.op in ("++", "--"):
							target = unparen(node.kids[0])
						elif node.kind == "unary" and node.op == "&":
							target = unparen(node.kids[0])
							if function.path.name != BRIDGE or not (target.kind == "id" and target.op in bridge):
								self.mark(target, self.escapes)
							continue
						if target is not None:
							self.mark(target, self.stored)
		self.facts = Facts(sorted(numbers))
		if pages:
			# (the C at its end has counters that grow a step a sweep through a field and a parameter: there they
			# are the type's whole range sooner, which takes nothing from the page links)
			self.facts.fast = 25
		for name in self.globals:
			if ("global", name) in self.stored:
				self.facts.values[("global", name)] = (0, 0)
		self.sweeps, self.verbose = 0, True
		self.leaves = {}                       # {name: whether it is followed with each call's arguments}
		self.not_unrolled = set()              # the loops whose test a turn left undecided: iterated and widened
		self.pointer_out = {name: self.out_params(function) for name, function in self.by_name.items()}

	def leaf(self, function):
		"""Whether a function is followed with each call's arguments (Walk.followed): LEAF statements at most, no
		loop, no call but the pure ones and the macros"""
		if function.name not in self.leaves:
			small = len(function.body) <= LEAF and all(statement[0] not in ("while", "for", "do")
			                                           for statement in walk_statements(function.tree))
			for what, item in function.body if small else ():
				for top in tops_of(what, item):
					for node in top.walk():
						if node.kind == "call" and not (node.kids[0].kind == "id" and (
								node.kids[0].op in PURE_CALLS or re.fullmatch(r"[A-Z][A-Z0-9_]*", node.kids[0].op))):
							small = False
			self.leaves[function.name] = small
		return self.leaves[function.name]

	def mark(self, target, into):
		if target.kind == "index":
			target = unparen(target.kids[0])
		if target.kind == "member":
			into.add(("field", target.op))
		elif target.kind == "id":
			into.add(("global", target.op))

	@staticmethod
	def out_params(function):
		"""{index: (name, type)} of the pointers to a number that the function only stores through (*p = x)"""
		found = {}
		for at, (type_, stars, name) in enumerate(function.params):
			kind = kind_of(type_) if stars == "*" else None
			if kind:
				found[at] = (name, kind)
		names = {name for name, _ in found.values()}
		if not names:
			return {}
		for what, item in function.body:
			for top in tops_of(what, item):
				covered = set()
				for node in top.walk():
					if node.kind == "unary" and node.op == "*" and unparen(node.kids[0]).kind == "id":
						covered.add(id(unparen(node.kids[0])))
				for node in top.walk():
					if node.kind == "id" and node.op in names and id(node) not in covered:
						names.discard(node.op)
		return {at: pair for at, pair in found.items() if pair[0] in names}

	def run(self):
		"""Follows the functions until the facts stop changing; the number of sweeps"""
		for sweep in range(SWEEPS):
			self.facts.changed = False
			self.found, self.lost = {}, set()
			before, started = dict(self.facts.values), time.time()
			for function in self.functions:
				for again in range(RERUNS):      # (a counter that its own function counts up grows a step at a time)
					version = self.facts.version
					Walk(self, function).run()
					if self.facts.version == version:
						break
			self.sweeps = sweep + 1
			if self.verbose:
				moved = sum(1 for key, value in self.facts.values.items() if before.get(key) != value)
				print(f"value_ranges: sweep {self.sweeps}: {moved} of {len(self.facts.values)} facts moved, "
				      f"{time.time() - started:.1f} s", flush=True)
			if not self.facts.changed:
				return self
		raise SystemExit("value_ranges: the facts did not settle")

	def range_of(self, node):
		"""(low, high) the node held in the last sweep, None where it was not reached or is no number"""
		if id(node) in self.lost:
			return None
		found = self.found.get(id(node))
		return None if found is None or empty(found) else found


class Walk:
	"""One function followed: its locals through its statements"""

	def __init__(self, program, function):
		self.program, self.function = program, function
		self.facts = program.facts
		self.quiet = 0
		self.breaks, self.continues = [], []
		self.turns, self.unrolling = 0, 0
		self.locals, self.taken = {}, set()
		count = defaultdict(int)
		for type_, stars, name in function.params:
			count[name] += 1
			self.locals[name] = None if stars else kind_of(type_)
		for what, item in function.body:
			if what == "declaration":
				for stars, name, _, text in item[1]:
					count[name] += 1
					self.locals[name] = None if stars or "[" in text else kind_of(item[0])
		for what, item in function.body:       # (an & anywhere but as an argument of a call that stores through it)
			for top in tops_of(what, item):
				given = set()
				for node in top.walk():
					if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in program.pointer_out:
						for at, arg in enumerate(node.kids[1:]):
							if at in program.pointer_out[node.kids[0].op]:
								given.add(id(unparen(arg)))
				for node in top.walk():
					if node.kind == "unary" and node.op == "&" and unparen(node.kids[0]).kind == "id" and \
							id(node) not in given:
						self.taken.add(unparen(node.kids[0]).op)
		for name, seen in count.items():
			if seen > 1:
				self.locals[name] = None
		self.returned = NONE

	# ---- the function

	def run(self):
		function = self.function
		self.facts.current = function.name
		env = {}
		for at, (type_, stars, name) in enumerate(function.params):
			kind = self.locals.get(name)
			if kind and name not in self.taken:
				if function.name in self.program.unknown_callers:
					env[name] = span(kind)
				else:
					fact = self.facts.get(("param", function.name, at))
					if fact is None:
						return              # (nothing calls it yet, as far as is known)
					env[name] = fact
		end = self.block(function.tree, env)
		if end is not None:
			self.publish(end)
		kind = kind_of(function.returns) if "*" not in function.returns else None
		if kind and not empty(self.returned):
			self.facts.add(("return", function.name), self.returned[0], self.returned[1], kind)

	def followed(self, values):
		"""(low, high) the function returns given its parameters' 'values', with no effect on the facts; None where it
		returns nothing"""
		self.quiet += 1
		env = {}
		for (type_, stars, name), value in zip(self.function.params, values):
			kind = self.locals.get(name)
			if kind and name not in self.taken:
				env[name] = span(kind) if value is None or empty(value) else wrap(value[0], value[1], kind)
		self.block(self.function.tree, env)
		return None if empty(self.returned) else self.returned

	def publish(self, env):
		"""What the function leaves in the fields it stored, for the others to read"""
		if self.quiet:
			return
		for key in env.get(DIRTY, ()):
			if key in env:
				self.publish_one(env, key)

	def publish_one(self, env, key):
		if key in env.get(DIRTY, ()) and key in env and not self.quiet:
			name = self.name_of(key)
			self.facts.add(("field", name), env[key][0], env[key][1], self.field_type(name))

	@staticmethod
	def name_of(key):
		return key.rsplit(".", 1)[-1]

	# ---- places (a local, a RAM variable, a field)

	def field_type(self, name):
		kinds = self.program.fields.get(name)
		return next(iter(kinds)) if kinds and len(kinds) == 1 and name not in self.program.bitfields else None

	def place(self, node):
		"""(key, type, kind, name) of what an expression names that holds a number, or None. The key of a field is
		its text, so that the same one is the same place until something stores in it"""
		node = unparen(node)
		if node.kind == "id":
			if node.op in self.locals:
				kind = self.locals[node.op]
				return (node.op, kind, "local", node.op) if kind and node.op not in self.taken else None
			kind = self.program.globals.get(node.op)
			if kind and ("global", node.op) not in self.program.escapes:
				return (node.op, kind, "global", node.op)
			return None
		if node.kind == "member":
			kind = self.field_type(node.op)
			if kind is None or ("field", node.op) in self.program.escapes:
				return None
			text = self.source(node)
			return (("\0f" + text) if text is not None else None, kind, "field", node.op)
		if node.kind == "index" and unparen(node.kids[0]).kind == "member":
			name = unparen(node.kids[0]).op
			kind = self.field_type(name)
			return (None, kind, "field", name) if kind and ("field", name) not in self.program.escapes else None
		return None

	def source(self, node):
		"""A field's access as text, None where it holds a call (the object is not the same each time)"""
		node = unparen(node)
		if node.kind == "id":
			return node.op
		if node.kind == "member":
			inner = self.source(node.kids[0])
			return None if inner is None else f"{inner}.{node.op}"
		if node.kind == "unary" and node.op == "*":
			inner = self.source(node.kids[0])
			return None if inner is None else f"*{inner}"
		return None

	def base(self, place):
		"""What a place holds where this function has narrowed nothing"""
		key, kind, what, name = place
		if what == "local":
			return span(kind)
		fact = self.facts.get(("global" if what == "global" else "field", name))
		if fact is not None:
			return fact
		return NONE if (("global" if what == "global" else "field", name)) in self.program.stored else span(kind)

	def read(self, place, env):
		key = place[0]
		if key is not None and key in env:
			return env[key]
		return self.base(place)

	def store(self, place, value, env):
		"""'value' (low, high, type) stored in a place"""
		key, kind, what, name = place
		low, high = span(kind) if value is None else wrap(value[0], value[1], kind)
		if what == "local":
			env[key] = (low, high)
			self.forget_text(env, name)
			return
		self.kill_field(env, name, key)
		if what == "global":
			if not self.quiet:
				self.facts.add(("global", name), low, high, kind)
			if key is not None:
				env[key] = (low, high)
			return
		if key is None:
			if not self.quiet:
				self.facts.add(("field", name), low, high, kind)
			return
		env[key] = (low, high)
		env[DIRTY] = env.get(DIRTY, frozenset()) | {key}

	def kill_field(self, env, name, keep=None):
		"""A store to a field: every text that can be the same place somewhere else is not known any more"""
		for key in [key for key in env if isinstance(key, str) and key.startswith("\0f") and key != keep
		            and self.name_of(key) == name]:
			self.publish_one(env, key)
			del env[key]

	def forget_text(self, env, name):
		"""A variable is assigned: the fields read through it are other places now"""
		for key in [key for key in env if isinstance(key, str) and key.startswith("\0f") and
		            re.search(rf"\b{name}\b", key)]:
			self.publish_one(env, key)
			del env[key]

	def after_call(self, env):
		"""A call can read and store any field and RAM variable: what this function stored is out, nothing is known"""
		self.publish(env)
		for key in [key for key in env if isinstance(key, str) and (key.startswith("\0f") or key in self.program.globals)]:
			del env[key]
		env[DIRTY] = frozenset()

	# ---- the environment's joins

	def join(self, first, second):
		if first is None:
			return second
		if second is None:
			return first
		found = {}
		for key in first.keys() & second.keys():
			if key != DIRTY:
				found[key] = hull(first[key], second[key])
		for key in first.keys() ^ second.keys():
			if key != DIRTY:
				self.publish_one(first if key in first else second, key)
		found[DIRTY] = first.get(DIRTY, frozenset()) | second.get(DIRTY, frozenset())
		return found

	def widen(self, old, new, severe):
		"""'new' (a loop's state again) over 'old': what grew goes to the numbers the program writes, or the type's"""
		found = {}
		for key, value in new.items():
			if key == DIRTY or key not in old:
				found[key] = value
				continue
			was = old[key]
			if not empty(was) and (value[0] < was[0] or value[1] > was[1]):
				kind = self.key_type(key)
				first, last = span(kind) if kind else (-(1 << 32), (1 << 32) - 1)
				low, high = value
				if value[0] < was[0]:
					low = first if severe else max(next((n for n in reversed(self.facts.thresholds) if n <= value[0]), first), first)
				if value[1] > was[1]:
					high = last if severe else min(next((n for n in self.facts.thresholds if n >= value[1]), last), last)
				value = (low, high)
			found[key] = value
		return found

	def key_type(self, key):
		if key in self.locals:
			return self.locals[key]
		if key in self.program.globals:
			return self.program.globals[key]
		return self.field_type(self.name_of(key)) if isinstance(key, str) and key.startswith("\0f") else None

	# ---- statements

	def block(self, tree, env):
		for statement in tree:
			if env is None and statement[0] not in ("case", "default"):
				continue
			env = self.statement(statement, env)
		return env

	def statement(self, statement, env):
		what = statement[0]
		if what == "block":
			return self.block(statement[1], env)
		if what == "expression":
			self.value(statement[1], env)
			return env
		if what == "declaration":
			for stars, name, init, text in statement[1][1]:
				if init is not None:
					value = self.value(init, env)
					place = self.place(_Name(name))
					if place and not stars:
						self.store(place, value, env)
				elif name in self.locals and self.locals[name] and name not in self.taken:
					env.pop(name, None)
			return env
		if what == "return":
			if statement[1] is not None:
				value = self.value(statement[1], env)
				kind = kind_of(self.function.returns) if "*" not in self.function.returns else None
				if kind:
					value = span(kind) if value is None else wrap(value[0], value[1], kind)
					self.returned = hull(self.returned, value)
			self.publish(env)
			return None
		if what == "break":
			self.breaks[-1].append(env)
			return None
		if what == "continue":
			self.continues[-1].append(env)
			return None
		if what == "if":
			self.value(statement[1], env)
			yes = self.refine(statement[1], True, dict(env))
			no = self.refine(statement[1], False, dict(env))
			return self.join(self.block([statement[2]], yes) if yes is not None else None,
			                 self.block([statement[3]], no) if no is not None else None)
		if what in ("while", "for", "do"):
			return self.loop(statement, env)
		if what == "switch":
			return self.switch(statement, env)
		return env

	def loop(self, statement, env):
		what = statement[0]
		step = None
		if what == "for":
			_, first, test, step, body = statement
			if first is not None:
				self.value(first, env)
		elif what == "while":
			_, test, body = statement
		else:
			_, body, test = statement
		if test is not None and id(statement) not in self.program.not_unrolled:
			if not self.unrolling:
				self.turns = 0                # (each outermost loop has UNROLL turns, its inner ones included)
			self.unrolling += 1
			try:
				found = self.unrolled(what, test, step, body, env)
			finally:
				self.unrolling -= 1
			if found is not False and found != "budget":
				return found
			if found is False or not self.unrolling:
				# (a test a turn left undecided; or past the turns, the outermost loop alone: an inner one is
				# followed a turn at a time where it is reached from elsewhere)
				self.program.not_unrolled.add(id(statement))
		entry = env
		for round in range(12):
			top = dict(entry)
			if what != "do" and test is not None:
				self.value(test, top)
			if what == "do" or test is None:
				stay, leave = top, None
			else:
				stay = self.refine(test, True, dict(top))
				leave = self.refine(test, False, dict(top))
			self.breaks.append([])
			self.continues.append([])
			end = self.block([body], dict(stay)) if stay is not None else None
			for other in self.continues.pop():
				end = self.join(end, other)
			broke = self.breaks.pop()
			if end is not None:
				if step is not None:
					self.value(step, end)
				if what == "do":
					self.value(test, end)
					leave = self.refine(test, False, dict(end))
					end = self.refine(test, True, dict(end))
			again = self.join(entry, end) if end is not None else entry
			if again is not entry and round >= 1:
				again = self.widen(entry, again, round >= 3)
			if again == entry:
				result = leave
				for other in broke:
					result = self.join(result, other)
				return result
			entry = again
		raise SystemExit(f"value_ranges: a loop in {self.function.name} does not settle")

	def decided(self, test, env):
		"""True or False where the loop's test comes out so for every value 'env' holds, else None"""
		found = self.peek(test, env)
		if found is None or empty(found):
			return None
		if found[0] == found[1] == 0:
			return False
		return True if found[0] > 0 or found[1] < 0 else None

	def unrolled(self, what, test, step, body, env):
		"""The loop followed a turn at a time, each turn from the state the one before left, where its test is decided
		at every turn (a counter that starts at a number and counts to its end): the state after it, which ties a
		pointer that each turn moves on to the turns the counter gives (base + N * K, not the type's whole range).
		False where a test is not decided, "budget" past UNROLL turns of the outermost loop's (inner ones included):
		the loop is then iterated and widened. A turn's state is what that turn can hold, so what it records and
		publishes is so too."""
		result, state = None, env
		while True:
			self.turns += 1
			if self.turns > UNROLL:
				return "budget"
			top = dict(state)
			if what != "do":
				truth = self.decided(test, top)
				if truth is None:
					return False
				self.value(test, top)
				if not truth:
					result = self.join(result, self.refine(test, False, top))
					return result
				top = self.refine(test, True, top)
				if top is None:
					return result
			self.breaks.append([])
			self.continues.append([])
			end = self.block([body], top)
			for other in self.continues.pop():
				end = self.join(end, other)
			for other in self.breaks.pop():
				result = self.join(result, other)
			if end is None:
				return result
			if step is not None:
				self.value(step, end)
			if what == "do":
				truth = self.decided(test, end)
				if truth is None:
					return False
				self.value(test, end)
				if not truth:
					return self.join(result, self.refine(test, False, end))
				end = self.refine(test, True, end)
				if end is None:
					return result
			state = end

	def switch(self, statement, env):
		_, value, body = statement
		self.value(value, env)
		self.breaks.append([])
		current, default = None, False
		for inner in body[1] if body[0] == "block" else [body]:
			if inner[0] in ("case", "default"):
				default = default or inner[0] == "default"
				entry = dict(env)
				if inner[0] == "case" and unparen(inner[1]).kind == "num" and number_of(unparen(inner[1])) is not None:
					number = number_of(unparen(inner[1]))
					entry = self.narrow(value, "==", (number, number), entry)
				current = self.join(current, entry)
			elif current is not None:
				current = self.statement(inner, current)
		result = self.join(current, None if default else env)
		for other in self.breaks.pop():
			result = self.join(result, other)
		return result

	# ---- guards

	def refine(self, test, truth, env):
		"""'env' as it is where 'test' came out as 'truth', None where that cannot be"""
		if env is None:
			return None
		test = unparen(test)
		if test.kind == "unary" and test.op == "!":
			return self.refine(test.kids[0], not truth, env)
		if test.kind == "binary" and test.op in ("&&", "||"):
			if (test.op == "&&") == truth:        # both hold (&& true) or neither does (|| false)
				env = self.refine(test.kids[0], truth, env)
				return self.refine(test.kids[1], truth, env) if env is not None else None
			left = self.refine(test.kids[0], truth, dict(env))
			rest = self.refine(test.kids[0], not truth, dict(env))
			right = self.refine(test.kids[1], truth, rest) if rest is not None else None
			return self.join(left, right)
		if test.kind == "binary" and test.op in COMPARE:
			op = test.op if truth else FLIP[test.op]
			first, second = test.kids
			one, two = self.peek(first, env), self.peek(second, env)
			if one is None or two is None or empty(one) or empty(two):
				return env
			if common(one[2], two[2]) == "uint32_t" and (one[0] < 0 or two[0] < 0):
				return env
			env = self.narrow(first, op, (two[0], two[1]), env)
			return self.narrow(second, SWAP[op], (one[0], one[1]), env) if env is not None else None
		return self.narrow(test, "!=" if truth else "==", (0, 0), env)    # an expression alone: not zero

	def narrow(self, node, op, other, env):
		"""'env' where the number 'node' names (through casts) is 'op' something in 'other'"""
		if env is None:
			return None
		casts = []
		node = unparen(node)
		while node.kind in ("cast", "paren"):
			if node.kind == "cast":
				if kind_of(node.op) is None:
					return env
				casts.append(kind_of(node.op))
			node = node.kids[0]
		place = self.place(node)
		if place is None or place[0] is None:
			return env
		now = self.read(place, env)
		if empty(now):
			return env
		if op == "!=":
			if casts or other[0] != other[1]:
				return env
			if now[0] == other[0] == now[1]:
				return None
			if now[0] == other[0]:
				env[place[0]] = (now[0] + 1, now[1])
			elif now[1] == other[0]:
				env[place[0]] = (now[0], now[1] - 1)
			return env
		wanted = {"<": (-INFINITE, other[1] - 1), "<=": (-INFINITE, other[1]), ">": (other[0] + 1, INFINITE),
		          ">=": (other[0], INFINITE), "==": other}[op]
		ranges = [now]                      # the place's value through the casts, the innermost first
		for kind in reversed(casts):
			ranges.append(wrap(ranges[-1][0], ranges[-1][1], kind))
		for at, kind in enumerate(casts):  # (the outermost cast first: back from the comparison to the place)
			wanted = preimage(kind, ranges[len(casts) - 1 - at], wanted)
			if wanted is None:
				return None
		new = meet(now, wanted)
		if new is None:
			return None
		env[place[0]] = new
		return env

	# ---- expressions

	def peek(self, node, env):
		"""The value of an expression, with no effect on 'env' or the facts"""
		self.quiet += 1
		try:
			return self.value(node, dict(env))
		finally:
			self.quiet -= 1

	def keep(self, node, value):
		if self.quiet or id(node) not in self.program.wanted:
			return
		program = self.program
		if value is None:
			program.lost.add(id(node))
		else:
			program.found[id(node)] = hull(program.found.get(id(node), NONE), (value[0], value[1]))

	def value(self, node, env):
		"""(low, high, type) of an expression, or None where it is no number; 'env' is what its effects leave"""
		result = self.evaluate(node, env)
		self.keep(node, result)
		return result

	def evaluate(self, node, env):
		kind = node.kind
		if kind == "num":
			if node.op == "sizeof" or not node.op[0].isdigit():
				return None
			number = number_of(node)
			ty = "uint32_t" if "u" in node.op.lower() or number >= 1 << 31 else "int32_t"
			return (number, number, ty) if number < 1 << 32 else None
		if kind == "paren":
			return self.value(node.kids[0], env)
		if kind == "id":
			place = self.place(node)
			if place is None:
				return None
			low, high = self.read(place, env)
			return low, high, place[1]
		if kind in ("member", "index"):
			place = self.place(node)
			for kid in node.kids:
				self.value(kid, env)
			if place is None:
				return None
			low, high = self.read(place, env)
			return low, high, place[1]
		if kind == "cast":
			inner = self.value(node.kids[0], env)
			ty = kind_of(node.op)
			if ty is None:
				return None
			if inner is None:
				return span(ty) + (ty,)
			return wrap(inner[0], inner[1], ty) + (ty,)
		if kind == "unary":
			return self.unary(node, env)
		if kind == "step":
			return self.advance(node.kids[0], node.op, env, True)
		if kind == "assign":
			return self.assign(node, env)
		if kind == "binary":
			return self.binary(node, env)
		if kind == "choose":
			self.value(node.kids[0], env)
			yes = self.refine(node.kids[0], True, dict(env))
			no = self.refine(node.kids[0], False, dict(env))
			first = self.value(node.kids[1], yes) if yes is not None else NONE + ("int32_t",)
			second = self.value(node.kids[2], no) if no is not None else NONE + ("int32_t",)
			joined = self.join(yes, no)
			env.clear()
			env.update(joined if joined is not None else {})
			if first is None or second is None:
				return None
			ty = common(first[2], second[2])
			return hull(wrap(first[0], first[1], ty), wrap(second[0], second[1], ty)) + (ty,)
		if kind == "call":
			return self.call(node, env)
		for kid in node.kids:
			self.value(kid, env)
		return None

	def unary(self, node, env):
		if node.op in ("++", "--"):
			return self.advance(node.kids[0], node.op, env, False)
		if node.op == "&":
			return None
		inner = self.value(node.kids[0], env)
		if node.op == "*":
			return None
		if node.op == "!":
			if inner is not None and inner[0] == inner[1]:
				return (int(inner[0] == 0),) * 2 + ("int32_t",)
			return 0, 1, "int32_t"
		if inner is None:
			return None
		ty = promoted(inner[2])
		low, high = wrap(inner[0], inner[1], ty)
		if empty((low, high)):
			return NONE + (ty,)
		if node.op == "-":
			return wrap(-high, -low, ty) + (ty,)
		if node.op == "+":
			return low, high, ty
		if node.op == "~":
			return (wrap(-high - 1, -low - 1, ty) if TY[ty][1] else (span(ty)[1] - high, span(ty)[1] - low)) + (ty,)
		return None

	def advance(self, target, op, env, after):
		"""x++, ++x, x--, --x: the value of the expression ('after': the old one), and what the place becomes"""
		target = unparen(target)
		place = self.place(target)
		old = self.value(target, env)
		if place is None:
			self.lose(target, env)
			return None
		if empty(old):
			return old
		new = (old[0] + (1 if op == "++" else -1), old[1] + (1 if op == "++" else -1))
		self.store(place, new + (place[1],), env)
		if after:
			return old
		return wrap(new[0], new[1], place[1]) + (place[1],)

	def lose(self, target, env):
		"""A store to something that is no place of ours: what it can be read through is not known any more"""
		target = unparen(target)
		if target.kind == "id":
			self.forget_text(env, target.op)
		elif target.kind == "member":
			self.kill_field(env, target.op)
		elif target.kind == "index":
			inner = unparen(target.kids[0])
			if inner.kind == "member":
				self.kill_field(env, inner.op)
		elif target.kind == "unary" and target.op == "*":
			self.out_store(target, None, env)

	def assign(self, node, env):
		target, right = node.kids
		place = self.place(target)
		value = self.value(right, env)
		inner = unparen(target)
		if place is None:
			for kid in inner.kids:
				self.value(kid, env) if inner.kind != "unary" else None
			if inner.kind == "unary" and inner.op == "*":
				self.out_store(inner, value if node.op == "=" else None, env)
			else:
				self.lose(inner, env)
			return None if node.op != "=" else value
		if node.op != "=":
			now = self.read(place, env)
			value = None if empty(now) else self.operate(node.op[:-1], now + (place[1],), value)
		self.store(place, value, env)
		low, high = self.read(place, env) if place[0] is not None and place[0] in env else self.base(place)
		return low, high, place[1]

	def out_store(self, node, value, env):
		"""*p = x in a function that has p as a pointer to a number: what its callers get back"""
		pointer = unparen(node.kids[0])
		if pointer.kind != "id" or self.quiet:
			return
		for at, (name, kind) in self.program.pointer_out.get(self.function.name, {}).items():
			if name == pointer.op:
				low, high = span(kind) if value is None else wrap(value[0], value[1], kind)
				self.facts.add(("out", self.function.name, at), low, high, kind)

	def binary(self, node, env):
		left, right = node.kids
		if node.op in ("&&", "||"):
			self.value(left, env)
			holds = self.refine(left, node.op == "&&", dict(env))
			skipped = self.refine(left, node.op != "&&", dict(env))
			if holds is not None:
				self.value(right, holds)
			joined = self.join(holds, skipped)
			env.clear()
			env.update(joined if joined is not None else {})
			return 0, 1, "int32_t"
		one = self.value(left, env)
		two = self.value(right, env)
		return self.operate(node.op, one, two)

	def operate(self, op, one, two):
		if one is not None and two is not None and (empty(one) or empty(two)):
			return NONE + ("int32_t",)
		if op in COMPARE:
			if one is None or two is None or common(one[2], two[2]) == "uint32_t" and (one[0] < 0 or two[0] < 0):
				return 0, 1, "int32_t"
			sure = {"<": (one[1] < two[0], one[0] >= two[1]), ">": (one[0] > two[1], one[1] <= two[0]),
			        "<=": (one[1] <= two[0], one[0] > two[1]), ">=": (one[0] >= two[1], one[1] < two[0]),
			        "==": (one[0] == one[1] == two[0] == two[1], one[1] < two[0] or two[1] < one[0]),
			        "!=": (one[1] < two[0] or two[1] < one[0], one[0] == one[1] == two[0] == two[1])}[op]
			return (1, 1, "int32_t") if sure[0] else (0, 0, "int32_t") if sure[1] else (0, 1, "int32_t")
		if one is None or two is None:
			if op == "&":
				known = one or two
				if known is not None and known[0] >= 0:
					return 0, known[1], promoted(known[2])
			return None
		if op in ("<<", ">>"):
			ty = promoted(one[2])
			low, high = wrap(one[0], one[1], ty)
			if two[0] != two[1] or not 0 <= two[0] < 32:
				if op == ">>" and low >= 0 and two[0] >= 0:
					return low >> min(two[1], 63), high >> two[0], ty
				return span(ty) + (ty,)
			if op == "<<":
				return wrap(low << two[0], high << two[0], ty) + (ty,)
			return low >> two[0], high >> two[0], ty
		ty = common(one[2], two[2])
		alow, ahigh = wrap(one[0], one[1], ty)
		blow, bhigh = wrap(two[0], two[1], ty)
		if op == "+":
			return wrap(alow + blow, ahigh + bhigh, ty) + (ty,)
		if op == "-":
			return wrap(alow - bhigh, ahigh - blow, ty) + (ty,)
		if op == "*":
			corners = [alow * blow, alow * bhigh, ahigh * blow, ahigh * bhigh]
			return wrap(min(corners), max(corners), ty) + (ty,)
		if op == "/":
			if blow <= 0:
				return span(ty) + (ty,)
			corners = [int(a / b) for a in (alow, ahigh) for b in (blow, bhigh)]
			return wrap(min(corners), max(corners), ty) + (ty,)
		if op == "%":
			if blow <= 0:
				return span(ty) + (ty,)
			return (0 if alow >= 0 else -(bhigh - 1)), (min(ahigh, bhigh - 1) if ahigh >= 0 else 0), ty
		if op in ("&", "|", "^") and alow == ahigh and blow == bhigh:
			number = {"&": alow & blow, "|": alow | blow, "^": alow ^ blow}[op]
			return wrap(number, number, ty) + (ty,)
		if op == "&":
			masks = [high for low, high in ((alow, ahigh), (blow, bhigh)) if low >= 0]
			if not masks:
				return span(ty) + (ty,)
			# (only the bits both sides can have: none, where a number has none of the bits the other can hold)
			bits = power_above(masks[0]) & power_above(masks[-1]) if len(masks) == 2 else power_above(masks[0])
			for low, high in ((alow, ahigh), (blow, bhigh)):
				if low == high and low >= 0:
					bits &= low
			return (0, min(min(masks), bits), ty)
		if op in ("|", "^"):
			if (alow, ahigh) == (0, 0) or (blow, bhigh) == (0, 0):
				return (blow, bhigh, ty) if (alow, ahigh) == (0, 0) else (alow, ahigh, ty)
			if alow >= 0 and blow >= 0:
				return (max(alow, blow) if op == "|" else 0), power_above(max(ahigh, bhigh)), ty
			return span(ty) + (ty,)
		return None

	def call(self, node, env):
		callee = unparen(node.kids[0])
		name = callee.op if callee.kind == "id" else None
		values = []
		for arg in node.kids[1:]:
			values.append(self.value(arg, env))
		if name is None:
			self.after_call(env)
			return None
		function = self.program.by_name.get(name)
		if function is None:
			if name in ("TABLE8", "TABLE16", "TABLE32"):
				return self.table(node, values)
			if name in ("ref_read8", "DATA8"):
				return 0, 255, "uint8_t"
			if name in ("ref_read16", "DATA16"):
				return 0, 0xFFFF, "uint16_t"
			if name in ("ref_read32", "DATA32"):
				return 0, 0xFFFFFFFF, "uint32_t"
			if name in ("tl_lifted_div8", "tl_lifted_div16") and len(values) == 2 and values[0] and values[1] and \
					not empty(values[0]) and not empty(values[1]) and values[1][0] > 0 and values[0][0] >= 0:
				return values[0][0] // values[1][1], values[0][1] // values[1][0], "uint32_t"
			if self.program.pages:
				found = self.paged(name, values)
				if found is not None:
					return found
			if name in PURE_CALLS or re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
				return None
			self.after_call(env)
			return None
		if not self.quiet and name not in self.program.unknown_callers:
			for at, ((type_, stars, _), value) in enumerate(zip(function.params, values)):
				kind = None if stars else kind_of(type_)
				if kind:
					low, high = span(kind) if value is None else wrap(value[0], value[1], kind)
					self.facts.add(("param", name, at), low, high, kind)
		self.after_call(env)
		for at, arg in enumerate(node.kids[1:]):    # (what the callee stores through a pointer to a local)
			arg = unparen(arg)
			if arg.kind == "unary" and arg.op == "&" and unparen(arg.kids[0]).kind == "id":
				place = self.place(unparen(arg.kids[0]))
				if place is not None:
					stored = self.facts.get(("out", name, at)) if at in self.program.pointer_out.get(name, {}) else None
					now = self.read(place, env)
					if stored is not None:
						env[place[0]] = hull(now, stored)
					elif at not in self.program.pointer_out.get(name, {}):
						env[place[0]] = span(place[1])
		returned = self.facts.get(("return", name))
		kind = kind_of(function.returns) if "*" not in function.returns else None
		if kind is None:
			return None
		if name not in self.program.unknown_callers and self.program.leaf(function):
			# (a function of a few statements that calls nothing and has no loop: what it returns for this call's
			# own arguments, followed as if its statements were here; the facts it stores, the walk of it with
			# every caller's arguments publishes)
			found = Walk(self.program, function).followed(values)
			if found is not None:
				return found + (kind,)
		if name in self.program.unknown_callers or returned is None:
			return (span(kind) if name in self.program.unknown_callers else NONE) + (kind,)
		return returned[0], returned[1], kind

	@staticmethod
	def paged(name, values):
		"""(tools/page_links.py's rules) the value of a call that gives an address of the work RAM, the same in every
		port (PAGE_CALLS), and of a move within a 64 KB page whose page is one number (LINKED, PAGE_ADD); None for
		any other"""
		if name in PAGE_CALLS:
			return PAGE_CALLS[name]
		if name not in ("LINKED", "PAGE_ADD") or len(values) != 2 or None in values or any(map(empty, values)):
			return None
		(low, high, _), (first, last, kind) = values
		if low >> 16 != high >> 16:
			return None
		page = low & 0xFFFF0000
		if name == "PAGE_ADD":
			first, last, _ = Walk.operate(None, "+", values[0], values[1])
			kind = "uint32_t"
		first, last = wrap(first, last, "uint16_t")
		return page + first, page + last, "uint32_t"

	def table(self, node, values):
		"""A byte, word or long of a table the cartridge holds: what its entries are, where the index is in it"""
		width = {"TABLE8": 1, "TABLE16": 2, "TABLE32": 4}[node.kids[0].op]
		ty = {1: "uint8_t", 2: "uint16_t", 4: "uint32_t"}[width]
		name = unparen(node.kids[1])
		if name.kind != "id" or len(values) < 2 or values[1] is None:
			return span(ty) + (ty,)
		if empty(values[1]):
			return NONE + (ty,)
		low, high = values[1][0], values[1][1]
		if low < 0 or high - low > 1 << 16:
			return span(ty) + (ty,)
		found = self.program.table_values(name.op, width, low, high)
		return (found[0], found[1], ty) if found else span(ty) + (ty,)


class _Name:
	"""A name as the node of an identifier (to ask for the place of a declared variable)"""
	kind = "id"
	kids = ()

	def __init__(self, name):
		self.op = name


def analyse(functions, header, routines, table_values, wanted, pages=False):
	return Program(functions, header, routines, table_values, wanted, pages).run()
