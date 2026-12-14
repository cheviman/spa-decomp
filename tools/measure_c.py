"""Counts, in a decompiled C folder, what the CPU's registers leave in it, function by function:
  regs      uses of the register globals (xwa0, xbc0, xde0, xhl0, xix, xiy, xiz, memory_sp, sr_rest, f_alt_rest)
  scratch   the same without xiz, memory_sp, sr_rest, f_alt_rest (the registers routines leave to each other)
  u32       parameters and locals declared uint32_t (values of 32 bits the Z80 has to carry)
  p_        parameters that are pointers to a register (uint32_t *p_...)
  partial   writes of a part of a variable: X = (X & ~M) | ..., X = (X & 0xFFFF0000u) | ..., LINKED(, IN_PAGE(
  regnamed  locals named after a register (xwa0_2, xhl3...)
  reglocal  uses of a register's name that is this function's own parameter or local (xhl0 once XHL is out of the
            context, or in a function the register is not global in): not counted in regs
  py tools/measure_c.py DIR [--functions F1,F2] [--json OUT]"""
import argparse
import json
import re
import sys
from pathlib import Path

GLOBALS = ("xwa0", "xbc0", "xde0", "xhl0", "xix", "xiy", "xiz", "memory_sp", "sr_rest", "f_alt_rest")
SCRATCH = ("xwa0", "xbc0", "xde0", "xhl0", "xix", "xiy")
TOKEN = re.compile(r"\b(" + "|".join(GLOBALS) + r")\b")
HEAD = re.compile(r"^(?:static\s+)?(?:const\s+)?[A-Za-z_][A-Za-z0-9_ ]*?\b([A-Za-z_][A-Za-z0-9_]*)\((.*)\)\s*$")
U32_PARAM = re.compile(r"\buint32_t\s+(?!\*)[A-Za-z_]")
P_PARAM = re.compile(r"\buint32_t\s*\*\s*p_")
DECL = re.compile(r"^\t(?:static\s+)?uint32_t\s+([^;(]*);")
PARTIAL = re.compile(r"\b(\w+(?:->\w+)*)\s*=\s*\(\s*\1\s*&\s*(?:~0x[0-9A-F]+u|0x[0-9A-F]+u)\s*\)\s*\|"
                     r"|\*(p_\w+)\s*=\s*\(\*\2\s*&|\bLINKED\(|\bIN_PAGE\(|\bPAGE_ADD\(")
ANY_DECL = re.compile(r"^\t+(?:static\s+)?(?:const\s+)?(?:u?int(?:8|16|32)_t|bool)\s+([^;(]*(?:\([^;]*\))?[^;]*);")
REGNAMED = re.compile(r"\b(?:xwa|xbc|xde|xhl|xix|xiy|xiz)\d*_\d+\b|\b(?:xwa|xbc|xde|xhl)[1-3]\b")


def functions(path):
	"""[(name, params, body lines)] of a C file: a head line, '{' alone, up to '}' alone."""
	lines = path.read_text(encoding="utf-8").splitlines()
	found, index = [], 0
	while index < len(lines):
		match = HEAD.match(lines[index])
		if match and index + 1 < len(lines) and lines[index + 1] == "{":
			end = index + 2
			while end < len(lines) and lines[end] != "}":
				end += 1
			found.append((match.group(1), match.group(2), lines[index + 2:end]))
			index = end
		index += 1
	return found


def measure(name, params, body):
	text = "\n".join(body)
	own = set(TOKEN.findall(params))
	for line in body:
		match = ANY_DECL.match(line)
		if match:
			own |= {part.split("=")[0].strip().lstrip("*") for part in match.group(1).split(",")} & set(GLOBALS)
	every = TOKEN.findall(text)
	regs = [r for r in every if r not in own]
	u32_locals = sum(len([part for part in m.group(1).split(",") if part.strip()]) for line in body
	                 for m in [DECL.match(line)] if m)
	return {
		"regs": len(regs),
		"scratch": sum(1 for r in regs if r in SCRATCH),
		"u32": len(U32_PARAM.findall(params)) + len(P_PARAM.findall(params)) + u32_locals,
		"p_": len(P_PARAM.findall(params)),
		"partial": len(PARTIAL.findall(text)),
		"regnamed": len(REGNAMED.findall(text)) + len(REGNAMED.findall(params)),
		"reglocal": len(every) - len(regs),
		"lines": len(body),
	}


def main():
	parser = argparse.ArgumentParser()
	parser.add_argument("dir")
	parser.add_argument("--functions")
	parser.add_argument("--json")
	args = parser.parse_args()
	wanted = set(args.functions.split(",")) if args.functions else None
	results = {}
	for path in sorted(Path(args.dir).glob("*.c")):
		for name, params, body in functions(path):
			if wanted is None or name in wanted:
				results[name] = measure(name, params, body)
	keys = ("regs", "scratch", "u32", "p_", "partial", "regnamed", "reglocal", "lines")
	total = {key: sum(r[key] for r in results.values()) for key in keys}
	with_regs = sum(1 for r in results.values() if r["regs"])
	with_scratch = sum(1 for r in results.values() if r["scratch"])
	print(f"{len(results)} functions, {with_regs} use a register global, {with_scratch} a scratch one")
	print("  ".join(f"{key} {total[key]}" for key in keys))
	if wanted:
		for name in sorted(results):
			print(f"  {name:20} " + "  ".join(f"{key} {results[name][key]}" for key in keys))
	if args.json:
		Path(args.json).write_text(json.dumps(results, indent=0), encoding="utf-8")


if __name__ == "__main__":
	sys.exit(main())
