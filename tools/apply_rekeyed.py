"""
Name:        apply_rekeyed.py
Description: puts in names.txt and symbols.txt the lines a generation with decompile_program.py --rekey re-keyed
Version:     0.3.0
Created:     14-12-2026
Modified:    14-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
Each line listed (OUT/rekeyed.txt, by its place in symbols.txt) is replaced by its new ones, where it is, its comment
kept on each of them (a line with no new one goes, and its comment stays as a line of its own). names.txt is where
symbols.txt's name and pointer lines come from (tools/listing_map.py), so it gets the same change, each line found
there by its words, with its comment there. Every line has to be the old one still, in both: if one is not, neither
file is written. The lines left out (OUT/names_left_out.txt) are not touched, or with --left-out comment are made
comments where they are, with why, so that a batch's generation runs with them and they stay to be read again.
  py tools/apply_rekeyed.py OUT [--symbols symbols.txt] [--names names.txt] [--left-out keep|comment]
--names: by default the names.txt beside symbols.txt; - for none (a symbols file of another name needs one of the two).
"""
import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WHERE = re.compile(r"[\w.]+:(\d+)")


def read_rekeyed(path):
	"""rekeyed.txt as [(the line's number, the line as it was, [the lines in its place])]."""
	found = []
	for at, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
		if not text or text.startswith("#"):
			continue
		where = WHERE.fullmatch(text)
		if where:
			found.append((int(where.group(1)), None, []))
		elif text.startswith("- ") and found and found[-1][1] is None:
			found[-1] = (found[-1][0], text[2:], found[-1][2])
		elif text.startswith("+ ") and found and found[-1][1] is not None:
			found[-1][2].append(text[2:])
		else:
			raise SystemExit(f"{path}:{at}: expected a line's place, '- ' and the line as it was, or '+ ' and a new one")
	if any(old is None for _, old, _ in found) or len({number for number, _, _ in found}) != len(found):
		raise SystemExit(f"{path}: a place with no old line, or listed twice")
	return found


def read_left_out(path, out):
	"""names_left_out.txt as read_rekeyed()'s entries, each line in place of itself as a comment, with why."""
	found = []
	for at, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
		if not text or text.startswith("#"):
			continue
		parts = text.split("\t")
		where = WHERE.fullmatch(parts[0])
		if len(parts) != 3 or where is None:
			raise SystemExit(f"{path}:{at}: expected the line's place, the line and why, separated by tabs")
		code = parts[1].partition("#")[0].rstrip()
		found.append((int(where.group(1)), parts[1], [f"# {code}   [left out, {out}: {parts[2]}]"]))
	return found


def with_comment(new, old):
	"""'new' with the comment of the line 'old', after the spaces it had."""
	code, mark, comment = old.partition("#")
	return new + (code[len(code.rstrip()):] or "  ") + mark + comment if mark else new


def words(line):
	"""A line's words, less its comment."""
	return tuple(line.partition("#")[0].split())


def in_names(text, entries, name):
	"""'entries' (symbols.txt's) with the numbers and the lines of names.txt's 'text', where a line has the same words."""
	lines = [line.removesuffix("\r") for line in text.split("\n")]
	found = defaultdict(list)    # {a line's words: the numbers of the lines that have them}
	for number, line in enumerate(lines, 1):
		found[words(line)].append(number)
	wanted = Counter(words(old) for _, old, _ in entries)
	wrong = [f"{name}: {len(found.get(one, ()))} lines where {count} has to be: {' '.join(one)}"
	         for one, count in wanted.items() if len(found.get(one, ())) != count]
	if wrong:
		raise SystemExit("\n".join(wrong + [f"{len(wrong)} lines differ: nothing was written"]))
	places = []
	for _, old, new in sorted(entries):
		number = found[words(old)].pop(0)
		places.append((number, lines[number - 1], new))
	return places


def applied(text, entries, name):
	"""'text' with the entries of read_rekeyed() applied; 'name' is the file's, for what does not fit."""
	lines = text.split("\n")
	ends = "\r" if lines and lines[0].endswith("\r") else ""
	wrong = []
	for number, old, _ in entries:
		now = lines[number - 1].removesuffix("\r") if number <= len(lines) else None
		if now != old:
			wrong.append(f"{name}:{number}: is not the line that was re-keyed:\n    then: {old}\n    now:  {now}")
	if wrong:
		raise SystemExit("\n".join(wrong + [f"{len(wrong)} lines differ: nothing was written"]))
	# (from the last one: the numbers of those before it stay)
	for number, old, new in sorted(entries, reverse=True):
		if new:
			place = [with_comment(line, old) for line in new]
		else:
			place = [old[old.index("#"):]] if "#" in old else []
		lines[number - 1:number] = [line + ends for line in place]
	return "\n".join(lines)


def main():
	parser = argparse.ArgumentParser(description="Puts a generation's re-keyed lines in names.txt and symbols.txt.")
	parser.add_argument("out", help="the folder of a generation with --rekey")
	parser.add_argument("--symbols", default=str(ROOT / "symbols.txt"), help="the symbols file to change")
	parser.add_argument("--names", help="the names file to change (default: names.txt beside symbols.txt; -: none)")
	parser.add_argument("--left-out", choices=("keep", "comment"), default="keep",
	                    help="the lines left out: as they are, or made comments with why")
	args = parser.parse_args()
	symbols = Path(args.symbols)
	# (a copy under another name is a trial: it must not change the names.txt beside it unasked)
	if args.names is None and symbols.name != "symbols.txt":
		parser.error(f"{symbols.name} is not symbols.txt: give --names FILE, or --names - for none")
	entries = read_rekeyed(Path(args.out) / "rekeyed.txt")
	if args.left_out == "comment":
		left = read_left_out(Path(args.out) / "names_left_out.txt", Path(args.out).name)
		if {number for number, _, _ in left} & {number for number, _, _ in entries}:
			raise SystemExit("a line is both re-keyed and left out")
		entries += left
	text = symbols.read_bytes().decode("utf-8")
	changed = [(symbols, applied(text, entries, symbols.name))]
	if args.names != "-":
		names = Path(args.names) if args.names else symbols.with_name("names.txt")
		text = names.read_bytes().decode("utf-8")
		changed.append((names, applied(text, in_names(text, entries, names.name), names.name)))
	# (both are worked out before either is written)
	for path, text in changed:
		path.write_bytes(text.encode("utf-8"))
		print(f"{path.name}: {len(entries)} lines re-keyed into {sum(len(new) for _, _, new in entries)}")


if __name__ == "__main__":
	main()
