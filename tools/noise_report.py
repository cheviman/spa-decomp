"""
Name:        noise_report.py
Description: counts what is left of the CPU and of the decompiler in the decompiled C (build/decompiled/*.c) and
             compares it with the counts last saved (tools/noise_baseline.txt)
Version:     0.1.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
Every kind of leftover the C can still have, counted in one pass, so a round shows what it took away and nothing
comes back unseen (the descompilado-prolijo standard's meter): gotos, functions and memory named after their
address, parameters and locals named after a register, the flags as variables, the decompiler's temporaries and
stack slots, the console's bus reached by a computed address, the ROM read by address (ROM8..., rom_at: a dump), the
program's data read by an address it works out, through the index of the assets' pieces (DATA8..., data_at: the
address is the data's identity), several fields read at once (AS/AT), pointers moved within a page (LINKED, PAGE_ADD, IN_PAGE), results copied back, partial writes, the
registers the whole program shares, the jumps no scenario gave, functions without a comment, the checks' trace,
casts; and the functions with none of the leftovers, per thousand. A count that went up (clean_functions down)
fails the run; functions, lines and the trace are measures, not leftovers.

Usage: py tools/noise_report.py [--save] [--src DIR]
"""
import argparse
import re
import sys
from pathlib import Path

# The fixed order of the report keys.
KEY_ORDER = [
	"functions",
	"lines",
	"goto",
	"sub_functions",
	"unk_names",
	"rom_names",
	"register_names",
	"flag_names",
	"temp_names",
	"stack_names",
	"bus_access",
	"rom_reads",
	"data_reads",
	"wide_access",
	"page_links",
	"copy_backs",
	"partial_writes",
	"context_registers",
	"invalid_jump",
	"uncommented",
	"trace_calls",
	"casts",
	"clean_functions",
]

# A function definition: an optional 'static', a return type and name, then '(' args ')'.
FUNC_DEF_RE = re.compile(r"^(?:static )?\w[\w *]*?\b(\w+)\((.*)\)$")

# The names the decompiler leaves for registers, flags, temps, and the stack.
REG_PARAM_RE = re.compile(r"^(?:p_)?x?(?:wa|bc|de|hl)[0-3](?:_\d+)?$")
REG_IDX_RE = re.compile(r"^(?:p_)?x(?:ix|iy|iz)(?:_\d+)?$")
TEMP_RE = re.compile(r"\bt\d+\b")
STACK_RE = re.compile(r"\bstack(?:_\d+)?\b")
FLAG_RE = re.compile(r"\b(?:zero|negative|overflow|carry|half_carry|subtract)\b")
GOTO_RE = re.compile(r"\bgoto\b")
SUB_FUNC_RE = re.compile(r"^sub_[0-9A-F]{6}$")
UNK_RE = re.compile(r"\bunk_[0-9A-F]{4,6}\b")
ROM_RE = re.compile(r"\brom_[0-9A-F]{6}\b")
BUS_RE = re.compile(r"\bngp_(?:read|write)(?:8|16|32)\(")
ROM_READ_RE = re.compile(r"\bROM(?:8|16|32)S?\(|\brom_at\(")
# the program's data read by an address it works out or keeps, through the index of the assets' pieces (its identity)
DATA_READ_RE = re.compile(r"\bDATA(?:8|16|32)S?\(|\bdata_at\(")
WIDE_RE = re.compile(r"\b(?:AS|AT)(?:8|16|32)\(")
PAGE_RE = re.compile(r"\b(?:LINKED|PAGE_ADD|IN_PAGE)\(")
COPY_BACK_RE = re.compile(r"^\s*\*p_\w+ = ")
PARTIAL_RE = re.compile(r"& ~0x[0-9A-F]+u\) \|")
CTX_RE = re.compile(r"\b(?:xiz|sr_rest|f_alt_rest|memory_sp)\b")
INVALID_RE = re.compile(r"\b(?:ngp_invalid_jump|unreachable|ngp_unknown_call)\(")
TRACE_RE = re.compile(r"ngp_trace_function")
CAST_RE = re.compile(r"\((?:u?int(?:8|16|32)_t)\)")


def parse_functions(lines):
	"""Return a list of (name, start, end, params) for every function in the lines."""
	funcs = []
	n = len(lines)
	i = 0
	while i < n:
		line = lines[i].rstrip("\n")
		m = FUNC_DEF_RE.match(line)
		if m and i + 1 < n and lines[i + 1].strip() == "{":
			name = m.group(1)
			params = m.group(2).strip()
			start = i
			depth = 0
			j = i + 1
			while j < n:
				l = lines[j].rstrip("\n")
				depth += l.count("{")
				depth -= l.count("}")
				if depth <= 0:
					break
				j += 1
			end = j
			funcs.append((name, start, end, params))
			i = end + 1
		else:
			i += 1
	return funcs


def function_body_lines(lines, start, end):
	"""Return the non-empty lines strictly inside the function body (between '{' and '}')."""
	out = []
	for k in range(start + 2, end):
		l = lines[k].rstrip("\n")
		if l.strip():
			out.append(l)
	return out


def function_header_lines(lines, start, end):
	"""Return the lines from the opening '{' up to the first statement, for local declarations."""
	result = []
	for k in range(start + 1, end):
		l = lines[k].rstrip("\n")
		if l.strip() in ("{", "}"):
			continue
		if not l.strip():
			continue
		if l.rstrip().endswith(";") or l.rstrip().endswith(","):
			result.append(l)
		else:
			break
	return result


def extract_identifiers(text):
	"""Return all identifiers in the text."""
	return re.findall(r"\w+", text)


def count_noise(src_dir):
	"""Count the noise metrics in all .c files in src_dir."""
	counts = {k: 0 for k in KEY_ORDER}
	all_funcs = []
	all_lines = []
	all_unk_names = set()
	all_rom_names = set()

	for c_file in sorted(src_dir.glob("*.c")):
		lines = c_file.read_text().splitlines()
		funcs = parse_functions(lines)
		all_funcs.extend(funcs)
		all_lines.extend(lines)

		# Per-file counts that are not per-function
		file_text = "\n".join(lines)

		counts["goto"] += len(GOTO_RE.findall(file_text))
		counts["bus_access"] += len(BUS_RE.findall(file_text))
		counts["rom_reads"] += len(ROM_READ_RE.findall(file_text))
		counts["data_reads"] += len(DATA_READ_RE.findall(file_text))
		counts["wide_access"] += len(WIDE_RE.findall(file_text))
		counts["page_links"] += len(PAGE_RE.findall(file_text))
		counts["partial_writes"] += len(PARTIAL_RE.findall(file_text))
		counts["context_registers"] += len(CTX_RE.findall(file_text))
		counts["invalid_jump"] += len(INVALID_RE.findall(file_text))
		counts["trace_calls"] += len(TRACE_RE.findall(file_text))
		counts["casts"] += len(CAST_RE.findall(file_text))

		# Distinct names across all files
		all_unk_names.update(UNK_RE.findall(file_text))
		all_rom_names.update(ROM_RE.findall(file_text))

		# Per-function counts
		for name, start, end, params in funcs:
			counts["functions"] += 1

			# Lines inside the function
			body_lines = function_body_lines(lines, start, end)
			counts["lines"] += len(body_lines)

			# sub_functions
			if SUB_FUNC_RE.match(name):
				counts["sub_functions"] += 1

			# uncommented: definition line not right after a line ending in '*/'
			if start == 0 or not lines[start - 1].rstrip().endswith("*/"):
				counts["uncommented"] += 1

			# register_names: from params and local declarations
			reg_names = set()
			# From params
			param_text = params
			for ident in extract_identifiers(param_text):
				if REG_PARAM_RE.match(ident) or REG_IDX_RE.match(ident):
					reg_names.add(ident)
			# From local declarations
			header_lines = function_header_lines(lines, start, end)
			header_text = "\n".join(header_lines)
			for ident in extract_identifiers(header_text):
				if REG_PARAM_RE.match(ident) or REG_IDX_RE.match(ident):
					reg_names.add(ident)
			counts["register_names"] += len(reg_names)

			# temp_names: distinct t\d+ in the function
			func_text = "\n".join(lines[start:end + 1])
			counts["temp_names"] += len(set(TEMP_RE.findall(func_text)))

			# stack_names: distinct stack(?:_\d+)? in the function
			counts["stack_names"] += len(set(STACK_RE.findall(func_text)))

			# flag_names: lines mentioning flags in the function
			flag_lines = 0
			for l in lines[start:end + 1]:
				if FLAG_RE.search(l):
					flag_lines += 1
			counts["flag_names"] += flag_lines

			# copy_backs: lines matching ^\s*\*p_\w+ = 
			copy_backs = 0
			for l in lines[start:end + 1]:
				if COPY_BACK_RE.match(l):
					copy_backs += 1
			counts["copy_backs"] += copy_backs

			# Clean function check
			is_clean = True
			# Check for goto
			if GOTO_RE.search(func_text):
				is_clean = False
			# Check for sub_ names
			if SUB_FUNC_RE.match(name):
				is_clean = False
			# Check for unk_ names
			if UNK_RE.search(func_text):
				is_clean = False
			# Check for rom_ names
			if ROM_RE.search(func_text):
				is_clean = False
			# Check for register names
			if reg_names:
				is_clean = False
			# Check for flag names
			if flag_lines > 0:
				is_clean = False
			# Check for temp names
			if TEMP_RE.search(func_text):
				is_clean = False
			# Check for stack names
			if STACK_RE.search(func_text):
				is_clean = False
			# Check for bus access
			if BUS_RE.search(func_text):
				is_clean = False
			# Check for ROM reads
			if ROM_READ_RE.search(func_text) or DATA_READ_RE.search(func_text):
				is_clean = False
			# Check for AS/AT
			if WIDE_RE.search(func_text):
				is_clean = False
			# Check for copy backs
			if copy_backs > 0:
				is_clean = False
			# Check for invalid_jump
			if INVALID_RE.search(func_text):
				is_clean = False

			if is_clean:
				counts["clean_functions"] += 1

	# Set the distinct name counts
	counts["unk_names"] = len(all_unk_names)
	counts["rom_names"] = len(all_rom_names)

	# clean_functions per thousand
	if counts["functions"] > 0:
		counts["clean_functions"] = int(counts["clean_functions"] * 1000 / counts["functions"])
	else:
		counts["clean_functions"] = 0

	return counts


def load_baseline(path):
	"""Load the baseline counts from the file."""
	baseline = {}
	if path.exists():
		for line in path.read_text().splitlines():
			line = line.strip()
			if not line:
				continue
			parts = line.split()
			if len(parts) >= 2:
				key = parts[0]
				try:
					value = int(parts[1])
					baseline[key] = value
				except ValueError:
					pass
	return baseline


def save_baseline(path, counts):
	"""Save the counts as the baseline."""
	lines = []
	for key in KEY_ORDER:
		lines.append(f"{key} {counts[key]}")
	path.write_text("\n".join(lines) + "\n")


def main():
	parser = argparse.ArgumentParser(description="Count the decompiler's leftovers in a decompiled C program.")
	parser.add_argument("--src", type=Path, default=Path("build/decompiled"), help="Directory with the .c files")
	parser.add_argument("--save", action="store_true", help="Write the counts as the baseline")
	args = parser.parse_args()

	baseline_path = Path("tools/noise_baseline.txt")

	counts = count_noise(args.src)

	if args.save:
		save_baseline(baseline_path, counts)
		print(f"Baseline saved to {baseline_path}")
		return

	baseline = load_baseline(baseline_path)

	# Print the table
	print(f"{'key':<20} {'now':>10} {'baseline':>10} {'change':>10}")
	for key in KEY_ORDER:
		now = counts[key]
		base = baseline.get(key, 0)
		change = now - base
		print(f"{key:<20} {now:>10} {base:>10} {change:>10}")

	# Check for failure conditions
	if baseline:
		failures = []
		for key in KEY_ORDER:
			if key in ("functions", "lines", "trace_calls", "clean_functions"):
				continue
			if counts[key] > baseline.get(key, 0):
				failures.append(f"{key} went up from {baseline.get(key, 0)} to {counts[key]}")
		if counts["clean_functions"] < baseline.get("clean_functions", 0):
			failures.append(f"clean_functions went down from {baseline.get('clean_functions', 0)} to {counts['clean_functions']}")
		if failures:
			print("\nFailures:")
			for f in failures:
				print(f"  {f}")
			sys.exit(1)


if __name__ == "__main__":
	main()
