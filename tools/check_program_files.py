"""
Name:        check_program_files.py
Description: tools/program_files.py's rule on a decompiled C that is already written: where each function would go,
             and, with --compare, that a C cut by theme has every function of another, byte for byte
Version:     0.1.0
Created:     02-12-2026
Modified:    02-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
  py tools/check_program_files.py C_FOLDER [--list]
reads the functions of C_FOLDER's files (each .c but table.c, with its entries.txt: their addresses in order) and
applies the rule to them: every function in exactly one file, the count of each file and of each rule, the functions
named by no theme (DEFAULT) and the unnamed ones that went with the function before them. --list prints every
function with its file.
  py tools/check_program_files.py C_FOLDER --compare OTHER_FOLDER
also takes OTHER_FOLDER's functions (a generation of the same program, cut another way) and says whether each
function's text is the same in both, and whether OTHER_FOLDER's functions are each in the file the rule gives.
It exits 1 if something is not as it should be.
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import program_files  # noqa: E402

# a function's first line: the line before a "{" at the start of a line, not a comment's, a declaration's or a
# preprocessor's
DEFINITION = re.compile(r"^[A-Za-z_][\w \*]*?\b([A-Za-z_]\w*)\(([^;]*)\)\s*$")


def functions(folder):
	"""{name: (file, text)}: each function of the folder's .c files but table.c, its text from the line after the
	previous function's last "}" (or after the file's #include) up to its own, with the blank lines around it taken
	away; and [names] in the order of the files' names and their places in them."""
	found, order = {}, []
	for path in sorted(Path(folder).glob("*.c")):
		if not program_files.is_program_source(path):
			continue
		lines = path.read_text(encoding="ascii").replace("\r\n", "\n").split("\n")
		start = next(index for index, line in enumerate(lines) if line.startswith("#include")) + 1
		name = None
		for index, line in enumerate(lines):
			if index < start:
				continue
			if name is None and index + 1 < len(lines) and lines[index + 1] == "{" and not line.startswith(
					(" ", "\t", "/", "*", "#")):
				match = DEFINITION.match(line)
				if match is None:
					raise SystemExit(f"{path.name}:{index + 1}: a function's first line that is not read: {line}")
				name = match.group(1)
			elif name is not None and line == "}":
				if name in found:
					raise SystemExit(f"{name} is in {found[name][0]} and in {path.name}")
				found[name] = (path.stem, "\n".join(lines[start:index + 1]).strip("\n"))
				order.append(name)
				name, start = None, index + 1
	return found, order


def main():
	parser = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
	parser.add_argument("folder", help="a decompiled C's folder (its .c files and entries.txt)")
	parser.add_argument("--compare", help="another generation's folder, cut by theme")
	parser.add_argument("--list", action="store_true", help="every function with its file")
	args = parser.parse_args()
	found, order = functions(args.folder)
	entries = [int(line, 16) for line in (Path(args.folder) / "entries.txt").read_text().split()]
	if len(entries) != len(order):
		raise SystemExit(f"{len(order)} functions in the C and {len(entries)} in entries.txt")
	# the files of a generation cut in parts are in the order of the addresses: the n-th function is the n-th entry
	names = dict(zip(sorted(entries), order))
	themes = program_files.placed(entries, names)
	faults = 0
	placed = Counter(path for path, _ in themes.values())
	if sum(placed.values()) != len(names) or len(set(names.values())) != len(names):
		print(f"FAULT: {len(names)} functions, {sum(placed.values())} placed, {len(set(names.values()))} names")
		faults += 1
	sizes = Counter()
	for entry, (path, _) in themes.items():
		sizes[path] += len(found[names[entry]][1]) + 1
	descriptions = {path: description for path, description, _, _ in program_files.THEMES} | program_files.POCKET_FILES
	print(f"{len(names)} functions in {len(placed)} files (each in exactly one: "
	      f"{'yes' if sum(placed.values()) == len(names) else 'no'})")
	print(f"{'file':28} {'functions':>9} {'KB':>6}  description")
	for path in sorted(placed):
		print(f"{path + '.c':28} {placed[path]:9} {sizes[path] / 1024:6.0f}  "
		      f"{descriptions.get(path, 'the functions no theme claims')[:70]}")
	rules = Counter(how for _, how in themes.values())
	print("by rule: " + ", ".join(f"{rules[how]} by {how}" for how in ("name", "address", "before", "default")))
	for how, title in (("default", f"in {program_files.DEFAULT}.c (no prefix, no range)"),
	                   ("before", "unnamed, with the function before them")):
		listed = [entry for entry, (_, rule) in sorted(themes.items()) if rule == how]
		print(f"{title}: {len(listed)}")
		for entry in listed:
			print(f"  {entry:06X} {names[entry]:20} -> {themes[entry][0]}.c")
	if args.list:
		for entry, (path, how) in sorted(themes.items()):
			print(f"{entry:06X} {names[entry]:20} {path}.c ({how})")
	if args.compare:
		other, _ = functions(args.compare)
		by_name = {name: entry for entry, name in names.items()}
		missing = sorted(set(found) - set(other))
		extra = sorted(set(other) - set(found))
		changed = sorted(name for name in set(found) & set(other) if found[name][1] != other[name][1])
		moved = sorted(name for name in set(found) & set(other) if other[name][0] != themes[by_name[name]][0])
		print(f"compared with {args.compare}: {len(set(found) & set(other))} functions in both, {len(missing)} only "
		      f"here, {len(extra)} only there, {len(changed)} with another text, {len(moved)} not in their file")
		for title, listed in (("only here", missing), ("only there", extra), ("another text", changed),
		                      ("not in their file", moved)):
			for name in listed[:20]:
				print(f"  {title}: {name}")
		faults += bool(missing or extra or changed or moved)
	return 1 if faults else 0


if __name__ == "__main__":
	sys.exit(main())
