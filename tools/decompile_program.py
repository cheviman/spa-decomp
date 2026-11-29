"""
Name:        decompile_program.py
Description: Sonic Pocket Adventure's TLCS-900/H program decompiled into C, through arcade-decomp's decompiler
             (tools/core/decompiler/) with console-decomp's TLCS-900/H frontend (tlcs900/)
Version:     0.1.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The program as tools/recompile.py finds it (the listing's instructions, the BIOS's the traces ran, the two copies
in RAM; the entries, the jumps ngpref --jumps saw, the register banks ngpref --banks saw) split into functions
(tlcs900/analysis.py), each lifted to IR (tlcs900/function.py), and the decompiler's passes as
arcade-decomp's decompile_sound.py runs them for a Z80: the stack, the data flow, the registers each function
keeps, the conditions, then the names, the structures and the C (tlcs900/emit.py). The object loop's call
(RunObjList's CALL T,XWA) is a handler's call through the object's slot 0, and XIZ, the object, is the program's
context (a global variable of the C). symbols.txt's var lines with no type take the widest the code reads or
writes them with (build/decompiled/symbols_typed.txt), its io lines a byte.
  py tools/decompile_program.py [--check] [--out build/decompiled] (with recompile.py's --trace --jumps --banks)
--check builds every function's IR and runs the analysis, and reports, writing nothing.
"""
import argparse
import re
import sys
import time
import types
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "console"))
sys.path.insert(0, str(ROOT / "tools" / "core"))
sys.path.insert(0, str(ROOT / "tools"))

# arcade-decomp's drivers read a game_profile at import: this program is not the V60's they work on, only their
# helpers are used
_profile = types.ModuleType("game_profile")
_profile.ROOT, _profile.GUARD, _profile.GAME, _profile.CPU, _profile.BINARY = ROOT, "SPA", "spa", "TLCS-900/H", "spa"
_profile.ROM_SET_TITLE = "Sonic the Hedgehog Pocket Adventure"
_profile.rom = types.ModuleType("rom")
_profile.rom.PROGRAM_AREAS = ((0x200000, 0x400000), (0xFF0000, 0x1000000))
_profile.rom.canonical_address = lambda address: address
sys.modules.setdefault("game_profile", _profile)

import recompile  # noqa: E402
from extract_assets import find_rom  # noqa: E402
from decompiler import conditions, cpu, dataflow, memory, preserved, signatures, stack  # noqa: E402
from tlcs900 import lift, profile  # noqa: E402
from tlcs900.analysis import Program  # noqa: E402
from tlcs900.function import Builder  # noqa: E402

BUILDER = None
OBJECT_CALL = 0x23774B        # RunObjList: CALL T,XWA, the object's routine from (XIZ+0)
# the calls of the code the program copies to 6E00 (tools/recompile.py's OVERLAYS): to the copy's source
REDIRECTS = {0x3F1F59: 0x3F1F79, 0x3F203B: 0x3F2195}
# LD XSP,(dword_4016): an object's routine ends (KillObject's way out), its JRL to MainLoop_Cont, the object
# loop's call's return address: a return from that call (Effect("object_end"))
OBJECT_ENDS = (0x23780E,)
# XWA, XBC, XDE, XHL of bank 0, XIX, XIY (the lift's numbers)
SCRATCH_REGISTERS = (0, 1, 2, 3, 16, 17)
TRACE_FUNCTIONS = False
# the cartridge's save area and the system's block after it: the flash the board keeps in its RAM (ngp/machine.h),
# not data of the game's assets
SAVE_AREA = (0x3F8000, 0x400000)


def load_program(args):
	"""The analysed program, its banks and its waits, as tools/recompile.py finds them."""
	image = Path(find_rom(args.rom)).read_bytes()
	bios = recompile.find_bios(args.rom).read_bytes()

	def read_byte(address):
		return bios[address - recompile.BIOS] if address >= recompile.BIOS else image[address - recompile.CARTRIDGE]

	rows = [line.split("\t") for line in (ROOT / "build" / "asm" / "cartridge_map.tsv").read_text(encoding="utf-8")
	        .splitlines() if not line.startswith("#")]
	instructions = {int(row[0], 16): int(row[1]) for row in rows if row[2] == "code"}
	instructions.update(recompile.bios_instructions(bios, args.trace)[0])

	def read_long(address):
		return sum(read_byte(address + offset) << (8 * offset) for offset in range(4))

	entries = {read_long(0x20001C) & 0xFFFFFF: None}
	entries.update({source: None for source in REDIRECTS.values()})
	# the interrupts' handlers: the functions the BIOS's vector table at FFFF00 starts (the program's own are
	# reached from them through the vectors in RAM)
	handlers = sorted({read_long(0xFFFF00 + 4 * index) & 0xFFFFFF for index in range(64)} & set(instructions))
	for table in (0xFFFF00, 0xFFFE00):
		for index in range(64):
			target = read_long(table + 4 * index) & 0xFFFFFF
			if target in instructions:
				entries.setdefault(target, None)
	for line in (ROOT / "symbols.txt").read_text(encoding="utf-8").splitlines():
		words = line.split("#", 1)[0].split()
		if len(words) >= 3 and words[1] == "func" and int(words[0], 16) in instructions:
			entries[int(words[0], 16)] = words[2]
	computed = {}
	for jumps in args.jumps:
		for line in Path(jumps).read_text(encoding="utf-8").splitlines():
			if line and not line.startswith("#"):
				origin, target = (int(word, 16) for word in line.split())
				computed.setdefault(origin, []).append(target)
	waits = [int(word, 16) for word in re.findall(r"0x([0-9A-Fa-f]{6})",
	                                                (ROOT / "runtime" / "src" / "frame_waits.c").read_text(encoding="utf-8"))]
	# the system calls: a SWI 1 right after LD RW3,n calls the BIOS's table's routine n (FFFE00 + 4n)
	from tlcs900 import disassembler as dis
	space = bytearray(0x1000000)
	for address, length in instructions.items():
		for offset in range(length):
			space[address + offset] = read_byte(address + offset)
	memory_image = dis.FlatMemory(bytes(space), 0xFFFFFF)
	order = sorted(instructions)
	system_calls = {}
	for position, address in enumerate(order):
		instruction = dis.decode(memory_image, address)
		if instruction.mnemonic != "swi" or instruction.operands[0].value != 1:
			continue
		# the LD RW3,n before it, back over instructions that go on to the next and leave W3 alone (the
		# handler multiplies W by 4 in its 8 bits: 0F0h, the debug BIOS's call, is entry C0h)
		for back in order[max(0, position - 12):position][::-1]:
			before = dis.decode(memory_image, back)
			if before.flow != dis.FLOW_NORMAL or (back + before.length) & 0xFFFFFF not in instructions:
				break
			if (before.mnemonic == "ld" and (before.operands[0].reg or "").upper() == "RW3"
			        and before.operands[1].mode == "immediate"):
				target = read_long(0xFFFE00 + ((4 * before.operands[1].value) & 0xFF)) & 0xFFFFFF
				if target in instructions:
					system_calls[address] = target
					entries.setdefault(target, None)
				break
			if any(register in before.text.upper() for register in ("W3", "WA3", "XWA3")):
				break
	# the SWI 1 handler's instructions up to its first PUSHW (the way back to its RETI, then the routine)
	code, at = [], read_long(0xFFFF04) & 0xFFFFFF
	while True:
		instruction = dis.decode(memory_image, at)
		if instruction.mnemonic == "pushw":
			break
		code.append(instruction)
		at += instruction.length
	# the RETs into a vector pushed just before (PUSHW (A+2), PUSHW (A), then no other stack operation): jumps
	# through the long at A, to where ngpref --jumps saw them go
	pushed_returns = {}
	for position, address in enumerate(order):
		first = dis.decode(memory_image, address)
		if first.mnemonic != "pushw" or position + 1 >= len(order):
			continue
		second = dis.decode(memory_image, order[position + 1])
		low, high = pushed_word(second), pushed_word(first)
		if second.mnemonic != "pushw" or low is None or high != low + 2:
			continue
		ret = following_ret(memory_image, instructions, (second.address + second.length) & 0xFFFFFF)
		if ret is not None:
			targets = tuple(sorted(set(computed.get(ret, ()))))
			pushed_returns[ret] = (low, targets, (first.address, second.address))
			for target in targets:
				entries.setdefault(target, None)
	program = Program(read_byte, instructions, entries, computed)
	program.system_call_code = code
	program.pushed_returns = pushed_returns
	program.handlers = handlers
	program.hand_over = read_long(0x20001C) & 0xFFFFFF
	program.system_calls = system_calls
	ran = recompile.load_banks(args.banks)
	# the code the program copies into RAM ran from its copy (6E00 on): its source, which the C calls (REDIRECTS),
	# runs in the banks the copy ran with
	for source, length, base in recompile.OVERLAYS:
		for offset in range(length):
			if base + offset in ran:
				ran.setdefault(source + offset, ran[base + offset])
	banks = recompile.function_banks(program, ran)
	return program, banks, waits


def pushed_word(instruction):
	"""The address a PUSHW of a word in memory at a fixed address pushes from, or None."""
	if instruction.mnemonic != "pushw" or len(instruction.operands) != 1:
		return None
	operand = instruction.operands[0]
	return operand.value if operand.mode == "memory" and operand.form == "absolute" else None


def following_ret(memory_image, instructions, start):
	"""The RET every path from 'start' comes to with no stack operation, call or jump out on the way (a
	conditional jump forward is followed both ways), or None."""
	from tlcs900 import disassembler as dis
	found, pending, seen = set(), [start], set()
	while pending:
		address = pending.pop()
		if address in seen:
			continue
		seen.add(address)
		if address not in instructions:
			return None
		instruction = dis.decode(memory_image, address)
		if instruction.mnemonic == "ret" and not any(operand.mode == "condition" for operand in instruction.operands):
			found.add(address)
			continue
		if instruction.mnemonic in ("push", "pushw", "pop", "call", "calr", "ret", "reti", "swi", "jp", "jrl") 				or "sp" in instruction.text.lower():
			return None
		following = (address + instruction.length) & 0xFFFFFF
		if instruction.flow == dis.FLOW_BRANCH and instruction.target is not None:
			if (instruction.target & 0xFFFFFF) <= address:
				return None
			pending.append(instruction.target & 0xFFFFFF)
		elif instruction.flow != dis.FLOW_NORMAL:
			return None
		pending.append(following)
	return found.pop() if len(found) == 1 else None


def configure():
	"""The TLCS-900/H's profile, and the program's own: XIZ the context, the objects' routine at slot 0."""
	cpu.use(profile.TLCS900)
	conditions.DIRECT_FLAGS = True
	dataflow.HANDLER_SLOTS = (0,)
	# XIZ, the object running; the SR's other bits and F''s, which the runtime shares for the interrupts; and
	# the SP of the functions whose stack stays in memory (decompiler/stack.py's MEMORY_SP), one for the whole
	# program as the CPU's: the hand-over's XSP to start with, so the objects' routines the object loop calls
	# push and pop where the original does, and the interrupts' handlers below them
	# and the registers the objects' routines leave to the next one the object loop runs, which may read them
	# before it writes them (3E6BEA's SetCameraMove takes the IY the routine before it left as the camera's Y
	# speed, 3E6E3D's the IX as the X speed): the scratch context, global variables in the functions that hand
	# them on (the routines and the handlers, the ones that call through the slot or wait, and their callers),
	# registers like the rest in the others (decompile.py's global_users)
	signatures.SCRATCH_CONTEXT = {register: 0xFFFFFFFF for register in SCRATCH_REGISTERS}
	signatures.CONTEXT = (lift.XIZ, lift.SR_REST, lift.F_ALT_REST, stack.MEMORY_SP) + SCRATCH_REGISTERS
	signatures.CONSTANT = {}
	memory.HOST = None
	memory.HOST_VARIABLES = frozenset()
	memory.HOST_SYNCED = frozenset()
	memory.ROM_FIELDS = frozenset()
	memory.ROM_FIELD_SYNCS = frozenset()


def build_functions(program, banks, waits):
	global BUILDER
	builder = BUILDER = Builder(program, banks, waits, slots={OBJECT_CALL: 0}, redirects=REDIRECTS,
	                            system_calls=program.system_calls, object_ends=OBJECT_ENDS,
	                            system_call_code=program.system_call_code, pushed_returns=program.pushed_returns)
	print(f"vectors:    {len(program.pushed_returns)} RETs into a pushed vector: " + ", ".join(
		f"{ret:06X} via {pointer:04X} to {' '.join(f'{target:06X}' for target in targets) or 'nothing seen'}"
		for ret, (pointer, targets, _) in sorted(program.pushed_returns.items())))
	built, failures = {}, []
	for entry in sorted(program.entries):
		try:
			built[entry] = builder.build(entry)
		except lift.Unsupported as problem:
			failures.append((entry, str(problem)))
	return built, failures




def stack_in_memory(function):
	"""decompiler/stack.py's own way out for a stack it cannot make slots of: SP the program's MEMORY_SP, every
	push, pop and access of the stack to memory."""
	from v60 import ir
	function.exits_caller = False
	function.memory_stack = True

	def change(node):
		if isinstance(node, ir.Reg) and node.index == cpu.current.sp:
			return ir.Reg(stack.MEMORY_SP, node.bits)
		return None
	for block in function.blocks.values():
		for index, statement in enumerate(block.statements):
			if isinstance(statement, ir.SetReg) and statement.index == cpu.current.sp:
				block.statements[index] = statement = ir.SetReg(stack.MEMORY_SP, statement.value)
			ir.map_statement(statement, change)
		ir.map_statement(block.end, change)


def slots_unwritable(function):
	"""True where the stack's slots cannot be C variables: a slot pushed at one width and popped at another
	(PUSH XWA ... POP WA), or a slot's address taken as a value."""
	from v60 import ir
	widths = defaultdict(set)
	for block in function.blocks.values():
		for statement in block.statements + [block.end]:
			if isinstance(statement, ir.SetStack):
				widths[statement.offset].add(statement.bits)
			for value in ir.statement_expressions(statement):
				for node in ir.walk(value):
					if isinstance(node, ir.Stack):
						widths[node.offset].add(node.bits)
					if isinstance(node, ir.Op) and node.name == "stack_address":
						return True
	return any(len(bits) > 1 for bits in widths.values())


def hands_stack_over(function):
	"""True where the function goes on into another (a tail call, a jump through a register) with the SP not
	where it started: what it pushed is the other's to pop (Timer0Int pushes XWA and jumps to the timer's
	callback, which pops it before its RETI), so its stack stays in memory, as the other's does. The stack
	analysis's own walk, on a copy, gives the SP at each block's start."""
	import copy
	from v60 import ir
	try:
		starts = stack.slots(copy.deepcopy(function))
	except stack.StackError:
		return False
	for label, block in function.blocks.items():
		if label not in starts or not isinstance(block.end, (ir.TailCall, ir.Switch)):
			continue
		sp, temps = starts[label], {}
		for statement in block.statements:
			if isinstance(statement, ir.SetTemp):
				offset = stack.offset_of(statement.value, sp, temps)
				if offset is not None:
					temps[statement.temp.name] = offset
			elif isinstance(statement, ir.SetReg) and statement.index == cpu.current.sp:
				offset = stack.offset_of(statement.value, sp, temps)
				if offset is not None:
					sp = offset
		if sp != 0:
			return True
	return False


def analyse(program, built, builder=None):
	"""Stack slots, the data flow, the registers each function keeps, the conditions; in place."""
	for entry, function in list(built.items()):
		if builder is not None and hands_stack_over(function):
			stack_in_memory(function)
			continue
		stack.analyse(function)
		if builder is not None and not getattr(function, "memory_stack", False) and slots_unwritable(function):
			built[entry] = function = builder.build(entry)
			stack_in_memory(function)
	analysis = types.SimpleNamespace(pointer_writes=[], pointer_tables={}, instructions=program.instructions)
	flow = dataflow.Program(built, analysis, program.handlers, signatures.CONTEXT)
	# (the scratch context registers are live where the objects' routines end: what the object loop runs next
	# reads what they leave; an interrupt's handler leaves nothing, it puts back what it uses)
	flow.scratch = dict(signatures.SCRATCH_CONTEXT)
	flow.boundaries = code_table(program, flow) - set(program.handlers)
	called = set()
	for function in built.values():
		for block in function.blocks.values():
			for statement in block.statements + [block.end]:
				if getattr(statement, "target", None) is not None:
					called.add(statement.target)
	signatures.OPEN = {entry for entry in program.orphans if entry in built and entry not in called}
	flow.declared = {}
	flow.solve()
	while sum(len(preserved.analyse(function, flow.call_writes, context=signatures.CONTEXT)) for function in built.values()):
		flow.solve()
	changed = sum(conditions.recover(function, flow) for function in built.values())
	if changed:
		flow.reset()
		flow.solve()
	flow.conditions_recovered = changed
	from decompile import global_users
	signatures.GLOBAL_USERS = global_users(built, flow)
	return flow


def code_table(program, flow):
	"""The code the runtime calls by address: the interrupts' handlers the BIOS's vectors start, and the objects'
	routines (what ngpref --jumps saw the object loop's call reach, and what the data flow saw stored where it
	reads them)."""
	table = set(program.handlers) | set(program.computed.get(OBJECT_CALL, ()))
	for targets in flow.slot_targets.values():
		table |= set(targets)
	return {address for address in table if address in flow.functions}


def access_widths(built):
	"""{address: the widest access the IR makes at it} for the work RAM's constant addresses."""
	from v60 import ir
	widths = defaultdict(int)
	for function in built.values():
		for block in function.blocks.values():
			for statement in block.statements:
				nodes = []
				if isinstance(statement, ir.Store):
					nodes.append((statement.address, statement.bits))
				for value in ir.statement_expressions(statement):
					for node in ir.walk(value):
						if isinstance(node, ir.Load):
							nodes.append((node.address, node.bits))
				for address, bits in nodes:
					if isinstance(address, ir.Const) and 0x4000 <= address.value < 0x7000:
						widths[address.value] = max(widths[address.value], bits)
	return widths


def program_data(address):
	"""Whether 'address' is the program's data the game loads from its assets: the cartridge but its save area,
	and the BIOS."""
	return 0x200000 <= address < SAVE_AREA[0] or address >= 0xFF0000


def data_names(symbols):
	"""{address: name} of symbols.txt's data labels without a type in the program's data: the names of the
	tables the C reads where the code reads them from a label's address."""
	found = {}
	for line in Path(symbols).read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if len(words) == 3 and words[1] == "data" and program_data(int(words[0], 16)):
			found.setdefault(int(words[0], 16), words[2])
	return found


def typed_symbols(built, out):
	"""symbols.txt with a type on every var line and bios line (the widest access; a byte where the code never
	reaches it by address) and on every io line (a byte), and its data lines with a type (names.txt's) as table lines: the
	cartridge's and the BIOS's tables the C reads by name."""
	widths = access_widths(built)
	lines = []
	for line in (ROOT / "symbols.txt").read_text(encoding="utf-8").splitlines():
		body, _, comment = line.partition("#")
		words = body.split()
		if len(words) >= 3 and words[1] == "bios":
			words[1] = "var"    # (the BIOS's work RAM, 6C00-6FFF, is RAM the program reads and writes as its own)
		if len(words) >= 4 and words[1] == "var":
			# symbols.txt's forms in the decompiler's: a value type stays (a pointer's structure is left for the
			# types' round), an array of values is NAME[COUNT] TYPE, a structure or an array of them a variable of
			# the widest access
			kind = words[3]
			match = re.fullmatch(r"([us](?:8|16|32))\[(\d+)\]", kind)
			if match:
				line = f"{words[0]}  var  {words[2]}[{match.group(2)}]  {match.group(1)}"
			elif re.fullmatch(r"[us](?:8|16|32)", kind):
				line = f"{words[0]}  var  {words[2]}  {kind}"
			else:
				line = f"{words[0]}  var  {words[2]}  u{widths.get(int(words[0], 16), 8)}"
			line += f"  #{comment}" if comment else ""
		elif len(words) == 3 and words[1] == "var":
			bits = widths.get(int(words[0], 16), 8)
			line = f"{words[0]}  var  {words[2]}  u{bits}" + (f"  #{comment}" if comment else "")
		elif len(words) == 3 and words[1] == "io":
			line = f"{words[0]}  io  {words[2]}  u8" + (f"  #{comment}" if comment else "")
		elif len(words) == 4 and words[1] == "data" and program_data(int(words[0], 16)):
			# a data label with a type (names.txt's): a table the C reads by name (an array: NAME[COUNT] TYPE)
			match = re.fullmatch(r"([us](?:8|16|32))\[(\d+)\]", words[3])
			if match:
				line = f"{words[0]}  table  {words[2]}[{match.group(2)}]  {match.group(1)}"
			else:
				line = f"{words[0]}  table  {words[2]}  {words[3]}"
			line += f"  #{comment}" if comment else ""
		lines.append(line)
	out.write_text("\n".join(lines) + "\n", encoding="utf-8")
	return out


def check(program, built, failures):
	print(f"functions:  {len(built)} built, {len(failures)} not")
	for entry, problem in failures[:20]:
		print(f"  {entry:06X}  {problem}")
	start = time.time()
	flow = analyse(program, built)
	found = signatures.compute(flow)
	print(f"analysis:   {time.time() - start:.0f} s, {flow.conditions_recovered} conditions recovered, "
	      f"{sum(1 for function in built.values() if getattr(function, 'memory_stack', False))} stacks in memory")
	sizes = Counter(len(signature.params) for signature in found.values())
	print("parameters: " + ", ".join(f"{count}: {number}" for count, number in sorted(sizes.items())))
	return 0


def main():
	parser = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
	parser.add_argument("--rom", default=str(ROOT / "rom"))
	parser.add_argument("--trace", nargs="*", default=[])
	parser.add_argument("--jumps", nargs="*", default=[])
	parser.add_argument("--banks", nargs="*", default=[])
	parser.add_argument("--out", default=str(ROOT / "build" / "decompiled"))
	parser.add_argument("--checks", action="store_true",
	                    help="a build for the checks: a jump past a switch's targets stops the program")
	parser.add_argument("--trace-functions", action="store_true",
	                    help="a build for the checks: every function starts with ngp_trace_function(its address)")
	parser.add_argument("--check", action="store_true")
	args = parser.parse_args()
	program, banks, waits = load_program(args)
	configure()
	from decompiler import emit as core_emit
	core_emit.CHECKED_JUMPS = args.checks
	global TRACE_FUNCTIONS
	TRACE_FUNCTIONS = args.trace_functions
	built, failures = build_functions(program, banks, waits)
	if args.check:
		return check(program, built, failures)
	if failures:
		raise SystemExit(f"{len(failures)} functions do not lift, the first: {failures[0][0]:06X} {failures[0][1]}")
	return write_c(program, built, Path(args.out))


def write_c(program, built, out):
	"""The C: the data flow's results cleaned (decompile_sound.write_c's passes), the names of symbols.txt on the
	console's memory map, each function written by tlcs900/emit.py's Writer, into out/."""
	import disassemble
	from decompile import IDENTIFIER, call_results, grouped_prototypes, source_files, write_sources
	from decompiler import cleanup, expressions, knownbits, pointers
	from tlcs900 import emit

	out.mkdir(parents=True, exist_ok=True)
	symbols = typed_symbols(built, out / "symbols_typed.txt")
	start = time.time()
	flow = analyse(program, built, BUILDER)
	found = signatures.compute(flow)
	print(f"analysis:   {time.time() - start:.0f} s")
	names = dict(program.names)
	for entry, name in names.items():
		if not IDENTIFIER.match(name):
			raise SystemExit(f"{entry:06X}: '{name}' cannot be a C function name")
	before = sum(len(block.statements) for function in built.values() for block in function.blocks.values())
	arguments = {}
	for entry, signature in found.items():
		registers = {value[1] for value in signature.params - signature.results if value[0] == "r"}
		returned = next(iter(signature.results)) if len(signature.results) == 1 else None
		if returned is not None and returned[0] == "r" and returned in signature.params:
			registers.add(returned[1])
		arguments[entry] = registers
	whole = set()
	live_after, live_at_start = {}, {}
	for entry, function in built.items():
		expressions.drop_repacks(function, flow)
		after, begin = cleanup.eliminate(flow, function, found[entry].results, signatures.CONTEXT, arguments)
		expressions.tidy(function, flow, after, whole)
		results_of_calls = call_results(function, found, flow)
		if expressions.propagate_constants(function, results_of_calls, signatures.CONTEXT) \
				| expressions.fold_kept_constants(function, results_of_calls, signatures.CONTEXT):
			after, begin = cleanup.eliminate(flow, function, found[entry].results, signatures.CONTEXT, arguments)
			expressions.tidy(function, flow, after, whole)
		if expressions.inline_registers(function, flow, after, whole):
			expressions.simplify_function(function)
		if expressions.switch_values(function, flow):
			after, begin = cleanup.eliminate(flow, function, found[entry].results, signatures.CONTEXT, arguments)
			expressions.tidy(function, flow, after, whole)
		knownbits.simplify(function, found[entry], signatures.CONTEXT, results_of_calls)
		expressions.simplify_function(function)
		live_after[entry] = after
		live_at_start[entry] = begin
	print(f"cleaned:    {time.time() - start:.0f} s")

	registers = {name.lower(): index for index, name in lift.NAMES.items()}
	known = disassemble.load_names(symbols, registers)
	# the cartridge's data but its save area, which is the flash the board keeps (read over its bus), and the BIOS's
	emit.ROM = ((0x200000, SAVE_AREA[0]), (0xFF0000, 0x1000000))
	emit.use_memory_map(known, {})
	typing = pointers.Program(built, flow, found,
	                          {entry: call_results(function, found, flow) for entry, function in built.items()},
	                          signatures.CONTEXT, known.targets, {}, {})
	fields, accesses = typing.run()
	through = [(hit[1], hit[2]) for found_fields in fields.values() for hit in found_fields.values() if hit[0] == "global"]
	named = memory.Memory(known, memory.accesses_of(built.values()) + through, data_names(ROOT / "symbols.txt"))
	always = {entry: set(summary.always) for entry, summary in flow.summaries.items()}
	emitter = emit.Emitter(built, found, names, named, always, pointers.Layouts(accesses, known), signatures.CONTEXT)
	emitter.writes = {entry: set(summary.writes) for entry, summary in flow.summaries.items()}
	emitter.param_pointers = {}
	emitter.flow = flow
	emitter.data_labels = {}
	emitter.code_labels = {}
	emitter.comments = dict(known.comments)
	emitter.param_names, emitter.result_names, emitter.local_sites, emitter.local_names = {}, {}, {}, {}
	texts, problems = {}, []
	writers = {entry: emit.Writer(emitter, function, live_after[entry], fields[entry], live_at_start[entry])
	           for entry, function in built.items()}
	for entry, writer in writers.items():
		try:
			texts[entry] = writer.write()
		except Exception as problem:            # (every function's problem is reported, not the first alone)
			problems.append((entry, f"{type(problem).__name__}: {problem}"))
	emitter.shared_results = emit.emit.shared_results(texts.values())
	for entry in texts:
		if emitter.shared_results.get(emitter.names.get(entry)):
			texts[entry] = writers[entry].write()
	if TRACE_FUNCTIONS:
		# (a build for the checks: each function says it started, for its order to be compared with the original's)
		for entry, text in texts.items():
			lines = text.split("\n")
			opening = lines.index("{")
			texts[entry] = "\n".join(lines[:opening + 1] + [f"\tngp_trace_function(0x{entry:06X}u);"] + lines[opening + 1:])
	(out / "entries.txt").write_text("".join(f"{entry:06X}\n" for entry in sorted(texts)), encoding="ascii")
	print(f"written:    {len(texts)} functions, {len(problems)} not, {time.time() - start:.0f} s")
	(out / "problems.txt").write_text("".join(f"{entry:06X} {names[entry]}: {problem}\n" for entry, problem in problems),
	                                  encoding="utf-8")
	kinds = Counter(problem.split(":")[0] + ": " + problem.split(":", 2)[-1][:60] for _, problem in problems)
	for kind, count in kinds.most_common(15):
		print(f"  {count:5} {kind}")
	if problems:
		return 1
	entries = sorted(texts)
	files = source_files(ROOT / "symbols.txt", entries, lambda entry: entry, "program_{number:02}",
	                     "the program's functions, part {number:02} (in the order of their addresses)")
	prototypes = grouped_prototypes(files, emitter.prototype)
	emitter.layouts.drop_unread(texts.values())
	context = ", ".join(emitter.context_name(index) for index in signatures.CONTEXT)
	(out / "program.h").write_text("#ifndef SPA_PROGRAM_H\n#define SPA_PROGRAM_H\n\n#include \"ngp/game.h\"\n\n"
	                               + f"/* the registers the whole program shares (table.c) */\nextern uint32_t {context};\n\n"
	                               + "\n".join(named.declarations()) + "\n\n" + "\n".join(emitter.layouts.declarations())
	                               + "\n\n" + "\n".join(prototypes) + "\n\n#endif\n", encoding="ascii")
	write_sources(out, files, texts, "program.h")
	write_table(program, flow, emitter, names, entries, out, named)
	left = sum(len(block.statements) for function in built.values() for block in function.blocks.values())
	gotos = sum(text.count("goto ") for text in texts.values())
	print(f"functions:  {len(entries)} in {out}")
	print(f"statements: {left} ({before - left} dead ones removed)")
	print(f"branches:   {flow.conditions_recovered} now compare values instead of flags")
	print(f"gotos:      {gotos}")
	return 0


def write_table(program, flow, emitter, names, entries, out, named):
	"""table.c: the registers the whole program shares; the code the runtime calls by address (the interrupts'
	handlers the BIOS's vectors start, the objects' routines the object loop's call finds in the object), through
	a wrapper where it takes parameters; the entry, the function the BIOS hands over to, with the registers it
	hands over (ngp_hand_over[], by the lift's numbers: 0-15 the banks' XWA...XHL, 16-19 XIX, XIY, XIZ, XSP); and
	the registry of the tables the C reads by name (ngp/game.h's game_tables), which the runtime sets from the
	game's assets."""
	from decompile import file_header
	from decompiler.emit import value_name
	table = sorted(address for address in code_table(program, flow) if address in entries)
	wrappers, rows = [], []
	for address in table:
		wrapper = emitter.wrapper(address)
		if wrapper is None:
			rows.append(f"\t{{ 0x{address:06X}u, {names[address]} }},")
		else:
			wrappers.append(wrapper)
			rows.append(f"\t{{ 0x{address:06X}u, call_{address:06X} }},")
	start = program.hand_over
	by_value, by_pointer = emitter.by_value(start), emitter.by_pointer(start)
	if emitter.returned(start) is not None or any(value[0] != "r" for value in by_value + by_pointer):
		raise SystemExit(f"{names[start]}: the entry takes flags or returns a value")
	entry = ["/* the function the BIOS hands over to, with the registers it hands over (what it hands back is",
	         "   dropped: it never comes back) */", "void ngp_game_entry(const uint32_t *hand_over)", "{"]
	if by_pointer:
		entry.append("\tuint32_t " + ", ".join(f"{value_name(value)} = hand_over[{value[1]}]" for value in by_pointer) + ";")
	arguments = [f"hand_over[{value[1]}]" for value in by_value] + [f"&{value_name(value)}" for value in by_pointer]
	entry += [f"\t{emitter.context_name(register)} = hand_over[{register}];" for register in SCRATCH_REGISTERS]
	entry += [f"\t{names[start]}({', '.join(arguments)});", "}"]
	context = ", ".join(emitter.context_name(index) for index in signatures.CONTEXT)
	parts = [file_header("table.c", "the registers the whole program shares, the code the runtime calls by address "
	                     "(the interrupts' handlers, the objects' routines) and the entry"),
	         '#include "program.h"', "",
	         "/* the registers the whole program shares: the runtime sets them from the hand-over */",
	         f"uint32_t {context};", ""]
	parts += wrappers
	parts += ["/* the registers the objects' routines leave to each other (the scratch context): the runtime keeps them",
	          "   around an interrupt's handler, as its pushes and pops do */",
	          "uint32_t *const ngp_game_scratch[] = { " + ", ".join(f"&{emitter.context_name(register)}" for register in SCRATCH_REGISTERS) + " };",
	          f"const unsigned ngp_game_scratch_count = {len(SCRATCH_REGISTERS)};", ""]
	parts += ["/* the code the runtime calls by address: the interrupts' handlers and the objects' routines */",
	          "const ngp_code_entry ngp_game_code[] =", "{"] + rows + ["};", "",
	          f"const unsigned ngp_game_code_count = {len(rows)};", ""] + entry
	parts += ["", "/* the tables the C reads by name: each one's pointer, which the runtime sets to its copy of the piece of",
	          "   the game's assets of that name (ngp_game_load_data) */"] + memory.table_registry(named.loaded_tables(), 6)
	(out / "table.c").write_text("\n".join(parts) + "\n", encoding="ascii")
	print(f"code table: {len(rows)} addresses ({len(wrappers)} through wrappers), entry {names[start]}")


if __name__ == "__main__":
	sys.exit(main())
