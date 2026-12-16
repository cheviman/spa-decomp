# license:BSD-3-Clause
# copyright-holders:Sebastian Toyos
"""
Name:        hardware.py
Description: the console's hardware behind an interface in the decompiled C (docs/notes-hardware.md)
Version:     0.1.0
Created:     14-12-2026
Modified:    14-12-2026
Author:      Sebastian Toyos

Two levels. The functions that are only hardware (JOBS) are the Pocket's side as they are: their generated bodies go
to files of their own (pocket_*.c), and a port writes its own under the same names and signatures. The other
functions of the game do its work and reach the hardware by the calls of ngp/hardware.h: apply() writes them in place
of the accesses by address, on the C's final text. The BIOS's two files are the Pocket's side too and stay as they are.

The hardware's registers are recognised by their names; where an address is worked out, RULES says which function's
access it is. A register accessed with no rule, or a rule that matches nothing, stops the generation.
"""
import re
from pathlib import Path

# ---- the jobs: a function's name -> the file of the Pocket's side it goes to (tools/program_files.py) ----

POCKET_FILES = {
	"pocket_video": "the Pocket's side: the functions that only write the screen (tile maps, patterns, sprites, "
	                "palettes, window, line effects)",
	"pocket_sound": "the Pocket's side: the Z80's memory and timer, and the sample's stream to the DAC",
	"pocket_save": "the Pocket's side: the save blocks in the cartridge's flash (the BIOS's flash calls)",
	"pocket_link": "the Pocket's side: the serial port, its interrupt and its setup, and the link cable's driver "
	               "(the BIOS's communication calls)",
}
JOBS = dict.fromkeys((
	# what spa-gg's src/spa_video.c stands in for already, and DrawLvlBlock
	"ApplyWindow", "CopySprToVDP", "RefreshScrReg", "ApplyPalettes", "CopyReqTiles", "CopyScr1Buf", "CopyScr2Buf",
	"DrawMapColumn", "DrawMapRow", "DrawLvlBlock",
	# tile maps
	"ClearScrollMap", "FillTileMap", "FlipTMapMonoPal", "DoSomethingVDP", "DrawMapScreen", "CopyTileMap",
	"SSTube_PutTMap", "WriteFontTile", "CopyTilesByID", "DoPauseCursor", "Obj4E_PalDown", "Obj4E_SetRowPal",
	# tile patterns
	"ClearBackground", "CopyTileBlk", "LoadLevelTiles", "DoRingAnimation", "CopyPauseChars", "CopyNumTiles",
	"CopyNumTilesInv", "Obj4E_TurnReel",
	# sprites and palettes
	"ClearSprites", "LoadMonoPalette", "SwapPalRedBlue", "DbgPalRot", "SndTst_PalStep", "SndTest_PalRot",
	# the line effects: timer 0's callbacks, which hand over to each other through Timer0Callback
	"Tmr0_Plane2Spl1", "Tmr0_Plane2Spl2", "Tmr0_Plane2Spl3", "ScrlBands_Int", "ScrollPlane1", "ScrollPlane2",
	"ScrollPlane2b", "ShowP_Duel_Tmr0", "ShowP_Stry_Tmr0", "ShowP_M5_Tmr0", "RestartTimer0", "Tmr0Callbk_Stop",
	"SetTmr0Callback", "ClearTmr0Callbk", "Timer0Int",
), "pocket_video")
JOBS.update(dict.fromkeys(("RefreshZ80Timer", "CopyZ80Data", "WaitForZ80Tick", "DoDACStream", "StopDACStream"),
                          "pocket_sound"))
JOBS.update(dict.fromkeys(("SerialCommInit", "SerialComm_Int", "Serial_RecvData",
                          # the link cable's driver: the game's calls of the BIOS's communication routines through
                          # SYSTEM_CALL, with the interrupts off around each; the game's link code calls these
                          "Comm_RecvStart", "Comm_EnableRTS", "Comm_DisableRTS", "Comm_SendData", "Comm_Init",
                          "Comm_RecvWait", "Comm_GetData", "Comm_Receive", "Comm_MainGet"), "pocket_link"))
# a save block erased and written in the flash by the BIOS's calls, and its sums checked: the Pocket's save memory
JOBS["WriteSRAMBlock"] = "pocket_save"
# the files whose functions keep their accesses by address: the Pocket's side
POCKET_SIDE = set(POCKET_FILES) | {"bios", "bios_calls"}

# ---- the calls ----

# (the access, the register) -> the call; {value} is the value written. A tuple has the one value the call stands for
REGISTERS = {
	("write8", "TRUN"): ("ngp_read8(TRUN) & 0x8Eu", "video_raster_stop()"),
	("write8", "T01MOD"): "video_raster_clock({value})",
	("write8", "TREG0"): "video_raster_lines({value})",
	("write8", "VDPScrollPrio"): "video_planes_order({value})",
	("write8", "VDPBGColor"): "video_backdrop_select({value})",
	("write16", "VDPBGPal"): "video_backdrop_colour({value})",
	("write16", "VDPWindowPal"): "video_outside_colour({value})",
	("write8", "VDPWindowColor"): "video_window_colour({value})",
	("read8", "VDPSprScrollX"): "video_sprite_offset_x()",
	("write16", "PSGEnable"): [("0xAAAAu", "sound_driver_stop()"), ("0x5555u", "sound_driver_start()")],
	("read8", "Z80Comm"): "sound_comm_read()",
	("write8", "Z80Comm"): "sound_comm_write({value})",
	("write8", "Z80TriggerNMI"): ("1u", "sound_nmi()"),
	("read8", "Z80CmdCount"): "sound_done_count()",
	("write8", "WatchdogTimer"): ("0x4Eu", "watchdog_clear()"),
}
# function -> [(the access, the address's text, the value's text or None for any, the call)], the first that matches:
# the accesses at a worked out address that reach the hardware. {address} and {value} are the access's own
RULES = {
	"BreakFGCell": [("read16", "xde0", None, "video_map_get({address})"),
	                ("write32", "xde0", None, "video_map_put_pair({address}, {value})"),
	                ("write32", "LINKED(xde0, (uint16_t)(xde0 | xhl0))", None, "video_map_put_pair({address}, {value})")],
	"RemoveFGCell": [("write32", "xde0", None, "video_map_put_pair({address}, {value})"),
	                 ("write32", "LINKED(xde0, (uint16_t)(xde0 | xhl0))", None, "video_map_put_pair({address}, {value})")],
	"LoadPause_Box": [("write16", "dest", None, "video_map_put({address}, {value})"),
	                  ("read16", "src", None, "video_map_get({address})")],
	"LoadPause_Duel": [("write16", "dest", "ROMWORD(font_src)->Value", "video_tiles_put({address}, {value})"),
	                   ("write16", "dest", None, "video_map_put({address}, {value})"),
	                   ("read16", "src", None, "video_map_get({address})")],
	"SSTube_CopyTile": [("write16", "back_dest", None, "video_tiles_put({address}, {value})"),
	                    ("write16", "dest", None, "video_tiles_put({address}, {value})")],
	"ReadConfigData": [("read8", "src", None, "save_read({address})")],
	"SRWorkRefresh": [("read8", "src", None, "save_read({address})")],
	# (not CalcSRAMChkSum: it sums the save data's work copy, which is the C's storage (SRAMWorkData_rec), as often as a
	# save block of the flash; its read is then a reference's, ref_read8 (the RAM's accessor, spa_read8), which finds
	# the storage, and takes the bus where the address is not the work RAM's)
}

# function -> [(the text, what it becomes)]: where the game reaches the hardware with no access by address, through
# a register's address that it keeps in a variable (a read of the Z80's command counter by RAMBYTE), or by a loop of its
# own over the BIOS's RAM (the interrupt vectors the program puts in place). Each text is once in its function, and
# is written before the accesses are looked at. (The Z80's RAM, 7000-7FFF, is not the work RAM: a RAM record's macro
# there reads the board's byte past the work RAM only because the two follow each other, and the guard's build, which
# closes everything outside 4000-6FFF, stops on it: WaitForZ80Tick's read of the driver's timer, frame 455 of attract)
REWRITES = {
	"WriteZ80CmdWait": [
		("\tram_byte = Z80CmdCount;\n", ""),
		("\tuint32_t ram_byte = 0, xde0 = 0;\n", "\tuint32_t xde0 = 0;\n"),
		("RAMBYTE(ram_byte)->Value == Z80CmdExpect", "ngp_read8(Z80CmdCount) == Z80CmdExpect"),
	],
	# (WaitForZ80Tick is the Pocket side's: of the passes here only its rewrites are made there)
	"WaitForZ80Tick": [("RAMBYTE(ram_byte)->Value", "ngp_read8(ram_byte)")],
	"EntryPoint": [
		("\trom_word = IntVectors_ADDRESS;\n\tram_word = BIOSIntVectors_ADDRESS;\n\txbc0 = 0x24u;\n\tdo\n\t{\n"
		 "\t\tvectors_left = xbc0 - 1u;\n\t\tRAMWORD(ram_word)->Value = ROMWORD(rom_word)->Value;\n"
		 "\t\txbc0 = vectors_left;\n\t\tram_word += 2u;\n\t\trom_word += 2u;\n\t} while (vectors_left != 0u);\n",
		 "\tirq_vectors_install(IntVectors_ADDRESS);\n"),
		("\tuint32_t ram_word = 0, rom_word = 0, dest = 0, src = 0, xwa0 = 0;\n", "\tuint32_t dest = 0, src = 0, xwa0 = 0;\n"),
		("\tuint16_t bytes_left = 0, vectors_left = 0;\n", "\tuint16_t bytes_left = 0;\n"),
	],
}

# the interrupts and the frame's wait: the same calls in the same places, under the interface's names. The game's DI and
# EI are the SR's level written and then the EI call (the level is the C's: sr_rest): the pair is one call, whose
# Pocket's side does both, and an EI 7 with no level before it is a system call's (the SWI's, which the BIOS's entry
# masks): system_call_begin. A PUSH of the SR and its POP are irq_save and irq_restore
SR_LEVELS = [
	(re.compile(r"^(\t+)sr_rest = \(sr_rest & 0x8FFFu\) \| 0x7000u;\n\1ngp_ei\(7\);$", re.M), "irq_off();"),
	(re.compile(r"^(\t+)sr_rest = sr_rest & 0x8FFFu;\n\1ngp_ei\(0\);$", re.M), "irq_on();"),
	(re.compile(r"^(\t+)(\w+) = sr_rest & ~0xD7u;$", re.M), "irq_save"),
	(re.compile(r"^(\t+)sr_rest = (\w+);\n\1ngp_sr_written\(\);$", re.M), "irq_restore"),
]
EFFECTS = {
	"ngp_ei(7);": "system_call_begin();",
	"ngp_check();": "irq_point();",
	"ngp_reti();": "system_call_end();",
	"ngp_frame_wait();": "frame_wait();",
}

# what the BIOS keeps in its work area (6C00-6FFF) for the game: the name's read -> the call
BIOS_READS = {
	"BIOS_Joypad": "input_buttons()",
	"SysStateFlags": "input_state_flags()",
	"User_Shutdown": "system_shutdown_requested()",
	"User_Answer": "system_answer()",
	"NgpLangMode": "system_language()",
	"NgpOSMode": "system_os_mode()",
}
# the name's writes: the name -> (the call for NAME = X, what of NAME op= X is read first)
BIOS_WRITES = {
	"User_Shutdown": "system_shutdown_set",
	"User_Answer": "system_answer_set",
	"SysCallPtr": "system_call_select",
}

# the interface's calls, by name: none of them is a call of the game's code (tools/check_code_targets.py)
HEADER = Path(__file__).resolve().parent / "console" / "ngp" / "runtime" / "include" / "ngp" / "hardware.h"
CALLS = frozenset(re.findall(r"^\w+ (\w+)\(", HEADER.read_text(encoding="utf-8"), flags=re.M))

ACCESS = re.compile(r"\bngp_(read|write)(8|16|32)\(")


def _arguments(text, start):
	"""The arguments of the call whose "(" is before 'start', split at its top commas, and where its ")" ends."""
	depth, parts, first = 0, [], start
	for index in range(start, len(text)):
		letter = text[index]
		if letter in "([":
			depth += 1
		elif letter in ")]":
			if depth == 0:
				parts.append(text[first:index])
				return parts, index + 1
			depth -= 1
		elif letter == "," and depth == 0:
			parts.append(text[first:index])
			first = index + 1
	raise SystemExit(f"hardware.py: a call with no end: {text[start - 20:start + 60]!r}")


class _Function:
	def __init__(self, name, registers, counts, used):
		self.name, self.registers, self.counts, self.used = name, registers, counts, used

	def call(self, access, address, value):
		"""The interface's call in place of an access, or None: not the hardware's."""
		rule = REGISTERS.get((access, address))
		if rule is not None:
			if isinstance(rule, str):
				return rule.format(value=value)
			for wanted, call in [rule] if isinstance(rule, tuple) else rule:
				if value == wanted:
					return call
			return None
		for index, (wanted_access, wanted_address, wanted_value, call) in enumerate(RULES.get(self.name, ())):
			if access == wanted_access and address == wanted_address and wanted_value in (None, value):
				self.used.add((self.name, index))
				return call.format(address=address, value=value)
		return None

	def rewrite(self, text):
		"""'text' with its accesses of the hardware as calls, the innermost first."""
		done = []
		position = 0
		while True:
			match = ACCESS.search(text, position)
			if match is None:
				done.append(text[position:])
				return "".join(done)
			parts, end = _arguments(text, match.end())
			parts = [part.strip() for part in parts]
			access = match.group(1) + match.group(2)
			address = parts[0]
			value = parts[1] if len(parts) > 1 else None
			# (the accesses inside its own arguments first: they are made first)
			address = self.rewrite(address)
			value = None if value is None else self.rewrite(value)
			call = self.call(access, address, value)
			done.append(text[position:match.start()])
			if call is None:
				call = f"{match.group(0)}{', '.join([address] + ([value] if value is not None else []))})"
			else:
				self.counts[call.split("(")[0]] = self.counts.get(call.split("(")[0], 0) + 1
			done.append(call)
			position = end

	def rewrites(self, text):
		for before, after in REWRITES.get(self.name, ()):
			if text.count(before) != 1:
				raise SystemExit(f"hardware.py: {self.name}: a rewrite's text is not once in the function: {before[:60]!r}")
			text = text.replace(before, after)
			self.counts["rewrites"] = self.counts.get("rewrites", 0) + 1
		return text

	def effects(self, text):
		for pattern, call in SR_LEVELS:
			def level(match):
				name = call.split("(")[0]
				self.counts[name] = self.counts.get(name, 0) + 1
				if call == "irq_save":
					return f"{match.group(1)}{match.group(2)} = irq_save();"
				if call == "irq_restore":
					return f"{match.group(1)}irq_restore({match.group(2)});"
				return f"{match.group(1)}{call}"
			text = pattern.sub(level, text)
		for before, after in EFFECTS.items():
			found = text.count(before)
			if found:
				call = after.split("(")[0]
				self.counts[call] = self.counts.get(call, 0) + found
				text = text.replace(before, after)
		if re.search(r"\bngp_(?:ei|sr_written)\(", text):
			raise SystemExit(f"hardware.py: {self.name}: an EI or an SR written that has no call")
		return text

	def bios_area(self, text):
		for name, setter in BIOS_WRITES.items():
			def written(match):
				self.counts[setter] = self.counts.get(setter, 0) + 1
				operator, value = match.group(2), match.group(3)
				if operator:
					if not re.fullmatch(r"\w+", value):
						value = f"({value})"
					value = f"{BIOS_READS[name]} {operator} {value}"
				return f"{match.group(1)}{setter}({value});"
			text = re.sub(rf"^(\t+){name} ([|&^+\-]?)= (.*);$", written, text, flags=re.M)
		for name, call in BIOS_READS.items():
			# (outside the comments: a function's own comment may name it)
			lines = text.split("\n")
			for number, line in enumerate(lines):
				if not line.startswith("\t"):    # (a comment's lines and the function's first have no tab)
					continue
				lines[number], found = re.subn(rf"\b{name}\b(?!\s*(?:=[^=]|\+\+|--))", call, line)
				if found:
					self.counts[call[:-2]] = self.counts.get(call[:-2], 0) + found
			text = "\n".join(lines)
		for name in {**BIOS_READS, **BIOS_WRITES}:
			code = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
			if re.search(rf"\b{name}\b", code):
				raise SystemExit(f"hardware.py: {self.name}: {name} is used in a way that has no call")
		return text


def apply(texts, names, files, registers):
	"""(the functions' texts with the interface's calls, {call: how many}): 'texts' and 'names' are by entry, 'files'
	the generation's ([(path, description, entries)]) and 'registers' the names of the hardware's places."""
	side = {entry: path for path, _, entries in files for entry in entries}
	counts, used, changed, written = {}, set(), dict(texts), set()
	left = []
	for entry, text in texts.items():
		name = names[entry]
		written.add(name)
		if side[entry] in POCKET_SIDE:
			if name in REWRITES:
				changed[entry] = _Function(name, registers, counts, used).rewrites(text)
			continue
		function = _Function(name, registers, counts, used)
		text = function.bios_area(function.effects(function.rewrite(function.rewrites(text))))
		for match in ACCESS.finditer(text):
			parts, _ = _arguments(text, match.end())
			if parts[0].strip() in registers:
				left.append(f"{name}: {match.group(0)}{', '.join(part.strip() for part in parts)})")
		changed[entry] = text
	missed = [f"{name}: {rule[0]} of {rule[1]}" for name, rules in RULES.items()
	          for index, rule in enumerate(rules) if (name, index) not in used]
	absent = sorted((set(JOBS) | set(REWRITES)) - written)
	if left or missed or absent:
		raise SystemExit("\n".join(["hardware.py:"] + [f"  a register with no call: {line}" for line in left]
		                           + [f"  a rule that matched nothing: {line}" for line in missed]
		                           + [f"  a job that is no function: {name}" for name in absent]))
	return changed, counts
