"""
Name:        ram_addresses.py
Description: the work RAM's addresses out of the game's C as numbers (the rest of batch 10 of the typed C,
             docs/notes-typed-c.md): what a RAM name's X_ADDRESS stands for, written as what it is
Version:     0.1.0
Created:     15-12-2026
Modified:    15-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) over the C that the passes up to rom_arrays have written, and leftovers(OUT)
once tools/ram_records.py has typed what it can as record pointers. The game's files only: bios*.c, pocket_*.c and
table.c are the Pocket's side (the hardware's and the BIOS's), which reach the RAM by address as the Pocket does.

apply
1. A store of a RAM address that nothing reads (the original's register left holding it: counter_address =
   LvlCycle1_ADDRESS) is out, and the local that held only it.
2. The objects the RAM keeps by name are pointers: OBJECT(PlayerObject_ADDRESS) is PLAYER_OBJECT (a macro of program.h
   over the name), and the number of one is obj_addr(PLAYER_OBJECT).
3. What the game reads or writes of the work RAM through the bus (ngp_read8(address), ngp_write8(address, value)) goes
   by the RAM's accessors (spa_read8, spa_write8, and their 16 and 32 bits): each byte, one at a time, is the C's
   storage where the address is of a variable that is the C's (spa_rec), the RAM's byte where it is not, and the bus's
   where it is not the RAM (the cartridge: the demo's record writes there, and nothing happens), so a variable that
   nothing but the game reached can be the C's, and a walk over several variables, a fill of words, or an access
   that crosses two of them cannot go wrong. The two fills of the RAM (the loops tools/ram_variables.py turns into
   clears) are left as they are.
4. The program's stack (memory_sp) as push and pop (stack_push32, stack_pop32): the values the code keeps there for
   itself, which nothing but it reaches.

leftovers
5. A RAM name's address that is still a number (a stored link, a value handed to a callee that takes a number, a value
   left in a register for the caller) is the number of the name's storage: rec_addr(&NAME), as a pointer a record
   keeps is. rec_addr finds the Pocket's address of a variable wherever it is, so what holds the number and what reads
   it by spa_read8(number) agree.

Usage: py -B tools/ram_addresses.py C_DIR [--leftovers]
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import object_pointers as op  # noqa: E402
import ram_records as rr  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OWN_FILES = ("ram.c", "ram_image.c")
POCKET_SIDE = ("pocket_", "bios", "table")
RAM_FIRST, RAM_END = 0x4000, 0x7000
# the objects the RAM keeps by name, and the macro that is the pointer to each
OBJECT_MACROS = {"RootObject": "ROOT_OBJECT", "NoObject": "NO_OBJECT", "GlobalObject": "GLOBAL_OBJECT",
                 "PlayerObject": "PLAYER_OBJECT", "PowerUpObject": "POWERUP_OBJECT"}
STACK_HELPERS = """/* The program's stack, for the values the code keeps there for itself (memory_sp is its pointer): the 32-bit value
   a push puts and a pop takes back, in the RAM the Pocket keeps its stack in */
void stack_push32(uint32_t value);
uint32_t stack_pop32(void);
"""


def is_game(path):
	return not path.name.startswith(POCKET_SIDE) and path.name not in OWN_FILES


def line_bounds(text, node):
	"""(first, past) of the whole line a statement is the only thing on, or None"""
	first = text.rfind("\n", 0, node.start) + 1
	if text[first:node.start].strip("\t") or text[node.end:node.end + 2] != ";\n":
		return None
	return first, node.end + 2


def braced(text, first):
	"""Whether the line before the one at 'first' ends a statement or opens a block (so that the line is a statement of its own)"""
	before = text[:first].rstrip("\n").rsplit("\n", 1)[-1].strip()
	return before == "" or before[-1] in "{};:" or before.startswith("/*") or before.endswith("*/")


def function_end(text, function):
	"""The character past the function's closing brace"""
	depth, at = 1, function.body_start
	for token in op.tokens_of(text[at:]):
		depth += {"{": 1, "}": -1}.get(token.text, 0)
		if depth == 0:
			return at + token.end
	raise SystemExit(f"ram_addresses: {function.name} has no end")


class Program(rr.Program):
	"""ram_records' program (the variables' lifetimes and what a function takes), for the questions here"""


class Pass:
	def __init__(self, out):
		self.out = Path(out)
		self.header = (self.out / "program.h").read_text(encoding="ascii")
		self.kinds = rr.kinds_of(self.header)
		self.addresses = {name: int(value, 16) for name, value in rr.ADDRESS_RE.findall(self.header)}
		self.ram_names = {name for name, address in self.addresses.items() if RAM_FIRST <= address < RAM_END}
		self.paths = [path for path in sorted(self.out.glob("*.c")) if path.name not in OWN_FILES]
		self.texts, self.functions = {}, []
		for path in self.paths:
			self.texts[path], found = op.parse_file(path)
			self.functions += found
		self.prototypes = {function.name: function for function in self.functions}
		self.program = Program(self.functions, self.prototypes, self.kinds, self.addresses)
		self.counts = Counter()

	# ---- the pieces of text ----

	def text_of(self, function, node):
		return self.texts[function.path][node.start:node.end]

	def render(self, function, node, convert):
		"""The node's text with what 'convert' changes in it (convert(node, render of its kids) -> text or None)"""
		text = self.texts[function.path]
		parts = [(kid, self.render(function, kid, convert)) for kid in node.kids]
		out, at = [], node.start
		for kid, new in parts:
			out.append(text[at:kid.start])
			out.append(new)
			at = kid.end
		out.append(text[at:node.end])
		inner = "".join(out)
		made = convert(node, [new for _, new in parts])
		return inner if made is None else made

	# ---- 1: the stores nobody reads ----

	def dead_stores(self, function, edits, declared):
		names = self.program.scope(function)
		webs = op.Webs(function, names, self.program)
		webs.keys()
		removed = []
		text = self.texts[function.path]
		for what, item in function.body:
			if what != "expression" or item.kind != "assign" or item.op != "=" or item.kids[0].kind != "id":
				continue
			name = item.kids[0].op
			if name not in webs.names:
				continue
			number = self.program.constant(item.kids[1])
			if number is None or not RAM_FIRST <= number < RAM_END:
				continue
			if ("at", name, item.kids[0].start) in webs.used:
				continue
			bounds = line_bounds(text, item)
			if bounds is None or not braced(text, bounds[0]):
				continue
			edits.append((*bounds, ""))
			removed.append((name, item.kids[0].start))
			self.counts["stores nobody reads"] += 1
		if removed:
			self.drop_locals(function, {name for name, _ in removed}, edits, [at for _, at in removed], declared)

	def drop_locals(self, function, names, edits, stores, declared):
		"""The locals of 'names' that the function says no more than its declaration and the stores that went"""
		text = self.texts[function.path]
		end = function_end(text, function)
		body = text[function.body_start:end]
		for what, item in function.body:
			if what != "declaration":
				continue
			kind, declarators, first, past = item
			keep = []
			for stars, name, init, source in declarators:
				uses = len(re.findall(rf"\b{name}\b", body))
				gone = len([at for at in stores if text[at:at + len(name)] == name and not text[at + len(name)].isalnum()])
				if name in names and uses - 1 - gone <= 0 and not stars:
					self.counts["locals that held only them"] += 1
					continue
				keep.append(source)
			if len(keep) == len(declarators):
				continue
			line = line_bounds_decl(text, first, past)
			if line is None:
				continue
			edits.append((*line, f"\t{kind} {', '.join(keep)};\n" if keep else ""))

	# ---- 2, 3 and 4: the objects, the bus and the stack ----

	def converter(self, function, objects, statement_ok):
		"""convert(node, kids' text) for render: what the pass writes in place of a node, or None"""
		def convert(node, kids):
			if node.kind == "call" and node.kids[0].kind == "id":
				name = node.kids[0].op
				if name == "OBJECT" and len(node.kids) == 2:
					inner = op.unwrap(node.kids[1])
					if inner.kind == "id" and inner.op.endswith("_ADDRESS") and inner.op[:-8] in OBJECT_MACROS:
						self.counts["objects by name"] += 1
						return OBJECT_MACROS[inner.op[:-8]]
				match = re.fullmatch(r"ngp_read(8|16|32)", name)
				if match and len(node.kids) == 2 and statement_ok(node):
					self.counts["reads of the RAM"] += 1
					return f"spa_read{match[1]}({kids[1]})"
			if node.kind == "id" and node.op.endswith("_ADDRESS") and node.op[:-8] in OBJECT_MACROS:
				self.counts["objects by name"] += 1
				return f"obj_addr({OBJECT_MACROS[node.op[:-8]]})"
			return None
		return convert

	def bus_and_objects(self, function, edits):
		text = self.texts[function.path]
		fills = {loop for loop in self.fill_loops.get(function.path, ())}
		skip = [(a, b) for a, b in fills if function.body_start <= a < b]
		statements = []
		for what, item in function.body:
			if what == "declaration":
				for stars, name, init, source in item[1]:
					if init is not None:
						statements.append(init)
			elif item is not None:
				statements.append(item)

		def inside_skip(node):
			return any(a <= node.start < b for a, b in skip)

		convert = self.converter(function, None, lambda node: not inside_skip(node))
		for node in statements:
			if (node.kind == "call" and node.kids[0].kind == "id" and re.fullmatch(r"ngp_write(8|16|32)", node.kids[0].op)
					and len(node.kids) == 3 and not inside_skip(node)):
				width = node.kids[0].op[9:]
				address = self.render(function, node.kids[1], convert)
				value = self.render(function, node.kids[2], convert)
				new = f"spa_write{width}({address}, {value})"
				self.counts["writes of the RAM"] += 1
			else:
				new = self.render(function, node, convert)
			if new != text[node.start:node.end]:
				edits.append((node.start, node.end, new))

	def stack(self, function, edits):
		"""memory_sp = memory_sp - 4u; ngp_write32(memory_sp, X);  and  ... ngp_read32(memory_sp) ...; memory_sp = memory_sp + 4u;"""
		text = self.texts[function.path]
		items = [(what, item) for what, item in function.body if what in ("expression", "declaration")]
		taken = set()
		for at, (what, item) in enumerate(items):
			if what != "expression" or at + 1 >= len(items) or item.start in taken:
				continue
			after = items[at + 1]
			if self.text_of(function, item) == "memory_sp = memory_sp - 4u" and after[0] == "expression" \
					and after[1].kind == "call" and after[1].kids[0].op == "ngp_write32" \
					and self.text_of(function, after[1].kids[1]) == "memory_sp" and "\n" not in text[item.end:after[1].start].strip("\t;\n"):
				first = line_bounds(text, item)
				second = line_bounds(text, after[1])
				if first is None or second is None or first[1] != second[0]:
					continue
				value = self.text_of(function, after[1].kids[2])
				edits.append((first[0], second[1], f"{text[first[0]:item.start]}stack_push32({value});\n"))
				taken.update((item.start, after[1].start))
				self.counts["pushes"] += 1
		for at, (what, item) in enumerate(items):
			if at + 1 >= len(items):
				continue
			after = items[at + 1]
			if after[0] != "expression" or self.text_of(function, after[1]) != "memory_sp = memory_sp + 4u":
				continue
			if item.start in taken or after[1].start in taken:
				continue
			reads = [node for node in item.walk() if node.kind == "call" and node.kids[0].op == "ngp_read32"
			         and self.text_of(function, node.kids[1]) == "memory_sp"]
			if len(reads) != 1 or what != "expression":
				continue
			node, line = reads[0], line_bounds(text, after[1])
			if line is None or text[item.end:line[0]] != ";\n":
				continue
			first = text.rfind("\n", 0, item.start) + 1
			new = text[first:node.start] + "stack_pop32()" + text[node.end:item.end] + ";\n"
			edits.append((first, line[1], new))
			taken.update((item.start, after[1].start))
			self.counts["pops"] += 1

	# ---- the run ----

	def find_fills(self):
		"""{path: [(first, past)]} the loops of a RAM's fill (tools/ram_variables.py turns them into a clear)"""
		import ram_variables as rv
		self.fill_loops = {}
		for path in self.paths:
			for copy in rv.copies(path, self.texts[path], self.addresses):
				if copy.fill:
					self.fill_loops.setdefault(path, []).append((copy.loop.start(), copy.loop.end()))

	def run(self):
		self.find_fills()
		header = self.header
		for path in self.paths:
			if not is_game(path):
				continue
			edits = []
			declared = {}
			for function in self.functions:
				if function.path != path:
					continue
				fn_edits = []
				self.dead_stores(function, fn_edits, declared)
				claimed = [(a, b) for a, b, _ in fn_edits]
				later = []
				self.bus_and_objects(function, later)
				self.stack(function, later)
				# (a dead store's line is no more: what else was to be changed in it goes with it)
				later = [edit for edit in later if not any(a <= edit[0] < b or edit[0] <= a < edit[1] for a, b in claimed)]
				edits += fn_edits + self.stack_clean(later)
			self.texts[path] = op.edited(self.texts[path], edits)
			path.write_text(self.texts[path], encoding="ascii", newline="\n")
		self.write_header()
		return ", ".join(f"{count} {what}" for what, count in sorted(self.counts.items()))

	def stack_clean(self, edits):
		"""The stack's edits cover whole lines; a bus edit inside one of them is the same text the stack's already holds"""
		out = []
		for edit in sorted(edits, key=lambda e: (e[0], -(e[1] - e[0]))):
			if out and edit[0] < out[-1][1]:
				continue
			out.append(edit)
		return out

	def write_header(self):
		header = self.header
		if "stack_push32" not in header:
			header = header.replace("\n#endif\n", "\n" + STACK_HELPERS + "\n#endif\n", 1)
		if "ROOT_OBJECT" not in header:
			lines = ["/* The objects the RAM keeps by name, as pointers (the rest are reached by a link, obj_from_ref) */"]
			for name, macro in OBJECT_MACROS.items():
				if f"#define {name} RAM32({name}_ADDRESS)" not in header:
					raise SystemExit(f"ram_addresses: program.h has no {name} of the form RAM32({name}_ADDRESS)")
				lines.append(f"#define {macro} ((struct Object *)(void *)&{name})")
			header = header.replace("\n#endif\n", "\n" + "\n".join(lines) + "\n\n#endif\n", 1)
		(self.out / "program.h").write_text(header, encoding="ascii", newline="\n")
		# (what a reference reads where it points into the RAM goes by the C's variables: ref.h's reads, as spa_read8 and its kin)
		ref_h = (self.out / "ref.h").read_text(encoding="ascii")
		if "spa_read8" not in ref_h:
			for width, kind in (("8", "uint8_t"), ("16", "uint16_t"), ("32", "uint32_t")):
				ref_h, found = re.subn(rf"#define ref_read{width}\(ref\) +ngp_read{width}\(ref\)",
				                       f"#define ref_read{width}(ref) spa_read{width}(ref)", ref_h)
				if found != 1:
					raise SystemExit(f"ram_addresses: ref.h has no ref_read{width}")
			ref_h = ref_h.replace("/* what a reference points at, the cartridge's or the RAM's */",
			                      "/* what a reference points at, the cartridge's or the RAM's (ram.c: the RAM's through the C's variables) */\n"
			                      "uint32_t spa_read8(uint32_t address);\nuint32_t spa_read16(uint32_t address);\nuint32_t spa_read32(uint32_t address);\n"
			                      "void spa_write8(uint32_t address, uint32_t value);\nvoid spa_write16(uint32_t address, uint32_t value);\n"
			                      "void spa_write32(uint32_t address, uint32_t value);", 1)
			(self.out / "ref.h").write_text(ref_h, encoding="ascii", newline="\n")
		# (ram.c gets their definitions from tools/ram_variables.py, which writes it)


def name_forms(header, names):
	"""{name: True} where the name is an array (a pointer to its first element), False where it is a scalar"""
	found = {}
	for name in names:
		line = re.search(rf"^#define {name} (.*)$", header, re.M)
		if line:
			found[name] = bool(re.match(r"\(\(u?int\d+_t \*\)", line[1]))
			continue
		line = re.search(rf"^extern (?:struct )?\w+ {name}(\[|;)", header, re.M)
		if line:
			found[name] = line[1] == "["
	return found


class Leftovers(Pass):
	def __init__(self, out, final=False):
		super().__init__(out)
		self.final = final

	def extents(self):
		"""[(address, size, name)] of the RAM's variables, by the listing tools/ram_variables.py keeps"""
		listing = self.out / "ram_variables.txt"
		found = []
		for line in listing.read_text(encoding="utf-8").splitlines():
			words = line.split()
			found.append((int(words[0], 16), int(words[2]), words[1]))
		return sorted(found)

	def name_at(self, number):
		for address, size, name in self.found:
			if address <= number < address + size:
				return name, number - address
		return None

	def run(self):
		import ram_variables as rv
		# (the first time, what is the argument of a record's macro stays: tools/ram_records.py's storage makes a pointer of
		# it where the record is C's; the last time, what is still there is a number of the storage's)
		macros = set(rv.record_macros(self.header))
		shield = {"OBJECT", "rec_addr", "K"} | (set() if self.final else macros)
		self.macros = macros
		self.found = self.extents() if self.final else []
		forms = name_forms(self.header, self.ram_names)
		for path in self.paths:
			if not is_game(path):
				continue
			edits = []
			for function in self.functions:
				if function.path != path:
					continue
				for what, item in function.body:
					nodes = [init for _, _, init, _ in item[1] if init is not None] if what == "declaration" else [item]
					for node in nodes:
						self.sweep(node, False, shield, forms, edits)
			if edits:
				self.texts[path] = op.edited(self.texts[path], edits)
				path.write_text(self.texts[path], encoding="ascii", newline="\n")
		return ", ".join(f"{count} {what}" for what, count in sorted(self.counts.items()))

	def sweep(self, node, shielded, shield, forms, edits):
		if self.final and node.kind == "num" and not shielded and self.inside_macro(node):
			number = op.number_of(node)
			found = self.name_at(number) if number is not None and RAM_FIRST <= number < RAM_END else None
			if found:
				name, offset = found
				base = f"rec_addr({name if forms.get(name) else '&' + name})"
				edits.append((node.start, node.end, base + (f" + {offset}u" if offset else "")))
				self.counts["constants as the storage's"] += 1
			return
		if node.kind == "id" and node.op.endswith("_ADDRESS") and not shielded:
			name = node.op[:-8]
			if name in self.ram_names:
				if name not in forms:
					raise SystemExit(f"ram_addresses: program.h gives no form of {name}")
				edits.append((node.start, node.end, f"rec_addr({name if forms[name] else '&' + name})"))
				self.counts["addresses as the storage's"] += 1
			return
		inner = shielded or (node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in shield)
		was = self.in_macro
		if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in self.macros:
			self.in_macro = True
		for kid in node.kids:
			self.sweep(kid, inner, shield, forms, edits)
		self.in_macro = was

	in_macro = False

	def inside_macro(self, node):
		return self.in_macro


def leftovers(out, final=False):
	"""What is still a number of a RAM name's address in the game's files, as the number of the name's storage ('final':
	the last time, after the storage is decided: the records' constants too)"""
	return Leftovers(out, final).run()


def line_bounds_decl(text, first, past):
	"""(first of its line, past its line) of a declaration that is alone in its line"""
	start = text.rfind("\n", 0, first) + 1
	if text[start:first].strip("\t") or text[past:past + 1] != "\n":
		return None
	return start, past + 1


ACCESS = re.compile(r"\bspa_(read|write)(8|16|32)\(")


def arguments(text, open_at):
	"""[(first, past)] of the arguments of the call whose '(' is at open_at, and the character past its ')'"""
	depth, first, found, at = 1, open_at + 1, [], open_at + 1
	while at < len(text):
		char = text[at]
		if char in "([":
			depth += 1
		elif char in ")]":
			depth -= 1
			if depth == 0:
				found.append((first, at))
				return found, at + 1
		elif char == "," and depth == 1:
			found.append((first, at))
			first = at + 1
		elif char in "\"'":
			at = text.index(char, at + 1)
		at += 1
	raise SystemExit("ram_addresses: a call with no end")


class Direct:
	"""An object's field by its address (spa_read8(obj_addr(object) + offset)...) as the field itself: no lookup
	(tools/ram_records.py's spa_rec) is made for it. A variable's array by its address and an index stays: nothing says
	the index is inside the array (the puzzle's held part is FFh for none, past PuzzleMemory's 96 bytes, where the
	original writes what follows)"""

	def __init__(self):
		self.counts = Counter()

	def place(self, base, rest, width):
		"""The access at base + rest, or None where the address is not an object's field"""
		if rest is None:
			return None
		match = re.fullmatch(r"obj_addr\((\w+)\)", base)
		if match:
			self.counts["object fields"] += 1
			return f"AT{width}(*{match[1]}, {rest})"
		match = re.fullmatch(r"LINKED\(obj_addr\(\w+\), (.+)\)", base)
		if match:
			self.counts["object fields (linked)"] += 1
			return f"AT{width}(*obj_from_ref({match[1]}), {rest})"
		return None

	def run(self, text):
		out, at = [], 0
		for match in ACCESS.finditer(text):
			if match.start() < at:
				continue
			args, end = arguments(text, match.end() - 1)
			width = int(match[2])
			address = text[args[0][0]:args[0][1]].strip()
			value = self.run(text[args[1][0]:args[1][1]].strip()) if len(args) > 1 else None
			if (match[1] == "write") != (value is not None):
				continue
			# (the address as a base and what is added to it, at the top level)
			base, rest = address, None
			depth = 0
			for index in range(len(address) - 3):
				char = address[index]
				depth += {"(": 1, ")": -1}.get(char, 0)
				if depth == 0 and address[index:index + 3] == " + ":
					base, rest = address[:index], address[index + 3:]
					break
			target = self.place(base, rest, width)
			if target is None:
				continue
			line_start = text.rfind("\n", 0, match.start()) + 1
			statement = match[1] == "write" and text[line_start:match.start()].strip("\t") == "" and text[end:end + 2] == ";\n"
			if match[1] == "write" and not statement:
				self.counts["not a statement"] += 1
				continue
			out.append(text[at:match.start()])
			out.append(f"{target} = {value}" if match[1] == "write" else target)
			at = end
		out.append(text[at:])
		return "".join(out)


def direct(out):
	"""The accesses by address of an object's field, as the field; a line of what it did"""
	out = Path(out)
	counts = Counter()
	for path in sorted(out.glob("*.c")):
		if not is_game(path):
			continue
		text = path.read_text(encoding="ascii")
		work = Direct()
		new = work.run(text)
		counts.update(work.counts)
		if new != text:
			path.write_text(new, encoding="ascii", newline="\n")
	return ", ".join(f"{count} {what}" for what, count in sorted(counts.items())) or "none"


def apply(out):
	"""Writes OUT's game files again with the RAM's addresses as what they stand for; a line of what it did"""
	return Pass(out).run()


def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("out")
	args = parser.parse_args()
	print(apply(args.out))


if __name__ == "__main__":
	main()
