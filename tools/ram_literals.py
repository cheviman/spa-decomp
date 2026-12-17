"""
Name:        ram_literals.py
Description: the hex numbers 4000-6FFF of the game's C, each one what it is (the rest of batch 10 of the typed C,
             docs/notes-typed-c.md): tools/ram_literals.txt says, for each number of each file, whether it is a value or a
             RAM address
Version:     0.1.1
Created:     15-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The C of the game writes some numbers of 4000h-6FFFh: the sprites' frames, the angles, a time limit, an offset of the video
memory, and a few addresses of the work RAM that the decompiler could not name (the object pool, the start of the save
area). Seen by tools/ram_variables.py and tools/ram_records.py every one of them looks like an address, and keeps the
variable that is there in the RAM (a "number" reason in ram_variables.txt). tools/ram_literals.txt says what each is:

  value   not an address. The passes that look for addresses blank it (blank), and the C keeps the number
  => TEXT an address: apply writes TEXT in its place, a name's address (NAME_ADDRESS, which tools/ram_addresses.py then
          writes as the storage's) or an expression of one
  gone    a number that goes with a loop that tools/ram_variables.py takes away (the fills of the RAM)

check(OUT) counts the numbers that the table does not have: the generation prints it, and the check of the whole wants 0.

Usage: py -B tools/ram_literals.py C_DIR [--apply]
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "tools" / "ram_literals.txt"
OWN_FILES = ("ram.c", "ram_image.c")
POCKET_SIDE = ("pocket_", "bios", "table")
NUMBER = re.compile(r"\b0x0*([4-6][0-9A-F]{3})u?\b")
POOL = "#define OBJECT_POOL OBJECT(0x4066u)"


def is_game(path):
	return not path.name.startswith(POCKET_SIDE) and path.name not in OWN_FILES


def read(path=TABLE):
	"""{(file, NUMBER): (kind, text)} of the table: kind is 'value', 'address' or 'gone'"""
	found = {}
	for line in Path(path).read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split(None, 3)
		if not words:
			continue
		if len(words) < 3 or not re.fullmatch(r"[0-9A-F]{4}", words[1]):
			raise SystemExit(f"ram_literals: cannot read {line!r}")
		kind = words[2]
		if kind == "=>":
			if len(words) < 4:
				raise SystemExit(f"ram_literals: no text after => in {line!r}")
			found[(words[0], words[1])] = ("address", words[3].strip())
		elif kind in ("value", "gone"):
			found[(words[0], words[1])] = (kind, "")
		else:
			raise SystemExit(f"ram_literals: {line!r}: the class is value, gone or => TEXT")
	return found


def blank(name, text, table=None):
	"""The text of the file 'name' with the numbers that are values taken out (a 0u), for the passes that look at addresses"""
	table = table or read()
	numbers = {number for (file, number), (kind, _) in table.items() if file == name and kind in ("value", "gone")}
	if not numbers:
		return text
	return NUMBER.sub(lambda match: "0u" if match[1] in numbers else match[0], text)


def apply(out):
	"""The addresses of the table written as what they are, in OUT's game files; a line of what it did"""
	out = Path(out)
	table = read()
	done = 0
	for path in sorted(out.glob("*.c")):
		if not is_game(path):
			continue
		text = path.read_text(encoding="ascii")
		first = text
		for (file, number), (kind, replacement) in table.items():
			if file != path.name or kind != "address":
				continue
			# (OBJECT(number) is the object there: the pointer, where the replacement is an object's number)
			pointer = re.fullmatch(r"obj_addr\((\w+)\)", replacement)
			if pointer:
				text, found = re.subn(rf"\bOBJECT\(0x0*{number}u\)", pointer[1], text)
				done += found
			text, found = re.subn(rf"\b0x0*{number}u?\b", lambda _: replacement, text)
			done += found
		if text != first:
			path.write_text(text, encoding="ascii", newline="\n")
	header_path = out / "program.h"
	header = header_path.read_text(encoding="ascii")
	if "OBJECT_POOL" not in header:
		note = "/* The thirty records the free list holds, after the named objects (InitObjList links them) */\n"
		header = header.replace("\n#endif\n", f"\n{note}{POOL}\n\n#endif\n", 1)
		header_path.write_text(header, encoding="ascii", newline="\n")
	return f"{done} addresses written as what they are"


def tidy(out):
	"""An object's number turned back into its pointer (object_pointers wraps the number this wrote) as the pointer"""
	done = 0
	for path in sorted(Path(out).glob("*.c")):
		if not is_game(path):
			continue
		text, found = re.subn(r"\bOBJECT\(obj_addr\((OBJECT_POOL|ROOT_OBJECT)\)\)", r"\1", path.read_text(encoding="ascii"))
		if found:
			path.write_text(text, encoding="ascii", newline="\n")
			done += found
	return f"{done} object numbers written as their pointer"


def check(out):
	"""(numbers in the game's files that the table does not have, those it has that are not there): lists of (file, number)"""
	table = read()
	missing, absent, seen = [], [], set()
	for path in sorted(Path(out).glob("*.c")):
		if not is_game(path):
			continue
		for number in sorted(set(NUMBER.findall(path.read_text(encoding="ascii")))):
			seen.add((path.name, number))
			if (path.name, number) not in table:
				missing.append((path.name, number))
	for key, (kind, _) in table.items():
		# (an address that is written as a name, and the numbers of a loop that is gone, are not in the C any more)
		if kind == "value" and key not in seen and is_game(Path(key[0])):
			absent.append(key)
	return missing, absent


def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("out")
	parser.add_argument("--apply", action="store_true")
	args = parser.parse_args()
	if args.apply:
		print(apply(args.out))
	missing, absent = check(args.out)
	print(f"{len(missing)} numbers of 4000-6FFF that the table does not have; {len(absent)} values it has that are not there")
	for file, number in missing:
		print(f"  {file} {number}")
	for file, number in absent:
		print(f"  gone: {file} {number}")
	sys.exit(1 if missing else 0)


if __name__ == "__main__":
	main()
