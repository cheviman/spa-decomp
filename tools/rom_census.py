"""
Name:        rom_census.py
Description: a census of the cartridge's and the BIOS's bytes the program reads as data, by function and by what is
             read, from ngpref --rom-reads, and of the decompiled C's reads by address and by name
Version:     0.1.0
Created:     29-11-2026
Modified:    02-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The reads are ngpref --rom-reads files ("PC FIRST-LAST": the instruction at PC read the bytes FIRST..LAST as data;
the same pair in several files counts once). A PC's function is the decompiled C's entry at or below it
(build/decompiled/entries.txt) by symbols.txt's name; a PC in RAM is the code the program copies there. A byte is the
binary file of assets.txt that holds it, else the data label of symbols.txt at or below it, with its row's kind in
the listing's map (code, data, binclude); in the BIOS, which has no listing, "BIOS". The C's reads are counted per
function: ROM8... and rom_at (a dump), DATA8... and data_at (the index of the assets' pieces), TABLE8... and the
tables' names (rom_ the unnamed ones), and the console's bus.
  py tools/rom_census.py [--reads FILE...] [--map build/asm/cartridge_map.tsv] [--symbols symbols.txt]
                         [--assets assets.txt] [--entries build/decompiled/entries.txt] [--c build/decompiled]
                         [--out docs/rom_census.txt]
"""
import argparse
import bisect
import glob
import os
import re
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = [("ROM", re.compile(r"\bROM(?:8|16|32)S?\(")), ("rom_at", re.compile(r"\brom_at\(")),
            ("DATA", re.compile(r"\bDATA(?:8|16|32)S?\(")), ("data_at", re.compile(r"\bdata_at\(")),
            ("TABLE", re.compile(r"\bTABLE(?:8|16|32)\("))]
ROM_NAME = re.compile(r"\brom_[0-9A-F]{6}\b")
BUS = re.compile(r"\bngp_read(?:8|16|32)\(")
FUNCTION = re.compile(r"^[A-Za-z_][\w \*]*\b(\w+)\([^;]*\)$")


def at(root, path):
	return path if os.path.isabs(path) else os.path.join(root, path)


def read_reads(paths):
	pairs = set()
	for path in paths:
		with open(path, encoding="utf-8") as f:
			for line in f:
				if line.startswith("#") or not line.strip():
					continue
				pc, span = line.split()
				first, last = (int(value, 16) for value in span.split("-"))
				pc = int(pc, 16)
				pairs.update((pc, byte) for byte in range(first, last + 1))
	return pairs


def read_symbols(path):
	"""({address: name} of the code places, sorted [(address, name)] of the data labels)."""
	code, data = {}, []
	with open(path, encoding="latin-1") as f:
		for line in f:
			words = line.partition("#")[0].split()
			if len(words) < 3 or words[0] in ("struct", "field") or not re.fullmatch(r"[0-9A-F]{6}", words[0]):
				continue
			if words[1] in ("func", "code"):
				code.setdefault(int(words[0], 16), words[2])
			elif words[1] == "data":
				data.append((int(words[0], 16), words[2]))
	return code, sorted(data)


def spans(rows):
	"""Sorted (start, end, value) and the starts, for bisect."""
	rows = sorted(rows)
	return rows, [row[0] for row in rows]


def find(table, starts, byte):
	index = bisect.bisect_right(starts, byte) - 1
	if index >= 0 and table[index][0] <= byte < table[index][1]:
		return table[index][2]
	return None


def scan_c(folder):
	"""{function: Counter of the patterns}, and the distinct rom_ names over all files."""
	found, names = {}, set()
	for path in sorted(name for name in glob.glob(os.path.join(folder, "*.c")) if os.path.basename(name) != "table.c"):
		with open(path, encoding="utf-8") as f:
			lines = f.read().splitlines()
		index = 0
		while index < len(lines):
			m = FUNCTION.match(lines[index])
			if not (m and index + 1 < len(lines) and lines[index + 1] == "{"):
				index += 1
				continue
			end = index + 2
			while end < len(lines) and lines[end] != "}":
				end += 1
			body = "\n".join(lines[index + 2:end])
			counts = Counter({name: len(pattern.findall(body)) for name, pattern in PATTERNS})
			own = set(ROM_NAME.findall(body))
			counts["rom_ names"] = len(own)
			names |= own
			counts["bus"] = len(BUS.findall(body))
			found[m.group(1)] = counts
			index = end + 1
	return found, names


def main():
	parser = argparse.ArgumentParser(description="The cartridge's and the BIOS's bytes the program reads as data.")
	parser.add_argument("--reads", nargs="*", default=None)
	parser.add_argument("--map", default="build/asm/cartridge_map.tsv")
	parser.add_argument("--symbols", default="symbols.txt")
	parser.add_argument("--assets", default="assets.txt")
	parser.add_argument("--entries", default="build/decompiled/entries.txt")
	parser.add_argument("--c", default="build/decompiled")
	parser.add_argument("--out", default="docs/rom_census.txt")
	args = parser.parse_args()
	reads = args.reads or sorted(glob.glob(os.path.join(ROOT, "build", "runs", "*.reads")))
	pairs = read_reads([at(ROOT, path) for path in reads])
	code, data_labels = read_symbols(at(ROOT, args.symbols))
	label_starts = [address for address, _ in data_labels]
	rows = []
	with open(at(ROOT, args.map), encoding="utf-8") as f:
		for line in f:
			if not line.startswith("#") and line.strip():
				start, length, kind = line.split("\t")[:3]
				rows.append((int(start, 16), int(start, 16) + int(length), kind))
	rows, row_starts = spans(rows)
	files = []
	with open(at(ROOT, args.assets), encoding="latin-1") as f:
		for line in f:
			words = line.split()
			if len(words) >= 4 and not line.startswith("#"):
				files.append((int(words[0], 16), int(words[0], 16) + int(words[1]), f"{words[2]} ({words[3]})"))
	files, file_starts = spans(files)
	with open(at(ROOT, args.entries), encoding="ascii") as f:
		entries = sorted(int(line, 16) for line in f if line.strip())

	def function_of(pc):
		if pc < 0x10000:
			return f"(RAM {pc:04X})", pc
		index = bisect.bisect_right(entries, pc) - 1
		if index < 0:
			return f"(before {entries[0]:06X})", pc
		entry = entries[index]
		return code.get(entry, f"sub_{entry:06X}"), entry

	def what(byte):
		if byte >= 0xFF0000:
			return "BIOS"
		found = find(files, file_starts, byte)
		if found:
			return found
		index = bisect.bisect_right(label_starts, byte) - 1
		return data_labels[index][1] if index >= 0 else f"{byte:06X}"

	by_function = defaultdict(lambda: [set(), set(), Counter()])    # PCs, bytes, things
	by_what = defaultdict(lambda: [set(), set(), set()])             # bytes, kinds, functions
	what_cache, code_bytes = {}, defaultdict(set)
	for pc, byte in pairs:
		name, entry = function_of(pc)
		thing = what_cache.get(byte)
		if thing is None:
			thing = what_cache[byte] = what(byte)
		kind = "BIOS" if byte >= 0xFF0000 else (find(rows, row_starts, byte) or "outside")
		by_function[(name, entry)][0].add(pc)
		by_function[(name, entry)][1].add(byte)
		by_function[(name, entry)][2][thing] += 1
		by_what[thing][0].add(byte)
		by_what[thing][1].add(kind)
		by_what[thing][2].add(name)
		if kind == "code":
			code_bytes[pc].add(byte)
	lines = ["# rom_census.py: the cartridge's and the BIOS's bytes the program reads as data",
	         "# reads: " + ", ".join(os.path.relpath(at(ROOT, path), ROOT).replace("\\", "/") for path in reads),
	         f"# map {args.map}, symbols {args.symbols}, assets {args.assets}, entries {args.entries}, C {args.c}", ""]
	all_bytes = {byte for _, byte in pairs}
	lines.append(f"total: {len(all_bytes)} bytes read by {len({pc for pc, _ in pairs})} instructions in "
	             f"{len(by_function)} functions")
	lines.append(f"of them in the BIOS: {sum(1 for byte in all_bytes if byte >= 0xFF0000)}")
	lines.append(f"code bytes read: {sum(len(found) for found in code_bytes.values())}")
	for pc, found in sorted(code_bytes.items()):
		lines.append(f"  {min(found):06X}-{max(found):06X} by {pc:06X}")
	lines += ["", "== by function (name, entry, instructions, bytes: what, bytes)"]
	for (name, entry), (pcs, found, things) in sorted(by_function.items(), key=lambda item: -len(item[1][1])):
		listed = ", ".join(f"{thing}:{count}" for thing, count in things.most_common(12))
		more = f", +{len(things) - 12} more" if len(things) > 12 else ""
		lines.append(f"{name:24} {entry:06X} {len(pcs):4} {len(found):7}  {listed}{more}")
	lines += ["", "== by what is read (bytes, kinds, functions)"]
	for thing, (found, kinds, names) in sorted(by_what.items(), key=lambda item: -len(item[1][0])):
		listed = ", ".join(sorted(names)[:8]) + (f", +{len(names) - 8} more" if len(names) > 8 else "")
		lines.append(f"{len(found):7}  {thing:44} {'/'.join(sorted(kinds)):16} {listed}")
	found, names = scan_c(at(ROOT, args.c))
	lines += ["", "== the C's reads by address and by name (function: counts)"]
	keys = [name for name, _ in PATTERNS] + ["rom_ names"]
	for function, counts in sorted(found.items(), key=lambda item: -sum(item[1][key] for key in keys)):
		if sum(counts[key] for key in keys):
			lines.append(f"{function:24} " + ", ".join(f"{key} {counts[key]}" for key in keys if counts[key]))
	totals = Counter()
	for counts in found.values():
		totals.update(counts)
	lines.append(f"C totals: ROM {totals['ROM']}, rom_at {totals['rom_at']}, DATA {totals['DATA']}, data_at "
	             f"{totals['data_at']}, TABLE {totals['TABLE']}, rom_ names {len(names)} (distinct over all files), "
	             f"bus {totals['bus']}")
	out = at(ROOT, args.out)
	os.makedirs(os.path.dirname(out), exist_ok=True)
	with open(out, "w", encoding="utf-8", newline="\n") as f:
		f.write("\n".join(lines) + "\n")
	print(lines[4])
	print(lines[-1])


if __name__ == "__main__":
	main()
