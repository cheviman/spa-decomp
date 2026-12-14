"""
Name:        variable_names.py
Description: the names of the decompiled C's parameters, results and local variables: names.txt's lines for them
             (checked, refused where they do not fit), the list of what they can name, and the names put in the C
Version:     0.2.0
Created:     29-11-2026
Modified:    14-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The lines (in names.txt; tools/listing_map.py checks them and puts them at symbols.txt's end) are the core's
(load_names), with one difference for the temporaries:
  param   FUNCTION REGISTER NAME          what it takes in a register (xwa0, xix)
  result  FUNCTION REGISTER NAME          what it hands back in one, through a pointer (p_NAME)
  local   FUNCTION WHERE REGISTER NAME    a variable, by every instruction that sets it
  local   FUNCTION WHERE sN NAME          a stack slot, N bytes (hexadecimal) below where SP was at the start
  local   FUNCTION WHERE t_KIND NAME      a temporary, by the instruction and what works it out (t_sub8, t_load16)
WHERE is addresses separated by commas, and "entry" for what the register holds when the function starts.
The core's tN is the N-th temporary of an instruction. The console's lift numbers them across a function, so it has
none, and any change of the passes could give the number to another one: KIND is the operator and the width instead.

A name is for one whole variable of the C, and only its name changes:
  - The C is written first, with no names. Then each name takes its variable's place in the function's text (not in
    its comments, its strings or a field's name) and in its prototype. The core gives its names to the registers'
    values as it makes the variables, and values of one name and width are one variable. So there, a name joins or
    splits them, and goes on to the callers' variables too. Here it cannot: it does not exist yet.
  - WHERE is every instruction that sets the variable. If the next C has one more or one less, or if two variables
    have the same ones, the line is refused: it may be another variable now. A parameter by value that its function
    also sets is a local line (entry and those instructions), and a param line is one that it never sets.
  - A pointer through which a function only hands a value back needs its result line. One that also takes a value
    needs a param line too, with the same name. (If one of the two ways goes or comes, the lines no longer fit.)
    What its function does with it has no sites: a change of that is not seen.
  - A name is in lower case. It cannot be one the decompiler makes up (xwa0, t1, stack_4, carry...), a word of C, a
    name something global or a header of the runtime has, or one the function already has. Each line gives a
    variable its first name: a second line for it is refused, even with the same name.
Anything that does not fit stops the generation, with every line that does not and, if it can tell, the line of the
variable that is there now. There is no skipping. Flags, control variables, the decompiler's ignored and
jump_target, and variables with a value that has no instruction, have no line: variables.txt says why for each one.

A change of the passes moves the variables' sites, so the generator's --rekey goes on where it would stop: rekey()
gives each line that no longer fits to the variable that has its sites now, where there is one and no doubt of it, and
leaves the rest out, for that generation. It lists both (rekeyed.txt, names_left_out.txt, with a pointer line's too),
and tools/apply_rekeyed.py puts the new lines in names.txt and symbols.txt.

The names are not in the analysis, which is kept in build/cache/ with no name of a variable.
"""
import re
from collections import Counter, defaultdict, namedtuple

KINDS = ("param", "result", "local")
REGISTER = re.compile(r"x(?:wa|bc|de|hl)[0-3]|xi[xyz]")
TEMPORARY = re.compile(r"t_[a-z_]+\d+")
SLOT = re.compile(r"s[0-9A-F]+")
NAME = re.compile(r"[a-z][a-z0-9_]*")
# what the decompiler calls its variables, and what can come before that
MADE_UP = re.compile(r"(?:p_|saved_)*(?:(?:x?(?:wa|bc|de|hl)[0-3]|x(?:ix|iy|iz|sp)|sr_rest|f_alt_rest|memory_sp|zero"
                     r"|negative|overflow|carry|half_carry|subtract|stack|ignored|ignored\d+|jump_target)(?:_\w+)?"
                     r"|t\d+|unk_\w+|rom_\w+|(?:byte|word|dword|off|loc|locret|sub)_[0-9A-Fa-f]+)")
WORDS = set("""auto break case char const continue default do double else enum extern float for goto if inline int long
	register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while bool
	true false main near far min max small interface near_ far_ asm fortran pascal cdecl""".split())
# a comment, a string or a character (which stay as they are), or a name that is no field's
CODE = re.compile(r"/\*.*?\*/|//[^\n]*|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|(?<![\w.])(?<!->)[A-Za-z_]\w*", re.S)
DECLARATION = re.compile(r"^\t(?:const )?(?:u?int(?:8|16|32|64)_t|bool|float|double|struct \w+) (.+);$")

Line = namedtuple("Line", "function key name where")    # (key: as a Variable's keys)
# name: the C's. kind: param, inout, result, local, slot, temporary, flag, control, other. keys: the lines that name it,
# without their names (kind, register) or (local, value, frozenset of WHERE). reads: where it is read. why: why no
# line can name it ("" where one can)
Variable = namedtuple("Variable", "name kind bits keys reads why")


def parse(words, where):
	"""A name line's words as a Line; refused if they are no such line."""
	kind = words[0]
	if kind in ("param", "result") and len(words) == 4 and REGISTER.fullmatch(words[2]):
		key = (kind, words[2])
	elif kind == "local" and len(words) == 5 and any(form.fullmatch(words[3]) for form in (REGISTER, SLOT, TEMPORARY)):
		spots = words[2].split(",")
		if any(not re.fullmatch(r"entry|[0-9A-F]{6}", spot) for spot in spots) or len(set(spots)) != len(spots) \
				or "entry" in spots and not REGISTER.fullmatch(words[3]):
			raise SystemExit(f"{where}: WHERE is addresses of six digits separated by commas, each one once, and "
			                 "entry for a register")
		key = (kind, words[3], frozenset(spots))
	else:
		raise SystemExit(f"{where}: expected 'param FUNCTION REGISTER NAME', 'result FUNCTION REGISTER NAME' or 'local "
		                 "FUNCTION WHERE REGISTER|sN|t_KIND NAME'")
	if not words[1].isidentifier():
		raise SystemExit(f"{where}: '{words[1]}' is no function's name")
	name = words[-1]
	if not NAME.fullmatch(name) or name in WORDS or MADE_UP.fullmatch(name):
		raise SystemExit(f"{where}: '{name}' is no name for a variable (lower case, no word of C and no name the "
		                 "decompiler makes up)")
	return Line(words[1], key, name, where)


def check_lines(lines):
	"""Refuses a second line for the same thing, in names.txt or symbols.txt."""
	seen = {}
	for line in lines:
		if (line.function, line.key) in seen:
			raise SystemExit(f"{line.where}: {shown(line.function, line.key)} has a line already ({seen[line.function, line.key]})")
		seen[line.function, line.key] = line.where
	return lines


def read_lines(path):
	"""The name lines of symbols.txt."""
	found = []
	for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
		words = text.partition("#")[0].split()
		if words and words[0] in KINDS:
			found.append(parse(words, f"{path.name}:{number}"))
	return check_lines(found)


def shown(function, key, name=""):
	"""A line for 'key', as names.txt has it."""
	words = [key[0], function] + ([",".join(sorted(key[2], key=lambda spot: (spot != "entry", spot)))]
	                              if key[0] == "local" else []) + [key[1]] + ([name] if name else [])
	return " ".join(words)


# ---- what the lines can name ----

def declared(text):
	"""{name: the C type's bits} of a function's variables, as its text declares them (not its parameters)."""
	found = {}
	for line in text.partition("\n{\n")[2].split("\n"):
		match = DECLARATION.match(line)
		if match is None:
			break    # (they come first)
		width = re.search(r"int(\d+)_t", line.split()[0])
		depth, part, parts = 0, "", []
		for character in match.group(1):
			depth += (character in "([{") - (character in ")]}")
			if character == "," and not depth:
				parts.append(part)
				part = ""
			else:
				part += character
		for one in parts + [part]:
			name = re.match(r"[\s*]*(\w+)", one)
			if name:
				found[name.group(1)] = int(width.group(1)) if width else 1
	return found


def statements_of(function):
	return [statement for block in function.blocks.values()
	        for statement in list(block.statements) + ([block.end] if block.end is not None else [])]


def spot(statement):
	origin = getattr(statement, "origin", None)
	return None if origin is None else f"{origin:06X}"


def temporary_kind(value):
	"""What works a temporary out, for its line: the operator and the width (sub8, load16, reg32)."""
	name = re.sub(r"[^a-z]+", "_", getattr(value, "name", type(value).__name__).lower()).strip("_") \
		if type(value).__name__ == "Op" else type(value).__name__.lower()
	return f"t_{name}{value.bits}"


def set_at(writer, registers):
	"""{the C's name before it was renumbered: set of (value, WHERE)} of the function's own variables: registers
	(not the shared ones), stack slots and temporaries. WHERE is None for a value with no instruction."""
	from v60 import ir
	found = defaultdict(set)
	members = defaultdict(list)
	for item in list(writer.vars.webs.parent):
		members[writer.vars.webs.find(item)].append(item)
	for root, name in writer.vars.names.items():
		if root in writer.vars.global_roots:
			continue    # (the register the whole program shares)
		for item in members.get(root, [root]):
			if item[0] == "entry":
				found[name].add((registers[item[1]], "entry"))
			else:
				found[name].add((registers[item[2]], spot(writer.vars.statement_of(item[1]))))
	for statement in statements_of(writer.function):
		if isinstance(statement, ir.SetTemp) and statement.temp.name in writer.temps:
			found[writer.temps[statement.temp.name]].add((temporary_kind(statement.value), spot(statement)))
		elif isinstance(statement, ir.SetStack) and statement.offset in writer.slots:
			found[writer.slots[statement.offset]].add((f"s{-statement.offset:X}", spot(statement)))
	return found


def read_at(writer):
	"""{the C's name before it was renumbered: where it is read}: an instruction's address, with "call:" before it for
	what a call or a way out takes; ? where it has none."""
	from v60 import ir

	def own(definitions):
		"""Whether they are a variable's, and not the register's the whole program shares (it can have its name)."""
		return bool(definitions) and writer.vars.webs.find(next(iter(definitions))) not in writer.vars.global_roots

	found = defaultdict(set)
	for statement in statements_of(writer.function):
		where = spot(statement) or "?"
		for expression in ir.statement_expressions(statement):
			for node in ir.walk(expression):
				name = None
				if isinstance(node, ir.Reg):
					name = writer.vars.use_name(node) if own(writer.vars.uses.get(id(node))) else None
				elif isinstance(node, ir.Temp):
					name = writer.temps.get(node.name)
				elif isinstance(node, ir.Stack):
					name = writer.slots.get(node.offset)
				if name is not None:
					found[name].add(where)
	for (identity, register), definitions in writer.vars.implicit.items():
		statement = writer.vars.statement_of(identity)
		if statement is not None and own(definitions) and writer.vars.really_reads(statement, register):
			name = writer.vars.implicit_name(statement, register)
			if name is not None:
				found[name].add("call:" + (spot(statement) or "?"))
	return found


def variables_of(entry, writer, emitter, text, registers):
	"""The Variables of a function whose C is 'text'. 'registers': {number: name}."""
	final = getattr(writer, "renumbered", None)
	if final is None:
		raise SystemExit("the writer keeps no renumbered names (emit.py: write() has to keep what renumbered() gives back)")

	def finals(names):
		found = defaultdict(set)
		for name, values in names.items():
			found[final.get(name, name)] |= values
		return found

	sets, reads = finals(set_at(writer, registers)), finals(read_at(writer))
	widths = declared(text)
	found = []

	def add(name, kind, bits, keys=(), why=""):
		# (a pointer with no copy of its own in the C: where the register's value is read)
		through = name[2:] if kind in ("inout", "result") and name[2:] not in widths else name
		where = tuple(sorted(reads.get(through, ())))
		found.append(Variable(name, kind, bits, tuple(keys), where, why))

	def local_key(name):
		"""(the key of a local line for the variable, or None and why there is none)."""
		values = {value for value, _ in sets.get(name, ())}
		spots = {where for _, where in sets.get(name, ())}
		if not spots:
			return None, "nothing sets it by an instruction"
		if None in spots:
			return None, "a value of it has no instruction"
		if len(values) != 1:
			return None, "more than one register, slot or temporary"
		return ("local", values.pop(), frozenset(spots)), ""

	signature = emitter.signatures[entry]
	seen = set()
	for value in emitter.by_value(entry):
		name = emitter.param_name(entry, value)
		seen.add(name)
		if value[0] != "r":
			add(name, "flag", 32, why="a flag")
			continue
		bits = emitter.param_widths.get(entry, {}).get(value[1], 32)
		key, why = local_key(name)
		if key is None and not sets.get(name) or key == ("local", registers[value[1]], frozenset({"entry"})):
			key, why = ("param", registers[value[1]]), ""
		add(name, "param", bits, (key,) if key else (), why)
	for value in emitter.by_pointer(entry):
		name = "p_" + emitter.param_name(entry, value)
		seen.add(name)
		if value[0] != "r":
			add(name, "flag", 32, why="a flag")
			continue
		both = value in signature.params
		keys = [("param", registers[value[1]])] if both else []
		add(name, "inout" if both else "result", 32, keys + [("result", registers[value[1]])])
	for name, bits in widths.items():
		if name in seen:
			continue
		if re.fullmatch(r"(?:zero|negative|overflow|carry|half_carry|subtract)(?:_\d+)?", name):
			add(name, "flag", bits, why="a flag")
		elif name in set(writer.controls.values()):
			add(name, "control", bits, why="a control variable")
		elif re.fullmatch(r"(?:ignored\d*|jump_target)(?:_\d+)?", name):
			add(name, "other", bits, why="the decompiler's own")
		else:
			key, why = local_key(name)
			kind = "local" if key is None or REGISTER.fullmatch(key[1]) else "slot" if SLOT.fullmatch(key[1]) else "temporary"
			if key is not None and not any(form.fullmatch(key[1]) for form in (REGISTER, SLOT, TEMPORARY)):
				key, why = None, f"no line for a {key[1]}"
			add(name, kind if key is not None else "other", bits, (key,) if key else (), why)
	# two variables with the same lines cannot be told apart, and nor can a name two of the C's variables got
	many = Counter(keys for _, _, _, keys, _, _ in found if keys)
	return [variable._replace(keys=(), why="another variable has the same WHERE") if many[variable.keys] > 1
	        else variable for variable in found]


def list_text(found, names):
	"""variables.txt: 'found' ({entry: its Variables}) a variable a line."""
	lines = ["# FUNCTION  KIND  NAME  BITS  LINES  READS  WHY, separated by tabs: the parameters, results and local",
	         "# variables of the C before names.txt names them. LINES: the lines that name it, less the name (an inout",
	         "# needs both, with one name), or - and WHY no line can. READS: where it is read, with call: for what a call",
	         "# or a way out takes"]
	for entry, variables in sorted(found.items()):
		for variable in variables:
			keys = "; ".join(shown(names[entry], key) for key in variable.keys) or "-"
			lines.append("\t".join((names[entry], variable.kind, variable.name, str(variable.bits), keys,
			                        ",".join(variable.reads) or "-", variable.why or "-")))
	return "\n".join(lines) + "\n"


def summary(found):
	"""A line for each kind of variable: how many, how many a line can name, and in how many functions they are."""
	number, nameable, functions = Counter(), Counter(), defaultdict(set)
	for entry, variables in found.items():
		for variable in variables:
			number[variable.kind] += 1
			nameable[variable.kind] += bool(variable.keys)
			functions[variable.kind].add(entry)
	return [f"  {kind:<10} {number[kind]:6} ({nameable[kind]} with a line) in {len(functions[kind])} functions"
	        for kind in ("param", "inout", "result", "local", "slot", "temporary", "flag", "control", "other") if number[kind]]


# ---- putting the names in ----

def words_of(text):
	"""The names of a function's code (not the fields', nor the words of its comments and strings)."""
	return {found.group(0) for found in CODE.finditer(text) if re.match(r"[A-Za-z_]", found.group(0))}


def renamed(text, names):
	"""'text' with each of 'names' ({old: new}) in its code under its new name, all at once."""
	return CODE.sub(lambda found: names.get(found.group(0), found.group(0)), text) if names else text


def header_words(texts):
	"""The macros, types, functions and variables that headers ('texts') declare outside braces and parentheses."""
	found = set()
	for text in texts:
		text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
		text = re.sub(r"extern\s*\"C\"\s*\{", "", text)    # (what is in its braces is outside every other)
		found |= set(re.findall(r"^[ \t]*#[ \t]*define[ \t]+(\w+)", text, re.M))
		outside, depth = "", 0
		for line in text.replace("\\\n", " ").split("\n"):
			if line.lstrip().startswith("#"):
				continue
			for character in line + "\n":
				depth = max(depth - (character in "})"), 0)    # (extern "C"'s own closes nothing)
				outside += character if depth == 0 else ""
				depth += character in "{("
		found |= set(re.findall(r"\b([A-Za-z_]\w*)\s*[(;,=\[]", outside))
	return found


def choose(lines, found, names, texts, taken):
	"""{entry: {a variable's name in the C: its new one}} for the name lines, every one of which has to fit: 'found'
	({entry: its Variables}), 'names' ({entry: the function's name}), 'texts' ({entry: its C}), 'taken' (a name -> True
	where it is something global's). Stops with everything that does not fit."""
	entries = {}
	for entry, name in names.items():
		entries.setdefault(name, []).append(entry)
	wrong, given = [], defaultdict(list)
	for line in lines:
		places = entries.get(line.function, [])
		if len(places) != 1 or places[0] not in found:
			wrong.append(f"{line.where}: {line.function} is no function of the C")
		else:
			given[places[0]].append(line)
	chosen = {}
	for entry, its_lines in sorted(given.items()):
		by_key = {key: variable for variable in found[entry] for key in variable.keys}
		of_variable = defaultdict(dict)
		for line in its_lines:
			variable = by_key.get(line.key)
			if variable is not None:
				of_variable[variable][line.key] = line
				continue
			now = [other for other in found[entry] if any(near(line.key, key) for key in other.keys)]
			unnamed = [other for other in found[entry] if not other.keys and line.key[1] in other.name]
			wrong.append(f"{line.where}: no variable of {line.function} is '{shown(line.function, line.key)}'"
			             + "".join(f"\n    now there is {other.name}: "
			                       + "; ".join(shown(line.function, key) for key in other.keys) for other in now[:4])
			             + "".join(f"\n    {other.name} has no line: {other.why}" for other in unnamed[:4] if not now))
		words = words_of(texts[entry])
		new = {}
		for variable, its in of_variable.items():
			first = next(iter(its.values()))
			missing = [key for key in variable.keys if key not in its]
			if missing:
				wrong.append(f"{first.where}: {variable.name} also needs " + "; ".join(
					shown(first.function, key, first.name) for key in missing))
				continue
			if len({line.name for line in its.values()}) != 1:
				wrong.append(f"{first.where}: {variable.name} is given more than one name: "
				             + ", ".join(sorted({line.name for line in its.values()})))
				continue
			name = "p_" + first.name if variable.kind in ("inout", "result") else first.name
			if taken(first.name) or taken(name):
				wrong.append(f"{first.where}: '{first.name}' is something global's name")
			elif name in words and name != variable.name:
				# (a local that holds a field's value is named after the field already: pos_x; the line that names
				# it so too is no other variable's)
				wrong.append(f"{first.where}: {first.function} already has a '{name}'")
			elif name in new.values():
				wrong.append(f"{first.where}: '{name}' is given to two variables of {first.function}")
			else:
				new[variable.name] = name
		chosen[entry] = new
	if wrong:
		raise SystemExit("\n".join(wrong + [f"{len(wrong)} name lines do not fit: nothing was written with them"]))
	for entry, new in chosen.items():
		# (nothing else may change: the names back give the same text, and each variable was and is there)
		after = renamed(texts[entry], new)
		if renamed(after, {name: old for old, name in new.items()}) != texts[entry] \
				or words_of(after) != {new.get(word, word) for word in words_of(texts[entry])} \
				or not set(new) <= words_of(texts[entry]):
			raise SystemExit(f"{names[entry]}: its names change more than their variables")
	return chosen


def near(key, other):
	"""Whether two keys are for the same register or share an instruction."""
	if key[0] != "local" or other[0] != "local":
		return key[1] == other[1]
	return bool(key[2] & other[2] - {"entry"}) or key[1] == other[1] and "entry" in key[2] & other[2]


# ---- lines that no longer fit (--rekey) ----

def may_be(line_key, key):
	"""Whether 'key', a variable's, may be where the variable of a line with 'line_key' went: near() it, and never
	across what a function takes in and what it sets. A local at entry may be a parameter now, and a parameter a local
	that is set at entry too; a result stays a result."""
	if not near(line_key, key):
		return False
	if line_key[0] == "local":
		return key[0] == "local" or key[0] == "param" and "entry" in line_key[2]
	if line_key[0] == "param":
		return key[0] == "param" or key[0] == "local" and "entry" in key[2]
	return key[0] == "result"


def rekey(lines, found, names):
	"""The name lines for the variables as they are now ('found' and 'names' as choose() takes them). A line with a key
	of no variable goes to the one variable of its register that may_be() it; a line is then given for each key of its
	variable (an inout's param and result, say), if no other line names that variable. Returns (kept, changes, left):
	every line that still stands, each one's replacements where it was; (the old line, the lines in its place) for each
	one re-keyed; and (line, why) for each one left out. Lines of no function of the C are kept as they are."""
	entries = defaultdict(list)
	for entry, name in names.items():
		entries[name].append(entry)
	given = defaultdict(list)    # {entry: its lines}
	for line in lines:
		places = entries.get(line.function, [])
		if len(places) == 1 and places[0] in found:
			given[places[0]].append(line)
	new, why = {}, {}    # {line: the lines in its place}, {line: why it is left out}
	for entry, its_lines in given.items():
		variables = found[entry]
		by_key = {key: number for number, variable in enumerate(variables) for key in variable.keys}
		exact, moved = defaultdict(list), defaultdict(list)    # {variable's number: its lines}
		for line in its_lines:
			if line.key in by_key:
				exact[by_key[line.key]].append(line)
				continue
			close = [number for number, variable in enumerate(variables)
			         if any(may_be(line.key, key) for key in variable.keys)]
			same = [number for number in close if any(key[1] == line.key[1] for key in variables[number].keys)]
			if len(same) == 1:
				moved[same[0]].append(line)
			elif same:
				why[line] = "more than one variable is near it: " + ", ".join(variables[number].name for number in same)
			elif close:
				why[line] = "only variables of another register are near it: " \
				            + ", ".join(variables[number].name for number in close)
			else:
				why[line] = "no variable a line can name is near it (inlined, or kept or passed another way now)"
		for number in sorted(set(exact) | set(moved)):
			variable = variables[number]
			its = exact.get(number, [])
			if its:
				for line in moved.get(number, []):
					why[line] = f"another line names {variable.name}"
				if {line.key for line in its} >= set(variable.keys):
					if len({line.name for line in its}) > 1:
						why.update(dict.fromkeys(its, f"{variable.name} is given more than one name"))
					continue
			else:
				its = moved[number]
			if len(its) > 1:
				why.update(dict.fromkeys(its, f"more than one line goes to {variable.name}: "
				                              + ", ".join(sorted(line.name for line in its))))
			elif any(key[1] != its[0].key[1] for key in variable.keys):
				why[its[0]] = f"{variable.name} has a key of another register"
			else:
				new[its[0]] = [its[0]._replace(key=key) for key in variable.keys]
	kept, changes, left = [], [], []
	for line in lines:
		if line in why:
			left.append((line, why[line]))
			continue
		place = new.get(line, [line])
		kept += place
		if place != [line]:
			changes.append((line, place))
	return kept, changes, left


def choose_rekeyed(lines, found, names, texts, taken):
	"""choose() with the lines re-keyed, and what it refuses of them left out too (a name its function has already
	there, say): (chosen, changes, left), changes and left as rekey() gives them."""
	kept, changes, left = rekey(lines, found, names)
	originals = {line.where: line for line in lines}
	while True:
		try:
			return choose(kept, found, names, texts, taken), changes, left
		except SystemExit as stop:
			refused = {}
			for where, reason in re.findall(r"^([\w.]+:\d+): (.*)$", str(stop), re.M):
				refused.setdefault(where, reason)
			if not any(line.where in refused for line in kept):
				raise
			left += [(originals[where], reason) for where, reason in refused.items()]
			kept = [line for line in kept if line.where not in refused]
			changes = [(old, place) for old, place in changes if old.where not in refused]


def write_rekeyed(folder, symbols, changes, left):
	"""'folder'/rekeyed.txt, which tools/apply_rekeyed.py puts in symbols.txt, and 'folder'/names_left_out.txt. In
	'changes' and 'left' (as rekey() gives them), a line is a Line or a pointer line's words; a pointer line's new ones
	are their text."""
	texts = symbols.read_text(encoding="utf-8").split("\n")
	words = defaultdict(list)    # {a line's words: the numbers of the lines that have them}
	for number, text in enumerate(texts, 1):
		words[tuple(text.partition("#")[0].split())].append(number)

	def numbered(old):
		if isinstance(old, Line):
			return int(old.where.rpartition(":")[2])
		return words[("pointer", *old)].pop(0)

	entries = sorted([(numbered(old), place, None) for old, place in changes]
	                 + [(numbered(old), None, reason) for old, reason in left], key=lambda entry: entry[0])
	rekeyed = [f"# {symbols.name}'s lines re-keyed: where, the line as it was (-) and the lines in its place (+)"]
	out = [f"# {symbols.name}'s lines left out: where, the line and why, separated by tabs"]
	for number, place, reason in entries:
		where = f"{symbols.name}:{number}"
		if place is None:
			out.append("\t".join((where, texts[number - 1], reason)))
			continue
		rekeyed += [where, "- " + texts[number - 1]]
		rekeyed += ["+ " + (shown(line.function, line.key, line.name) if isinstance(line, Line) else line)
		            for line in place]
	(folder / "rekeyed.txt").write_text("\n".join(rekeyed) + "\n", encoding="utf-8", newline="\n")
	(folder / "names_left_out.txt").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
