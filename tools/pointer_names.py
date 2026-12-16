"""
Name:        pointer_names.py
Description: a pointer to a record of the RAM that is still named after a register takes the record's name (round 7)
Version:     0.1.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The generator runs it right after the names pass (tools/decompile_program.py, POINTER_NAMES). tools/ram_records.py types
a parameter or a local that holds a record's address as `struct S *`, and the names pass names the values by what the
code does with them; one that the code only reads fields through (`xiy->PalID`, `xwa0->MapAddr`) is left as the
register. Here it takes the record's name in snake case (struct PalSlot *pal_slot, struct LevelCur *level_cur), in the
function and in its prototype, where no other name of the function, or of the program's own (a macro, a function, a
variable, a type: not a parameter or a field), is that already. Which object a `struct Object *` is, the record's name
does not say: one set to an object at a fixed address takes that object's name (`xiy = PLAYER_OBJECT;` -> player),
and one whose address a call fills (`AddObjToGblList(..., &xiy)`) the name the callee's prototype gives what it hands
back (`struct Object **p_child` -> child).

Usage: py -B tools/pointer_names.py C_DIR      (changes C_DIR in place)
"""
import re
import sys
from pathlib import Path

REGISTER = r"(?:x?(?:wa|bc|de|hl)[0-3]|x(?:ix|iy|iz))(?:_\d+)?"
# the records whose name says what a pointer to one is (not the objects: struct Object)
SKIP = {"Object"}
# the objects at a fixed address, by the name a pointer set to one takes
FIXED = {"PLAYER_OBJECT": "player", "POWERUP_OBJECT": "power_up", "GLOBAL_OBJECT": "global_obj",
         "ROOT_OBJECT": "root_obj", "NO_OBJECT": "no_obj"}
HEAD = re.compile(r"^(\w[\w *]*?)\b(\w+)\((.*)\)$")


def snake(name):
	return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).lower()


def split_top(text):
	"""The arguments of a call or the parameters of a prototype: TEXT split at its top-level commas."""
	parts, depth, start = [], 0, 0
	for at, char in enumerate(text):
		depth += char in "([" and 1 or char in ")]" and -1 or 0
		if char == "," and depth == 0:
			parts.append(text[start:at].strip())
			start = at + 1
	parts.append(text[start:].strip())
	return parts


def own_names(header):
	"""The program's own names in program.h: macros, functions, variables and types, not parameters or fields."""
	names = set(re.findall(r"^#define (\w+)", header, re.M))
	names |= set(re.findall(r"\b(?:struct|union|enum) (\w+)", header))
	names |= set(re.findall(r"^typedef\b[^;]*?\b(\w+)(?:\[[^]]*\])?;", header, re.M))
	names |= set(re.findall(r"^extern\b[^;(]*?\b(\w+)(?:\[[^]]*\])*;", header, re.M))
	names |= {found.group(2) for line in header.split("\n") if line.endswith(");")
	          for found in [HEAD.match(line.rstrip(";"))] if found}
	return names


def parameter_names(header):
	"""Each prototype's parameters' names, in order, by function."""
	params = {}
	for line in header.split("\n"):
		found = HEAD.match(line.rstrip(";")) if line.endswith(");") else None
		if found:
			params[found.group(2)] = [re.findall(r"\w+", part)[-1] if re.findall(r"\w+", part) else ""
			                          for part in split_top(found.group(3))]
	return params


def declared(params, body):
	"""The (struct, register) of each parameter and local declared `struct S *REGISTER`, every declarator of a line."""
	found = [re.fullmatch(rf"struct (\w+) \*({REGISTER})", part).groups() for part in split_top(params)
	         if re.fullmatch(rf"struct (\w+) \*({REGISTER})", part)]
	for line in body:
		local = re.fullmatch(r"\t(?:static )?struct (\w+) (\*.*);", line)
		if not local:
			continue
		for part in split_top(local.group(2)):
			register = re.match(rf"\*({REGISTER})(?: = .*)?$", part)
			if register:
				found.append((local.group(1), register.group(1)))
	return found


def object_name(register, text, params):
	"""The name of a `struct Object *` still named after a register, from what it is set to; None if nothing says."""
	fixed = {FIXED[found] for found in re.findall(rf"(?<![\w.>]){register} = (\w+_OBJECT);", text) if found in FIXED}
	if len(fixed) == 1:
		return fixed.pop()
	handed = set()
	for found in re.finditer(rf"\b(\w+)\(([^;]*?&{register}\b[^;]*)\);", text):
		callee, args = found.group(1), split_top(found.group(2))
		for at, arg in enumerate(args):
			if arg == f"&{register}" and at < len(params.get(callee, [])) and params[callee][at].startswith("p_"):
				handed.add(params[callee][at][2:])
	return handed.pop() if len(handed) == 1 else None


def apply(out):
	out = Path(out)
	header_path = out / "program.h"
	header = header_path.read_text(encoding="utf-8")
	taken_globally = own_names(header)
	params = parameter_names(header)
	renamed = {}
	count = 0
	for path in sorted(out.glob("*.c")):
		if path.name in ("ram.c", "ram_image.c"):
			continue
		lines = path.read_text(encoding="ascii").split("\n")
		changed = False
		index = 0
		while index < len(lines):
			found = HEAD.match(lines[index]) if index + 1 < len(lines) and lines[index + 1] == "{" else None
			if not found:
				index += 1
				continue
			end = lines.index("}", index)
			text = "\n".join(lines[index:end + 1])
			names = set(re.findall(r"\b[A-Za-z_]\w*\b", text))
			changes = {}
			for struct, register in declared(found.group(3), lines[index + 2:end]):
				if register in changes:
					continue
				new = object_name(register, text, params) if struct in SKIP else snake(struct)
				if not new or new in names or new in taken_globally or new in changes.values():
					continue
				changes[register] = new
			if changes:
				pattern = re.compile(r"(?<![\w.>])(" + "|".join(sorted(changes, key=len, reverse=True)) + r")\b")
				lines[index:end + 1] = [pattern.sub(lambda m: changes[m.group(1)], line) for line in lines[index:end + 1]]
				renamed[found.group(2)] = changes
				count += len(changes)
				changed = True
			index = end + 1
		if changed:
			path.write_text("\n".join(lines), encoding="ascii", newline="\n")
	# the prototypes in program.h
	lines = header.split("\n")
	for at, line in enumerate(lines):
		found = HEAD.match(line.rstrip(";")) if line.endswith(");") else None
		if found and found.group(2) in renamed:
			changes = renamed[found.group(2)]
			params = re.sub(r"(?<![\w.>])(" + "|".join(changes) + r")\b", lambda m: changes[m.group(1)], found.group(3))
			lines[at] = f"{found.group(1)}{found.group(2)}({params});"
	header_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
	return f"{count} pointers to a record or an object named after it, in {len(renamed)} functions"


if __name__ == "__main__":
	if len(sys.argv) != 2:
		raise SystemExit(__doc__)
	print(apply(sys.argv[1]))
