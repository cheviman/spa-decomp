#!/usr/bin/env python3
"""carried.py - the values the C only carries from routine to routine, and nobody uses, out of the C (round 10).

    Name:        carried.py
    Description: a pass over the written C, after the form (results.finish): a parameter, a local or a member of a
                 result whose value, along the whole chain it is handed down, is read by nobody (every read of it is
                 an argument at a parameter that carries too, a copy to a local that does, or a store in a result's
                 member that does) is no value of the program: the TLCS-900 leaves the register as it was, and the C
                 took it in and handed it on. It goes from the prototype, from every call, from the declarations,
                 from the lines that write it and from the result's structure
    Version:     0.1.1
    Created:     17-12-2026
    Modified:    17-12-2026
    Author:      Sebastian Toyos

license:BSD-3-Clause
tools/pass_through.py finds the values that only carry, over the whole program at once (the greatest set of values
whose every read goes to one of the set). This pass takes them out, so the strict form of that set: a parameter handed
back unchanged as the function's own value (`return p;`, the two halves of a joined result), which pass_through takes
as carried because the caller has the same value, is a read here, since the caller reads it from the function. A
value goes only where each of its places can go:
  - its writes are whole statements (`v = ...;`, `v += ...;`, `v++;`) of a value with no effect: a number, the
    function's variables and members, a cast, the operators, the ROM's and the routines' macros; a write of a call's
    result keeps the call (`v = F(...);` is `F(...);`); a write that is the only statement of an if, else or loop
    with no braces stays (the statement would go with it);
  - the calls that hand it are on one line, so the argument can go;
  - no other occurrence: a read in a condition, an address taken (`&v`), a part written (`v.lo = ...`) is a use;
  - the functions the C written by hand names (results.named_outside) keep their parameters, the result structures
    keep at least one member.
What cannot go is pinned, the set is solved again without it, and so on until what is left can all go. The pass then
repeats on the C it wrote, as a value whose last read went is now carried too (a variable only written).

The program does the same with and without these values: nothing reads them. tools/run_scenarios.py says so.

    py -I tools/carried.py OUT            rewrites OUT in place and prints what it did
    py -I tools/carried.py OUT --dry      only counts, and with --list FILE writes what would go
"""

import argparse
import collections
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import noise_report as noise                                  # noqa: E402
import pass_through                                            # noqa: E402

# a call whose value has no effect: the ROM's and the routines' macros (all capitals) and these
PURE_CALLS = {"routine_of", "routine_address", "obj_addr", "rec_addr", "obj_from_ref", "rec_from_ref"}
WRITE_RE = re.compile(r"^(\s*)(\w+) ((?:[-+|&^*/%]|<<|>>)?)= (.+);\s*$")
STEP_RE = re.compile(r"^\s*(\w+)(?:\+\+|--);\s*$")
FIELD_STORE_RE = re.compile(r"^\s*result_out->(\w+) = (.+);\s*$")
UNBRACED_HEAD_RE = re.compile(r"^\s*(?:(?:\}\s*)?else\s*|(?:(?:\}\s*)?else )?(?:if|while|for)\s*\(.*\)\s*)$")
WORD_RE = re.compile(r"[A-Za-z_]\w*")


def strict_solve(functions, pinned):
	"""pass_through.solve, strict: a value handed back as the function's own value is read; pinned nodes do not
	carry."""
	edges = {}
	for function in functions.values():
		for name in function.declared:
			if name == "result_out" or name in function.structs:
				continue
			edges[pass_through.value_node(function, name)] = pass_through.reads(functions, function, name)
		for key, targets in pass_through.field_reads(function).items():
			edges.setdefault(key, []).extend(targets)
	carrying = set(edges) - pinned
	changed = True
	while changed:
		changed = False
		for node in sorted(carrying):
			if any(t is None or t == "free" or t not in carrying for t in edges[node]):
				carrying.discard(node)
				changed = True
	return carrying


def pure(text, variables):
	"""Whether evaluating text has no effect: no call but the macros and the pure helpers, no assignment."""
	if re.search(r"(?<![=!<>])=(?!=)|\+\+|--", text):
		return False
	for found in re.finditer(r"\b([A-Za-z_]\w*)\s*\(", text):
		name = found.group(1)
		if name in ("uint8_t", "uint16_t", "uint32_t", "int8_t", "int16_t", "int32_t", "bool"):
			continue
		if not (name.isupper() or name in PURE_CALLS):
			return False
	return True


def program_call(text, functions):
	"""The callee when text is one call of a function of the program, `F(...)`, and nothing else."""
	found = re.fullmatch(r"([A-Za-z_]\w*)\((.*)\)", text.strip())
	if found and found.group(1) in functions and pass_through.closing(text.strip(), len(found.group(1))) == len(text.strip()) - 1:
		return found.group(1)
	return None


def drop_arguments(line, removed, functions):
	"""The line with the arguments at the removed places of each call taken out; None where a call is not closed on
	the line."""
	out, at = [], 0
	for call in pass_through.CALL_RE.finditer(line):
		callee = call.group(1)
		if callee not in removed or call.start() < at:
			continue
		open_at = call.end() - 1
		close_at = pass_through.closing(line, open_at)
		if close_at < 0:
			return None
		parts = pass_through.top_level_split(line[open_at + 1:close_at])
		if len(parts) != len(functions[callee].params):
			return None
		kept = [part.strip() for index, (_, part) in enumerate(parts) if index not in removed[callee]]
		out.append(line[at:open_at + 1])
		out.append(", ".join(kept))
		at = close_at
	out.append(line[at:])
	return "".join(out)


class Plan:
	"""The edits that take a set of carried values out of the C, or the values that cannot go."""

	def __init__(self, src, functions, carrying):
		self.src, self.functions, self.carrying = src, functions, carrying
		self.removed = collections.defaultdict(set)         # function -> the places of its parameters that go
		for kind, name, variable in carrying:
			if kind == "p":
				self.removed[name].add(functions[name].params.index(variable))
		self.fields = collections.defaultdict(set)          # struct prefix -> its members that go
		for node in carrying:
			if node[0] == "f":
				self.fields[node[1]].add(node[2])
		self.failed = set()
		self.files = {}
		self.dropped = collections.Counter()

	def gone(self, function, name):
		return pass_through.value_node(function, name) in self.carrying

	def run(self):
		for path in noise.game_files(self.src):
			lines = path.read_text(encoding="utf-8").split("\n")
			new = list(lines)
			for name, start, end, params in noise.parse_functions(lines):
				function = self.functions.get(name)
				if function is None:
					continue
				self.function_lines(function, lines, new, start, end)
			# the calls outside the functions (there are none in the C, but a file is read whole)
			if new != lines:
				self.files[path] = new
		header = self.src / "program.h"
		lines = header.read_text(encoding="utf-8").split("\n")
		new = self.header_lines(lines)
		if new != lines:
			self.files[header] = new
		return not self.failed

	def function_lines(self, function, lines, new, start, end):
		# the parameters
		if function.name in self.removed:
			found = noise.FUNC_DEF_RE.match(lines[start])
			params = found.group(2)
			parts = [part for index, (_, part) in enumerate(pass_through.top_level_split(params))
			         if index not in self.removed[function.name]]
			kept = ", ".join(part.strip() for part in parts) or "void"
			new[start] = lines[start][:found.start(2)] + kept + lines[start][found.end(2):]
			self.dropped["parameters"] += len(self.removed[function.name])
		previous = ""
		for k in range(start + 2, end):
			line = new[k]
			if not line.strip() or noise.BLOCK_COMMENT_RE.match(line) or pass_through.COMMENT_LINE_RE.match(line):
				continue
			result = self.body_line(function, line, previous)
			if result is not False:
				new[k] = result
			if line.strip():
				previous = line

	def body_line(self, function, line, previous):
		"""The line as it is to be (None: it goes), or False where it stays as it is."""
		declaration = pass_through.DECLARATION_RE.match(line)
		if declaration and not line.lstrip().startswith("return"):
			decl = re.match(r"^(\t+(?:const )?(?:struct )?\w+ )(.*);$", line)
			if decl:
				parts = noise.top_level(decl.group(2), ", ")
				kept = []
				for part in parts:
					named = re.match(r"\s*\**\s*(\w+)", part)
					if named and self.gone(function, named.group(1)):
						self.dropped["locals"] += 1
						continue
					kept.append(part.strip())
				if len(kept) == len(parts):
					return self.calls(function, line)
				if not kept:
					return None
				return decl.group(1) + ", ".join(kept) + ";"
		unbraced = UNBRACED_HEAD_RE.match(previous) is not None and len(line) - len(line.lstrip("\t")) > \
			len(previous) - len(previous.lstrip("\t"))
		write = WRITE_RE.match(line)
		if write and self.gone(function, write.group(2)):
			return self.write(function, write.group(2), write.group(1), write.group(4), unbraced)
		step = STEP_RE.match(line)
		if step and self.gone(function, step.group(1)):
			if unbraced:
				self.failed.add(pass_through.value_node(function, step.group(1)))
				return False
			self.dropped["writes"] += 1
			return None
		store = FIELD_STORE_RE.match(line)
		if store and function.result and store.group(1) in self.fields.get(function.result, ()):
			node = ("f", function.result, store.group(1))
			if unbraced or not pure(store.group(2), function.declared):
				self.failed.add(node)
				return False
			self.dropped["stores"] += 1
			return None
		return self.calls(function, line)

	def write(self, function, variable, indent, value, unbraced):
		node = pass_through.value_node(function, variable)
		callee = program_call(value, self.functions)
		if callee is not None:
			# (the call stays, as a statement: calls() says False where it takes no argument out of it)
			self.dropped["writes"] += 1
			call = f"{indent}{value.strip()};"
			result = self.calls(function, call)
			return call if result is False else result
		if unbraced or not pure(value, function.declared):
			self.failed.add(node)
			return False
		self.dropped["writes"] += 1
		return None

	def calls(self, function, line):
		"""The line with the arguments that go taken out of its calls; False where it stays."""
		result = line
		if any(callee in self.removed for callee in re.findall(r"\b([A-Za-z_]\w*)\(", line)):
			result = drop_arguments(line, self.removed, self.functions)
			if result is None:
				for callee in re.findall(r"\b([A-Za-z_]\w*)\(", line):
					for index in self.removed.get(callee, ()):
						self.failed.add(("p", callee, self.functions[callee].params[index]))
				return False
			self.dropped["arguments"] += sum(len(self.removed[callee]) for callee in re.findall(r"\b([A-Za-z_]\w*)\(", line)
			                                 if callee in self.removed)
		# what is left of a value that goes is a use: it cannot go
		for found in WORD_RE.finditer(result):
			name = found.group(0)
			if name in function.declared and self.gone(function, name) \
					and not result[:found.start()].endswith((".", "->")):
				self.failed.add(pass_through.value_node(function, name))
				return False
		return result if result != line else False

	def header_lines(self, lines):
		new = []
		struct = None
		for line in lines:
			found = re.match(r"^struct (\w+)_Result$", line)
			if found:
				struct = found.group(1)
			elif line.startswith("}"):
				struct = None
			elif struct is not None and struct in self.fields:
				member = re.match(r"^\t[\w ]+?\**\s*(\w+);$", line)
				if member and member.group(1) in self.fields[struct]:
					self.dropped["members"] += 1
					continue
			prototype = re.match(r"^(\w[\w *]*?\b(\w+)\()(.*)(\);)$", line)
			if prototype and prototype.group(2) in self.removed and struct is None:
				parts = [part for index, (_, part) in enumerate(pass_through.top_level_split(prototype.group(3)))
				         if index not in self.removed[prototype.group(2)]]
				line = prototype.group(1) + (", ".join(part.strip() for part in parts) or "void") + prototype.group(4)
			new.append(line)
		return new


def fixed_pins(src, functions):
	"""What stays whatever the solve says: the parameters of the functions the C written by hand names, and the
	pointers (a parameter or a local a function writes through, or hands on, is no plain value)."""
	import results
	outside = results.named_outside()
	pinned = set()
	for function in functions.values():
		if function.name in outside:
			pinned.update(("p", function.name, param) for param in function.params)
	for path in noise.game_files(src):
		lines = path.read_text(encoding="utf-8").split("\n")
		for name, start, end, params in noise.parse_functions(lines):
			if name not in functions:
				continue
			for _, part in pass_through.top_level_split(params):
				named = re.search(r"(\w+)\s*$", part)
				if named and "*" in part:
					pinned.add(("p", name, named.group(1)))
			for line in noise.function_body_lines(lines, start, end):
				for found in re.finditer(r"\*\s*(\w+)\s*(?:=|,|;)", line):
					if pass_through.DECLARATION_RE.match(line):
						pinned.add(("l", name, found.group(1)))
	return pinned


def members(src):
	"""{struct prefix: its members} of program.h's result structures."""
	found, struct = {}, None
	for line in (src / "program.h").read_text(encoding="utf-8").split("\n"):
		start = re.match(r"^struct (\w+)_Result$", line)
		if start:
			struct = start.group(1)
			found[struct] = []
		elif line.startswith("}"):
			struct = None
		elif struct is not None and (member := re.match(r"^\t[\w ]+?\**\s*(\w+);$", line)):
			found[struct].append(member.group(1))
	return found


def plan(src):
	"""The plan of one pass over the C as it is: (the Plan, what was pinned)."""
	functions = pass_through.load(src)
	structs = members(src)
	pinned = fixed_pins(src, functions)
	while True:
		carrying = strict_solve(functions, pinned)
		# (a structure keeps one member: the function still hands something back)
		for struct, fields in structs.items():
			going = [field for field in fields if ("f", struct, field) in carrying]
			if going and len(going) == len(fields):
				pinned.add(("f", struct, going[-1]))
		carrying = strict_solve(functions, pinned)
		work = Plan(src, functions, carrying)
		if work.run():
			return work, pinned
		pinned |= work.failed


def apply(out, dry=False, listing=None):
	out = pathlib.Path(out)
	totals, rounds, gone = collections.Counter(), 0, []
	while True:
		work, pinned = plan(out)
		if not work.carrying:
			break
		rounds += 1
		totals.update(work.dropped)
		gone.extend(sorted(work.carrying))
		if dry:
			break
		for path, lines in work.files.items():
			path.write_text("\n".join(line for line in lines if line is not None), encoding="utf-8", newline="\n")
		if rounds >= 8:
			break
	if listing:
		pathlib.Path(listing).write_text("".join(" ".join(node) + "\n" for node in gone), encoding="utf-8",
		                                 newline="\n")
	values = sum(1 for node in gone if node[0] != "f")
	return (f"{values} values only carried taken out in {rounds} rounds ({sum(1 for node in gone if node[0] == 'p')} "
	        f"parameters, {sum(1 for node in gone if node[0] == 'l')} locals, {sum(1 for node in gone if node[0] == 'f')} "
	        f"result members); {totals["arguments"]} arguments, {totals['writes']} writes, {totals['stores']} "
	        f"stores, {len(pinned)} kept where they could not go")


def main():
	parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
	parser.add_argument("out")
	parser.add_argument("--dry", action="store_true")
	parser.add_argument("--list")
	args = parser.parse_args()
	print(apply(args.out, args.dry, args.list))


if __name__ == "__main__":
	main()
