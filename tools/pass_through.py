"""
Name:        pass_through.py
Description: finds the parameters and locals of the decompiled C that only carry a register's value through
             (a parameter handed back unchanged, a local only passed to such parameters) and splits the names
             noise_report.py counts as a register's into those, and the rest
Version:     0.1.3
Created:     16-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The TLCS-900's routines hand on what a register held even when nobody reads it: an animation command passes WA, BC
and HL to the next one and back in its result, a caller zeroes QBC because the callee's code once took a 32-bit
value there. In the C these are parameters and locals named after the register (qwa0, qbc0), and they have no
meaning in the game: they should go, not be named. A value carries only when every read of it is
  - an argument at a parameter that carries (the callee's, so the whole program is solved together: a parameter
    is taken to carry until a read of it says otherwise), or a copy to a local that carries, or
  - for a parameter never written, handed back in the function's result (`return (struct F_Result){..., p, ...}`,
    `return (uint32_t)p << 16 | x;`, `return p;`), or
  - stored in the result a caller passed (`result_out->qbc0 = v;`) when no caller reads that member but to carry it.
A piece of a value handed on (`(uint16_t)v`, `(v >> 16)`) is handed on like the whole (0.1.2). Writes of any kind (`v = 0u;`, `v = r.qbc0;`) do not make a value read. The rest of the register names are what is
left: the halves the C really reads (a 32-bit value put together, a comparison), the bytes, the index registers.

Usage: py tools/pass_through.py [--src DIR] [--list FILE]
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import noise_report as noise                                  # noqa: E402

CALL_RE = re.compile(r"\b([A-Za-z_]\w*)\(")
COMMENT_LINE_RE = re.compile(r"^\s*(?:/\*|//|\*(?:/|\s|$))")
NOT_CALLS = {"if", "while", "for", "switch", "return", "sizeof"}


def top_level_split(text):
	"""The comma-separated parts of text at depth 0 of (), {} and [], with their start offsets."""
	parts, depth, start = [], 0, 0
	for k, ch in enumerate(text):
		if ch in "([{":
			depth += 1
		elif ch in ")]}":
			depth -= 1
		elif ch == "," and depth == 0:
			parts.append((start, text[start:k]))
			start = k + 1
	parts.append((start, text[start:]))
	return parts


def closing(text, open_at):
	"""The offset of the bracket that closes the one at open_at, or -1."""
	depth = 0
	for k in range(open_at, len(text)):
		if text[k] in "([{":
			depth += 1
		elif text[k] in ")]}":
			depth -= 1
			if depth == 0:
				return k
	return -1


def bare_arguments(line):
	"""(callee, position, name, offset) for each argument of a call in the line that is a bare name."""
	found = []
	for call in CALL_RE.finditer(line):
		if call.group(1) in NOT_CALLS:
			continue
		open_at = call.end() - 1
		close_at = closing(line, open_at)
		if close_at < 0:
			continue
		inner = line[open_at + 1:close_at]
		for position, (start, part) in enumerate(top_level_split(inner)):
			name = part.strip()
			# (0.1.2) a piece of the value is handed on as well as the whole: `(uint16_t)v`, `(v >> 16)`,
			# `(uint8_t)(v >> 8)`; a value split between two parameters carries when both of them do
			piece = PIECE_RE.fullmatch(name)
			if piece:
				name = piece.group(1) or piece.group(2)
			if re.fullmatch(r"\w+", name):
				found.append((call.group(1), position, name, open_at + 1 + start + part.index(name)))
	return found


PIECE_RE = re.compile(r"\(u?int(?:8|16)_t\)(\w+)|(?:\(u?int(?:8|16)_t\))?\(?(\w+) >> (?:8|16|24)\)?")


def handed_back(line):
	"""(name, offset) for each bare name the line hands back in the function's result."""
	found = []
	literal = re.match(r"(\s*return \(struct \w+\)\{)(.*)\};\s*$", line)
	if literal:
		base = len(literal.group(1))
		for start, part in top_level_split(literal.group(2)):
			name = part.strip()
			if re.fullmatch(r"\w+", name):
				found.append((name, base + start + part.index(name)))
		return found
	field = re.match(r"(\s*result_out->\w+ = )(\w+);\s*$", line)
	if field:
		return [(field.group(2), len(field.group(1)))]
	joined = re.match(r"(\s*(?:return|result_out->\w+ =) \(uint32_t\))(\w+)( << 16 \| )(\w+);\s*$", line)
	if joined:
		found.append((joined.group(2), len(joined.group(1))))
		found.append((joined.group(4), len(joined.group(1)) + len(joined.group(2)) + len(joined.group(3))))
		return found
	single = re.match(r"(\s*return )(\w+);\s*$", line)
	if single:
		found.append((single.group(2), len(single.group(1))))
	return found


class Function:
	def __init__(self, name, params, header, body, declared, path):
		self.name, self.path = name, path
		self.params = [re.findall(r"\w+", part)[-1] for _, part in top_level_split(params)
		               if part.strip() not in ("", "void") and re.findall(r"\w+", part)]
		found = re.search(r"struct (\w+)_Result \*result_out", params)
		self.result = found.group(1) if found else None
		self.structs = {}                                     # result variable -> its struct's name
		for line in header:
			for kind, var in re.findall(r"struct (\w+)_Result (\w+);", line):
				self.structs[var] = kind
		# (0.1.3: a comment's line, not a write through a pointer, `*p_child = child;`, which starts with * too: it was
		# taken for a comment, and the pointer it writes carried)
		self.body = [line for line in body if not COMMENT_LINE_RE.match(line)]
		self.declared = declared


# (0.1.2) a line that declares, of any type (RomRef, a pointer to a struct), with or without initialisers
DECLARATION_RE = re.compile(r"^\t+(?!return\b)(?:const )?(?:struct )?\w+ \**\w+(?:\[[^\]]*\])?(?: = .+?)?(?:, .*)?;$")


def initialisers(header):
	"""The declarations' initialisers that are not a number, as the writes they are: `\tpos_y_2 = pos_y_in;`."""
	found = []
	for line in header:
		decl = re.match(r"^\t+(?:const )?(?:struct )?\w+ (.*);$", line)
		for part in noise.top_level(decl.group(1), ", "):
			if re.match(r"\s*\**\s*\w+(?:\[[^\]]*\])? = (?!(?:0x[0-9A-Fa-f]+|\d+)u?$)", part):
				found.append(f"\t{part.strip().lstrip('*').strip()};")
	return found


def load(src):
	functions = {}
	for path in noise.game_files(src):
		lines = path.read_text(encoding="utf-8").splitlines()
		for name, start, end, params in noise.parse_functions(lines):
			# (0.1.2) the declarations are the lines at the head of the body that declare (noise.DECLARATION_RE), not
			# every line up to the first that does not end in ';': in a function with no if or loop that took the
			# whole body, and every value of it carried. An initialiser that is not a number is a write like any
			# other (`uint16_t pos_y_2 = pos_y_in;` copies pos_y_in).
			body = noise.function_body_lines(lines, start, end)
			count = 0
			while count < len(body) and DECLARATION_RE.match(body[count]):
				count += 1
			header, body = body[:count], body[count:]
			body = initialisers(header) + body
			functions[name] = Function(name, params, header, body, noise.declared_names(params, header), path.name)
	return functions


def written(function, name):
	return any(re.match(r"\s*%s (?:[-+|&^]|<<|>>)?= " % re.escape(name), line) or
	           re.search(r"\b%s(?:\+\+|--)" % re.escape(name), line) for line in function.body)


def value_node(function, name):
	return ("p" if name in function.params else "l", function.name, name)


def reads(functions, function, name):
	"""Where each read of name in the function goes: a node (a parameter, a local, a result's field), 'free' (a
	parameter handed back unchanged) or None (a read the game makes)."""
	word = re.compile(r"\b%s\b" % re.escape(name))
	unchanged = name in function.params and not written(function, name)
	result = []
	for line in function.body:
		spots = [m.start() for m in word.finditer(line) if not line[:m.start()].endswith((".", "->"))]
		if not spots:
			continue
		copy = re.match(r"\s*(\w+) = (\w+);\s*$", line)
		if copy and copy.group(2) == name and copy.group(1) != name:
			result.append(value_node(function, copy.group(1)))
			continue
		target = re.match(r"\s*%s = " % re.escape(name), line)
		if target:
			spots = [s for s in spots if s >= target.end()]
		args = {}
		for callee, position, arg, offset in bare_arguments(line):
			if arg == name:
				called = functions.get(callee)
				args[offset] = ("p", callee, called.params[position]) \
					if called and position < len(called.params) else None
		back = {}
		field = re.match(r"(\s*result_out->(\w+) = )(\w+);\s*$", line)
		if field and field.group(3) == name and function.result:
			back[len(field.group(1))] = ("f", function.result, field.group(2))
		if unchanged:
			for arg, offset in handed_back(line):
				if arg == name:
					back.setdefault(offset, "free")
		for spot in spots:
			if spot in args:
				result.append(args[spot])
			elif spot in back:
				result.append(back[spot])
			else:
				result.append(None)
	return result


def field_reads(function):
	"""Where each read of a result's field in the function goes, by (struct, field)."""
	found = {}
	for line in function.body:
		for var, field in re.findall(r"\b(\w+)\.(\w+)\b", line):
			if var not in function.structs:
				continue
			key = ("f", function.structs[var], field)
			copy = re.match(r"\s*(\w+) = %s\.%s;\s*$" % (re.escape(var), re.escape(field)), line)
			found.setdefault(key, []).append(value_node(function, copy.group(1)) if copy else None)
	return found


def solve(functions):
	"""The values that only carry: the greatest set of nodes whose every read goes to one of the set."""
	edges = {}
	for function in functions.values():
		for name in function.declared:
			if name == "result_out" or name in function.structs:
				continue
			edges[value_node(function, name)] = reads(functions, function, name)
		for key, targets in field_reads(function).items():
			edges.setdefault(key, []).extend(targets)
	carrying = set(edges)
	changed = True
	while changed:
		changed = False
		for node in sorted(carrying):
			if any(t is None or (t != "free" and t not in carrying) for t in edges[node]):
				carrying.discard(node)
				changed = True
	return carrying


def split(functions, carrying, counted=noise.register_name):
	"""(function, name, 'param' | 'local', 'carry' | 'left') for every name noise_report.py counts as a register's
	(or, with counted=noise.bookkeeping_name, as the machine's bookkeeping)."""
	rows = []
	for function in sorted(functions.values(), key=lambda f: (f.path, f.name)):
		for name in sorted(function.declared):
			if not counted(name):
				continue
			node = value_node(function, name)
			rows.append((function.name, name, "param" if node[0] == "p" else "local",
			             "carry" if node in carrying else "left"))
	return rows


def main():
	parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
	parser.add_argument("--src", default="build/decompiled")
	parser.add_argument("--list", help="write every register name with its kind to this file")
	args = parser.parse_args()
	functions = load(Path(args.src))
	carrying = solve(functions)
	rows = split(functions, carrying)
	carry = sum(1 for row in rows if row[3] == "carry")
	print(f"register names {len(rows)}: carry a value through {carry}, left {len(rows) - carry}")
	kept = split(functions, carrying, noise.bookkeeping_name)
	carry_kept = sum(1 for row in kept if row[3] == "carry")
	print(f"bookkeeping names {len(kept)}: carry a value through {carry_kept}, left {len(kept) - carry_kept}")
	print(f"values that carry: {sum(1 for n in carrying if n[0] != 'f')}, result fields that carry: {sum(1 for n in carrying if n[0] == 'f')}")
	if args.list:
		Path(args.list).write_text("".join(f"{f} {n} {r} {k}\n" for f, n, r, k in rows), encoding="utf-8", newline="\n")


if __name__ == "__main__":
	main()
