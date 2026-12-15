"""
Name:        rom_structs.py
Description: the cartridge's structs read once a function: where a function reads several fields of the struct that
             one reference names (SCRIPTBYTE(cursor)->Value, SCRIPTBYTE(cursor)->Next), it takes the pointer once
Version:     0.1.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The cartridge's records are read through macros over a reference (LEVELOBJ(ref), ref_at in program.h). Each use is a
read of the cartridge: a port with the cartridge in banks pages it in at each one. Where a function reads the same
struct again through the same reference, with nothing in between that changes the reference, it takes the pointer once,
where the first of them is evaluated whenever the statement is:

	const struct ScriptByte *script_byte_2 = 0;
	...
	script_byte_2 = SCRIPTBYTE(cursor);
	... script_byte_2->Value ... script_byte_2->Next

A use of the same reference by the same macro in the statements that follow in the same block, up to the last that
no change of what the reference is made of (a variable it holds assigned or lent, anything but a local and the
cartridge's own bytes) comes between, is the pointer's. A reference that is read once stays as it is.
tools/decompile_program.py calls apply(OUT) after rom_arrays; py tools/rom_structs.py OUT does it alone.
"""
import re
from collections import defaultdict
from pathlib import Path

from object_pointers import edited, parse_file

MACRO = re.compile(r"^#define (\w+)\(address\) \(\(const struct (\w+) \*\)ref_at\(address\)\)$", re.M)
PURE = frozenset("ref_step ref_link ref_read8 ref_read16 ref_read32 ROM_REF".split())
SKIP_FILES = ("table.c", "ram.c", "ram_image.c")


def snake(name):
	return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()


def statement_nodes(statement):
	"""The expressions a statement evaluates itself (not what its inner statements do)"""
	what = statement[0]
	if what in ("expression", "return", "case"):
		return [statement[1]] if statement[1] is not None else []
	if what == "declaration":
		return [init for _, _, init, _ in statement[1][1] if init is not None]
	if what in ("if", "while", "switch"):
		return [statement[1]]
	if what == "for":
		return [node for node in statement[1:4] if node is not None]
	if what == "do":
		return [statement[2]]
	return []


def inner_statements(statement):
	what = statement[0]
	if what == "block":
		return list(statement[1])
	if what == "if":
		return [statement[2], statement[3]]
	if what in ("while", "switch"):
		return [statement[2]]
	if what == "do":
		return [statement[1]]
	if what == "for":
		return [statement[4]]
	return []


def all_nodes(statement):
	"""Every expression node in a statement, inner statements included"""
	for node in statement_nodes(statement):
		yield from node.walk()
	for inner in inner_statements(statement):
		yield from all_nodes(inner)


def unconditional(node, macros):
	"""The macro calls of an expression that are evaluated whenever it is (not the right of && and ||, not the
	branches of ?:)"""
	found = []

	def walk(node):
		if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in macros:
			found.append(node)
		if node.kind == "binary" and node.op in ("&&", "||"):
			walk(node.kids[0])
			return
		if node.kind == "choose":
			walk(node.kids[0])
			return
		for kid in node.kids:
			walk(kid)
	walk(node)
	return found


def first_level(statement, macros):
	"""The macro calls a statement itself evaluates, whenever it runs"""
	found = []
	what = statement[0]
	nodes = statement_nodes(statement)
	if what == "do":
		nodes = []                    # (the body runs first: not what the test does)
	for node in nodes:
		found += unconditional(node, macros)
	return found


def assigned(statement):
	"""{names} the statement assigns, steps or lends (&name) anywhere in it"""
	found = set()
	for node in all_nodes(statement):
		target = None
		if node.kind in ("assign", "step") or node.kind == "unary" and node.op in ("++", "--", "&"):
			target = node.kids[0]
		while target is not None and target.kind in ("paren", "cast", "member", "index"):
			target = target.kids[0]
		if target is not None and target.kind == "id":
			found.add(target.op)
	return found


def arg_names(node):
	"""The names an argument is made of, None where it is something that changes under it (a field, a call that is
	no read of the cartridge)"""
	names = set()

	def walk(node, local):
		if node.kind == "call":
			if node.kids[0].kind != "id" or node.kids[0].op not in PURE:
				return False
			if node.kids[0].op == "ROM_REF":
				return True
			return all(walk(kid, local) for kid in node.kids[1:])
		if node.kind in ("member", "index") or node.kind == "unary" and node.op in ("*", "&", "++", "--"):
			return False
		if node.kind in ("assign", "step", "choose"):
			return False
		if node.kind == "id":
			names.add(node.op)
			return True
		return all(walk(kid, local) for kid in node.kids)
	return names if walk(node, None) else None


def line_start(text, at):
	return text.rfind("\n", 0, at) + 1


def statement_start(text, statement):
	"""The first character of a statement (the line it is on starts where it does, after the indentation)"""
	nodes = statement_nodes(statement)
	if statement[0] == "declaration":
		return statement[1][2]
	first = min(node.start for node in nodes)
	what = statement[0]
	if what in ("if", "while", "switch", "for"):
		before = text[:first].rstrip()
		if before.endswith("("):
			before = before[:-1].rstrip()
		for keyword in ("if", "while", "switch", "for"):
			if before.endswith(keyword):
				return len(before) - len(keyword)
		raise SystemExit(f"rom_structs: no keyword before {text[first - 30:first + 20]!r}")
	if what == "return":
		before = text[:first].rstrip()
		return len(before) - len("return")
	return first


def apply(out):
	"""Takes the pointer once in every function that reads the same struct of the cartridge by the same reference
	again; a line of what it did"""
	out = Path(out)
	header = (out / "program.h").read_text(encoding="ascii")
	macros = {name: struct for name, struct in MACRO.findall(header)}
	if not macros:
		return "no struct of the cartridge is read through ref_at"
	words = set(re.findall(r"\b\w+\b", header))
	counts = defaultdict(int)
	for path in sorted(out.glob("*.c")):
		if path.name in SKIP_FILES:
			continue
		text, functions = parse_file(path)
		edits = []
		for function in functions:
			made = cluster_function(text, function, macros, words, counts)
			edits += made
		if edits:
			path.write_text(edited(text, edits), encoding="ascii", newline="\n")
	counts["structs of the cartridge"] = len(macros)
	return ", ".join(f"{count} {what}" for what, count in sorted(counts.items()))


def cluster_function(text, function, macros, words, counts):
	"""[(start, end, text)] that take the pointers of one function"""
	locals_ = {name for _, stars, name in function.params} | {name for what, item in function.body if what == "declaration"
	                                                          for _, name, _, _ in item[1]}
	lent = set()
	for statement in function.tree:
		lent |= {node.kids[0].op for node in all_nodes(statement)
		         if node.kind == "unary" and node.op == "&" and node.kids[0].kind == "id"}
	taken = set()                           # the names this function now has
	edits, declared = [], []
	used = words | set(re.findall(r"\b\w+\b", text[function.header[0]:function.header[1]])) | {
		name for what, item in function.body if what == "declaration" for _, name, _, _ in item[1]}
	consumed = set()

	def walk_block(statements):
		"""The clusters of a block's own statements, then of the blocks inside them"""
		uses = defaultdict(list)             # (macro, argument text) -> [(statement index, call node)]
		for at, statement in enumerate(statements):
			for node in all_nodes(statement):
				if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in macros and len(node.kids) == 2 \
						and id(node) not in consumed:
					uses[(node.kids[0].op, "".join(text[node.kids[1].start:node.kids[1].end].split()))].append((at, node))
		for (macro, argument), found in sorted(uses.items(), key=lambda item: (item[1][0][0], item[0])):
			if len(found) < 2:
				continue
			names = arg_names(found[0][1].kids[1])
			if names is None or not names <= locals_ or names & lent:
				continue
			# the first statement that evaluates the reference whenever it runs: from there on, until it changes
			def evaluated(statement):
				return any(call.kids[0].op == macro and "".join(text[call.kids[1].start:call.kids[1].end].split()) == argument
				           for call in first_level(statement, macros))
			indexes = {at for at, _ in found}
			begin = next((at for at in sorted(indexes) if evaluated(statements[at])), None)
			if begin is None or names & assigned(statements[begin]):
				continue
			last = begin
			for at in range(begin + 1, len(statements)):
				if names & assigned(statements[at]):
					break
				last = at
			chosen = [call for at, call in found if begin <= at <= last]
			if len(chosen) < 2:
				continue
			name = snake(macros[macro])
			count = 1
			while name in used or name in taken:
				count += 1
				name = f"{snake(macros[macro])}_{count}"
			taken.add(name)
			used.add(name)
			declared.append(f"const struct {macros[macro]} *{name} = 0;")
			start = statement_start(text, statements[begin])
			indent = text[line_start(text, start):start]
			edits.append((line_start(text, start), line_start(text, start),
			              f"{indent}{name} = {macro}({text[chosen[0].kids[1].start:chosen[0].kids[1].end]});\n"))
			for call in chosen:
				edits.append((call.start, call.end, name))
				consumed.add(id(call))
			counts["pointers taken once"] += 1
			counts["reads through them"] += len(chosen)
		for statement in statements:
			for inner in inner_blocks(statement):
				walk_block(inner)

	def inner_blocks(statement):
		for inner in inner_statements(statement):
			if inner[0] == "block":
				yield inner[1]
			else:
				yield from inner_blocks(inner)

	walk_block(function.tree)
	if declared:
		position = function.body_start
		for statement in function.tree:
			if statement[0] != "declaration":
				break
			position = statement[1][3]
		edits.append((position, position, "".join(f"\n\t{line}" for line in declared)))
	return edits


if __name__ == "__main__":
	import sys
	print(apply(sys.argv[1]))
