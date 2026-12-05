"""
Name:        decompile_sound_program.py
Description: decompiles Sonic Pocket Adventure's Z80 sound driver into C, with the timing model's blocks, through
             arcade-decomp's tools/core/decompile_sound.py
Version:     0.1.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The core's sound decompiler, given this board: its profile (game_profile, which it reads at import) says where the
driver is (sound/SoundDriver.bin in your cartridge, which the game copies to the Z80's RAM at 0000: LoadSoundDriver)
and what of the Z80's map is the console's (the T6W28 at 4000-4001, the byte the two CPUs pass at 8000, C000 the
TLCS-900/H's INT5), and the Z80's memory map for its emitter: the RAM it shares with the TLCS-900/H, 0000-0FFF,
which holds the driver's code and tables as well as its variables (no ROM of its own: what it reads of the driver's
data, it reads in that RAM, where the game put it). sound_symbols.txt has the entries, the main loop's top and the
jump table. The C goes to build/decompiled_sound/, the blocks of the timing model to its timing.txt.

Usage: py tools/decompile_sound_program.py [--check] [--checks]  (the core's options; --out and --timing are set)
"""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "core"))
sys.path.insert(0, str(ROOT / "tools"))

NL = chr(10)
DRIVER = (0x3E85AE, 2549)
SIGNATURE = 0x40       # the driver's bytes the sound side recognises it by (write_signature)        # SndDrvData in the cartridge's space, its length (assets.txt: sound/SoundDriver.bin)


def load_set(folder):
	return folder


def build_sound(folder):
	"""The Z80's 64 KB as the game leaves them: the driver at 0000."""
	from extract_assets import find_rom
	cartridge = Path(find_rom(str(folder))).read_bytes()
	start = DRIVER[0] - 0x200000
	image = bytearray(0x10000)
	image[:DRIVER[1]] = cartridge[start:start + DRIVER[1]]
	return bytes(image)


_profile = types.ModuleType("game_profile")
_profile.ROOT, _profile.GUARD, _profile.GAME, _profile.CPU, _profile.BINARY = ROOT, "SPA", "spa", "Z80", "spa"
_profile.ROM_SET_TITLE = "Sonic the Hedgehog Pocket Adventure"
_profile.rom = types.ModuleType("rom")
_profile.rom.load_set, _profile.rom.build_sound = load_set, build_sound
# (disassemble.py, which the core reads the names with, wants the main program's areas: the cartridge's)
_profile.rom.PROGRAM_AREAS = ((0x200000, 0x400000), (0xFF0000, 0x1000000))
_profile.rom.canonical_address = lambda address: address
_profile.SOUND_HARDWARE = [(0x4000, 0x4002, "PSG"), (0x8000, 0x8001, "COMM"), (0xC000, 0xC001, "MAIN_INT5"),
                           (0xF000, 0xF008, "LOOP")]    # (the runtime's places for the main loop's registers)
_profile.SOUND_NOTES = {
	"variables": ["/* the driver's variables, in the RAM it shares with the TLCS-900/H (0000-0FFF) */"],
	"scoped": ["/* shared RAM as one family of functions uses it */"],
	"tables": ["/* the driver's tables, in that RAM */"],
	"hardware": ["/* the console's: the T6W28, the byte the two CPUs pass, the TLCS-900/H's INT5 */"],
}
_profile.SOUND_BLOCK_FETCHES = False     # (the driver never reads R)
sys.modules["game_profile"] = _profile

from z80 import emit  # noqa: E402

emit.SHARED_RAM = (0x0000, 0x1000)
emit.PROGRAM_ROM = (0x1000, 0x1000)      # (none: the driver runs from the shared RAM)

import dataclasses  # noqa: E402

from decompiler import cpu, signatures, stack  # noqa: E402
from v60 import ir  # noqa: E402

# the Z80's profile with LEFT_CALLER (decompiler/stack.py): the driver drops a return address (StreamCmd5's way out
# at 043D, below)
cpu.Z80 = dataclasses.replace(
	cpu.Z80, registers=cpu.Z80.registers + (stack.LEFT_CALLER,),
	register_bits={**cpu.Z80.register_bits, stack.LEFT_CALLER: 8},
	register_names={**cpu.Z80.register_names, stack.LEFT_CALLER: "left_caller"},
	variable_names={**cpu.Z80.variable_names, stack.LEFT_CALLER: "left_caller"})
stack.COUNT_LEFT_CALLER = True    # (the event reader leaves; the main loop, which checks after 05C2, must not)

import decompile_sound  # noqa: E402

A_ALT = 10         # the lift's A' (tools/core/z80/lift.py)
HANDLERS = (0x0038, 0x0066)    # the IRQ's handler (IM 1) and the NMI's: they take nothing and hand nothing back
# what a turn of the main loop reads before it writes it, which the turn before left (the data flow's reads at its
# top): BC, DE, IX, IY. The board calls the loop a turn at a time: the loop leaves them in the runtime's places for
# them (LOOP_REGISTERS, on the Z80's bus where nothing is) as it goes back to the board, and takes them back as it
# starts (keep_loop_registers)
SCRATCH_REGISTERS = ()
LOOP_REGISTERS = {0: 0xF000, 1: 0xF002, 3: 0xF004, 4: 0xF006}    # BC, DE, IX, IY
LOOP = 0x026B
RESTART = 0x0584   # 057D: "ld hl,0; push hl; retn": the NMI's command 0 starts the driver again from 0000
# StreamCmd5's end of the stream (0436): "pop af; pop af; ret" drops its return address and the HL the event reader
# pushed before calling the command (0335), and returns for the event reader, whose caller writes A and the flags
# first (039F: XOR A): the two pops are its return address dropped, and the event reader's push a slot left behind
DROPPED = (0x043D, 0x043E)
# the driver writes into its own code: the operands of LD HL,nn (06A8, which 065D writes) and of four LD (HL),n
# (06CC, 06CF, 06D2, 06D5: 05FF, 061D, 0623, 0627) are the RAM's when they run, as the CPU fetches them
# (patched_operands finds them from the stores at fixed addresses into an instruction's operand); and the CALL at
# 02D2 goes to the callback its callers put at 02D3 (the channels' loop at 02BA: LD HL,callback before going
# there), one of CALLBACKS
PATCHED_CALL = (0x02D2, 0x02D3)
CALLBACKS = (0x0399, 0x0705, 0x0954, 0x069A, 0x06FA)   # 02B7, 02E3, 02E8, 05E8, 06E4

COMMANDS = (0x0381, 8, 0x05E5)   # the stream commands' table (a width and an address each), and the JP (HL) it goes by

from z80 import analysis as z80_analysis  # noqa: E402

_decode_all = z80_analysis.Program.decode_all


# What the 54 scenarios' runs recorded (build/runs/*.sound_jumps, in the order they give them), kept here so that a
# checkout with no runs makes the same C and timing.txt: without 050B, the C has no case for it at 05E5 and the model
# no block there (0507, 050B, 0511), and attract and objects_1-2 stop (the closing, 4-12-2026)
RECORDED = [(0x05E5, int(target, 16)) for target in
            "0297 02E8 0454 034A 03FB 06D8 0504 033C 03C3 03E8 04BA 050B 02DE 06EF".split()]


def recorded_jumps():
	"""Where the runs saw the JP (HL)s go (ngpref --sound-timing with NGP_SOUND_JUMPS: build/runs/*.sound_jumps),
	as (the jump's address, its target): 05F5's commands of C0h and up take the address out of the table at 09FB,
	in the sound data the game loads, which no table of the driver's says. RECORDED first, then any new ones."""
	found = list(RECORDED)
	for path in sorted((ROOT / "build" / "runs").glob("*.sound_jumps")):
		for line in path.read_text(encoding="ascii").split(NL):
			if line.strip():
				found.append(tuple(int(word, 16) for word in line.split()))
	return found


def decode_all(program):
	"""The core's decoding, with more targets for the JP (HL)s first (so that their code is decoded and walked):
	the stream commands' handlers, which the table at 05BA's jump goes to as well (08A8 takes the command's
	address out of the table at 0381 and goes to 05E0: a table of 3-byte entries, which sound_symbols.txt's jumps
	lines, of words, cannot say), and the targets the runs recorded."""
	start, count, jump = COMMANDS
	handlers = [program.mem.r16(start + 3 * index + 1) for index in range(count)]
	tables = program.analysis.jump_tables
	tables[jump] = list(dict.fromkeys(tables.get(jump, []) + handlers))
	for origin, target in recorded_jumps():
		targets = tables.setdefault(origin, [])
		if target not in targets:
			targets.append(target)
	_decode_all(program)


z80_analysis.Program.decode_all = decode_all

_configure = decompile_sound.configure


def configure():
	"""The core's, and A' shared: the timer's interrupt counts its ticks there (0038), the main loop reads them."""
	from decompiler import dataflow
	_configure()
	# A' and, as the scratch context, the registers one turn of the main loop leaves to the next (the board calls
	# it a turn at a time: the C it hands sound_05F5 for a command of C0h or more, the IX of the ticks before)
	signatures.SCRATCH_CONTEXT = {}
	signatures.CONTEXT = (A_ALT,)
	dataflow.HANDLER_SLOTS = (0,)    # (no call through a memory slot in the driver)


def analyse(program, built):
	"""The core's (decompile_sound.analyse), with the scratch context: live where the main loop's turn ends
	(its top, the boundary), global variables in the functions that hand it on (global_users)."""
	from decompiler import conditions, dataflow, preserved
	for function in built.values():
		stack.analyse(function)
	# (what drops its callers' return addresses goes back past them: 0436's, two; the core's decompile.py does it
	# for the main program, its sound decompiler not)
	stack.link_caller_exits(built)
	flow = dataflow.Program(built, program.analysis, list(HANDLERS), signatures.CONTEXT)
	# (the interrupts' handlers are no code nothing calls: they start with the registers of the code they interrupt,
	# which they put back)
	signatures.OPEN = decompile_sound.open_entries(program, built) - set(HANDLERS)
	flow.declared = decompile_sound.declared_results(program, signatures.OPEN)
	flow.scratch = dict(signatures.SCRATCH_CONTEXT)
	flow.boundaries = {address for address, symbol in program.symbols.items() if symbol.kind == "loop"}
	flow.solve()
	while sum(len(preserved.analyse(function, flow.call_writes, context=signatures.CONTEXT))
	          for function in built.values()):
		flow.solve()
	changed = sum(conditions.recover(function, flow) for function in built.values())
	if changed:
		flow.reset()
		flow.solve()
	flow.conditions_recovered = changed
	signatures.GLOBAL_USERS = global_users(built, flow)
	return flow


def global_users(built, flow):
	"""decompile.py's global_users without its seeds at the interrupts' points (every block of the driver is one:
	z80_block): the scratch registers are global variables in the main loop, the functions they only go through,
	and the callers of those; the IRQ and the NMI put back what they use."""
	from decompile import uses_register
	seeds = set(flow.boundaries)
	callers = {}
	for entry, function in built.items():
		for block in function.blocks.values():
			for statement in block.statements + [block.end]:
				if isinstance(statement, ir.Call):
					for target in flow.call_targets(statement):
						callers.setdefault(target, set()).add(entry)
				elif isinstance(statement, ir.TailCall):
					callers.setdefault(statement.target, set()).add(entry)
	found = {}
	for index in signatures.SCRATCH_CONTEXT:
		users = set(seeds)
		for entry, function in built.items():
			summary = flow.summaries.get(entry)
			goes_through = summary is not None and any(variable[0] == "r" and variable[1] == index
			                                           for variable in summary.reads | summary.writes)
			if goes_through and not uses_register(function, index):
				users.add(entry)
		pending = list(users)
		while pending:
			entry = pending.pop()
			for caller in callers.get(entry, ()):
				if caller not in users:
					users.add(caller)
					pending.append(caller)
		found[index] = users
	return found


decompile_sound.configure = configure
decompile_sound.analyse = analyse

_build_functions = decompile_sound.build_functions


def build_functions(program):
	"""The core's, with the driver's restart (RESTART's block): Effect("sound_restart"), which the runtime takes as
	the Z80 starting over at 0000, the calls and the NMI it was in left behind."""
	built, failures = _build_functions(program)
	if LOOP in built:
		keep_loop_registers(built[LOOP])
	patched = patched_operands(program)
	for function in built.values():
		for block in function.blocks.values():
			read_patched_operands(program, block, patched)
	for function in built.values():
		for block in function.blocks.values():
			copies_through_stack(program, block)
			if DROPPED[1] in getattr(block, "addresses", ()):
				drop = ir.SetReg(lift_registers().SP, ir.op("add", (ir.Reg(lift_registers().SP, 16), ir.const(2, 16)), 16))
				drop.origin = DROPPED[0]
				kept, placed = [], False
				for statement in block.statements:
					if getattr(statement, "origin", None) in DROPPED and not (
							isinstance(statement, ir.Effect) and statement.name in ("z80_block", "z80_cycles")):
						if not placed:
							kept.append(drop)
							placed = True
						continue
					kept.append(statement)
				block.statements = kept
			if RESTART in getattr(block, "addresses", ()) and isinstance(block.end, ir.Return):
				timing = [statement for statement in block.statements
				          if isinstance(statement, ir.Effect) and statement.name in ("z80_block", "z80_cycles")]
				block.statements = timing + [ir.Effect("sound_restart")]
	return built, failures


decompile_sound.build_functions = build_functions


def keep_loop_registers(function):
	"""The main loop's registers between its turns: loaded from LOOP_REGISTERS where its first block starts (after
	its time), stored there before every way back to the board. A pair whose bytes the loop uses apart (pairs.py's
	B, C, D, E) is kept as those bytes."""
	from z80 import lift
	split = {lift.BC: (11, 12), lift.DE: (13, 14)}
	used = set()
	for block in function.blocks.values():
		for statement in block.statements + [block.end]:
			if isinstance(statement, ir.SetReg):
				used.add(statement.index)
			for expression in ir.statement_expressions(statement):
				used |= {node.index for node in ir.walk(expression) if isinstance(node, ir.Reg)}
	loads, stores = [], []
	for register, address in LOOP_REGISTERS.items():
		high_low = split.get(register)
		if high_low and (high_low[0] in used or high_low[1] in used):
			for index, offset in zip(high_low, (1, 0)):
				value = ir.Temp(f"kept_{index}", 8)
				loads += [ir.SetTemp(value, ir.Load(ir.const(address + offset, 16), 8)), ir.SetReg(index, value)]
				stores.append(ir.Store(ir.const(address + offset, 16), ir.Reg(index, 8), 8))
		else:
			value = ir.Temp(f"kept_{register}", 16)
			loads += [ir.SetTemp(value, ir.Load(ir.const(address, 16), 16)), ir.SetReg(register, value)]
			stores.append(ir.Store(ir.const(address, 16), ir.Reg(register, 16), 16))
	entry = function.blocks[function.entry]
	timing = 1 if entry.statements and isinstance(entry.statements[0], ir.Effect) else 0
	entry.statements[timing:timing] = loads
	for block in function.blocks.values():
		if isinstance(block.end, ir.Return):
			block.statements += [ir.Store(store.address, store.value, store.bits) for store in stores]


def patched_operands(program):
	"""{address of an instruction: (address of its operand, width)} for the operands the program writes at a fixed
	address (LD (nn),A, LD (nn),rr): what the code fetches there is the RAM's when it runs."""
	instructions = program.analysis.instructions
	starts = {}
	for address, instruction in instructions.items():
		for offset in range(1, instruction.length):
			starts[(address + offset) & 0xFFFF] = address
	found = {}
	for instruction in instructions.values():
		if instruction.mnemonic != "ld" or len(instruction.operands) != 2:
			continue
		target, source = instruction.operands
		if target.mode != "direct":
			continue
		written = getattr(target, "value", None)
		if written is None or written not in starts:
			continue
		width = 8 if source.reg == "a" else 16
		found[starts[written]] = (written, width)
	return found


def read_patched_operands(program, block, patched):
	"""In 'block', the instructions whose operand the program writes: their constant becomes a read of the RAM at
	the operand (a temporary loaded before the instruction's statements); PATCHED_CALL's call goes through it to one
	of CALLBACKS."""
	from z80 import lift
	for address in list(getattr(block, "addresses", ())):
		if address == PATCHED_CALL[0]:
			for index, statement in enumerate(block.statements):
				if isinstance(statement, ir.Call) and getattr(statement, "origin", None) == address:
					target = ir.Temp(f"callback_{address:04X}", 16)
					load = ir.SetTemp(target, ir.Load(ir.const(PATCHED_CALL[1], 16), 16))
					load.origin = address
					call = ir.Call(address=target, choices=CALLBACKS, return_address=statement.return_address)
					call.origin = address
					block.statements[index:index + 1] = [load, call]
					break
			continue
		if address not in patched:
			continue
		operand, width = patched[address]
		instruction = program.analysis.instructions[address]
		original = program.mem.r8(operand) if width == 8 else program.mem.r16(operand)
		value = ir.Temp(f"fetched_{operand:04X}", width)
		load = ir.SetTemp(value, ir.Load(ir.const(operand, 16), width))
		load.origin = address

		def change(node):
			if isinstance(node, ir.Const) and node.bits == width and node.value == original:
				return value
			return None
		statements, placed = [], False
		for statement in block.statements:
			if getattr(statement, "origin", None) == address and not (
					isinstance(statement, ir.Effect) and statement.name in ("z80_block", "z80_cycles")):
				if not placed:
					statements.append(load)
					placed = True
				ir.map_statement(statement, change)
			statements.append(statement)
		block.statements = statements


def lift_registers():
	from z80 import lift
	return lift


def copies_through_stack(program, block):
	"""A PUSH of a pair and a POP of another right after it, in the same block, are a copy of one into the other
	(the Z80 has no LD HL,IY): the two instructions' statements become that copy, before the stack analysis
	makes a slot of it (which the same function may use at another width: 08E9's, then PUSH AF's)."""
	from z80 import lift
	pairs = {"bc": lift.BC, "de": lift.DE, "hl": lift.HL, "ix": lift.IX, "iy": lift.IY}
	instructions = program.analysis.instructions
	for address in list(block.addresses):
		first = instructions.get(address)
		if first is None or first.mnemonic != "push" or first.operands[0].reg not in pairs:
			continue
		following = (address + first.length) & 0xFFFF
		second = instructions.get(following)
		if second is None or second.mnemonic != "pop" or second.operands[0].reg not in pairs 				or following not in block.addresses:
			continue
		copy = ir.SetReg(pairs[second.operands[0].reg], ir.Reg(pairs[first.operands[0].reg], 16))
		copy.origin = address
		statements, placed = [], False
		for statement in block.statements:
			if getattr(statement, "origin", None) in (address, following) and not (
					isinstance(statement, ir.Effect) and statement.name in ("z80_block", "z80_cycles")):
				if not placed:
					statements.append(copy)
					placed = True
				continue
			statements.append(statement)
		block.statements = statements

_stack_analyse = stack.analyse
APART = -0x10000     # where the 8-bit uses of a slot also used at 16 bits go


def stack_analyse(function):
	"""The core's stack slots; then an offset the function uses at 16 bits (PUSH IX) and at 8 (PUSH AF's two
	bytes, at another moment) gets its 8-bit uses an offset of their own: the C writer makes one variable of a
	slot, at one width, and the pushes never overlap."""
	found = _stack_analyse(function)
	widths = {}
	for block in function.blocks.values():
		for statement in block.statements + [block.end]:
			if isinstance(statement, ir.SetStack):
				widths.setdefault(statement.offset, set()).add(statement.bits)
			for expression in ir.statement_expressions(statement):
				for node in ir.walk(expression):
					if isinstance(node, ir.Stack):
						widths.setdefault(node.offset, set()).add(node.bits)
	wide = {offset for offset, bits in widths.items() if 16 in bits}
	mixed = {offset for offset, bits in widths.items() if 8 in bits and (offset in wide or offset - 1 in wide)}
	if not mixed:
		return found

	def change(node):
		if isinstance(node, ir.Stack) and node.bits == 8 and node.offset in mixed:
			return ir.Stack(node.offset + APART, 8)
		return None
	for block in function.blocks.values():
		for index, statement in enumerate(block.statements):
			if isinstance(statement, ir.SetStack) and statement.bits == 8 and statement.offset in mixed:
				moved = ir.SetStack(statement.offset + APART, statement.value, 8)
				if hasattr(statement, "origin"):
					moved.origin = statement.origin
				block.statements[index] = statement = moved
			ir.map_statement(statement, change)
		ir.map_statement(block.end, change)
	return found


stack.analyse = stack_analyse

_emitter_init = emit.SoundEmitter.__init__


def emitter_init(self, *args, **kwargs):
	"""The core's sound emitter, with the registers the whole program shares (A', a global variable in C)."""
	_emitter_init(self, *args, **kwargs)
	self.context = tuple(signatures.CONTEXT)


emit.SoundEmitter.__init__ = emitter_init

_effect = emit.SoundWriter.effect


def effect(self, statement):
	if statement.name == "sound_restart":
		return ["sound_restart();"]
	return _effect(self, statement)


emit.SoundWriter.effect = effect


def main():
	out = ROOT / "build" / "decompiled_sound"
	arguments = [argument for argument in sys.argv[1:]]
	trace = "--trace-functions" in arguments
	arguments = [argument for argument in arguments if argument != "--trace-functions"]
	if "--check" not in arguments:
		arguments += ["--out", str(out), "--timing", str(out / "timing.txt")]
		# (always: without its default, a switch on a jump's target goes on in silence with an unknown one)
		arguments += [] if "--checks" in arguments else ["--checks"]
	sys.argv = [sys.argv[0]] + arguments
	status = decompile_sound.main()
	if status or "--check" in arguments:
		return status
	write_registers(out)
	write_signature(out / "timing.txt")
	write_entries(out, trace)
	return 0


def write_entries(out, trace):
	"""entries.txt, the functions' addresses (for the comparison with the entries MAME's Z80 reaches); with
	--trace-functions (a build for the checks), each function of the C starts with sound_trace(its address)."""
	import re
	program = decompile_sound.load_program()
	by_name = {name: address for address, name in program.names.items()}
	(out / "entries.txt").write_text("".join(f"{address:04X}" + NL for address in sorted(by_name.values())), encoding="ascii")
	if not trace:
		return
	definition = re.compile(r"^[A-Za-z_][A-Za-z_0-9 *]*?\b([A-Za-z_][A-Za-z_0-9]*)\(.*\)$")
	for path in sorted(out.glob("sound_*.c")):
		lines = path.read_text(encoding="ascii").split(NL)
		written = []
		for index, line in enumerate(lines):
			written.append(line)
			if line == "{" and index > 0:
				found = definition.match(lines[index - 1])
				if found and found.group(1) in by_name:
					written.append(chr(9) + f"sound_trace(0x{by_name[found.group(1)]:04X}u);")
		path.write_text(NL.join(written), encoding="ascii")


def write_signature(path):
	"""The driver's first 64 bytes (its reset, its restarts, its IRQ's handler: code, which nothing writes) as the
	timing table's 'driver' line: the sound side keeps the model, and runs the decompiled program, only while the
	shared RAM holds the game's driver (before the game loads it, the Z80 runs the BIOS's code)."""
	image = build_sound(ROOT / "rom")
	line = "driver 0000 " + image[:SIGNATURE].hex().upper()
	text = path.read_text(encoding="ascii")
	if "driver " not in text:
		path.write_text(text + line + NL, encoding="ascii")


def write_registers(out):
	"""registers.h and registers.c: the registers the whole sound program shares (A', and the scratch context
	where it is the global variable), each as wide as the Z80's register, and sound.h made to include them."""
	names = [cpu.Z80.register_names[register] for register in (A_ALT,) + SCRATCH_REGISTERS]
	types = {register: "uint8_t" if cpu.Z80.register_bits[register] == 8 else "uint16_t"
	         for register in (A_ALT,) + SCRATCH_REGISTERS}
	lines = [f"{types[register]} {cpu.Z80.register_names[register]}" for register in (A_ALT,) + SCRATCH_REGISTERS]
	header = decompile_sound.file_header("registers.h", "the registers the whole sound program shares: A', which the "
	                                     "timer's interrupt counts its ticks in, and the ones a turn of the main loop "
	                                     "leaves to the next")
	(out / "registers.h").write_text(header + "#ifndef SPA_SOUND_REGISTERS_H" + NL + "#define SPA_SOUND_REGISTERS_H" + NL + NL
	                                 + "#include <stdint.h>" + NL + NL
	                                 + "".join(f"extern {line};" + NL for line in lines) + NL + "#endif" + NL, encoding="ascii")
	source = decompile_sound.file_header("registers.c", "the registers the whole sound program shares")
	scratch = [cpu.Z80.register_names[register] for register in SCRATCH_REGISTERS]
	if not scratch:
		keep = ["/* (no scratch registers: the interrupts' handlers leave the shared ones as they are) */",
		        "void sound_registers_push(void)", "{", "}", "", "void sound_registers_pop(void)", "{", "}"]
	else:
		keep = ["/* an interrupt's handler pushes the registers it uses and pops them before it returns: the runtime keeps",
	        "   the scratch ones around it (sound_cpu.c), A' aside, which the timer's handler counts in */",
	        "static struct { " + " ".join(f"{types[register]} {cpu.Z80.register_names[register]};" for register in SCRATCH_REGISTERS)
	        + " } kept[4];", "static unsigned depth;", "",
	        "void sound_registers_push(void)", "{",
	        "	if (depth < 4)", "	{"] + [f"		kept[depth].{name} = {name};" for name in scratch] + ["	}", "	depth++;", "}", "",
	        "void sound_registers_pop(void)", "{", "	depth--;", "	if (depth < 4)", "	{"] + [
	        f"		{name} = kept[depth].{name};" for name in scratch] + ["	}", "}"]
	(out / "registers.c").write_text(source + "#include " + chr(34) + "registers.h" + chr(34) + NL + NL
	                                 + "".join(f"{line};" + NL for line in lines) + NL
	                                 + NL.join(keep).replace(chr(92) + "t", chr(9)) + NL, encoding="ascii")
	sound_h = out / "sound.h"
	text = sound_h.read_text(encoding="ascii")
	include = "#include " + chr(34) + "sound/support.h" + chr(34) + NL
	if "registers.h" not in text:
		text = text.replace(include, include + "#include " + chr(34) + "registers.h" + chr(34) + NL, 1)
		sound_h.write_text(text, encoding="ascii")
	print(f"registers:  {', '.join(names)} (registers.h)")


if __name__ == "__main__":
	sys.exit(main())
