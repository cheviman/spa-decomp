"""
Name:        rom_walks.py
Description: the record a function reads at one place as the reference it steps goes past it read as one pointer:
             DACSETUP(dac_setup)->Reg ... dac_setup += 2u; DACSETUP(dac_setup - 0x2u)->TrdcAnd becomes dac_setup_2->Reg
             ... dac_setup_2->TrdcAnd; and a table's row by its index
Version:     0.1.1
Created:     16-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The TLCS-900 reads a record through a register it steps as it goes ((XDE+), INC 4,XHL): the C the passes write keeps
the reference and its steps, and reads each field through the struct's macro at the reference as it is then, less
what it has gone past (DACSETUP(dac_setup - 0x7u)->Reg3). Where, in one block, a local reference is only stepped by
constants between reads of the same struct, every read is a place a known number of bytes from where the reference
was at the first of them: the reads of one place are one record, whose pointer is taken once before the first of
them, and each read is its field. Only one record a pointer: the next row is looked up again at its own address,
because the cartridge's data is in pieces and the C finds a piece by the address (data_at); a pointer into one piece
does not reach the next (a script's next command after a label, say). A read in an inner statement of the block is
the pointer's too, where nothing in the statement changes the reference. The steps nothing reads after are taken
away: no read of the reference comes after them, nor in a loop around them.
A table's row, where the reference was set to ROM_REF(Table) plus a whole number of rows: ROM_ROW (rom_data.h), the
same address looked up.
tools/decompile_program.py calls apply(OUT) after use_names; py tools/rom_walks.py OUT does it alone.
"""
import re
from collections import defaultdict
from pathlib import Path

import rom_structs
from object_pointers import edited, number_of, parse_file
from rom_structs import MACRO, SKIP_FILES, all_nodes, inner_statements, line_start, snake, statement_nodes, \
	statement_start

LOOPS = ("while", "do", "for")
# the calls that give the same again with nothing changed in between (reads of the cartridge and of the objects)
SAME_CALLS = frozenset("ref_read8 ref_read16 ref_read32 ROM_AT8 ROM_AT16 ROM_AT32 ROM_REF obj_addr obj_from_ref".split())
RAM_MACRO = re.compile(r"^#define (\w+)\(address\) \(\(struct (\w+) \*\)ram_at\(address\)\)$", re.M)


def constant(node):
	"""The integer a node is (a literal, in parentheses or a cast to a width), or None"""
	while node.kind == "paren" or node.kind == "cast" and node.op in ("uint8_t", "uint16_t", "uint32_t", "RomRef"):
		node = node.kids[0]
	return number_of(node)


def place(node):
	"""(name, offset) where a macro's argument is a name, or a name plus or less a constant; else None"""
	while node.kind == "paren":
		node = node.kids[0]
	if node.kind == "id":
		return node.op, 0
	if node.kind == "binary" and node.op in ("+", "-") and node.kids[0].kind == "id":
		number = constant(node.kids[1])
		if number is not None:
			return node.kids[0].op, number if node.op == "+" else -number
	return None


def pure_step(statement):
	"""(name, bytes) where the statement is only a step of a name by a constant (x++, x--, x += 4u, x -= 2u)"""
	if statement[0] != "expression":
		return None
	node = statement[1]
	if node.kind in ("step", "unary") and node.op in ("++", "--") and node.kids[0].kind == "id":
		return node.kids[0].op, 1 if node.op == "++" else -1
	if node.kind == "assign" and node.op in ("+=", "-=") and node.kids[0].kind == "id":
		number = constant(node.kids[1])
		if number is not None:
			return node.kids[0].op, number if node.op == "+=" else -number
	return None


def assigned_names(statement):
	"""{names} a statement assigns, steps or lends anywhere in it"""
	found = set()
	for node in all_nodes(statement):
		target = None
		if node.kind in ("assign", "step") or node.kind == "unary" and node.op in ("++", "--", "&"):
			target = node.kids[0]
		while target is not None and target.kind in ("paren", "cast"):
			target = target.kids[0]
		if target is not None and target.kind == "id":
			found.add(target.op)
	return found


def apply(out):
	"""Reads every function's walks, a pointer a record, and the tables' rows by index; a line of what it did"""
	out = Path(out)
	header = (out / "program.h").read_text(encoding="ascii")
	macros = dict(MACRO.findall(header))
	# (the RAM's records by address too, OBJECT(object - 0x1Eu): the same place read again, one pointer)
	ram = dict(RAM_MACRO.findall(header))
	macros |= ram
	if not macros:
		return "no struct of the cartridge is read through ref_at"
	sizes = struct_sizes(header)
	words = set(re.findall(r"\b\w+\b", header))
	counts = defaultdict(int)
	# (rom_structs' pointers, taken before the names, read again at each place: the walks take them, then rom_structs
	# again what is left)
	undone = rom_structs_undone(out, macros, counts)
	for path in sorted(out.glob("*.c")):
		if path.name in SKIP_FILES:
			continue
		text, functions = parse_file(path)
		edits, touched = [], set()
		for function in functions:
			made = walk_function(text, function, macros, sizes, words, counts, set(ram))
			if made:
				touched.add(function.name)
			edits += made
		if edits:
			path.write_text(edited(text, edits), encoding="ascii", newline="\n")
			text, functions = parse_file(path)
			edits = []
			for function in functions:
				if function.name in touched:
					edits += unused_locals(text, function, counts)
			if edits:
				path.write_text(edited(text, edits), encoding="ascii", newline="\n")
	if counts["rows of a table read by index"]:
		rom_data = (out / "rom_data.h").read_text(encoding="ascii")
		if "ROM_ROW(" not in rom_data:
			end = rom_data.rindex("#endif")
			(out / "rom_data.h").write_text(rom_data[:end] + ROW + rom_data[end:], encoding="ascii", newline="\n")
	again = rom_structs.apply(out)
	return ", ".join(f"{count} {what}" for what, count in sorted(counts.items())) + f"; structs again: {again}"


def rom_structs_undone(out, macros, counts):
	"""Writes rom_structs' pointers back as the reads they were made of: a local 'const struct S *p = 0' set once, p =
	MACRO(reference), and read only as p->field, is MACRO(reference)->field at each read (rom_structs took it only where
	nothing changes the reference in between)"""
	for path in sorted(out.glob("*.c")):
		if path.name in SKIP_FILES:
			continue
		text, functions = parse_file(path)
		edits = []
		for function in functions:
			for what, item in function.body:
				if what != "declaration" or not item[0].startswith("const struct "):
					continue
				for stars, name, init, _ in item[1]:
					if stars != "*" or init is None or text[init.start:init.end] != "0":
						continue
					uses = [node for statement in function.tree for node in all_nodes(statement)
					        if node.kind == "id" and node.op == name]
					sets = [node for statement in function.tree for node in all_nodes(statement)
					        if node.kind == "assign" and node.kids[0].kind == "id" and node.kids[0].op == name]
					if len(sets) != 1 or sets[0].op != "=" or sets[0].kids[1].kind != "call" \
							or sets[0].kids[1].kids[0].kind != "id" or sets[0].kids[1].kids[0].op not in macros \
							or macros[sets[0].kids[1].kids[0].op] != item[0][len("const struct "):]:
						continue
					reads = [node for node in uses if node is not sets[0].kids[0]]
					if any(text[node.end:node.end + 2] != "->" for node in reads):
						continue
					take = sets[0]
					line = (line_start(text, take.start), text.index("\n", take.end) + 1)
					if text[line[0]:line[1]].strip() != text[take.start:take.end] + ";":
						continue
					edits.append(line + ("",))
					view = text[take.kids[1].start:take.kids[1].end]
					edits += [(node.start, node.end, view) for node in reads]
					declaration = (item[2], item[3])
					edits.append(("drop", name, declaration))
					counts["rom_structs' pointers read again where they were"] += 1
		if edits:
			drops = defaultdict(set)
			for edit in edits:
				if edit[0] == "drop":
					drops[edit[2]].add(edit[1])
			plain = [edit for edit in edits if edit[0] != "drop"]
			for (start, end), names in drops.items():
				statement = text[start:end]
				parts = [part.strip() for part in statement[statement.index(" ", len("const struct ")) + 1:-1].split(",")]
				kept = [part for part in parts if part.lstrip("*").split("=")[0].strip() not in names]
				head = statement[:statement.index(" ", len("const struct "))]
				if kept:
					plain.append((start, end, f"{head} {', '.join(kept)};"))
				else:
					plain.append((line_start(text, start), text.index("\n", end) + 1, ""))
			path.write_text(edited(text, plain), encoding="ascii", newline="\n")


# rom_data.h's row of a table of structs, by its index
ROW = """/* the row 'index' of a table of structs, read through the struct's macro (tools/rom_walks.py): its reference is the
   table's and the index times the struct's size, in 32 bits, as the original's address was made (a row past the
   table's end is what follows it, as the game read it; the table's name is pasted as it is written, not expanded
   first: a table that is a part of another is a macro, (&Font_Tiles[0x1900u]), and has a reference of its own) */
#define ROM_ROW(view, table, index) view(table##_ADDRESS + (uint32_t)(index) * (uint32_t)sizeof(*view(0)))

"""


def struct_sizes(header):
	"""{struct: bytes} of program.h's size asserts"""
	return {name: int(size, 16) for name, size in
	        re.findall(r"_Static_assert\(sizeof\(struct (\w+)\) == 0x([0-9A-F]+),", header)}


def walk_function(text, function, macros, sizes, words, counts, ram=frozenset()):
	"""[(start, end, text)] that read one function's walks through one pointer each"""
	locals_ = {name for _, stars, name in function.params if not stars} | {
		name for what, item in function.body if what == "declaration" for stars, name, _, _ in item[1] if not stars}
	lent = {node.kids[0].op for statement in function.tree for node in all_nodes(statement)
	        if node.kind == "unary" and node.op == "&" and node.kids[0].kind == "id"}
	candidates = locals_ - lent
	groups = []           # (block, macro, root, [(call, offset, statement index, root's offset there)])

	def walk_block(statements):
		for root in sorted(candidates):
			reads, family, origin = defaultdict(list), {root: 0}, [None]

			def close():
				for macro, found in reads.items():
					if len(found) >= 2 or origin[0] is not None:
						groups.append((statements, macro, root, found, origin[0]))
				reads.clear()
				family.clear()
				family[root] = 0
				origin[0] = None

			for at, statement in enumerate(statements):
				step = pure_step(statement)
				if step is not None and step[0] in family:
					family[step[0]] += step[1]
					continue
				copy = pure_copy(statement, candidates)
				if copy is not None and copy[1] in family and copy[0] != root:
					family[copy[0]] = family[copy[1]]
					continue
				changed = assigned_names(statement)
				if root in changed or statement[0] in ("case", "default"):
					# (a label is reached by a jump that went past the pointer)
					close()
					# (a table's row: the root set to the table's reference and an offset into it)
					origin[0] = table_row(statement, root, at)
					continue
				for name in changed & set(family):
					del family[name]
				for node in all_nodes(statement):
					if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in macros \
							and len(node.kids) == 2:
						where = place(node.kids[1])
						if where is not None and where[0] in family:
							reads[node.kids[0].op].append((node, family[where[0]] + where[1], at, family[root]))
			close()
		for statement in statements:
			for inner in blocks_in(statement):
				walk_block(inner)

	walk_block(function.tree)
	if not groups:
		return []
	edits, declared, taken, replaced = [], [], set(), set()
	used = words | set(re.findall(r"\b\w+\b", text[function.header[0]:function.header[1]])) | {
		name for what, item in function.body if what == "declaration" for _, name, _, _ in item[1]}
	takes = defaultdict(set)           # name -> {id of the statement before which its pointer is taken}
	rows_by_index = []                 # (id of the root's statement, edit's index, the take through the root instead)
	walked = set()                     # the names of the walks read through a pointer
	# (one record a pointer: the reads of each place apart, the next row looked up again at its own address)
	groups = [(statements, macro, root, [read for read in found if read[1] == offset], origin)
	          for statements, macro, root, found, origin in groups for offset in sorted({read[1] for read in found})]
	groups.sort(key=lambda group: -len(group[3]))
	for statements, macro, root, found, origin in groups:
		struct = macros[macro]
		size = sizes.get(struct)
		found = [read for read in found if id(read[0]) not in replaced]
		if size is None or not found or len(found) < 2 and origin is None:
			continue
		if any(text[call.end:call.end + 2] != "->" for call, _, _, _ in found):
			continue                    # (a read of the struct as a pointer, not of one of its fields)
		low = found[0][1]
		if macro in ram and origin is not None and len(found) < 2:
			continue                    # (a record of the RAM read once is read where it is)
		index = None
		if origin is not None and low % size == 0:
			index = row_index(text, origin[3], size, low // size)
		if index is None and len(found) < 2:
			continue
		if index is None and macro not in ram and all(place(call.kids[1]) == (root, 0) for call, _, _, _ in found):
			continue                    # (the same place again with no step: rom_structs takes it once)
		first = min(at for _, _, at, _ in found)
		# (the root's offset where the pointer is taken, before the first read's statement)
		start_offset = next(before for _, _, at, before in found if at == first)
		pointer = snake(struct)
		number = 1
		while pointer in used or pointer in taken:
			number += 1
			pointer = f"{snake(struct)}_{number}"
		taken.add(pointer)
		declared.append(f"{'' if macro in ram else 'const '}struct {struct} *{pointer} = 0;")
		shift = low - start_offset
		argument = root if shift == 0 else f"{root} {'+' if shift > 0 else '-'} 0x{abs(shift):X}u"
		view = f"{macro}({argument})"
		begin = start_of(text, statements[first])
		indent = text[line_start(text, begin):begin]
		if index is not None and macro not in ram:
			# (the row of the table, taken where the root is set: what its index is made of is what it was there)
			view = f"ROM_ROW({macro}, {origin[2]}, {index})"
			after = text.index("\n", origin[1][1].end) + 1
			through = root if low == 0 else f"{root} + 0x{low:X}u"
			rows_by_index.append((id(origin[1]), len(edits), f"{indent}{pointer} = {macro}({through});\n"))
			edits.append((after, after, f"{indent}{pointer} = {view};\n"))
		else:
			edits.append((line_start(text, begin), line_start(text, begin), f"{indent}{pointer} = {view};\n"))
			takes[root].add(id(statements[first]))
		for call, _, _, _ in found:
			edits.append((call.start, call.end + 2, f"{pointer}->"))
			replaced.add(id(call))
			walked.add(place(call.kids[1])[0])
		walked.add(root)
		counts["walks read as one pointer"] += 1
		counts["reads through them"] += len(found)
	if not declared:
		return []
	moved, dead = dead_moves(text, function, walked, takes, replaced, candidates, counts)
	for origin_id, at, through in rows_by_index:
		if origin_id in dead:
			counts["rows of a table read by index"] += 1
		else:
			# (the root is still read after it is set: the row is read through it, not by an index that would be
			# worked out a second time)
			edits[at] = (edits[at][0], edits[at][1], through)
	edits += moved
	position = function.body_start
	for statement in function.tree:
		if statement[0] != "declaration":
			break
		position = statement[1][3]
	edits.append((position, position, "".join(f"\n\t{line}" for line in declared)))
	return edits


def start_of(text, statement):
	"""The first character of a statement, a for (;;) or a block with no expression of its own too"""
	if statement[0] == "do":
		# (its test is after the body: the statement starts at the keyword before the body)
		inner = min(node.start for node in all_nodes(statement[1]))
		return text.rindex("do", 0, inner)
	if statement_nodes(statement) or statement[0] == "declaration":
		return statement_start(text, statement)
	inner = min(node.start for node in all_nodes(statement))
	if statement[0] == "for":
		return text.rindex("for", 0, inner)
	if statement[0] == "block":
		return text.rindex("{", 0, inner)
	raise SystemExit(f"rom_walks: where a {statement[0]} starts, before {text[inner:inner + 40]!r}")


def table_row(statement, root, at):
	"""(statement index, statement, table, offset node) where the statement sets the root to a table's reference plus
	an offset (root = ROM_REF(Table) + offset, or offset + ROM_REF(Table)); else None"""
	if statement[0] != "expression":
		return None
	node = statement[1]
	if node.kind != "assign" or node.op != "=" or node.kids[0].kind != "id" or node.kids[0].op != root:
		return None
	value = node.kids[1]
	if value.kind != "binary" or value.op != "+":
		return None
	for table, offset in ((value.kids[0], value.kids[1]), (value.kids[1], value.kids[0])):
		if table.kind == "call" and table.kids[0].kind == "id" and table.kids[0].op == "ROM_REF" and len(table.kids) == 2 \
				and table.kids[1].kind == "id":
			# (the offset is evaluated again where the row is taken, after the statement: not of the root itself, nor
			# with anything it changes)
			if any(node.kind == "id" and node.op == root or node.kind in ("assign", "step")
			       or node.kind == "unary" and node.op in ("++", "--")
			       or node.kind == "call" and (node.kids[0].kind != "id" or node.kids[0].op not in SAME_CALLS)
			       for node in offset.walk()):
				return None
			return at, statement, table.kids[1].op, offset
	return None


def row_index(text, offset, size, rows):
	"""The index of the row an offset into a table is, where the offset is a whole number of rows whatever its value:
	X * size or X << k (2^k the size) is the row X (ROM_ROW multiplies it back as the address did, in 32 bits);
	a multiple of the size cut to a width the size divides, (int8_t)(X << 3), is that over the size; else None"""
	while offset.kind == "paren":
		offset = offset.kids[0]
	written = text[offset.start:offset.end]
	cast_bits = None
	inner = offset
	if offset.kind == "cast":
		found = re.fullmatch(r"u?int(8|16|32)_t", offset.op)
		if found is None:
			return None
		cast_bits = int(found.group(1))
		inner = offset.kids[0]
		while inner.kind == "paren":
			inner = inner.kids[0]
	if inner.kind != "binary" or inner.op not in ("*", "<<"):
		return None
	factor = constant(inner.kids[1])
	other = inner.kids[0]
	if factor is None and inner.op == "*":
		factor, other = constant(inner.kids[0]), inner.kids[1]
	if factor is None:
		return None
	if inner.op == "<<":
		factor = 1 << factor
	if factor % size:
		return None
	if cast_bits is not None:
		if cast_bits < 32 and (1 << cast_bits) % size:
			return None
		index = f"{written} / {size}"
	elif factor == size:
		index = text[other.start:other.end]
		if other.kind not in ("id", "member", "paren", "call", "index"):
			index = f"({index})"
	else:
		index = f"{text[other.start:other.end]} * {factor // size}" if other.kind in ("id", "member", "paren") \
			else f"({text[other.start:other.end]}) * {factor // size}"
	return f"{index} + {rows}" if rows else index


def unused_locals(text, function, counts):
	"""[(start, end, text)] that take the function's locals nothing uses any more out of its declarations"""
	edits = []
	for statement in function.tree:
		if statement[0] != "declaration":
			break
		kind, declarators, start, end = statement[1]
		kept = [declarator for declarator in declarators
		        if len(re.findall(rf"\b{declarator[1]}\b", text[function.body_start:function_end(text, function)])) > 1]
		if len(kept) == len(declarators):
			continue
		counts["locals nothing uses any more taken away"] += len(declarators) - len(kept)
		if not kept:
			edits.append((line_start(text, start), text.index("\n", end) + 1, ""))
		else:
			edits.append((start, end, f"{kind} {', '.join(declarator[3] for declarator in kept)};"))
	return edits


def function_end(text, function):
	"""The character past the function's closing brace"""
	depth, at = 1, function.body_start
	while depth:
		depth += {"{": 1, "}": -1}.get(text[at], 0)
		at += 1
	return at


def pure_copy(statement, candidates):
	"""(target, source) where the statement is only a copy of one local into another (x = y)"""
	if statement[0] != "expression":
		return None
	node = statement[1]
	if node.kind == "assign" and node.op == "=" and node.kids[0].kind == "id" and node.kids[1].kind == "id" \
			and node.kids[0].op in candidates and node.kids[1].op != node.kids[0].op:
		return node.kids[0].op, node.kids[1].op
	return None


def blocks_in(statement):
	for inner in inner_statements(statement):
		if inner[0] == "block":
			yield inner[1]
		else:
			yield from blocks_in(inner)


def dead_moves(text, function, walked, takes, replaced, candidates, counts):
	"""([(start, end, "")], {id of each statement taken away}) for the steps and copies of the walks' names that nothing reads after any more: a name is
	read after a statement where a statement that may run after it reads it (the rest of its block, then what comes
	after the statements around it, all of a loop around it), the step of the name itself and the copies taken away
	not counted"""
	owner = {}                         # id of a statement -> (its block, index, the statement around the block)

	def index(statements, around):
		for at, statement in enumerate(statements):
			owner[id(statement)] = (statements, at, around)
			for inner in inner_statements(statement):
				index(inner[1], statement) if inner[0] == "block" else index([inner], statement)

	index(function.tree, None)
	moves = {}                         # id of a statement -> (statement, the name it writes, the name it reads or None)
	for statement_id, (statements, at, _) in owner.items():
		statement = statements[at]
		step = pure_step(statement)
		if step is not None and step[0] in walked:
			moves[statement_id] = (statement, step[0], None)
		copy = pure_copy(statement, candidates)
		if copy is not None and copy[0] in walked:
			moves[statement_id] = (statement, copy[0], copy[1])
		elif statement[0] == "expression" and statement[1].kind == "assign" and statement[1].kids[0].kind == "id" \
				and statement[1].kids[0].op in walked and written(statement, statement[1].kids[0].op) \
				and all(node.kind != "call" or node.kids[0].kind == "id" and node.kids[0].op in SAME_CALLS | {"ROM_REF"}
				        for node in statement[1].kids[1].walk()) \
				and not any(node.kind in ("assign", "step") or node.kind == "unary" and node.op in ("++", "--")
				            for node in statement[1].kids[1].walk()):
			# (a walk's name set to what it reads, with nothing else done)
			moves[statement_id] = (statement, statement[1].kids[0].op, "")
	dead = set()
	changed = True
	while changed:
		changed = False
		for statement_id, (statement, name, _) in moves.items():
			if statement_id not in dead and not read_after(statement, name, owner, moves, dead, takes, replaced):
				dead.add(statement_id)
				changed = True
	edits, gone = [], set()
	for statement_id in dead:
		statement = moves[statement_id][0]
		start = line_start(text, statement[1].start)
		end = text.index("\n", statement[1].end) + 1
		if text[start:end].strip() != text[statement[1].start:statement[1].end].strip() + ";":
			continue
		edits.append((start, end, ""))
		gone.add(statement_id)
		counts["steps and copies nothing reads after taken away"] += 1
	return edits, gone


def reads_name(statement, name, moves, dead, takes, replaced):
	"""True where the statement (its inner ones too) reads the name: not the steps of the name, nor the copies taken
	away, nor the reads that are now the pointer's; a pointer taken before it reads its walk's name"""
	if name in takes and id(statement) in takes[name]:
		return True
	move = moves.get(id(statement))
	if move is not None and (move[1] == name and not move[2] or id(statement) in dead):
		return False
	if move is not None and move[2] == name:
		return True
	for node in statement_nodes(statement):
		inside = [(call.kids[1].start, call.kids[1].end) for call in node.walk()
		          if call.kind == "call" and id(call) in replaced]
		targets = {id(found.kids[0]) for found in node.walk() if found.kind == "assign" and found.op == "="}
		for found in node.walk():
			if found.kind == "id" and found.op == name and id(found) not in targets \
					and not any(low <= found.start < high for low, high in inside):
				return True
	return any(reads_name(inner, name, moves, dead, takes, replaced) for inner in inner_statements(statement))


def read_after(statement, name, owner, moves, dead, takes, replaced):
	"""True where a statement that may run after 'statement' reads the name"""
	current = statement
	while True:
		statements, at, around = owner[id(current)]
		for later in statements[at + 1:]:
			if reads_name(later, name, moves, dead, takes, replaced):
				return True
			if later[0] == "return" or written(later, name):
				return False
		if around is None:
			return False
		if around[0] in LOOPS and reads_name(around, name, moves, dead, takes, replaced):
			return True
		current = around


def written(statement, name):
	"""True where the statement is only a plain assignment of the name that does not read it"""
	if statement[0] != "expression":
		return False
	node = statement[1]
	return node.kind == "assign" and node.op == "=" and node.kids[0].kind == "id" and node.kids[0].op == name \
		and not any(found.kind == "id" and found.op == name for found in node.kids[1].walk())


if __name__ == "__main__":
	import sys
	print(apply(sys.argv[1]))
