"""
Name:        scenario_coverage.py
Description: what the scenarios' traces start and run, function by function, and what is left by how the game
             gets to it; whether each new scenario reached what its script says; and the instructions that have no
             way in that can be seen
Version:     0.4.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The instructions are the listing's (tools/listing_coverage.py reads it and the traces, ngpref --trace's). A function
starts at each "func" line of symbols.txt. The report with --entries (the C's entries.txt) takes only the addresses in
that file, and symbols.txt only gives their names: sub_ and the address for one with none there, and one that is only
in symbols.txt is no function of that C. Its instructions are the listing's from there up to the next function, so a
function that nothing starts can still have code that another one jumps into. A function is started when a trace
has its first address. The BIOS's functions are counted, but the listing has none of their instructions.

  py tools/scenario_coverage.py report [--entries FILE] [--left FILE] TRACE [TRACE ...]
      The functions started and the instructions run, and what is left by group. --left writes it function by
      function. It exits with 1 when a function with something left is in no group. One with no name in symbols.txt
      (only in --entries) that no group takes is in the group of the named one before it, as a new one is usually cut
      out of it. That is a guess: the report says how many there are, and --left marks each one with "before".
  py tools/scenario_coverage.py check SCRIPT=TRACE [SCRIPT=TRACE ...]
      Each script's lines "# must reach: NAME or ADDRESS ..." (a function's name in symbols.txt, or the address of an
      instruction) against its own trace, and the same for "# must not reach:", which none of them may be in. It exits
      with 1 when one is missing, or is there and must not, and with 2 when a script has no "must reach" line, names
      something that is not there, or has one in both. Its "# may reach:" lines are only reported. A trace has no order
      or times: "must not" is never, in the whole run.
  py tools/scenario_coverage.py no-way --out FILE TRACE [TRACE ...]
      Writes the stretches of instructions with no way in that can be seen, from the cartridge and the listing: from
      what the traces ran, it follows each instruction to the next one (unless it always leaves), to where it
      branches, jumps or calls, and to each address that it holds or names. Every address in the data that is the start
      of an instruction, or that a line of data names, is taken as reachable, whoever reads it. What is left can only be
      reached by an address that is worked out in another way: that is not seen, so it is not proof on its own. The
      file's lines that start with "computed" are those, found by hand: they are kept when the file is written again.

tests/coverage/groups.txt has the groups, in order: a line "group KEY WHO: what it is", and then lines of regular
expressions (the whole name) or ranges of addresses (3E5AE1-3E5F8F). The first group that matches a function has it.
WHO is who can get there. A group whose WHO is "started" only takes functions that are started, so it cannot hide one
that is not. tests/coverage/no_way.txt is what no-way writes. It has addresses and labels, no bytes.
"""
import argparse
import bisect
import collections
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import listing_coverage as listing  # noqa: E402

BIOS = range(0xFF0000, 0x1000000)
FUNCTION = re.compile(r"^([0-9A-F]{6})\s+func\s+(\w+)")
GROUP = re.compile(r"^group\s+(\S+)\s+(\S+):\s*(.*)$")
RANGE = re.compile(r"^([0-9A-F]{6})-([0-9A-F]{6})$")
REACH = re.compile(r"^#\s*(must not|must|may) reach:\s*(.*)$")


def read_functions(symbols, entries, only=False):
	"""{address: name} of symbols.txt's functions and of the addresses in 'entries' (a file, or None). With 'only', and
	a file, of the addresses in it alone."""
	found = {}
	for line in Path(symbols).read_text(encoding="utf-8").splitlines():
		match = FUNCTION.match(line)
		if match:
			found[int(match.group(1), 16)] = match.group(2)
	if entries:
		addresses = [int(word, 16) for word in Path(entries).read_text(encoding="ascii").split()]
		if only:
			found = {address: found[address] for address in addresses if address in found}
		for address in addresses:
			found.setdefault(address, f"sub_{address:06X}")
	return {address: name for address, name in found.items() if address in listing.CARTRIDGE or address in BIOS}


def read_trace(path):
	"""The addresses that a trace has, the BIOS's too."""
	found = set()
	with open(path, encoding="latin-1") as trace:
		for line in trace:
			line = line.strip()
			if line and not line.startswith("#"):
				found.add(int(line, 16))
	return found


def read_groups(path):
	"""[(key, who, what, [regular expressions], [(first, last)])] in the file's order."""
	groups = []
	for number, line in enumerate(Path(path).read_text(encoding="ascii").splitlines(), 1):
		line = line.strip()
		if not line or line.startswith("#"):
			continue
		match = GROUP.match(line)
		if match:
			groups.append((match.group(1), match.group(2), match.group(3), [], []))
			continue
		if not groups:
			raise SystemExit(f"{path}, line {number}: it comes before any group")
		for word in line.split():
			span = RANGE.match(word)
			if span:
				groups[-1][4].append((int(span.group(1), 16), int(span.group(2), 16)))
			else:
				groups[-1][3].append(re.compile(word))
	keys = [group[0] for group in groups]
	if len(set(keys)) != len(keys):
		raise SystemExit(f"{path}: a group is there twice")
	return groups


def group_of(groups, address, name, started):
	for group in groups:
		if group[1] == "started" and not started:
			continue
		if any(expression.fullmatch(name) for expression in group[3]) \
				or any(first <= address <= last for first, last in group[4]):
			return group[0]
	return None


def read_no_way(path):
	"""([(first, last, kind)] of the file's stretches, its lines that start with "computed")."""
	stretches, computed = [], []
	if path and Path(path).exists():
		for line in Path(path).read_text(encoding="ascii").splitlines():
			words = line.split()
			if not words or words[0].startswith("#"):
				continue
			if words[0] == "computed":
				computed.append(line)
				stretches.append((int(words[1], 16), int(words[2], 16), "computed"))
			else:
				stretches.append((int(words[0], 16), int(words[1], 16), "no way"))
	return stretches, computed


class Regions:
	"""The listing's instructions, by the function whose region each one is in."""
	def __init__(self, instructions, functions):
		self.starts = sorted(functions)
		self.functions = functions
		self.of = {}
		self.members = collections.defaultdict(list)
		for instruction in instructions:
			start = self.function_at(instruction.address)
			self.of[instruction.address] = start
			self.members[start].append(instruction.address)

	def function_at(self, address):
		place = bisect.bisect_right(self.starts, address) - 1
		return self.starts[place] if place >= 0 else None


def report(args):
	instructions, _, _ = listing.parse_listing(args.listing)
	functions = read_functions(args.symbols, args.entries, only=True)
	named = read_functions(args.symbols, None)
	named_starts = sorted(named)
	regions = Regions(instructions, functions)
	ran = set()
	for path in args.traces:
		ran |= read_trace(path)
	stretches, _ = read_no_way(args.no_way)
	kinds = {}
	for first, last, kind in stretches:
		for instruction in instructions:
			if first <= instruction.address <= last:
				if kinds.get(instruction.address) != "computed":
					kinds[instruction.address] = kind
	groups = read_groups(args.groups)
	known = {instruction.address for instruction in instructions}
	wrong = sorted(address for address in ran if address in listing.CARTRIDGE and address not in known)
	missed = [address for address, kind in kinds.items() if kind == "no way" and address in ran]

	cartridge = [address for address in functions if address in listing.CARTRIDGE]
	bios = [address for address in functions if address in BIOS]
	not_started = {address for address in functions if address not in ran}
	done = len(known & ran)
	print(f"{len(args.traces)} traces, {len(functions)} functions ({len(cartridge)} of the cartridge and {len(bios)} of the BIOS)")
	print(f"functions started: {len(functions) - len(not_started)}; not started: {len(not_started)} "
		f"({sum(address in listing.CARTRIDGE for address in not_started)} of the cartridge and "
		f"{sum(address in BIOS for address in not_started)} of the BIOS)")
	print(f"instructions of the cartridge run: {done} of {len(known)} ({100 * done / len(known):.2f}%); left: {len(known) - done}")
	print(f"left with no way in that is seen: {sum(1 for a, k in kinds.items() if k == 'no way' and a not in ran)}; "
		f"reached only by an address worked out: {sum(1 for a, k in kinds.items() if k == 'computed' and a not in ran)}")
	if wrong:
		print(f"run in the cartridge, and no start of an instruction: {len(wrong)} ({listing.listed(['%06X' % a for a in wrong])})")
	if missed:
		print(f"WRONG: run by a trace, and no_way.txt says that they have no way in: {len(missed)} "
			f"({listing.listed(['%06X' % a for a in sorted(missed)])})")

	# not started, left in them, the others with any left, left in them, no way
	rows = collections.defaultdict(lambda: [0, 0, 0, 0, 0])
	details, unsorted, guessed = [], [], []
	for address in sorted(functions):
		members = regions.members.get(address, [])
		cold = [member for member in members if member not in ran]
		dead = sum(kinds.get(member) == "no way" for member in cold)
		started = address not in not_started
		if started and not cold:
			continue
		# (a function whose first instruction has no way in can't be started by any scenario: it is counted in that
		# group. The code after it that others jump into is in the group of its name, as in a started one)
		never = not started and kinds.get(address) == "no way"
		live = len(cold) - dead
		if never:
			rows["no-way"][0] += 1
			rows["no-way"][4] += dead
			details.append(("no-way", address, functions[address], "no-way", dead, len(members), dead, ""))
			if not live:
				continue
		key, mark = group_of(groups, address, functions[address], started or never), ""
		if key is None and address not in named:
			place = bisect.bisect_right(named_starts, address) - 1
			before = named_starts[place] if place >= 0 else None
			if before is not None and (before in BIOS) == (address in BIOS):
				key = group_of(groups, before, named[before], started or never)
				if key is not None:
					mark = " before"
					guessed.append((address, started or never, live))
		if key is None:
			unsorted.append(functions[address])
			key = "IN-NO-GROUP"
		row = rows[key]
		if started or never:
			row[2] += 1
			row[3] += live
		else:
			row[0] += 1
			row[1] += live
		if not never:
			row[4] += dead
		details.append((key, address, functions[address], "code-inside" if never else "started" if started else "not-started",
			live if never else len(cold), len(members), 0 if never else dead, mark))
	print()
	print("what is left, by group: the functions not started and their instructions not run; the started ones with any left,")
	print("and theirs (with the code after a first instruction with no way in); and the instructions with no way in")
	order = [(key, who, what) for key, who, what, _, _ in groups] + [("no-way", "nobody", "no way is seen to its first instruction"),
		("IN-NO-GROUP", "?", "in no group of groups.txt")]
	totals = [0] * 5
	print(f"{'group':<14} {'who':<10} {'not started':>11} {'instr.':>7} {'others':>8} {'instr.':>7} {'no way':>7}")
	for key, who, what in order:
		if key not in rows:
			continue
		row = rows[key]
		totals = [total + value for total, value in zip(totals, row)]
		print(f"{key:<14} {who:<10} {row[0]:>11} {row[1]:>7} {row[2]:>8} {row[3]:>7} {row[4]:>7}  {what}")
	print(f"{'all':<14} {'':<10} {totals[0]:>11} {totals[1]:>7} {totals[2]:>8} {totals[3]:>7} {totals[4]:>7}")
	if guessed:
		print(f"with no name in symbols.txt, and in the group of the named function before them: {len(guessed)} "
			f"({sum(not other for _, other, _ in guessed)} not started), {sum(left for _, _, left in guessed)} instructions")
	if totals[1] + totals[3] + totals[4] != len(known) - done:
		print(f"WRONG: the groups have {totals[1] + totals[3] + totals[4]} instructions, and {len(known) - done} are left")
		missed.append(0)
	if args.left:
		with open(args.left, "w", encoding="ascii", newline="\n") as out:
			out.write("# what is left: group, address, function, whether it is started (no-way: no way is seen to its first "
				"instruction; code-inside: the code after that which others jump into), its instructions not run in that "
				"group, all of them, how many of those not run have no way in, and \"before\" when its group is the one "
				"of the named function before it\n")
			places = {key: place for place, (key, _, _) in enumerate(order)}
			for key, address, name, state, cold, size, dead, mark in sorted(details, key=lambda row: (places[row[0]], row[1])):
				out.write(f"{key} {address:06X} {name} {state} {cold} {size} {dead}{mark}\n")
	if unsorted:
		print(f"in no group: {listing.listed(unsorted)}")
	return 1 if unsorted or missed or wrong else 0


def check(args):
	functions = read_functions(args.symbols, args.entries)
	names = {name: address for address, name in functions.items()}
	instructions, _, _ = listing.parse_listing(args.listing)
	known = {instruction.address for instruction in instructions}
	status = 0
	for pair in args.pairs:
		script, _, trace = pair.partition("=")
		if not trace:
			raise SystemExit(f"{pair}: it is not SCRIPT=TRACE")
		words, never, may = [], [], []
		for line in Path(script).read_text(encoding="ascii").splitlines():
			match = REACH.match(line)
			if match:
				{"must": words, "must not": never, "may": may}[match.group(1)].extend(match.group(2).split())
		places, unknown = {}, []
		for word in words + never + may:
			address = names.get(word)
			if address is None and re.fullmatch(r"[0-9A-F]{6}", word):
				address = int(word, 16)
				if address not in known and address not in BIOS:
					address = None
			if address is None:
				unknown.append(word)
			else:
				places[word] = address
		if unknown or not words:
			print(f"{script}: " + ("no 'must reach' line" if not words else "not known: " + " ".join(unknown)))
			status = max(status, 2)
			continue
		both = sorted(word for word in never if places[word] in {places[other] for other in words + may})
		if both:
			print(f"{script}: it must not reach what it must or may: {' '.join(both)}")
			status = max(status, 2)
			continue
		ran = read_trace(trace)
		missing = [word for word in words if places[word] not in ran]
		wrong = [word for word in never if places[word] in ran]
		other = [word for word in may if places[word] not in ran]
		print(f"{script}: {len(words) - len(missing)} of {len(words)} that it must reach"
			+ (f"; NOT: {' '.join(missing)}" if missing else "")
			+ (f"; {len(wrong)} of {len(never)} that it must not" + (f", WRONG: {' '.join(wrong)}" if wrong else "") if never else "")
			+ (f"; and {len(may) - len(other)} of {len(may)} that it may"
			+ (f" (not {' '.join(other)})" if other else "") if may else ""))
		if missing or wrong:
			status = max(status, 1)
	return status


def no_way(args):
	sys.path.insert(0, str(ROOT / "tools" / "console"))
	from tlcs900 import disassembler as dis
	instructions, _, _ = listing.parse_listing(args.listing)
	starts = {instruction.address for instruction in instructions}
	cartridge = Path(args.rom).read_bytes()
	base = listing.CARTRIDGE.start
	image = bytearray(0x1000000)
	image[base:base + len(cartridge)] = cartridge
	memory = dis.FlatMemory(bytes(image), 0xFFFFFF)
	decoded, owner = {}, {}
	for instruction in instructions:
		decoded[instruction.address] = dis.decode(memory, instruction.address)
		for offset in range(instruction.length):
			owner[instruction.address + offset] = instruction.address
	holds, roots = collections.defaultdict(set), set()
	# the addresses in the cartridge: 4 bytes, the last one 0, at any place. In an instruction, all of it has to be there
	for offset in range(len(cartridge) - 3):
		if cartridge[offset + 3] or not 0x20 <= cartridge[offset + 2] < 0x40:
			continue
		value = int.from_bytes(cartridge[offset:offset + 3], "little")
		if value in starts:
			place = base + offset
			if place not in owner:
				roots.add(value)
			elif owner.get(place + 3) == owner[place]:
				holds[owner[place]].add(value)
	# and the labels that the listing's lines name, in any form (3 bytes, 2 bytes, a difference)
	labels, lines = {}, []
	with open(args.listing, encoding="latin-1") as source:
		for line in source:
			match = listing.NUMBERED.match(line.rstrip("\r\n"))
			if not match:
				continue
			address, text = int(match.group(1), 16), match.group(2)[20:]
			named = listing.LABEL.match(text)
			if address not in listing.CARTRIDGE:
				continue
			if named:
				labels.setdefault(named.group(1), address)
				text = text[named.end():]
			lines.append((address, text.split(";")[0]))
	for address, text in lines:
		for word in set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text)):
			target = labels.get(word)
			if target in starts:
				if address in starts:
					holds[address].add(target)
				else:
					roots.add(target)
	ran = set()
	for path in args.traces:
		ran |= read_trace(path) & starts
	seen, work = set(), list(ran | roots)
	while work:
		address = work.pop()
		if address in seen:
			continue
		seen.add(address)
		instruction = decoded[address]
		leaves = instruction.flow in (dis.FLOW_JUMP, dis.FLOW_RETURN) and instruction.condition in (None, "", "T")
		after = address + instruction.length
		if not leaves and after in starts:
			work.append(after)
		if instruction.target in starts:
			work.append(instruction.target)
		work.extend(holds.get(address, ()))
	_, computed = read_no_way(args.out)
	ranges = [(int(line.split()[1], 16), int(line.split()[2], 16)) for line in computed]
	left = [instruction for instruction in instructions if instruction.address not in seen
		and not any(first <= instruction.address <= last for first, last in ranges)]
	stretches = []
	for instruction in left:
		if stretches and stretches[-1][1].address + stretches[-1][1].length == instruction.address \
				and stretches[-1][0].label == instruction.label:
			stretches[-1][1] = instruction
			stretches[-1][2] += 1
		else:
			stretches.append([instruction, instruction, 1])
	with open(args.out, "w", encoding="ascii", newline="\n") as out:
		out.write("# Written by tools/scenario_coverage.py no-way, but for the lines that start with \"computed\".\n"
			"# Instructions with no way in that can be seen: the first and the last of a stretch, how many, and the\n"
			"# listing's label they are under.\n"
			"# \"computed FIRST LAST\" and why: no way is seen either, but the code goes there with an address it works out.\n")
		for line in computed:
			out.write(line + "\n")
		for first, last, count in stretches:
			out.write(f"{first.address:06X} {last.address:06X} {count} {first.label}\n")
	print(f"{len(starts)} instructions; {len(ran)} run by {len(args.traces)} traces; {len(seen) - len(ran)} more have a way in; "
		f"{len(starts) - len(seen)} have none that is seen, {len(starts) - len(seen) - len(left)} of them in {len(computed)} "
		f"computed lines: {len(left)} in {len(stretches)} stretches are in {args.out}")
	return 0


def main():
	parser = argparse.ArgumentParser(description="What the scenarios' traces start and run, and what is left.")
	commands = parser.add_subparsers(dest="command", required=True)
	for name, run in (("report", report), ("check", check), ("no-way", no_way)):
		sub = commands.add_parser(name)
		sub.set_defaults(run=run)
		sub.add_argument("--listing", default=str(ROOT / "build" / "asm" / "Main.lst"))
		if name != "no-way":
			sub.add_argument("--symbols", default=str(ROOT / "symbols.txt"))
			sub.add_argument("--entries", help="the C's entries.txt, for its functions with no name in symbols.txt")
		if name == "report":
			sub.add_argument("--groups", default=str(ROOT / "tests" / "coverage" / "groups.txt"))
			sub.add_argument("--no-way", default=str(ROOT / "tests" / "coverage" / "no_way.txt"))
			sub.add_argument("--left", help="where to write what is left, function by function")
		if name == "no-way":
			sub.add_argument("--rom", default=str(ROOT / "rom" / "sonic.ngc"))
			sub.add_argument("--out", required=True)
		if name == "check":
			sub.add_argument("pairs", nargs="+", metavar="SCRIPT=TRACE")
		else:
			sub.add_argument("traces", nargs="+", metavar="TRACE")
	args = parser.parse_args()
	return args.run(args)


if __name__ == "__main__":
	sys.exit(main())
