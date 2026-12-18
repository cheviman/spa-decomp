"""
Name:        decompile_program.py
Description: Sonic Pocket Adventure's TLCS-900/H program decompiled into C, through arcade-decomp's decompiler
             (tools/core/decompiler/) with console-decomp's TLCS-900/H frontend (tlcs900/)
Version:     0.16.1
Created:     29-11-2026
Modified:    18-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The program: the listing's instructions, and the BIOS's code that the game can reach, found with no trace
(tools/static_targets.py: from the system calls the game makes and the interrupts, with the game's vectors in RAM,
by what writes them); the targets of every jump and call through a register, from the code and its tables
(game_targets); and the register bank of every instruction, from the one the BIOS sets just before it goes to the
game, the LDFs, and the PUSH SR and POP SR (code_banks). What the runs saw (ngpref --jumps, --trace and --banks) is
only a check of that. It is split into functions
(tlcs900/analysis.py), each lifted to IR (tlcs900/function.py), and the decompiler's passes as
arcade-decomp's decompile_sound.py runs them for a Z80: the stack, the data flow, the registers each function
keeps, the conditions, then the names, the structures and the C (tlcs900/emit.py). The object loop's call
(RunObjList's CALL T,XWA) is a handler's call through the object's slot 0, and XIZ, the object, is the program's
context (a global variable of the C). symbols.txt's var lines with no type take the widest the code reads or
writes them with (build/decompiled/symbols_typed.txt), its io lines a byte. The object a function runs on is its
family's (the objects' own variables, scoped lines): by its name, by a family line of symbols.txt, or as a state
the family's code puts in its own object (object_families; the last two in build/decompiled/families.txt).
  py tools/decompile_program.py [--check] [--out build/decompiled] (with recompile.py's --trace --jumps --banks)
--check builds every function's IR and runs the analysis, and reports, writing nothing.
The analysed program is kept in build/cache/, under a key of everything it comes from (analysis_key: the sources the
analysis runs, the dumps, the listing's map, the functions' addresses, the traces, jumps and banks), and taken from
there where nothing of that has changed: a change of the names, the types or the writer alone takes a minute instead
of ten. --no-cache neither takes it nor keeps it.
"""
import argparse
import ast
import dataclasses
import hashlib
import inspect
import pickle
import re
import shutil
import sys
import time
import types
from collections import Counter, defaultdict, namedtuple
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
import static_targets  # noqa: E402
from forms import bounds  # noqa: E402
from extract_assets import find_rom  # noqa: E402
from decompiler import conditions, cpu, dataflow, memory, preserved, signatures, stack  # noqa: E402
from tlcs900 import disassembler as dis, lift, profile  # noqa: E402
from tlcs900.analysis import Program  # noqa: E402
from tlcs900.function import Builder  # noqa: E402
import hardware  # noqa: E402
import object_pointers  # noqa: E402
import by_part  # noqa: E402
import program_files  # noqa: E402
import ram_addresses  # noqa: E402
import ram_literals  # noqa: E402
import ram_records  # noqa: E402
import ram_pointers  # noqa: E402
import ram_fields  # noqa: E402
import pointer_names  # noqa: E402
import ram_variables  # noqa: E402
import rom_arrays  # noqa: E402
import rom_refs  # noqa: E402
import rom_structs  # noqa: E402
import rom_walks  # noqa: E402
import page_links  # noqa: E402
import ref_values  # noqa: E402
import rom_indexes  # noqa: E402
import results  # noqa: E402
import carried  # noqa: E402
import use_names  # noqa: E402
import block_comments  # noqa: E402
import widths  # noqa: E402
import plain_casts  # noqa: E402
import enums  # noqa: E402
import halves  # noqa: E402
import pairs  # noqa: E402
import wide_reads  # noqa: E402
import routine_names  # noqa: E402
import routine_refs  # noqa: E402
import variable_names  # noqa: E402

BUILDER = None
# the data's addresses by name (step B of the assets' design): the lift marks the constant of every operand that the
# listing writes as a data label's address (ir.Mark, matched by the instruction: operand_labels()). The marks change
# nothing in the C; with it on, the analysis is a new one (analysis_key). Off by default
DATA_MARKS = True
# and the C names the marked constants by their labels (NAME_ADDRESS, the core's emit.MARK_NAMES), which program.h
# defines; names_printed.txt, beside table.c, says where each one comes from (tools/check_marks.py checks them). It needs
# DATA_MARKS. Off by default
DATA_NAMES = True
# a routine's address in the C by the routine's name too (NAME_ADDRESS, tools/routine_names.py): an object's state, a
# routine handed on, a case of a switch on one. The same number to the compiler: only the C's text changes, once
# everything that reads its words is done
ROUTINE_NAMES = True
# and every routine reached by address has a number, its row in table.c's table, which the C keeps and switches on
# (tools/routine_refs.py, the writer's last pass; it needs ROUTINE_NAMES)
ROUTINE_NUMBERS = True
# a function that hands results back through pointers is also written with all its ways back going on to one end, where
# it writes them back once, and that way is kept where it writes them back before fewer returns, with no more control
# variables and no gotos (decompile.ways_out_joined and keep_joined_ways, as arcade-decomp's write_c does)
JOIN_EXITS = True
# and, for each of them that still writes results back before an early return, what each of its other ways was found
# to be (the log's "ways out left:" lines): only printed, the C does not change
JOINED_REASONS = True
OBJECT_CALL = 0x23774B        # RunObjList: CALL T,XWA, the object's routine from (XIZ+0)
# the calls of the code the program copies to 6E00 (tools/recompile.py's OVERLAYS): to the copy's source
REDIRECTS = {0x3F1F59: 0x3F1F79, 0x3F203B: 0x3F2195}
# the LDIRs that copy code to the RAM (tools/forms/records.txt's "copied" lines): the link's interrupt (3F1CE0, 89
# bytes) to 6D26, and the flash's two routines (3F1F79, 115; 3F2195, 98) to 6E00
CODE_COPIES = (0x3F1CD9, 0x3F1F54, 0x3F2032)
# the copy that starts by its address in the RAM, not by a call: the serial receive's vector has it (SerialCommInit)
COPIED_HANDLERS = {0x6D26: 0x3F1CE0}
# The console going off is the host's: Bios_Shutdown, which the game's frame loop and the vertical blank call, and
# Bios_Sleep, where the power button's interrupt goes with the battery too low for it (or its SP, or the second flash
# chip, not as a game has them). The C has nothing after them. The power button's interrupt itself stays: it runs
# while the game does, and starts the count that turns the console off.
POWER_OFF = {0xFF27A2: "power_off", 0xFF1074: "power_off"}
# and what that interrupt goes on to only on a console that was not running a game: the cold start (the watchdog
# control's bit 4, which the game never clears) and the way out of the sleep (the word at 6C7C is not 5AA5h, as the
# BIOS's boot leaves it for the game)
POWER_STOPS = (0xFF204A, 0xFF1980)
# the BIOS's vertical blank handlers of its own screens (Bios_DoVBJob, Bios_StpVBlank, Bios_LogoVBlank): the runs
# recorded them before the hand-over and after the power off, where Bios_SetVBlHnd's callers put them in the vector.
# None of the code the game reaches in between does
SCREEN_HANDLERS = frozenset({0xFF1F8C, 0xFF4D0D, 0xFF590B})
# The BIOS's code in the C is what the game can reach from these, with no trace (tools/static_targets.py): the
# routines of the system calls it makes, by SWI 1 or by its own SYSTEM_CALL (the CALL T,(XIX) inside it), each with
# its number as a constant, and the handlers of these interrupts. Any other interrupt stops the program, as its vector
# has no function (docs/notes-rom.md, "What is kept, with no trace", says which ones can come).
SYSTEM_CALL, SYSTEM_CALL_JUMP = 0x3F1D40, 0x3F1D58
HANDLED = {0x04: "SWI 1", 0x20: "the power button", 0x2C: "the vertical blank", 0x30: "the Z80",
           0x40: "timer 0", 0x48: "timer 2 (the voice)", 0x60: "the serial port's receive",
           0x64: "the serial port's send", 0x70: "the A/D (the battery)"}
# the two SWI 1 that only a development console's cartridge makes (WriteSRAMBlock, with the header's byte 20001F at
# FFh): the calls 6 and 0F0h, which stay ngp_swi. This cartridge's byte is checked
DEBUG_SWIS = frozenset({0x237692, 0x2376A5})
# the game's vectors in RAM, which the interrupts' handlers go on to; and the long with the routine that the SWI 1's
# handler goes on to (SysCallPtr)
RAM_VECTORS = range(0x6FB8, 0x7000, 4)
SYSTEM_CALL_POINTER = 0x6C49
# WAVE_OUT's store of the voice's handler (DoDACStream) in the vector of the channel's timer, through the address in
# the channel's record (DACTmSetupPtrs). The channel, masked at 3F1D64, is still in A where it picks the record:
# between them there are a compare, the call of StopDACStream, which saves WA, a store, and the two ADDs of A to
# itself (by 4). Every other part is checked as it is read, and the addresses come from the cartridge's records
TABLE_WRITES = (static_targets.TableWrite(store=0x3F1DC0, value=0x3F1E2C, load=0x3F1D78, table=0x3F1DDC,
                                          masked=0x3F1D64, mask=3, offset=9),)
# The objects' routines (static_targets.object_routines). AddToGlobalLst2 makes the objects that have a place of their
# own (in XIY): the player, the one after it and the first one, at the addresses its calls give; the others are in
# the 30 records of 4Ch bytes from 401A on, with 494E for the one that is made with none free
MAKE_FIXED_OBJECT, OBJECT_RECORDS = 0x2377A5, range(0x401A, 0x499A)
FIXED_OBJECTS = frozenset({0x499C, 0x6708, 0x6754})
OBJECT_SIZE = 0x4C
# the stores of a routine through a register that has an object's address by what runs before them, which Values
# does not follow
OBJECT_BASES = {
	0x237775: "AddToGlobalList's, in the new object: XIY, from the free ones, or who calls AddToGlobalLst2",
	**dict.fromkeys((0x39CC16, 0x39CC4B, 0x39CC72, 0x39CC8D, 0x39CCB2), "DoSpring's, through its table: XIY, "
	                "which it loads with the player's address just before that jump (39CBD1)"),
}
# the other stores of 32 bits through a register at what it points at, with what each one writes. (A value that is
# always a number that is no instruction needs a line too: RemoveObject's FFFFFFFF is the only one that does not.)
OTHER_STORES = {
	0x23B75A: "the default times, in the save", 0x23B75D: "the default times, in the save",
	0x23BAA0: "a time trial's time, in the save", 0x23BFD1: "0, in the sprites",
	0x23C1E3: "0, in the list of sprites", 0x23E1F3: "a palette's colours",
	**dict.fromkeys((0x23E4E0, 0x23E55A, 0x23E562, 0x23E5B1, 0x23E5BD, 0x23E5CC, 0x23E5E4, 0x23E608, 0x23E621, 0x23E72A,
	                 0x23E745, 0x23E760, 0x23E7EE), "where a script is, in an object's record of its script (+1Eh)"),
	0x23E758: "asWriteLong's, at the byte of the object that the script says: none says one under 0Ch (the scripts' "
	          "data, not the code)",
	0x23E8CC: "a map's address, in the record of its plane",
	0x23E9CA: "a routine of the planes' list at 502E (nothing calls this code)",
	0x23F2F3: "the trial's level and the timer, at +2Eh, for the link",
	**dict.fromkeys((0x23F403, 0x23F4CD, 0x23F525, 0x23F58C), "a word of the link, at 504A"),
	**dict.fromkeys((0x291AEB, 0x291AF1, 0x291B00, 0x291B06, 0x291B0E, 0x291B14, 0x291B1C, 0x291B21, 0x291B65, 0x291B77,
	                 0x291B83, 0x291B89, 0x291BAE, 0x291BC0, 0x291BC9, 0x291BCE), "a block of a plane's map"),
	**dict.fromkeys((0x3986D4, 0x3986E6, 0x398709, 0x39871B), "0, in a plane's map"),
	0x39E8AF: "where a list of colours is, at +32h or +3Ch",
	0x3C9589: "where the special stage's colours are, in their record", 0x3C95A4: "the same, for the other way",
	**dict.fromkeys((0x3DC28D, 0x3DC316, 0x3DC3E2), "four letters of a name"),
	0x3F1A74: "0, in the sequences' list",
	0x3F1DC0: "the voice's handler, in a vector (TABLE_WRITES)",
	0x3F1EFC: "StopDACStream's RETI, at an address read from byte 8 of the channel's record, not 9 (NOWHERE)",
}
# StopDACStream's store: the table of the channels' records, and the byte its address is read from. No memory is
# there (it is the vector's address, moved up one byte), so it writes nothing; that is checked
NOWHERE = (0x3F1DDC, 4, 8)
# the instructions that change XIZ inside a PUSH and a POP of it: between them it is not the running object. (The
# others are the object loop's, the ones that take an object out, and the POPs.)
XIZ_CHANGES = (0x23BFF9, 0x23C06E, 0x23C081, 0x23C117, 0x23C16A, 0x23C173, 0x23C1B8, 0x23F214, 0x399D66, 0x3F2264)
XIZ_OBJECTS = frozenset({0x237706, 0x237721, 0x237734, 0x237743, 0x23774D, 0x2377E4, 0x23781A})
TableRead = static_targets.TableRead
OBJECT_READS = (
	# DoDeath, by the way to die: its calls have 1 to 4 (entry 0 is 0)
	TableRead(0x39C462, 0x39C45D, 0x39C431, 4, 0, 5, (0x39C45A, "A")),
	TableRead(0x39E3DF, 0x39E3CE, 0x39DE1A, 14, 4, 17, "LevelTable, by CurLevel: 39E5E2 adds one to it with no check"),
	TableRead(0x39F232, 0x39F1F9, 0x39F580, 4, 0, 122, "ObjectPtrList, by a byte of the object in the act's layout, or "
	          "of the one that makes it. The program also reads past its end: that stops", True),
	TableRead(0x3E1321, 0x3E131B, 0x3E15AC, 4, 0, 2, "off_3E15AC, by the byte +0Ah of the object's definition"),
)
# Every other jump and call through a register of the game, by where its target comes from. One in none of these, or
# in two, stops the generation. The ones through a table, with what bounds the index where the code does (the pause's
# menu, when it opens and in each frame after it, has the game mode, 0 to 4, or 5 in a special stage; 3 and FFh do not
# get to the second):
TABLE_JUMPS = {
	0x23BDAE: TableRead(0x23BDA9, 0x23BDA1, 0x23BBA0, 4, 0, 6, (0x23BDA1, "A")),
	0x23BE29: TableRead(0x23BE24, 0x23BE1C, 0x23BB88, 4, 0, 6, (0x23BE1C, "A")),
	0x39DA36: TableRead(0x39DA31, 0x39DA2C, 0x39DA11, 4, 0, 5, (0x39DA29, "A")),
	0x3CE52F: TableRead(0x3CE52D, 0x3CE527, 0x3CE563, 4, 0, 5, (0x3CE524, "L")),
	0x23EFF8: TableRead(0x23EFF6, 0x23EFF0, 0x23EFC7, 4, 0, 8, "a text's control code, from the text"),
	0x39CBE3: TableRead(0x39CBDE, 0x39CBD6, 0x39CBE5, 4, 0, 8, "a byte of the spring (+3Eh) at 39F838 (it is 2 at "
	                    "39FD01). Entries 5 and 7 have no target"),
	0x39DF41: TableRead(0x39DF3C, 0x39DF37, 0x39DF43, 4, 0, 17, "CurLevel: 39E5E2 adds one to it with no check"),
	0x39F25C: TableRead(0x39F254, 0x39F24E, 0x39F560, 8, 0, 4, "a byte of the object's definition (+0Ch)"),
	0x39FF24: TableRead(0x39FF1F, 0x39FF1A, 0x39FF38, 4, 0, 4, "a byte of the running object (+0Dh), from its path"),
	0x39FF36: TableRead(0x39FF31, 0x39FF2C, 0x39FF48, 4, 0, 4, "a byte of the running object (+0Dh), from its path"),
	0x3A0661: TableRead(0x3A065F, 0x3A0652, 0x3A0663, 4, 0, 8, "a byte of the running object (+10h): the boss", True),
	0x3A25C6: TableRead(0x3A25C1, 0x3A25BC, 0x3A25C8, 4, 0, 4, "a byte of the boss's list of colours"),
	0x3A281D: TableRead(0x3A2818, 0x3A2813, 0x3A2829, 4, 0, 6, "a byte of the boss's moves (the code only leaves out "
	                    "80h and over)"),
	0x3A41D7: TableRead(0x3A41D2, 0x3A41CD, 0x3A41D9, 4, 0, 4, "a byte of the table 3A41E9, less 1"),
	0x3C9438: TableRead(0x3C9433, 0x3C942E, 0x3C943A, 4, 0, 5, "a command of a tube's script"),
	0x3C9BD8: TableRead(0x3C9BD3, 0x3C9BC6, 0x3C9BDA, 4, 0, 13, "a command of a special stage's script"),
	0x3D6936: TableRead(0x3D6934, 0x3D692D, 0x3D7023, 4, 0, 44, "the room's number (+0Ch) less 1", False, 1),
	0x3DA33D: TableRead(0x3DA33B, 0x3DA335, 0x3DA442, 4, 0, 9, "how many of Obj26_Stages are not over the place: its last "
	                    "FFh does not stop FFh"),
	0x3E2A85: TableRead(0x3E2A83, 0x3E2A7D, 0x3E2B28, 3, 0, 4, "how many of Obj68_Ends are not over the count"),
	0x3E2C19: TableRead(0x3E2C17, 0x3E2C10, 0x3E2D08, 4, 0, 5, "a byte of the running object (+44h)"),
	0x3E4331: TableRead(0x3E432F, 0x3E4328, 0x3E463D, 4, 0, 3, "a byte of the running object (+0Ch)"),
}
# the ones into a table of jumps: the scripts' commands, and the conditions of asCondJump
JUMP_TABLES = {
	0x23E50A: static_targets.JumpTable(0x23E505, 0x23E50F, 3, 15, "a command of a script"),
	0x23E7DD: static_targets.JumpTable(0x23E7CA, 0x23E7F4, 4, 10, "a byte of a script's asCondJump"),
}
# the ones with constants in their register: the planes' drawing as they scroll, the level's music or the invincible
# one's, and the two ways to print a digit
CONSTANT_JUMPS = (0x23E945, 0x23E98F, 0x39D18A, 0x3D7C1D)
# the ones through a variable: timer 0's and a tile of the font's; and the ones through a field of the running
# object, with every store that puts a routine there: the HUD's two, a generic object's, and a boss's, once it ends
VARIABLE_JUMPS = {0x3A59D9: 0x68E4, 0x23EDBF: 0x5040}
FIELD_JUMPS = {
	0x39DCC5: static_targets.Field(0x38, (0x39DC5A,)), 0x39DCDA: static_targets.Field(0x3C, (0x39DC5D,)),
	0x39F298: static_targets.Field(0x3E, (0x39F259,)),
	0x3A0A07: static_targets.Field(0x32, (0x3A11DD, 0x3A1C83, 0x3A257B)),
}
FIELD_READS = (
	TableRead(0x39DC55, 0x39DC4B, 0x39DBBB, 8, 0, 5, (0x39DC48, "A")),
	TableRead(0x39DC58, 0x39DC4B, 0x39DBBB, 8, 4, 5, (0x39DC48, "A")),
	TableRead(0x39F257, 0x39F24E, 0x39F560, 8, 4, 4, "a byte of the object's definition (+0Ch)"),
)
# asCall's, and how many of them the listing has; and the one that never has a target: VBlankCallback only has
# another value than 0 by 20022E, which nothing calls (that is checked: it stops the program)
SCRIPT_CALL, SCRIPT_CALLS = 0x23E5DA, 36
NO_TARGET = {0x2000E7: (0x4006, 0x20022E)}
# the addresses of the code that an instruction has as a number, and that are no target found in the game: what they
# are. Any other one that is not a target stops the generation. (The data's lines of 3 and 4 bytes are checked too.)
OTHER_ADDRESSES = {
	0x3F1CE0: "the link's interrupt, which is copied to the RAM (COPIED_HANDLERS)",
	0x3F1F79: "a flash routine, which is copied to the RAM (REDIRECTS)", 0x3F2195: "a flash routine (the same)",
	0x3F1E2C: "the voice's handler, in a vector (TABLE_WRITES)", 0x3F1F0A: "StopDACStream's (NOWHERE)",
}
# An instruction with an address of the code has to be where a target that was found comes from, a comparison with
# it, the base of a table of jumps (JUMP_TABLES), one of OTHER_ADDRESSES, or here: one whose value nothing uses
UNUSED_ADDRESSES = {0x39C455: "DoDeath's, in XBC, which the entry of DeathRoutines takes the place of (39C462)"}
# and a line of 3 or 4 bytes of the data with one has to be an entry that a TableRead reads (or the start of the
# record it points at), an asCall, the cartridge's start, a vector of the table that is copied to the RAM (its
# address), or here: what reads it as something else
VECTOR_TABLE = 0x20024E
OTHER_LINES = {0x39F7D6: "LvlObjList's entry for level 10h, Test Stage 2: it is read as the place of the act's layouts, "
                         "and not as code"}
# What each jump or call through a register goes to (program.kinds, {kind: {target: the jumps and calls, or the vectors,
# that it is for}}). It is the caller's word which kind each one is of; the rest is checked (check_kinds). The kinds
# with no jump here: the interrupts' handlers the BIOS's table starts, the vectors' handlers, the system calls, and
# "unknown", the ones of UNREACHED that are of no other kind. The C has none of the BIOS's objects ("BIOS object")
OBJECT_KIND, POKED_KIND = "object routine", "object routine of a scenario"
JUMP_KINDS = {
	OBJECT_CALL: OBJECT_KIND, SYSTEM_CALL_JUMP: "system call", SCRIPT_CALL: "script routine",
	0x3A59D9: "timer 0 callback",
	**dict.fromkeys((0x23BDAE, 0x23BE29), "pause menu"),
	**dict.fromkeys((0x23E50A, 0x23E7DD, 0x3C9438, 0x3C9BD8), "script command"),
	**dict.fromkeys(FIELD_JUMPS, "routine in an object's field"),
	**dict.fromkeys((0x23E945, 0x23E98F, 0x23EDBF, 0x39D18A, 0x3D7C1D), "routine chosen by the code"),
	**dict.fromkeys((0x23EFF8, 0x39CBE3, 0x39DA36, 0x39DF41, 0x39F25C, 0x39FF24, 0x39FF36, 0x3A0661, 0x3A25C6, 0x3A281D,
	                 0x3A41D7, 0x3CE52F, 0x3D6936, 0x3DA33D, 0x3E2A85, 0x3E2C19, 0x3E4331), "table's entry"),
}
OTHER_KINDS = ("interrupt handler", "vector handler", "BIOS object", "unknown")
# Where the BIOS hands over: PUSHW (6C02), PUSHW (6C00), LDF and RET, a jump through the cartridge's entry that it keeps
# there. Its LDF gives the bank that the game starts in (hand_over_bank). The C has none of what runs before that
HAND_OVER = 0xFF1C7A
ENTRY_POINTER = 0x6C00
# An interrupt comes in whatever bank the program is in, so its code can run in any of them. The C has it in this
# one. It is the same in any if the handlers keep the registers they use, and take none from what they interrupt,
# which nothing here checks. The code that the game runs too has the game's bank. Where an interrupt's code goes on
# to that in another one, it must give it nothing in a register of the bank, and take nothing back: these are the
# places, each with how it is so
INTERRUPT_BANK = 0
OTHER_BANK_CALLS = {
	0xFF2CFD: "Bios_ComTxInt's, of Bios_ComTxNext (which the game runs in bank 3): it reads no register it has not "
	          "written, but for the part of XWA that it keeps, and the handler pushes A and XDE before it and pops them after it",
}
# the functions that nothing known gets to from the start of the game and the interrupts, each with why; their register
# bank is not known, and is 0 in the C. The generation works out the reasons again, and stops if they differ
UNREACHED = ROOT / "tools" / "unreached.txt"
# The routines that only a scenario puts in an object, with a poke (tests/controls), to get to what it would take too
# long to play to. They are in the C because of this list alone: the scenarios are only checked against it. One
# that pokes a routine that is neither here nor the game's stops the generation.
POKED_ROUTINES = {
	0x23AFDB: "the SEGA screen's object, at the debug menu's LD XWA, after the test of the development hardware",
	0x3A1BF5: "the boss of act 2-2, as its last hit leaves it", 0x3A24A8: "the boss of act 3-2, the same",
	0x3A303E: "the boss of act 5-2, the same", 0x3A3984: "the boss of act 6-2, the same",
	0x3A4735: "the boss of Last Utopia (the true ending's scenario), the same",
	0x3DCFD3: "the capsule after a boss, where its button is found pressed",
}
# the pokes of the lowest byte alone, with the routine that the object has there
POKED_LOW = {0x499C: 0x23AFBB}
# LD XSP,(dword_4016): an object's routine ends (KillObject's way out), its JRL to MainLoop_Cont, the object
# loop's call's return address: a return from that call (Effect("object_end"))
OBJECT_ENDS = (0x23780E,)
# LD XSP,(StartStackPtr): CheckGameReset's way out (A + B + Option held), its JRL to EntryPoint: the SP set back to where
# the entry left it, and the program from the entry again (Effect("restart")). It hands the entry no register: of the
# ones the entry takes, XBC3 it only writes, and XHL3 is settled (SETTLED's 200040)
RESTARTS = (0x200219,)
# No scratch registers (14-12-2026): XWA, XBC, XDE, XHL, XIX and XIY are out. What one routine reads of what the
# one before it left in them is a handler's save (SETTLED), a path the game never takes (unread, SETTLED) or a named
# handoff (LEFT_BEHIND, LEFT_OWN_RECORD), so they are registers like the rest in every function, their parameters,
# results and locals the data flow's
SCRATCH_REGISTERS = ()
# the objects' record, its own variables (the places each kind of object uses its own way: from 38h on, and the
# word at 18h), and the routines that make objects: the new one's routine in XWA, its record back in XIY
OBJECT = "Object"
OBJECT_OWN = frozenset(range(0x38, 0x4C)) | {0x18, 0x19}
# the places of shared fields that a family keeps its own variables in, where the shared name is false for it:
# {family: {offset: type}}, each made an unnamed field of the family's own (unk_XX), which its functions' accesses
# name in place of the shared field (emit.py prefers a family's field). An access of the whole shared field still
# has its name. Each comes from the listing:
#  - Boss5's bomb (Boss5_BombLoad...BombFall, Boss5_Blast) counts in 2A-2D, LvlData's place: LDW (XIZ+2Ah),0,
#    a word at 2C that it adds to and a byte at 2D that it counts up and down
#  - Obj4E's slot machine keeps its reels in 2E-35, BodyBox's and AtkBox's place, once a player has grabbed it
#    (Obj4E_ReelsInit: three records of a word, the time each spins (46h 14h, 32h 1Eh, 2Eh 28h), and two bytes,
#    the reel's place and symbol), then the prize it pays: the rings still to count at 2E (LDW, CP) and the
#    sprite at 32 (LD (XIZ+32h),XHL); its load (Obj4E_Load) sets 2E as a whole hit box, BodyBox, and keeps it
#  - Boss6's parts (Boss6_PartLoad) take a palette's number at 2E (LD WA,(XIZ+2Eh) for AddObjPalette), which
#    Boss6_PartOn, DashPrep and Fist set (LDW (XIY+2Eh),1D2h or 0FFFFh); the boss's own 2E is a whole hit box
OBJECT_OWN_FIELDS = {
	"Boss5": {0x2A: "u16", 0x2C: "u16"},
	"Obj4E": {0x2E: "u16", 0x30: "u8", 0x31: "u8", 0x32: "u32"},
	"Boss6": {0x2E: "u16"},
}
SPAWNERS = {address: (0, lift.XIY) for address in (0x237752, 0x237775, 0x2377A5)}
# XIX (batch 4 of the typed C): the registers whose writes of an address's bank clear its top byte (bank_writes)
BANK_REGISTERS = (lift.XIX,)
# what a routine reads of the register the one before it left, a real handoff (kind 4 of docs/notes-typed-c.md): a
# variable of the program's for that part only, so that the register is a local everywhere else. LEFT_IX is its place
# among the context's variables (left_ix). Each entry: the variable, the register, the bits, the instruction that
# leaves the value (its function, its address) and the routine that takes it.
# 3E6E3D (Credits_CongIn) gives SetCameraMove the IX it finds as the plane's X speed: the low word of Plane2_PosX's
# address, which ResetAllCamMove's LD XIX (29111C) left in the global object's frame before it, a slip of the original
# 3E6BEA and 3E6DA7 (Credits_SlideIn, which Credits_WinOn goes on into, and Credits_SlidOut) give SetCameraMove the
# IY they find as the plane's Y speed: 4EF8h, the end of PalObj_Sprite, which RefreshPalettes' INC 8,IY (23E1D8) left
# in the global object's frame before them, the same slip
LEFT_IX, LEFT_IY = 40, 41
# the registers for the values a function pushes and leaves on the stack for the one it goes on into, which pops them
# or returns past them (decompiler/stack.py's handed_starts and pass_slots): one for each place of the stack of each
# set of functions that share a frame so. Timer0Int pushes XWA for the timer's callback to pop before its RETI;
# PrintNum_Digit pushes the digits and the position for PrintNum_Next, through the font's routine; SSTube_LdTiles1 and
# 2 two values for SSTube_CopyTile; the BIOS's Bios_IdFlash and Bios_IdFlash2 three for Bios_IdFlash2B
STACK_PASSES = tuple(range(48, 64))
LEFT_BEHIND = ((LEFT_IX, "left_ix", lift.XIX, 16, (0x29110F, 0x29111C), (0x3E6E3D,)),
               (LEFT_IY, "left_iy", lift.XIY, 16, (0x23E1BA, 0x23E1D8), (0x3E6BEA, 0x3E6DA7)))
# the register's value where a routine starts is its own object's record: what the object that made it got back from
# AddObjToGblList and did not change, and the new one runs right after its maker. The special stage's signs
# (DoSSCheckpoint, SSClrMsg1_Init, SSClrMsg2_Show) set their priority through it (LD (XIY+14h),18h), where XIZ was
# meant. No variable: the routine starts with the register set from XIZ
LEFT_OWN_RECORD = ((lift.XIY, (0x3D43B0, 0x3D449E, 0x3D451D)),)
# the registers that point at nothing known where an instruction writes them, whatever their value's kind
# (pointers.NO_KIND), in the code as write_c has cleaned it. InitializeRNG hands the BIOS's clock (VECT_RTCGET) the
# running object's bytes from 1Eh on as its buffer and reads its minutes and seconds back from there: those are the
# clock's, not the object's fields. The cleaned code keeps only 23B22F's LDA XHL,(XIZ+1Eh) (XHL of bank 0, the
# lift's 3); the SWI pushes XHL and pops it into XHL3, and 23B232's LD XHL3,XHL is gone. Each is given by the
# instruction alone: the registers it writes are the ones the cleaned code has it write (with XHL out of the scratch
# context the LDA's value is carried into its use, no register is written there, and there is nothing to mark: the
# entry went with batch 1, 14-12-2026, and the SWI's XHL3 has a pointer line of its own)
NO_KIND_SITES = set()
# what starts the names the listing makes up for its functions and labels (symbols.txt's func and code lines): of
# their address (sub_23B474, loc_200052, locret_23AE71), or of a number (nullsub_1). They say nothing of the kind of
# object the code is for, and nor does any other name that is a word and an address (the data's: byte_237842)
MADE_UP_NAMES = ("sub", "loc", "locret", "nullsub")
TRACE_FUNCTIONS = False
# the cartridge's save area and the system's block after it: the flash the board keeps in its RAM (ngp/machine.h),
# not data of the game's assets
SAVE_AREA = (0x3F8000, 0x400000)

# The BIOS's tables the game reads after the BIOS hands over to it, which the C defines itself (table.c, by names): the
# C never reads the BIOS's space (FF0000-FFFFFF) from the assets. (name, address, bytes, kind): level_registers is rows
# of 'register copy' (the hardware register's address and the BIOS's RAM copy of it, 4 bytes each); code_words is a
# routine's address as 16-bit words, the low one first (as the bytes lie); handlers4 is routines' addresses, 4 bytes
# each. The BIOS's other labels (BiosLogoOfs, BiosHdrStart, BiosHdrCatalog, BiosHdrVersion, BiosLastByte) are read by no C
BIOS_BASE = 0xFF0000
BIOS_TABLES = (
	("BiosIntLvRegs", 0xFF1284, 48, "level_registers"),
	("SysCallRetAddr", 0xFF279E, 4, "code_words"),
	("BiosCallTable", 0xFFFE00, 108, "handlers4"),
	("BiosVectors", 0xFFFF00, 132, "handlers4"),
)
BIOS_RETURN_TABLE = "SysCallRetAddr"    # (the one the C reads as an array of words, NAME[0], NAME[1]: it is defined, not a macro)


class DataReader:
	"""The one reader of the dumps for the generation (dis.FlatMemory's r8 over the cartridge and the BIOS): it keeps
	every byte of the cartridge's data that it is asked for ('of_data': the listing's data and binary files below the
	save area), with the functions that asked ('read', {address: {name}}): the facts the generation takes from the
	data (facts.txt). 'everything' reads the same bytes and keeps nothing, for the checks that go through all of the
	data to look for an address of the code (check_addresses, check_uses, the asCalls' search): what they can find
	is the other kind of fact (code_lines)."""
	# the helpers between a read and the function it is for
	HELPERS = frozenset({"r8", "read_long", "read", "<genexpr>", "<listcomp>", "<lambda>"})

	def __init__(self, whole, of_data):
		self.data, self.mask, self.of_data = whole, 0xFFFFFF, of_data
		self.read = defaultdict(set)
		self.everything = dis.FlatMemory(whole, 0xFFFFFF)

	def r8(self, address):
		address &= self.mask
		if address in self.of_data:
			frame = sys._getframe(1)
			while frame.f_code.co_name in self.HELPERS and frame.f_back is not None:
				frame = frame.f_back
			self.read[address].add(frame.f_code.co_name)
		return self.data[address]


def data_bytes(rows):
	"""The addresses of the cartridge's data that the assets have: the listing's data and binary files ('rows', the
	map's) below the save area."""
	found = set()
	for row in rows:
		if row[2] in ("data", "binclude"):
			start = int(row[0], 16)
			found.update(range(start, min(start + int(row[1]), SAVE_AREA[0])))
	return found


def code_lines(reader, data, instructions, script_calls):
	"""The facts of the other kind: [(address, length, what)] of the lines of 3 or 4 bytes of the data that have the
	address of an instruction (as check_addresses and check_uses look for them), and the asCalls' commands (their 9
	and their routine's address, whose count is a fact). None of the data's other bytes may get such an address."""
	found = {}
	for address, length in data:
		if length in (3, 4) and static_targets.read_long(reader.everything, address) & (
				0xFFFFFF if length == 3 else 0xFFFFFFFF) in instructions:
			found[address] = (length, "an address of the code")
	for commands in script_calls.values():
		for command in commands:
			found[command] = (1, "an asCall")
			found[command + 1] = (3, "an asCall's routine")
	return [(address, length, what) for address, (length, what) in sorted(found.items())]


def changed_data(image, set_number, facts, rows, instructions, data):
	"""The cartridge 'image' with every byte of its data that 'facts' (a facts.txt) does not name changed, for the
	proof that facts.txt names all of the facts (--data-set; never written to a file). Set 1 flips all of a byte's
	bits, 2 its lowest, 3 makes it 0 (FFh if it was 0), 4 takes a value from its address that is none of those and
	not the original. A line of 3 or 4 bytes of the data may not get the address of an instruction: where it would,
	its last changed byte takes the next value, in a fixed order. Prints how many took a second choice, by rule, and
	stops where a byte has no valid value."""
	named = set()
	for line in Path(facts).read_text(encoding="utf-8").splitlines():
		words = line.split()
		if len(words) >= 3 and words[0] in ("read", "code"):
			named.update(range(int(words[1], 16), int(words[1], 16) + int(words[2])))
	changed = bytearray(image)

	def choices(address, value):
		first = {1: value ^ 0xFF, 2: value ^ 1, 3: 0xFF if value == 0 else 0}
		if set_number in first:
			start = first[set_number]
		else:
			start = (address * 2654435761 >> 8) & 0xFF
			while start in (value, *first.values()):
				start = (start + 1) & 0xFF
		return [(start + step) & 0xFF for step in range(256) if (start + step) & 0xFF != value]

	at_bytes = sorted(data_bytes(rows) - named)
	for address in at_bytes:
		changed[address - recompile.CARTRIDGE] = choices(address, image[address - recompile.CARTRIDGE])[0]
	seconds, vectors = Counter(), set(RAM_VECTORS)

	def long_at(address):
		return int.from_bytes(changed[address - recompile.CARTRIDGE:address - recompile.CARTRIDGE + 4], "little")

	def code_address(value):
		return value in instructions or 0xFF0000 <= value <= 0xFFFFFF

	# the places the checks that go through all of the data look at: a line of 3 or 4 bytes may not get the address of
	# an instruction of the game or the BIOS (check_addresses, check_uses, unreached_reasons, the asCalls' search), and
	# no 4 bytes in a line may get the address of a vector in RAM (vector_targets)
	def is_code(length):
		mask = 0xFFFFFF if length == 3 else 0xFFFFFFFF
		return lambda value: code_address(value & mask)

	places = [(address, length, address, "a line of 3 or 4 bytes that would have the address of an instruction",
	           is_code(length)) for address, length in data if length in (3, 4)]
	places += [(at, 4, address, "4 bytes that would be the address of a vector in RAM", vectors.__contains__)
	           for address, length in data for at in range(address, address + length - 3)]
	for _ in range(8):
		moved = False
		for at, length, line, rule, bad in places:
			if not bad(long_at(at)):
				continue
			free = [k for k in range(at, at + length) if k not in named and k < SAVE_AREA[0]]
			if not free:
				continue
			last = free[-1]
			for value in choices(last, image[last - recompile.CARTRIDGE]):
				changed[last - recompile.CARTRIDGE] = value
				seconds[rule] += 1
				moved = True
				if not bad(long_at(at)):
					break
			else:
				raise SystemExit(f"{last:06X}: no value of the byte keeps the line at {line:06X} right: {rule} "
				                 f"(--data-set {set_number})")
		if not moved:
			break
	else:
		raise SystemExit(f"--data-set {set_number}: the second choices of the two rules do not settle")
	print(f"data set:   {set_number}: {len(at_bytes)} bytes of the data changed, the {len(named)} of {facts} kept; "
	      + (", ".join(f"{count} second choices for {rule}" for rule, count in seconds.items()) or "no second choice"))
	return bytes(changed)


def load_program(args):
	"""The analysed program, its banks and its waits, as tools/recompile.py finds them."""
	image = Path(find_rom(args.rom)).read_bytes()
	bios = recompile.find_bios(args.rom).read_bytes()
	rows = [line.split("\t") for line in (ROOT / "build" / "asm" / "cartridge_map.tsv").read_text(encoding="utf-8")
	        .splitlines() if not line.startswith("#")]
	instructions = {int(row[0], 16): int(row[1]) for row in rows if row[2] == "code"}
	data = [(int(row[0], 16), int(row[1])) for row in rows if row[2] == "data"]
	of_data = data_bytes(rows)
	if getattr(args, "data_set", None):
		image = changed_data(image, args.data_set, args.facts, rows, instructions, data)

	def read_byte(address):
		"""The code's bytes, for the program's instructions (tlcs900/analysis.Program): the data only through the
		reader."""
		if address in of_data:
			raise SystemExit(f"{address:06X}: a byte of the data read around the reader (DataReader)")
		return bios[address - recompile.BIOS] if address >= recompile.BIOS else image[address - recompile.CARTRIDGE]

	def read_long(address):
		return static_targets.read_long(memory_image, address)

	recorded = {}
	for jumps in args.jumps:
		for line in Path(jumps).read_text(encoding="utf-8").splitlines():
			if line and not line.startswith("#"):
				origin, target = (int(word, 16) for word in line.split())
				recorded.setdefault(origin, []).append(target)
	whole = bytearray(0x1000000)
	whole[recompile.CARTRIDGE:recompile.CARTRIDGE + len(image)] = image
	whole[recompile.BIOS:recompile.BIOS + len(bios)] = bios
	memory_image = DataReader(bytes(whole), of_data)
	found = bios_code(memory_image, instructions, data)
	check_runs(found, recorded, recompile.bios_instructions(bios, args.trace)[0])
	lengths, last = {}, None
	for row in rows:
		# (the lines under a label, one after another: all of them data, or all of them code)
		if tuple(row[2:4]) != last:
			start, last = int(row[0], 16), tuple(row[2:4])
		lengths[start] = int(row[0], 16) + int(row[1]) - start
	game = game_targets(memory_image, instructions, lengths, data, recorded)
	check_addresses(memory_image.everything, instructions, data, game, found)
	check_uses(memory_image.everything, instructions, data, game)
	check_called(game)
	check_game(game, check_pokes(game.routines, instructions), recorded)
	instructions.update(found.code)
	computed = {jump: sorted(targets) for jump, targets in game.jumps.items()}
	computed[SYSTEM_CALL_JUMP] = sorted(found.system_targets)
	computed[OBJECT_CALL] = sorted(game.routines.keys() | POKED_ROUTINES.keys())

	entries = {read_long(0x20001C) & 0xFFFFFF: None}
	entries.update({source: None for source in REDIRECTS.values()})
	# the interrupts' handlers: the functions the BIOS's vector table at FFFF00 starts (the program's own are
	# reached from them through the vectors in RAM)
	handlers = sorted(found.handlers)
	reached = set(handlers) | found.system_targets | set(found.system_calls.values())
	for _, targets, _ in found.pushed_returns.values():
		reached |= {COPIED_HANDLERS.get(target, target) for target in targets}
	entries.update({target: None for target in reached})
	known = set(entries)
	for line in (ROOT / "symbols.txt").read_text(encoding="utf-8").splitlines():
		words = line.split("#", 1)[0].split()
		if len(words) >= 3 and words[1] == "func" and int(words[0], 16) in instructions \
				and int(words[0], 16) not in POWER_STOPS:
			entries[int(words[0], 16)] = words[2]
	waits = [int(word, 16) for word in re.findall(r"0x([0-9A-Fa-f]{6})",
	                                                (ROOT / "runtime" / "src" / "frame_waits.c").read_text(encoding="utf-8"))]
	# the SWI 1 handler's instructions up to its first PUSHW (the way back to its RETI, then the routine)
	code, at = [], read_long(0xFFFF04) & 0xFFFFFF
	while True:
		instruction = dis.decode(memory_image, at)
		if instruction.mnemonic == "pushw":
			break
		code.append(instruction)
		at += instruction.length
	program = Program(read_byte, instructions, entries, computed)
	# a name of symbols.txt that only labels code the function before it runs on into (nothing calls it or jumps to it
	# from elsewhere, and nothing reaches it by address): no function of its own, the code is that function's
	labels = label_entries(program, set(entries) - known)
	if labels:
		print("labels:     " + ", ".join(f"{program.names[entry]} (in {program.names[owner]})"
		                                 for entry, owner in sorted(labels.items())) + ": code of the function before them")
		for entry in labels:
			del entries[entry]
		program = Program(read_byte, instructions, entries, computed)
	program.system_call_code = code
	program.dump = memory_image
	program.pushed_returns = found.pushed_returns
	program.handlers = handlers
	program.hand_over = read_long(0x20001C) & 0xFFFFFF
	# (the facts of the other kind, the lines with an address of the code, for facts.txt)
	program.code_lines = code_lines(memory_image, data, instructions, game.jumps[SCRIPT_CALL])
	program.system_calls = found.system_calls
	# the objects' routines, each with where it comes from: the object loop calls these, with the object in XIZ, and
	# nothing else is here (no handler, callback or menu). POKED_ROUTINES, each with its reason, are apart
	program.object_routines, program.poked_routines = game.routines, dict(POKED_ROUTINES)
	ran = recompile.load_banks(args.banks)
	# the code the program copies into RAM ran from its copy (6E00 on): its source, which the C calls (REDIRECTS),
	# runs in the banks the copy ran with
	for source, length, base in recompile.OVERLAYS:
		for offset in range(length):
			if base + offset in ran:
				ran.setdefault(source + offset, ran[base + offset])
	banks, sources = code_banks(program, found, ran)
	check_object_banks(program, banks)
	unreached = check_unreached(program, found, data, sources, ran)
	check_spawner_banks(program, banks, sources, unreached)
	program.kinds = target_kinds(program, found, unreached)
	check_kinds(program, found, program.kinds)
	return program, banks, waits


def label_entries(program, named):
	"""{entry: the function it is in} for the entries of 'named' (symbols.txt's functions that nothing else made
	entries) that are only labels: no instruction calls them or jumps to them through a register, and the one way into
	them is the code before them, of the function before, running on into them. (One that a jump reaches is left a
	function: LoadLevelCS, which Game_LoadLvl jumps to in another part of the program, and Bios_DIPowerOff, the
	power-off that Bios_PowerInt jumps to from three places.)"""
	targets = {target for instruction in program.instructions.values() for target in program.targets_of(instruction)}
	owners = {}
	for entry, body in program.bodies.items():
		for address in body:
			owners.setdefault(address, set()).add(entry)
	labels = {}
	for entry in sorted(named):
		if entry in targets or entry not in program.entries:
			continue
		ways = [address for address in program.callers[entry] if address != entry]
		if len(ways) == 1 and ways[0] + program.instructions[ways[0]].length == entry \
				and len(owners.get(ways[0], ())) == 1:
			labels[entry] = min(owners[ways[0]])
	return labels


Found = namedtuple("Found", "code handlers system_targets system_calls pushed_returns")


Game = namedtuple("Game", "routines jumps")


def game_targets(image, instructions, lengths, rows, recorded):
	"""The game's targets that are found with no trace (Game): the objects' routines, each with where it comes from,
	and {jump or call: {target: where}} for the others. Every address found is a way into its code, so it is
	worked out again until nothing changes; the recorded ones are ways in too, the last time, and nothing may change.
	'rows' are the listing's data, as (address, length)."""
	seen = {target for targets in recorded.values() for target in targets}
	code, targets, last = None, set(), None
	while True:
		code = static_targets.Code(image, instructions, targets, code)
		values = static_targets.Values(code)
		check_xiz(code)
		check_nowhere(image)
		fixed = set()
		for call in code.calls[MAKE_FIXED_OBJECT]:
			constants, loads, unknown = values.of(call, "XIY")
			if loads or unknown:
				raise static_targets.Unknown(f"{call:06X}: an object made at an address that is not known")
			fixed |= set(constants)
		if fixed != FIXED_OBJECTS or any(address in OBJECT_RECORDS for address in fixed):
			raise static_targets.Unknown("the objects that have a place of their own: "
			                             + " ".join(f"{address:04X}" for address in sorted(fixed)))
		routines, loose = static_targets.object_routines(code, values, fixed, OBJECT_RECORDS, OBJECT_BASES, OBJECT_READS,
		                                                 OTHER_STORES, XIZ_CHANGES, lengths)
		check_jumps(code)
		jumps, indexes = {}, {}
		for jump, read in TABLE_JUMPS.items():
			jumps[jump], indexes[jump] = static_targets.table_targets(code, values, read, lengths)
			check_jump(code, values, jump, read)
		for jump, table in JUMP_TABLES.items():
			jumps[jump] = static_targets.jump_table_targets(code, jump, table, lengths)
		for jump in CONSTANT_JUMPS:
			jumps[jump] = static_targets.constant_targets(code, values, jump)
		for jump, variable in VARIABLE_JUMPS.items():
			jumps[jump] = static_targets.variable_targets(code, values, jump, variable)
		reads = {read.read: read for read in FIELD_READS}
		for jump, field in FIELD_JUMPS.items():
			jumps[jump] = static_targets.field_targets(code, values, jump, field, reads, lengths)
		check_fields(code, values)
		jumps[SCRIPT_CALL] = static_targets.script_calls(image.everything, rows, code.instructions)
		if sum(map(len, jumps[SCRIPT_CALL].values())) != SCRIPT_CALLS:
			raise static_targets.Unknown(f"{SCRIPT_CALL:06X}: the scripts have "
			                             f"{sum(map(len, jumps[SCRIPT_CALL].values()))} asCalls, not {SCRIPT_CALLS}")
		for jump, (variable, only) in NO_TARGET.items():
			check_no_target(code, values, jump, variable, only)
		found = (routines, jumps)
		more = set(routines).union(*jumps.values())
		if found == last and targets == more | seen:
			break
		targets = more | seen if found == last else more
		last = found
	direct = {target for target, sources in routines.items() if any("table" not in source for source in sources)}
	print(f"the game:   {len(routines)} objects' routines, with no trace ({len(direct)} that the code stores or gives to a "
	      f"new object, {len(set(routines) - direct)} only from a table); fixed objects "
	      + " ".join(f"{address:04X}" for address in sorted(fixed)))
	for text in sorted(set(loose)):
		print(f"            no bound in the code: the table {text}")
	print(f"            {len(jumps)} other jumps and calls through a register, with "
	      f"{len(set().union(*jumps.values()))} targets, and {len(NO_TARGET)} with none:")
	for jump in sorted(jumps):
		read = TABLE_JUMPS.get(jump) or JUMP_TABLES.get(jump)
		bound = ("bounded by the code: " + ", ".join(map(str, indexes[jump])) if indexes.get(jump) else
		         "no bound in the code: " + (read.index if jump in TABLE_JUMPS else read.reason)) if read else \
			"constants" if jump in CONSTANT_JUMPS else "a variable" if jump in VARIABLE_JUMPS else \
			"the scripts' asCall" if jump == SCRIPT_CALL else "a field of the running object"
		print(f"            {jump:06X}: {len(jumps[jump])} targets ({bound})")
	return Game(routines, jumps)


def check_jump(code, values, jump, read):
	"""Stops unless a jump or a call goes where a TableRead reads, and nowhere else."""
	_, loads, unknown = values.of(jump, code.instructions[jump].operands[-1].reg)
	if loads != {read.read} or unknown:
		raise static_targets.Unknown(f"{jump:06X}: it does not go through the read at {read.read:06X} alone")


def check_addresses(image, instructions, rows, game, found):
	"""Stops if an instruction has the address of another one as a number, or a line of 3 or 4 bytes of the data has it
	('rows', as (address, length)), and it is no target of game_targets' or of bios_code's (OTHER_ADDRESSES are
	what else they can be in an instruction). It does not use the lists of stores and jumps: it says if they miss
	one. Other sizes of the data's lines are left out, as a number there can be an address by chance."""
	targets = set(game.routines).union(*game.jumps.values())
	vectors = {target for _, some, _ in found.pushed_returns.values() for target in some}
	vectors.add(static_targets.read_long(image, 0x20001C) & 0xFFFFFF)
	code = static_targets.Code(image, instructions)
	for target in sorted(code.taken.keys() - targets - OTHER_ADDRESSES.keys()):
		raise static_targets.Unknown(f"{target:06X}: the address of an instruction, at "
		                             + " ".join(f"{place:06X}" for place in code.taken[target])
		                             + ", and it is no target that was found")
	for target in sorted(OTHER_ADDRESSES.keys() - (code.taken.keys() - targets)):
		raise static_targets.Unknown(f"{target:06X}: in the list of other addresses, and it is not one")
	lines = 0
	for address, length in rows:
		target = static_targets.read_long(image, address)
		if length == 3:
			target &= 0xFFFFFF
		if length not in (3, 4) or target not in instructions:
			continue
		lines += 1
		if target not in targets and target not in vectors:
			raise static_targets.Unknown(f"{address:06X}: the data has the address {target:06X}, of an instruction, and "
			                             "it is no target that was found")
	print(f"            {len(code.taken)} addresses of the code are in its instructions, and all but "
	      f"{len(OTHER_ADDRESSES)}, which are known, are targets; so are the ones of {lines} lines of the data")


def origins(program, found):
	"""{(where, kind): targets} of every place that calls or jumps to a target: the jumps and calls through a register
	(JUMP_KINDS), the interrupts (by their vector in the BIOS's table) and the vectors in RAM (by their address)."""
	places = {(jump, JUMP_KINDS[jump]): set(targets) for jump, targets in program.computed.items()}
	places[OBJECT_CALL, OBJECT_KIND] = set(program.object_routines)
	places[OBJECT_CALL, POKED_KIND] = set(program.poked_routines)
	for address, target in program.system_calls.items():
		places[address, "system call"] = {target}
	for vector in HANDLED:
		places[0xFFFF00 + vector, "interrupt handler"] = {
			static_targets.read_long(program.dump, 0xFFFF00 + vector) & 0xFFFFFF}
	for low, targets, _ in found.pushed_returns.values():
		if low in RAM_VECTORS:
			places.setdefault((low, "vector handler"), set()).update(
				COPIED_HANDLERS.get(target, target) for target in targets)
	return places


def target_kinds(program, found, unreached):
	"""program.kinds: what each target is, with each place that goes to it. One can be of several kinds."""
	kinds = {kind: {} for kind in (OBJECT_KIND, POKED_KIND, *dict.fromkeys(JUMP_KINDS.values()), *OTHER_KINDS)}
	for (place, kind), targets in origins(program, found).items():
		for target in targets:
			kinds[kind].setdefault(target, set()).add(place)
	for entry in set(unreached).difference(*kinds.values()):
		kinds["unknown"][entry] = set()
	print("the kinds:  " + ", ".join(f"{len(targets)} {kind}" for kind, targets in kinds.items()))
	several = defaultdict(list)
	for kind, targets in kinds.items():
		for target in targets:
			several[target].append(kind)
	for target, names in sorted(several.items()):
		if len(names) > 1:
			print(f"            {target:06X} {program.names[target]}: " + ", ".join(names))
	return kinds


def check_kinds(program, found, kinds):
	"""Stops if a target is not in its kind, if it is in one that no place it comes from is of, if the objects' kinds
	are not the sets of game_targets and POKED_ROUTINES, or if an object's routine is of any other kind
	(that would give XIZ a type by mistake). It cannot tell if JUMP_KINDS gives a jump another wrong kind."""
	if set(JUMP_KINDS) != set(program.computed):
		raise static_targets.Unknown(f"{min(set(JUMP_KINDS) ^ set(program.computed)):06X}: a jump through a register "
		                             "with no kind, or a kind of no jump")
	places = origins(program, found)
	for (place, kind), targets in places.items():
		for target in targets:
			if place not in kinds[kind].get(target, ()):
				raise static_targets.Unknown(f"{target:06X}: from {place:06X}, and it is not a {kind}")
	for kind, targets in kinds.items():
		for target, named in targets.items():
			if kind != "unknown" and not named:
				raise static_targets.Unknown(f"{target:06X}: a {kind} that nothing goes to")
			for place in named:
				if target not in places.get((place, kind), ()):
					raise static_targets.Unknown(f"{target:06X}: {place:06X} does not go to it as a {kind}")
	for kind, routines in ((OBJECT_KIND, program.object_routines), (POKED_KIND, program.poked_routines)):
		for target in sorted(kinds[kind].keys() ^ routines.keys()):
			raise static_targets.Unknown(f"{target:06X}: in the kind {kind} or in its own set, and not in both")
	objects = kinds[OBJECT_KIND].keys() | kinds[POKED_KIND].keys()
	for kind, targets in kinds.items():
		if kind not in (OBJECT_KIND, POKED_KIND) and objects & targets.keys():
			raise static_targets.Unknown(f"{min(objects & targets.keys()):06X}: an object's routine, and a {kind}")


def reached_functions(program, found, roots):
	"""The functions that 'roots' call, jump or go on to, and so on: by the code, by the targets of the jumps and calls
	through a register, the vectors in RAM and the system calls, and by the calls to the code copied to the RAM."""
	reached, pending = set(), list(roots)
	while pending:
		entry = pending.pop()
		if entry in reached or entry not in program.bodies:
			continue
		reached.add(entry)
		for address, instruction in program.bodies[entry].items():
			pending += program.targets_of(instruction)
			pending += [following for following in program.successors(instruction) if following in program.entries]
			pending += [place[address] for place in (REDIRECTS, program.system_calls) if address in place]
			if address in found.pushed_returns:
				pending += [COPIED_HANDLERS.get(target, target) for target in found.pushed_returns[address][1]]
	return reached


def unreached_reasons(program, found, rows, sources, ran):
	"""{function: why} of the ones that nothing gets to from the start of the game and the interrupts. Whether a run
	measured a function does not change that, but none of them can be one that a run started ('ran': the banks of the
	instructions that ran)."""
	reached = reached_functions(program, found, {program.hand_over, *program.handlers})
	code = static_targets.Code(program.mem, program.instructions)
	named = set(code.taken)
	for address, length in rows:
		if length in (3, 4):
			named.add(static_targets.read_long(program.dump.everything, address) & (0xFFFFFF if length == 3 else 0xFFFFFFFF))
	owners = defaultdict(set)
	for entry, body in program.bodies.items():
		for address in body:
			owners[address].add(entry)
	nowhere = static_targets.constant(code, 0x3F1EFC, "XDE")       # (StopDACStream's, in OTHER_STORES)
	reasons = {}
	for entry in sorted(program.bodies.keys() - reached):
		callers = set().union(*(owners[address] for address in program.callers[entry])) - {entry}
		if entry in ran:       # (another one of its instructions can be in code that it shares)
			raise static_targets.Unknown(f"{entry:06X}: a run ran it, and nothing known gets to it")
		if callers:
			reasons[entry] = "from " + " ".join(f"{caller:06X}" for caller in sorted(callers))
		elif entry == nowhere:
			reasons[entry] = "nowhere"
		elif entry in named:
			raise static_targets.Unknown(f"{entry:06X}: nothing known goes to it, and its address is in the program")
		else:
			reasons[entry] = "dead"
	for entry in sorted(program.bodies):
		if (entry in reached) != (sources[entry] != "none"):
			raise static_targets.Unknown(f"{entry:06X}: the calls and jumps "
			                             + ("get" if entry in reached else "do not get") + " to it, and its register bank is "
			                             + ("not known" if entry in reached else "known"))
	return reasons


def check_unreached(program, found, rows, sources, ran):
	"""Compares UNREACHED (a line: ADDRESS REASON, and what comes after # is for who reads it) with the reasons that
	are worked out, and gives them. The reasons: nowhere (what is stored where there is no
	memory), from A B (only those call it or go to it, and they are here too), and dead (nothing calls, jumps or goes
	on to it, and its address is no number in an instruction, nor in the data's lines of 3 and 4 bytes)."""
	reasons, listed = unreached_reasons(program, found, rows, sources, ran), {}
	for line in UNREACHED.read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if words:
			if int(words[0], 16) in listed:
				raise static_targets.Unknown(f"{words[0]}: twice in {UNREACHED.name}")
			listed[int(words[0], 16)] = " ".join(words[1:])
	for entry in sorted(reasons.keys() | listed.keys()):
		if reasons.get(entry) != listed.get(entry):
			raise static_targets.Unknown(f"{entry:06X}: {UNREACHED.name} has {listed.get(entry) or 'no line for it'}, and it is "
			                             + (reasons.get(entry) or "got to"))
	counts = Counter(reason.split()[0] for reason in reasons.values())
	print(f"            {len(reasons)} functions that nothing known gets to ({UNREACHED.name}): "
	      + ", ".join(f"{count} {reason}" for reason, count in sorted(counts.items())))
	return reasons


def check_uses(image, instructions, rows, game):
	"""Stops if an instruction, or a line of 3 or 4 bytes of the data, has an address of the code for something that
	is not known: so a store that object_stores does not follow (through another displacement, a block copy, or in
	parts) can only put a routine in an object if its value is from one of the known places too (or worked out, or
	copied from another object)."""
	code = static_targets.Code(image, instructions)
	places = defaultdict(set)
	for target, sources in game.routines.items():
		places[target] |= {int(source, 16) for source in sources if re.fullmatch("[0-9A-F]{6}", source)}
	for jump, targets in game.jumps.items():
		if jump in CONSTANT_JUMPS or jump in VARIABLE_JUMPS:
			for target, sources in targets.items():
				places[target] |= set(sources)
		elif jump in FIELD_JUMPS:
			for target, sources in targets.items():
				places[target] |= {int(source, 16) for source in sources if re.fullmatch("[0-9A-F]{6}", source)}
	bases, counts, unused = {table.load for table in JUMP_TABLES.values()}, Counter(), set()
	for target, takers in sorted(code.taken.items()):
		for taker in takers:
			instruction = code.instructions[taker]
			following = code.instructions.get(taker + instruction.length)
			if taker in places[target]:
				counts["where a target comes from"] += 1
			elif instruction.mnemonic == "cp" or (
					following is not None and following.mnemonic == "cp" and instruction.mnemonic == "ld"
					and following.operands[1].mode == "register" and following.operands[1].reg == instruction.operands[0].reg):
				counts["compared"] += 1
			elif taker in bases:
				counts["a table of jumps"] += 1
			elif target in OTHER_ADDRESSES:
				counts["of other addresses"] += 1
			elif taker in UNUSED_ADDRESSES:
				counts["with no use"] += 1
				unused.add(taker)
			else:
				raise static_targets.Unknown(f"{taker:06X}: {instruction.text} has the address {target:06X} of the code, and "
				                             "what it is for is not known")
	read = {0x20001C} | {VECTOR_TABLE + 4 * number for number in range(len(RAM_VECTORS))}
	read |= {command + 1 for commands in game.jumps[SCRIPT_CALL].values() for command in commands}
	for table in (*TABLE_JUMPS.values(), *FIELD_READS, *OBJECT_READS):
		for entry in range(table.entries):
			at = table.table + table.stride * entry + table.offset
			read.add(at)
			if table.through:
				read.add(static_targets.read_long(image, at) & 0xFFFFFF)
	lines, others = 0, set()
	for address, length in rows:
		target = static_targets.read_long(image, address) & (0xFFFFFF if length == 3 else 0xFFFFFFFF)
		if length in (3, 4) and target in instructions:
			lines += 1
			if address in OTHER_LINES:
				others.add(address)
			if address not in read and address not in OTHER_LINES:
				raise static_targets.Unknown(f"{address:06X}: the data has the address {target:06X} of the code, and what "
				                             "reads it is not known")
	for address in sorted((UNUSED_ADDRESSES.keys() - unused) | (OTHER_LINES.keys() - others)):
		raise static_targets.Unknown(f"{address:06X}: in a list of addresses with another use, and it has none")
	print("            what each address in an instruction is for: "
	      + ", ".join(f"{count} {what}" for what, count in counts.most_common())
	      + f"; {lines - len(others)} lines of the data are read by what is known, and {len(others)} is no code")


def check_called(game):
	"""Stops if the routines that the scripts call are not the ones that tools/data_assets.py lets an asset call."""
	for target in sorted(game.jumps[SCRIPT_CALL].keys() ^ bounds.CALLED):
		raise static_targets.Unknown(f"{target:06X}: a routine that the scripts call "
		                             + ("and tools/forms/bounds.py (CALLED) does not have" if target not in bounds.CALLED
		                                else "for tools/forms/bounds.py (CALLED), and no script does"))


def check_jumps(code):
	"""Stops if a jump or a call through a register is in none of the lists, or in two, or if a list has another."""
	lists = (TABLE_JUMPS, JUMP_TABLES, CONSTANT_JUMPS, VARIABLE_JUMPS, FIELD_JUMPS, NO_TARGET,
	         (SCRIPT_CALL, OBJECT_CALL, SYSTEM_CALL_JUMP))
	known = Counter(jump for jumps in lists for jump in jumps)
	found = {address for address, instruction in code.instructions.items()
	         if instruction.flow in (dis.FLOW_CALL, dis.FLOW_JUMP, dis.FLOW_BRANCH) and instruction.target is None
	         and instruction.mnemonic in ("jp", "call")}
	for jump in sorted(found ^ known.keys()):
		raise static_targets.Unknown(f"{jump:06X}: " + ("a jump through a register, and where it goes is in no list"
		                             if jump in found else "it is in a list, and is no jump through a register"))
	for jump, count in sorted(known.items()):
		if count > 1:
			raise static_targets.Unknown(f"{jump:06X}: it is in {count} of the lists of jumps")


def check_fields(code, values):
	"""Stops if a store puts an address of the code in a field, as a constant, and it is in no list."""
	known = {store: field.offset for field in FIELD_JUMPS.values() for store in field.stores}
	for store, offset in sorted(static_targets.field_constants(code, values).items()):
		if known.get(store) != offset:
			raise static_targets.Unknown(f"{store:06X}: {code.instructions[store].text} puts a routine in a field, and "
			                             "what jumps through it is in no list")


def check_no_target(code, values, jump, variable, only):
	"""Stops unless the variable that a jump goes through has 0, and nothing else but what the store 'only' puts
	there, which is in code that nothing gets to."""
	_, loads, unknown = values.of(jump, code.instructions[jump].operands[-1].reg)
	found, why = values.variable(variable, 32)
	if unknown or {code.instructions[place].operands[1].value for place in loads} != {variable} or set(found) != {0} \
			or {place for place, _ in why} != {only} or code.entered(only) or only in code.calls or code.ways.get(only):
		raise static_targets.Unknown(f"{jump:06X}: the variable {variable:04X} can have a routine, by "
		                             + " ".join(f"{place:06X}" for place, _ in sorted(why)))


def check_xiz(code):
	"""Stops if an instruction that changes XIZ is in none of the lists."""
	for address, instruction in sorted(code.instructions.items()):
		target = instruction.operands[0] if instruction.operands else None
		if target is None or target.mode != "register" or static_targets.family(target.reg) != ("IZ", "") \
				or instruction.mnemonic in ("push", "pop", "cp", "bit"):
			continue
		if address not in XIZ_OBJECTS and address not in XIZ_CHANGES:
			raise static_targets.Unknown(f"{address:06X}: {instruction.text} changes XIZ")


def check_nowhere(image):
	"""Stops if StopDACStream's store can write somewhere: the console has nothing in 400000-7FFFFF."""
	table, entries, offset = NOWHERE
	for entry in range(entries):
		record = static_targets.read_long(image, table + 4 * entry) & 0xFFFFFF
		address = static_targets.read_long(image, record + offset) & 0xFFFFFF
		if not 0x400000 <= address < 0x7FFFFC:
			raise static_targets.Unknown(f"{record + offset:06X}: StopDACStream writes at {address:06X}")


def check_pokes(routines, instructions):
	"""Stops if a scenario (tests/controls) pokes a routine in an object that is neither the game's nor in
	POKED_ROUTINES, or only a part of one, and if one of POKED_ROUTINES is the game's, or no instruction. A poke is of
	the 4 bytes at an object's start, in the same frame, or of its lowest byte alone (POKED_LOW). It gives {routine: the scenarios
	that poke it}, only to be printed."""
	for target in POKED_ROUTINES:
		if target in routines or target not in instructions:
			raise static_targets.Unknown(f"{target:06X}: in the list of the routines that only a scenario pokes, and it is "
			                             + ("one of the game's" if target in routines else "no instruction"))
	starts = {address for address in OBJECT_RECORDS if (address - OBJECT_RECORDS[0]) % OBJECT_SIZE == 0} | FIXED_OBJECTS
	found = {target: [] for target in POKED_ROUTINES}
	for path in sorted((ROOT / "tests" / "controls").glob("*.txt")):
		frames, frame = defaultdict(dict), 0
		for line in path.read_text(encoding="utf-8").splitlines():
			words = line.partition("#")[0].split()      # (ngp/script.h: FRAME, or +N after the event before)
			if words:
				frame = frame + int(words[0][1:]) if words[0].startswith("+") else int(words[0])
			if words[1:2] == ["poke"]:
				frames[frame][int(words[2], 16)] = int(words[3], 16)
		for frame, bytes_ in frames.items():
			for start in starts:
				put = [bytes_.get(start + offset) for offset in range(4)]
				if None not in put:
					target = int.from_bytes(bytes(put), "little") & 0xFFFFFF
				elif start in POKED_LOW and put[0] is not None and put[1:] == [None] * 3 and POKED_LOW[start] in routines:
					target = POKED_LOW[start] & 0xFFFF00 | put[0]
				elif put != [None] * 4:
					raise static_targets.Unknown(f"{path.name}, frame {frame}: a poke of a part of the routine at {start:04X}")
				else:
					continue
				if target not in routines and target not in found:
					raise static_targets.Unknown(f"{path.name}, frame {frame}: it pokes the routine {target:06X} at {start:04X}, "
					                             "which is neither the game's nor in POKED_ROUTINES")
				if target in found and path.stem not in found[target]:
					found[target].append(path.stem)
	return found


def check_game(game, poked, recorded):
	"""The runs are only a check here too: each target they recorded has to be one of those found."""
	objects = set(recorded.get(OBJECT_CALL, ()))
	static_targets.check_recorded("the object loop's call", objects, game.routines.keys() | poked)
	for jump, targets in game.jumps.items():
		static_targets.check_recorded(f"{jump:06X}", recorded.get(jump, ()), targets)
	for jump in NO_TARGET:
		static_targets.check_recorded(f"{jump:06X}", recorded.get(jump, ()), ())
	print(f"            {len(objects)} of the objects' routines are in the runs' jumps, and "
	      f"{len(game.routines.keys() - objects)} of those found are not; {len(poked)} only a scenario puts there: "
	      + ", ".join(f"{target:06X} ({len(names)} scenarios)" for target, names in poked.items()))
	runs = {jump: set(recorded.get(jump, ())) for jump in game.jumps}
	print(f"            the other jumps and calls: {sum(map(len, runs.values()))} of their "
	      f"{sum(map(len, game.jumps.values()))} targets are in the runs'; not all in "
	      + ", ".join(f"{jump:06X} ({len(seen)} of {len(game.jumps[jump])})" for jump, seen in sorted(runs.items())
	                  if len(seen) < len(game.jumps[jump])))


def check_object_banks(program, banks):
	"""An object's routine has to return in the register bank it starts in, the object loop's: it stops the generation
	where it starts in another, or where an LDF may come to a return with no POP SR that takes the bank back (or
	with no PUSH SR before it)."""
	if banks.get(OBJECT_CALL) != 0:
		raise static_targets.Unknown(f"{OBJECT_CALL:06X}: the object loop's call is in the bank {banks.get(OBJECT_CALL)}")
	for entry in program.object_routines.keys() | program.poked_routines.keys():
		if entry in banks and banks[entry] != 0:
			raise static_targets.Unknown(f"{entry:06X}: an object's routine that starts in the bank {banks[entry]}")
	image, game = program.mem, {at for at in program.instructions if at < recompile.BIOS}
	code = static_targets.Code(image, game)
	changes = [at for at in sorted(game) if code.instructions[at].mnemonic in ("ldf", "incf", "decf")]
	for change in changes:
		for what, start, following, done in (
				("return", change, lambda at: static_targets.successors(code.instructions[at]), "pop sr"),
				("start", change, lambda at: code.ways.get(at, ()), "push sr")):
			seen, pending = set(), list(following(start))
			if not pending or what == "start" and (change in code.calls or code.entered(change)):
				raise static_targets.Unknown(f"{change:06X}: {code.instructions[change].text}, with no {done.upper()}")
			while pending:
				at = pending.pop()
				if at in seen:
					continue
				seen.add(at)
				instruction = code.instructions.get(at)
				if instruction is not None and instruction.text.lower() == done:
					continue
				ahead = list(following(at)) if instruction is not None else []
				if instruction is None or not ahead or instruction.mnemonic in ("ret", "retd", "reti") \
						or what == "start" and (at in code.calls or code.entered(at)):
					raise static_targets.Unknown(f"{change:06X}: {code.instructions[change].text}, and a {what} of the "
					                             f"function at {at:06X} with no {done.upper()}")
				pending += ahead
	print(f"            the objects' routines start in bank 0, the object loop's call's, and each of the {len(changes)} "
	      "LDFs of the game has its PUSH SR before and its POP SR after it")


def check_spawner_banks(program, banks, sources, unreached):
	"""SPAWNERS take the new object's routine from bank 0's XWA, so what calls one or goes on to it has to be in the
	bank 0, in functions that the game gets to (code_banks): it stops the generation where it is in another one, or in
	a function whose bank nothing gives. What only the interrupts get to can run in any bank. Only the functions that
	nothing known gets to ('unreached') are left out: they never run, and the C has them in the bank 0 too."""
	owners, counts = defaultdict(set), Counter()
	for entry, body in program.bodies.items():
		for address in body:
			owners[address].add(entry)
	for spawner in sorted(SPAWNERS):
		if spawner not in program.callers:
			raise static_targets.Unknown(f"{spawner:06X}: it is in SPAWNERS, and it is no function")
		for address in sorted(set(program.callers[spawner])):
			where = f"{address:06X}: what gets to {program.names[spawner]}"
			if address not in banks or not owners[address]:
				raise static_targets.Unknown(f"{where} is in no function, or has no register bank")
			for entry in sorted(owners[address]):
				if sources.get(entry) != "game" and (sources.get(entry) != "none" or entry not in unreached):
					raise static_targets.Unknown(f"{where} is in {program.names[entry]}, " + (
						"which only an interrupt gets to, in any register bank" if sources.get(entry) == "interrupt"
						else "and nothing gives its register bank"))
			if banks[address] != 0:
				raise static_targets.Unknown(f"{where} is in the register bank {banks[address]}, and the spawner's "
				                             "routine is in bank 0's XWA")
			counts[any(sources[entry] == "game" for entry in owners[address])] += 1
	print(f"            {counts[True]} calls of the routines that make objects that the game gets to, and {counts[False]} "
	      "that nothing gets to: all in the bank 0")


def pushes(image, instructions):
	"""{RET: (the address of the long pushed just before it, the two PUSHWs)}: PUSHW (A+2), PUSHW (A), then no other
	stack operation. It is a jump through the long at A."""
	found, order = {}, sorted(instructions)
	for address, following in zip(order, order[1:]):
		first = dis.decode(image, address)
		if first.mnemonic != "pushw":
			continue
		second = dis.decode(image, following)
		low, high = pushed_word(second), pushed_word(first)
		if second.mnemonic != "pushw" or low is None or high != low + 2:
			continue
		ret = following_ret(image, instructions, (second.address + second.length) & 0xFFFFFF)
		if ret is not None:
			found[ret] = (low, (first.address, second.address))
	return found


def bios_code(image, game, data):
	"""The BIOS's code that the game can reach after the hand-over, and where its jumps go: from the dumps and the
	game's instructions, with no trace (Found); 'data' are the game's tables. The vectors' writers are in the code
	that they reach too, so it is worked out until nothing changes."""
	def long_at(address):
		return static_targets.read_long(image, address) & 0xFFFFFF

	if image.r8(0x20001F) == 0xFF:
		raise static_targets.Unknown("20001F is FFh: the program makes a development console's calls (DEBUG_SWIS)")
	listing = static_targets.Code(image, game)
	numbers = static_targets.call_numbers(listing, SYSTEM_CALL)
	system_targets = {long_at(0xFFFE00 + 4 * number) for number in numbers.values()}
	handlers = {long_at(0xFFFF00 + vector) for vector in HANDLED}
	code, last = {}, None
	while True:
		every = {**game, **code}
		listing = static_targets.Code(image, every, last=listing)
		system_calls = {}
		for address, instruction in listing.instructions.items():
			if instruction.mnemonic != "swi" or address in DEBUG_SWIS:
				continue
			number = static_targets.call_number(listing, address)
			if instruction.operands[0].value != 1 or number is None:
				raise static_targets.Unknown(f"{address:06X}: {instruction.text}, with no number the code gives it")
			system_calls[address] = long_at(0xFFFE00 + 4 * number)
		vectors = static_targets.vector_targets(listing, RAM_VECTORS, TABLE_WRITES, data, scan=image.everything)
		pushed_returns = {}
		for ret, (low, addresses) in pushes(image, every).items():
			targets = vectors.get(low, ())
			if low == SYSTEM_CALL_POINTER:
				targets = system_calls.values()
			pushed_returns[ret] = (low, tuple(sorted(set(targets))), addresses)
		jumps = {ret: targets for ret, (_, targets, _) in pushed_returns.items()}
		jumps.update({address: (target,) for address, target in system_calls.items()})
		starts = [("the game's SWI 1", {system_calls[address] for address in system_calls if address in game}),
		          ("SYSTEM_CALL", system_targets)]
		starts += [(what, {long_at(0xFFFF00 + vector)}) for vector, what in HANDLED.items()]
		reached, added = {}, []
		for what, targets in starts:
			count = len(reached)
			reached.update(static_targets.reach(image, targets, recompile.BIOS, {*POWER_OFF, *POWER_STOPS}, jumps))
			added.append((what, len(reached) - count))
		if (reached, pushed_returns, system_calls) == last:
			break
		code, last = reached, (reached, pushed_returns, system_calls)
	print(f"the BIOS:   {len(code)} instructions the game can reach after the hand-over, with no trace: "
	      + ", ".join(f"{count} from {what}" for what, count in added))
	print("            the vectors in RAM: " + "; ".join(
		f"{low:04X} " + " ".join(f"{target:06X}" for target in targets)
		for low, targets, _ in sorted(pushed_returns.values()) if low in vectors))
	return Found(code, handlers, system_targets, system_calls, pushed_returns)


def check_runs(found, computed, traced):
	"""The runs are only a check of what was found with no trace: a jump they recorded has to be to one of its
	targets, and what they ran in the BIOS ('traced', with what that reaches) has to be the same instructions as the
	code found, where the two meet."""
	static_targets.check_recorded("SYSTEM_CALL", computed.get(SYSTEM_CALL_JUMP, ()), found.system_targets)
	for ret, (low, targets, _) in found.pushed_returns.items():
		static_targets.check_recorded(f"the RET at {ret:06X} (the long at {low:04X})", computed.get(ret, ()),
		                              {*targets, *(SCREEN_HANDLERS if low == 0x6FCC else ())})
	inside = {at: address for address, length in found.code.items() for at in range(address, address + length)}
	for address, length in traced.items():
		for at in range(address, address + length):
			if at in inside and (inside[at] != address or found.code[address] != length):
				raise static_targets.Unknown(f"{address:06X}: an instruction the runs give, and the code found with no "
				                             f"trace has another one over it, at {inside[at]:06X}")
	print(f"            {len(found.code.keys() & traced.keys())} of them are in the traces' code too, "
	      f"{len(found.code.keys() - traced.keys())} are not")


def hand_over_bank(image):
	"""The register bank the BIOS sets just before it goes to the game's entry (HAND_OVER), from its dump."""
	code, at = [], HAND_OVER
	for _ in range(4):
		code.append(dis.decode(image, at))
		at += code[-1].length
	pushed = [pushed_word(instruction) for instruction in code[:2]]
	if (pushed != [ENTRY_POINTER + 2, ENTRY_POINTER] or code[2].mnemonic != "ldf" or code[3].mnemonic != "ret"
			or code[3].flow != dis.FLOW_RETURN):
		raise static_targets.Unknown(f"{HAND_OVER:06X}: it is not the BIOS's jump to the game: "
		                             + "; ".join(instruction.text for instruction in code))
	return code[2].operands[0].value & 3


def walk_banks(program, found, roots):
	"""({instruction: the register banks it can have}, {(place, what it goes on to or calls): the banks then}) from
	the 'roots' ((address, bank)). Each state has the bank, the ones PUSH SR saved and POP SR has not taken back, and
	the one its function was called in, which it has to return in, so that a call leaves the bank as it was. It stops
	at what it cannot follow. A RETI takes back the bank of what it interrupted, or of the SWI 1's caller."""
	seen, banks, edges = defaultdict(set), defaultdict(set), defaultdict(set)
	work = [(address, (bank, (), bank)) for address, bank in roots]
	while work:
		at, state = work.pop()
		if state in seen[at] or at not in program.instructions:
			continue
		seen[at].add(state)
		bank, saved, called_in = state
		instruction = program.instructions[at]
		text = instruction.text.lower()
		banks[at].add(bank)
		if at in POWER_OFF or at in POWER_STOPS:
			continue
		following = []
		if instruction.mnemonic == "ldf":
			bank = instruction.operands[0].value & 3
		elif instruction.mnemonic in ("incf", "decf") or text.startswith(("ld sr", "ldc sr")):
			raise static_targets.Unknown(f"{at:06X}: {instruction.text} changes the register bank")
		elif text == "push sr":
			saved += (bank,)
		elif text == "pop sr":
			if not saved:
				raise static_targets.Unknown(f"{at:06X}: POP SR, with no bank that a PUSH SR saved")
			bank, saved = saved[-1], saved[:-1]
		elif at in found.pushed_returns:
			low, targets, _ = found.pushed_returns[at]
			# the SWI 1's goes back to its RETI from the routine, as from a call; the others' go on to the handler
			for target in targets:
				target = COPIED_HANDLERS.get(target, target)
				following.append((target, (bank, (), bank) if low == SYSTEM_CALL_POINTER else (bank, saved, called_in)))
		elif instruction.mnemonic in ("ret", "retd"):
			if bank != called_in or saved:
				raise static_targets.Unknown(f"{at:06X}: it returns in the register bank {bank} from a function that was "
				                             f"called in {called_in}, with {len(saved)} banks saved")
		elif instruction.mnemonic == "reti" and saved:
			raise static_targets.Unknown(f"{at:06X}: a RETI with {len(saved)} banks that PUSH SR saved and no POP SR takes back")
		if at not in found.pushed_returns and instruction.mnemonic not in ("reti",):
			calls = []
			if instruction.mnemonic == "swi":
				calls = [static_targets.read_long(program.dump, 0xFFFF04) & 0xFFFFFF] if at in program.system_calls else []
			elif instruction.flow == dis.FLOW_CALL:
				calls = [REDIRECTS[at]] if at in REDIRECTS else program.targets_of(instruction)
			elif instruction.flow == dis.FLOW_JUMP and instruction.target is None:
				following += [(target, (bank, saved, called_in)) for target in program.targets_of(instruction)]
			following += [(target, (bank, (), bank)) for target in calls]
			following += [(address, (bank, saved, called_in)) for address in program.successors(instruction)]
		for target, after in following:
			edges[at, target].add(after[0])
			work.append((target, after))
	return dict(banks), dict(edges)


def code_banks(program, found, ran):
	"""({instruction: its register bank}, {function: how it is known}): "game", from the start of the game, with one
	bank for each instruction; "interrupt", what only an interrupt gets to, in INTERRUPT_BANK; or "none", what
	nothing gets to, in 0 (UNREACHED). What the runs measured ('ran') has to be one of the banks that can be got to."""
	game, _ = walk_banks(program, found, [(program.hand_over, hand_over_bank(program.dump))])
	for address, some in sorted(game.items()):
		if len(some) != 1:
			raise static_targets.Unknown(f"{address:06X}: the game runs it in the register banks "
			                             + " and ".join(map(str, sorted(some))))
	interrupted = {bank for some in game.values() for bank in some}
	swi = static_targets.read_long(program.dump, 0xFFFF04) & 0xFFFFFF
	handlers = [handler for handler in program.handlers if handler != swi]
	# any of them has to work (it stops at what cannot); the runs can only agree with the ones they started each handler in
	walk_banks(program, found, [(handler, bank) for handler in handlers for bank in interrupted])
	came_in = {handler: interrupted if ran.get(handler, INTERRUPT_BANK) is None else {ran.get(handler, INTERRUPT_BANK)}
	           for handler in handlers}
	if not set().union(*came_in.values()) <= interrupted:
		raise static_targets.Unknown("a run started an interrupt's handler in a register bank the game is never in")
	interrupts, _ = walk_banks(program, found, [(handler, bank) for handler, some in came_in.items() for bank in some])
	chosen, edges = walk_banks(program, found, [(handler, INTERRUPT_BANK) for handler in handlers])
	banks = {address: min(some) for address, some in game.items()}
	for address, some in sorted(chosen.items()):
		if address not in banks:
			if len(some) != 1:
				raise static_targets.Unknown(f"{address:06X}: an interrupt runs it in the register banks "
				                             + " and ".join(map(str, sorted(some))))
			banks[address] = min(some)
	others = set()
	for (place, target), some in sorted(edges.items()):
		if place not in game and target in game and some != {banks[target]}:
			if place not in OTHER_BANK_CALLS:
				raise static_targets.Unknown(f"{place:06X}: an interrupt goes to {target:06X} in the register bank "
				                             f"{min(some)}, and the C has it in {banks[target]}")
			others.add(place)
	for place in sorted(OTHER_BANK_CALLS.keys() - others):
		raise static_targets.Unknown(f"{place:06X}: in the list of the calls in another register bank, and it is not one")
	for address, bank in sorted(ran.items()):
		if address in program.instructions:
			possible = game.get(address, set()) | interrupts.get(address, set())
			if (bank is None and len(possible) < 2) or (bank is not None and bank not in possible):
				raise static_targets.Unknown(f"{address:06X}: a run ran it in "
				                             + ("more than one register bank" if bank is None else f"the register bank {bank}")
				                             + ", and by the code it can be in " + (" ".join(map(str, sorted(possible))) or "none"))
	sources = {entry: "game" if entry in game else "interrupt" if entry in chosen else "none" for entry in program.bodies}
	for address in program.instructions:
		banks.setdefault(address, 0)
	counts = Counter(sources.values())
	apart = sum(address in program.instructions and bank != banks[address] for address, bank in ran.items())
	print(f"the banks:  {len(game)} instructions that the game gets to, each in one bank by the code "
	      f"({sum(some == {3} for some in game.values())} in bank 3), and "
	      f"{len(chosen.keys() - game.keys())} that only the interrupts get to, in {INTERRUPT_BANK} or the one they set; "
	      f"{sum(address in program.instructions for address in ran)} were measured, and they agree, "
	      f"{apart} of them in another bank than the C's, in an interrupt too")
	print(f"            {counts['game']} functions from the game, {counts['interrupt']} only from the interrupts, and "
	      f"{counts['none']} that nothing gets to; {len(others)} calls in another bank")
	return banks, sources


def pushed_word(instruction):
	"""The address a PUSHW of a word in memory at a fixed address pushes from, or None."""
	if instruction.mnemonic != "pushw" or len(instruction.operands) != 1:
		return None
	operand = instruction.operands[0]
	return operand.value if operand.mode == "memory" and operand.form == "absolute" else None


def following_ret(memory_image, instructions, start):
	"""The RET every path from 'start' comes to with no stack operation, call or jump out on the way (a
	conditional jump forward is followed both ways), or None."""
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
	# the variables of what one routine leaves to another (LEFT_BEHIND) are registers of the profile's own
	found = profile.TLCS900
	kept = {place: name for place, name, *_ in LEFT_BEHIND}
	# and so are the values one routine pushes and the one it goes on into pops (STACK_PASSES), C variables pushed1...
	# (the parameter and the variables of one have the same name, as a register's have)
	passed = {place: f"pushed{number + 1}" for number, place in enumerate(STACK_PASSES)}
	cpu.use(dataclasses.replace(found, registers=found.registers + tuple(kept) + STACK_PASSES,
	                            register_bits={**found.register_bits, **dict.fromkeys(kept, 32),
	                                           **dict.fromkeys(STACK_PASSES, 32)},
	                            register_names={**found.register_names, **kept, **passed},
	                            variable_names={**found.variable_names, **kept, **passed}))
	conditions.DIRECT_FLAGS = True
	# the flags a statement reads (an SCC's condition, an ADC's carry) are the comparison or the value that set them, as
	# a branch's are: not 'zero = x == 0u; carry = (zero == 0u) >> 0;'
	conditions.FLAG_READS = True
	# a pop whose value an operation reads ("SUB BC,(XSP+)", 291D09) is its slot's read, not the stack's RAM
	stack.TEMP_ADDRESSES = True
	from decompiler import emit as core_emit, expressions, needs
	# what is read after a function ends also goes down to what it calls, so a 16-bit write there keeps the rest of its
	# register (3A556A's LD IY,0); and a call that may write a register does not always write it, so a value the
	# caller left there is kept (23E5CF's LD XWA, the address it calls)
	dataflow.THROUGH_CALLS = True
	expressions.CALLS_MUST_WRITE = True
	# what a call reads for each part of a register it hands back, not for the whole register, once everything is
	# solved (write_c's narrow_passes): a byte write whose other parts nothing reads after the call needs none of them
	dataflow.PASSES_BY_PART = True
	# the CPU's addresses are 24 bits: what an access reads of the register it takes its address from
	needs.ADDRESS = 0xFFFFFF
	# each saved register is put back by its PUSH and its POP on every way, checked where the saves are taken out
	preserved.VERIFY = needs.verify_saved
	# at each way out, a scratch register live there is in its global variable (handed_in.WAY_OUT, flags-22)
	from decompiler import handed_in
	handed_in.WAY_OUT = True
	core_emit.DROP_UNREAD_COPIES = True    # (a parameter copied to a variable that nothing uses has no declaration)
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
	# (but no part of XWA: the object loop writes all of it, LD XWA,(XIZ+0) at 237748, before its next call, and an
	# object's end goes back through MainLoop_Cont; it is still read whole where interrupts come and at the call)
	signatures.SCRATCH_CONTEXT[0] = 0
	signatures.CONTEXT = (lift.XIZ, lift.SR_REST, lift.F_ALT_REST, stack.MEMORY_SP) + SCRATCH_REGISTERS \
		+ tuple(place for place, *_ in LEFT_BEHIND)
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
	                            system_call_code=program.system_call_code, pushed_returns=program.pushed_returns,
	                            code_copies=CODE_COPIES, host_functions=POWER_OFF, stops=POWER_STOPS,
	                            copied_handlers=COPIED_HANDLERS, restarts=RESTARTS,
	                            operand_labels=operand_labels(ROOT / "build" / "asm" / "Main.lst", ROOT / "symbols.txt")[0]
	                            if DATA_MARKS else None)
	print(f"vectors:   {len(program.pushed_returns)} RETs into a pushed vector: " + ", ".join(
		f"{ret:06X} via {pointer:04X} to {' '.join(f'{target:06X}' for target in targets) or 'nothing seen'}"
		for ret, (pointer, targets, _) in sorted(program.pushed_returns.items())))
	built, failures = {}, []
	for entry in sorted(program.entries):
		try:
			built[entry] = builder.build(entry)
		except lift.Unsupported as problem:
			failures.append((entry, str(problem)))
	if DATA_MARKS:
		named = builder.operand_labels
		unmatched = sorted(set(builder.unmatched))
		print(f"data marks: {sum(map(len, named.values()))} operands of {len(named)} instructions name a data label; "
		      f"{len(unmatched)} are not their label's address, and are left unmarked" + "".join(
			f"\n            {address:06X} operand {position}: {label}{offset:+d} is not 0x{value:X} ({bits} bits)"
			for address, position, label, offset, value, bits in unmatched))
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


def split_slots(function):
	"""Variables for a stack whose slots cannot be as stack.analyse() left them (slots_unwritable): a place used at
	several widths, each read reached only by the stores of its own width (r0C_Best_TimeRw: PUSH L and POP L, later
	PUSH XBC where L was), has a variable for each width; where a read takes a part of a wider store (Obj_PutOnFloor:
	PUSH XBC, POP WA, POP BC), the wider store and read are split into pieces of the narrowest width. True when done;
	False, with the function as it was, where a stack address serves as a value or a read has no store on some way."""
	from v60 import ir

	def nodes(statement):
		for value in ir.statement_expressions(statement):
			yield from ir.walk(value)

	for block in function.blocks.values():
		for statement in block.statements + [block.end]:
			if any(isinstance(node, ir.Op) and node.name == "stack_address" for node in nodes(statement)):
				return False
	# the stores that reach each read, byte by byte: a read is (block, statement, offset, bits), a store (block,
	# statement)
	start = {function.entry: {}}
	pending = [function.entry]
	reads, stores = {}, {}
	while pending:
		label = pending.pop()
		state = dict(start[label])
		block = function.blocks[label]
		for index, statement in enumerate(block.statements + [block.end]):
			for node in nodes(statement):
				if isinstance(node, ir.Stack) and node.offset < 0:
					found = reads.setdefault((label, index, node.offset, node.bits), set())
					for byte in range(node.offset, node.offset + node.bits // 8):
						found |= state.get(byte, {None})
			if isinstance(statement, ir.SetStack):
				stores[(label, index)] = statement
				for byte in range(statement.offset, statement.offset + statement.bits // 8):
					state[byte] = frozenset({(label, index)})
		for successor in block.successors():
			old = start.get(successor)
			new = state if old is None else {
				byte: old.get(byte, frozenset({None})) | state.get(byte, frozenset({None}))
				for byte in old.keys() | state.keys()}
			if new != old:
				start[successor] = dict(new)
				pending.append(successor)
	# the webs: the reads and the stores that reach them, joined
	parent = {}

	def find(key):
		while parent.setdefault(key, key) != key:
			parent[key] = parent[parent[key]]
			key = parent[key]
		return key

	for store in stores:
		find(store)
	for read, reaching in reads.items():
		if None in reaching:
			return False
		for store in reaching:
			parent[find(read)] = find(store)
	webs = defaultdict(list)
	for key in list(parent):
		webs[find(key)].append(key)
	pieces = {}    # a read or a store to split: the width of its pieces
	for keys in webs.values():
		places = {key: (key[2], key[3]) if len(key) == 4 else (stores[key].offset, stores[key].bits) for key in keys}
		if len(set(places.values())) < 2:
			continue
		width = min(bits for _, bits in places.values())
		base = min(offset for offset, _ in places.values())
		if any((offset - base) % (width // 8) or bits % width for offset, bits in places.values()):
			return False
		pieces.update((key, width) for key, (_, bits) in places.items() if bits > width)

	def joined(node, width):
		value = None
		for place in range(node.bits // width):
			part = ir.op("zext", (ir.Stack(node.offset + place * width // 8, width),), node.bits)
			if place:
				part = ir.op("shl", (part, ir.const(place * width, node.bits)), node.bits)
			value = part if value is None else ir.op("or", (value, part), node.bits)
		return value

	for label, block in function.blocks.items():
		statements = []
		for index, statement in enumerate(block.statements + [block.end]):
			def change(node):
				if isinstance(node, ir.Stack) and (label, index, node.offset, node.bits) in pieces:
					return joined(node, pieces[(label, index, node.offset, node.bits)])
				return None
			ir.map_statement(statement, change)
			if index == len(block.statements):
				break    # (the block's end: no statement of its own)
			if (label, index) not in pieces:
				statements.append(statement)
				continue
			width, value = pieces[(label, index)], statement.value
			origin = getattr(statement, "origin", None)
			if not isinstance(value, (ir.Reg, ir.Const, ir.Temp)):
				# (worked out once, as the one store it was: a load is one access of the bus)
				temp = ir.Temp(f"t{origin or 0:06X}_{index}_split", statement.bits)
				statements.append(ir.SetTemp(temp, value))
				value = temp
			for place in range(statement.bits // width):
				part = value if not place else \
					ir.op("shr", (value, ir.const(place * width, statement.bits)), statement.bits)
				piece = ir.SetStack(statement.offset + place * width // 8, ir.op("trunc", (part,), width), width)
				if origin is not None:
					piece.origin = origin
				statements.append(piece)
		block.statements = statements
	# a variable for each width of a place: the first one stored keeps the offset, the others get one of their own
	widths = defaultdict(dict)    # offset: {bits: the first instruction that stores it}
	for block in function.blocks.values():
		for statement in block.statements:
			if isinstance(statement, ir.SetStack):
				first = widths[statement.offset].get(statement.bits, 0x1000000)
				widths[statement.offset][statement.bits] = min(first, getattr(statement, "origin", None) or 0)
	moved, names = {}, {}
	for offset, found in widths.items():
		for number, bits in enumerate(sorted(found, key=lambda bits: (found[bits], bits))[1:], 1):
			moved[(offset, bits)] = offset - 0x1000 * number
			names[offset - 0x1000 * number] = f"stack_{-offset:X}_{bits}"

	def change(node):
		if isinstance(node, ir.Stack) and (node.offset, node.bits) in moved:
			return ir.Stack(moved[(node.offset, node.bits)], node.bits)
		return None

	for block in function.blocks.values():
		for statement in block.statements + [block.end]:
			ir.map_statement(statement, change)
			if isinstance(statement, ir.SetStack):
				statement.offset = moved.get((statement.offset, statement.bits), statement.offset)
	function.slot_names = names
	return True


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


def bank_write(statement):
	"""What "R = (R & FF00FFFFh) | rest" puts in bits 16-23 (rest, which sets no other bits), or None."""
	from decompiler import needs
	from v60 import ir
	value = statement.value
	if not (isinstance(value, ir.Op) and value.name == "or"):
		return None
	kept, rest = value.args
	if not (isinstance(kept, ir.Op) and kept.name == "and" and isinstance(kept.args[0], ir.Reg)
			and kept.args[0].index == statement.index and isinstance(kept.args[1], ir.Const)
			and kept.args[1].value == 0xFF00FFFF):
		return None
	return None if needs.possible(rest) & ~0xFF0000 else rest


def bank_writes(built, flow):
	"""A write of an address's bank (LD QIXL,n: bits 16-23, the top byte kept) that nothing reads the top byte of
	writes it too, with 0. The data flow goes by parts (0-7, 8-15 and 16-31) and takes the kept byte for a read of
	what the caller left there, which makes the register a parameter up to the objects' routines; the needs, bit by
	bit and with an address read as 24 bits (needs.ADDRESS), say whether anything does read it: the generation stops
	on a write where something does, and on a routine that reads the top byte of what the one before it left."""
	from decompiler import context_masks, needs
	from v60 import ir
	sites = {(entry, label, position): bank_write(statement)
	         for entry, function in built.items() for label, block in function.blocks.items()
	         for position, statement in enumerate(block.statements)
	         if isinstance(statement, ir.SetReg) and statement.index in BANK_REGISTERS}
	sites = {site: rest for site, rest in sites.items() if rest is not None}
	# (SETTLED: a handler's save of the register on the stack in memory, and its callees', is no read)
	found = needs.Needs(context_masks.copies_of(built), flow, dataflow.INTERRUPT_EFFECTS, settled=SETTLED)
	found.boundary_ends = 0
	found.slot_need = found.interrupt_need = found.context & ~found.scratch
	for entry in found.code:
		found.ask((entry, 0))
	found.settle()
	live_at_end = found.ends()
	top = 0
	for register in BANK_REGISTERS:
		top |= needs.register_bits(register, 0xFF000000)
	for entry in sorted(set(flow.boundaries) | set(found.handlers)):
		if entry in found.code and found.live(entry, live_at_end[entry])[found.code[entry].entry] & top:
			raise SystemExit(f"BANK_REGISTERS: {entry:06X} reads the top byte of what the routine before it left")
	for entry in sorted({site[0] for site in sites}):
		code = found.code[entry]
		into = found.live(entry, live_at_end[entry])
		for label, block in code.blocks.items():
			live = found.end_back(code, block, into, live_at_end[entry] & ~code.preserved, found.need)
			for position in reversed(range(len(block.statements))):
				statement = block.statements[position]
				if (entry, label, position) in sites and live >> 32 * statement.index & 0xFF000000:
					raise SystemExit(f"BANK_REGISTERS: {entry:06X}: the top byte kept by {statement} is read after it")
				live = found.back(code, statement, live, found.need)
	for (entry, label, position), rest in sites.items():
		statement = built[entry].blocks[label].statements[position]
		low = ir.op("and", (ir.Reg(statement.index), ir.Const(0xFFFF, 32)), 32)
		statement.value = ir.op("or", (low, rest), 32)
	print(f"bank writes: {len(sites)} clear the top byte nothing reads, in "
	      f"{len({site[0] for site in sites})} functions", flush=True)


def left_behind(built):
	"""LEFT_BEHIND's variables in the code: the value kept after the instruction that leaves it, and taken into the
	register where the routine that reads it starts."""
	from v60 import ir

	def part(register, bits):
		return ir.op("zext", (ir.op("trunc", (ir.Reg(register),), bits),), 32)

	def take(register, value, reader):
		taken = ir.SetReg(register, value)
		taken.origin = reader
		built[reader].blocks[reader].statements.insert(0, taken)

	for register, readers in LEFT_OWN_RECORD:
		for reader in readers:
			take(register, ir.Reg(lift.XIZ), reader)
	for place, name, register, bits, (function, instruction), readers in LEFT_BEHIND:
		found = [(block, position) for block in built[function].blocks.values()
		         for position, statement in enumerate(block.statements)
		         if isinstance(statement, ir.SetReg) and statement.index == register
		         and getattr(statement, "origin", None) == instruction]
		if len(found) != 1:
			raise SystemExit(f"LEFT_BEHIND: {name}: {len(found)} writes of the register at {instruction:06X}")
		block, position = found[0]
		kept = ir.SetReg(place, part(register, bits))
		kept.origin = instruction
		block.statements.insert(position + 1, kept)
		rest = ir.op("and", (ir.Reg(register), ir.Const(0xFFFFFFFF & ~((1 << bits) - 1), 32)), 32)
		for reader in readers:
			take(register, ir.op("or", (rest, part(place, bits)), 32), reader)


def handed_over(program, built, builder):
	"""The functions that hand values to the one they go on into on the stack (decompiler/stack.py's handed_starts),
	analysed in the frame they share, with the places handed over as STACK_PASSES' registers (pass_slots): {entry: the
	SP it starts at}. A set of them of which one cannot have its stack as slots keeps its stack in memory, all of it,
	as the functions do that hand over what handed_starts cannot follow (hands_stack_over)."""
	outside = set(program.handlers) | program.object_routines.keys() | program.poked_routines.keys()
	starts, groups = stack.handed_starts(built, outside)
	free = list(STACK_PASSES)
	done = {}
	for members in sorted(groups, key=min):
		for entry in sorted(members):
			stack.analyse(built[entry], start_sp=starts.get(entry, 0))
		try:
			if any(getattr(built[entry], "memory_stack", False) for entry in members):
				raise stack.StackError("a stack in memory")
			assign = stack.pass_slots(built, members, starts, free)
			if any(slots_unwritable(built[entry]) for entry in members):
				raise stack.StackError("slots that cannot be variables")
		except stack.StackError as problem:
			print(f"handed:     {' '.join(sorted(built[entry].name for entry in members))} keep their stack in memory: "
			      f"{problem}")
			for entry in members:
				built[entry] = builder.build(entry)
				stack_in_memory(built[entry])
			continue
		free = free[len(assign):]
		done.update((entry, starts.get(entry, 0)) for entry in members)
		print(f"handed:     {' '.join(sorted(built[entry].name for entry in members))}: "
		      f"{len(assign)} places of the stack as variables")
	return done


def analyse(program, built, builder=None):
	"""Stack slots, the data flow, the registers each function keeps, the conditions; in place."""
	handed = handed_over(program, built, builder) if builder is not None else {}
	for entry, function in list(built.items()):
		if entry in handed:
			continue
		if builder is not None and hands_stack_over(function):
			stack_in_memory(function)
			continue
		stack.analyse(function)
		if builder is not None and not getattr(function, "memory_stack", False) and slots_unwritable(function) \
				and not (split_slots(function) and not slots_unwritable(function)):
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
	left_behind(built)
	bank_writes(built, flow)
	flow.solve()
	# (between these solves only the functions whose saves the pass takes out have changed: the others' summaries
	# stand, unless one they looked up changes)
	flow.carry = True
	while True:
		kept = {entry for entry, function in built.items()
		        if preserved.analyse(function, flow.call_writes, context=signatures.CONTEXT)}
		if not kept:
			break
		flow.touched |= kept
		flow.solve()
	flow.carry = False
	changed = sum(conditions.recover(function, flow) for function in built.values())
	if changed:
		flow.reset()
		flow.solve()
	flow.conditions_recovered = changed
	return flow


def module_files(roots):
	"""The source files of the modules named 'roots' and of every module of these tools they import, at whatever
	depth. extract_assets.py and what it imports are left out: the analysis takes from it only where the dump is.
	A name is looked for where Python looks for it, in the same order (two modules have a recompile.py): the roots,
	which are loaded, must be the files found."""
	places = (ROOT / "tools", ROOT / "tools" / "core", ROOT / "tools" / "console")

	def resolve(name):
		for place in places:
			base = place.joinpath(*name.split("."))
			for path in (base.with_suffix(".py"), base / "__init__.py"):
				if path.exists():
					return path
		return None

	pending = [resolve(name) for name in roots]
	if None in pending:
		raise SystemExit(f"a module of the analysis is not there: {roots[pending.index(None)]}")
	found = set()
	while pending:
		path = pending.pop()
		if path is None or path in found or path.name == "extract_assets.py":
			continue
		found.add(path)
		place = max((place for place in places if place in path.parents), key=lambda place: len(place.parts))
		package = path.relative_to(place).parts[:-1]
		for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
			if isinstance(node, ast.Import):
				pending += [resolve(alias.name) for alias in node.names]
			elif isinstance(node, ast.ImportFrom):
				module = list(package[:len(package) - node.level + 1]) if node.level else []
				module += node.module.split(".") if node.module else []
				if module:
					pending.append(resolve(".".join(module)))
				pending += [resolve(".".join(module + [alias.name])) for alias in node.names]
	for name in roots:
		if Path(sys.modules[name].__file__).resolve() not in found:
			raise SystemExit(f"{name} is {sys.modules[name].__file__}, not a file of the analysis's key")
	return sorted(found)


def analysis_key(args, program):
	"""A name for everything the analysed program comes from: the sources of the analysis (and this file's part
	of it), the dumps, the listing's map, the frame waits, the functions' addresses (not their names, which are put
	back when it is taken) and the recorded traces, jumps and banks."""
	digest = hashlib.sha256(sys.version.encode())

	def add(label, data):
		digest.update(f"{label} {len(data)}\n".encode())
		digest.update(data)

	for path in module_files(("decompiler.stack", "decompiler.dataflow", "decompiler.preserved",
	                          "decompiler.conditions", "decompiler.signatures", "decompiler.cpu", "tlcs900.lift",
	                          "tlcs900.profile", "tlcs900.analysis", "tlcs900.function", "recompile",
	                          "static_targets", "decompiler.needs")):
		add(path.relative_to(ROOT).as_posix(), path.read_bytes().replace(b"\r\n", b"\n"))
	for part in (load_program, label_entries, game_targets, check_jump, check_jumps, check_fields, check_no_target,
	             check_addresses, check_uses, check_called, origins, target_kinds, check_kinds, reached_functions,
	             unreached_reasons, check_unreached,
	             check_xiz, check_nowhere, check_pokes, check_game,
	             check_object_banks, hand_over_bank, walk_banks, code_banks, pushes, bios_code, check_runs, pushed_word, following_ret, configure, build_functions, stack_in_memory,
	             slots_unwritable, split_slots, hands_stack_over, handed_over, bank_write, bank_writes, left_behind, analyse, code_table,
	             access_widths):
		add(part.__name__, inspect.getsource(part).encode())
	add("constants", repr((OBJECT_CALL, sorted(REDIRECTS.items()), CODE_COPIES, sorted(POWER_OFF.items()),
	                       POWER_STOPS, sorted(SCREEN_HANDLERS), OBJECT_ENDS, RESTARTS, SCRATCH_REGISTERS, STACK_PASSES,
	                       sorted(COPIED_HANDLERS.items()), SYSTEM_CALL, SYSTEM_CALL_JUMP, sorted(HANDLED),
	                       sorted(DEBUG_SWIS), RAM_VECTORS, SYSTEM_CALL_POINTER, TABLE_WRITES, BANK_REGISTERS, LEFT_BEHIND,
	                       LEFT_OWN_RECORD)).encode())
	add("targets", repr((sorted(program.object_routines), sorted(program.poked_routines),
	                     sorted((jump, sorted(targets)) for jump, targets in program.computed.items()))).encode())
	for path in (Path(find_rom(args.rom)), Path(recompile.find_bios(args.rom)),
	             ROOT / "build" / "asm" / "cartridge_map.tsv", ROOT / "runtime" / "src" / "frame_waits.c"):
		add(path.name, path.read_bytes())
	add("entries", " ".join(f"{entry:06X}" for entry in sorted(program.entries)).encode())
	if DATA_MARKS:
		# (the marks are in the kept functions: what the listing's operands and symbols.txt's data names give, and not
		# the rest of symbols.txt, whose functions' names are put back as the analysis is taken: a names.txt that
		# changes no data label and no function keeps the analysis, which takes a quarter of an hour)
		marks = operand_labels(ROOT / "build" / "asm" / "Main.lst", ROOT / "symbols.txt")[0]
		add("data marks", repr(sorted((address, sorted(found.items())) for address, found in marks.items())).encode())
	if getattr(args, "data_set", None):
		# (the proof's changed bytes: never the real data's analysis)
		add(f"data set {args.data_set}", Path(args.facts).read_bytes().replace(b"\r\n", b"\n"))
	for label, names in (("trace", args.trace), ("jumps", args.jumps), ("banks", args.banks)):
		for name in sorted(names):
			add(f"{label} {Path(name).name}", Path(name).read_bytes())
	return digest.hexdigest()[:24]


def analysed(program, args):
	"""(the functions, the data flow) of the program, from build/cache/ where it was kept, or worked out (and
	kept, but with --no-cache). What the kept copy leaves out comes from the program itself: the instructions'
	table and the functions' names. flow.access_widths is access_widths() of the functions as they were lifted,
	before the passes take accesses out. (A pickle runs code as it loads: these are this tool's own, under build/,
	never a file from elsewhere.)"""
	kept = ROOT / "build" / "cache" / f"analysis_{analysis_key(args, program)}.pickle"
	if not args.no_cache and kept.exists():
		with kept.open("rb") as file:
			built, flow, signatures.OPEN = pickle.load(file)
		if len(built) != len(flow.functions) or any(flow.functions.get(entry) is not function for entry, function in built.items()):
			raise SystemExit(f"{kept.name}: the data flow's functions are not the ones kept with it")
		flow.analysis.instructions = program.instructions
		for entry, function in built.items():
			function.name = program.names[entry]
		print(f"analysis:   kept in {kept.relative_to(ROOT).as_posix()}")
		return built, flow
	print("analysis:   none kept for this tree: working it out (about 15 minutes)"
	      + ("" if args.no_cache else ", and keeping it"), flush=True)
	built, failures = build_functions(program, args.function_banks, args.waits)
	if failures:
		raise SystemExit(f"{len(failures)} functions do not lift, the first: {failures[0][0]:06X} {failures[0][1]}")
	widths = dict(access_widths(built))
	flow = analyse(program, built, BUILDER)
	flow.access_widths = widths
	if not args.no_cache:
		kept.parent.mkdir(parents=True, exist_ok=True)
		instructions, flow.analysis.instructions = flow.analysis.instructions, None
		partial = kept.with_suffix(".partial")
		with partial.open("wb") as file:
			pickle.dump((built, flow, signatures.OPEN), file, protocol=pickle.HIGHEST_PROTOCOL)
		partial.replace(kept)
		flow.analysis.instructions = instructions
	return built, flow


def code_table(program, flow):
	"""The code the runtime calls by address: the interrupts' handlers the BIOS's vectors start, and the objects'
	routines (game_targets), with the ones that only a scenario puts there. What the data flow has for the object
	loop's call has to be one of them: a callback or a menu in it stops the generation."""
	routines = program.object_routines.keys() | program.poked_routines.keys()
	others = set(program.computed[OBJECT_CALL]).union(*flow.slot_targets.values()) - routines
	if others:
		raise static_targets.Unknown(f"{min(others):06X}: called as an object's routine, and it is not one")
	table = set(program.handlers) | routines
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


def hardware_names(symbols):
	"""{address: name} of symbols.txt's registers (its io, z80, k2ge and video lines) but IDA's names."""
	from tlcs900.emit import MADE_UP
	found = {}
	for line in Path(symbols).read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if len(words) >= 3 and words[1] in ("io", "z80", "k2ge", "video") and not MADE_UP.fullmatch(words[2]):
			found.setdefault(int(words[0], 16), words[2])
	return found


def program_data(address):
	"""Whether 'address' is the program's data the game loads from its assets: the cartridge but its save area,
	and the BIOS."""
	return 0x200000 <= address < SAVE_AREA[0] or address >= 0xFF0000


def data_ends(symbols, listing):
	"""{address: where its data ends} of data_names()' labels in the cartridge, where 'listing' (tools/listing_map.py's
	map) shows it: up to the next label of symbols.txt, the first byte that is not data, or the start of a binary
	file (some have no label), whichever comes first; a label on a binary file has that file. The BIOS has no listing,
	so nothing says where its labels' data ends."""
	labels = set()
	for line in Path(symbols).read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if len(words) >= 3 and words[1] in ("func", "code", "data"):
			labels.add(int(words[0], 16))
	wanted = data_names(symbols)
	ends, label, kind, end = {}, None, None, None
	for line in Path(listing).read_text(encoding="utf-8").splitlines():
		if line.startswith("#"):
			continue
		start, length, row_kind = line.split("\t")[:3]
		start, length = int(start, 16), int(length)
		if start in labels or start != end or row_kind != kind or row_kind == "binclude":
			label, kind = start if start in wanted else None, row_kind
		end = start + length
		if label is not None and kind in ("data", "binclude"):
			# (a label that symbols.txt has in the middle of a row ends it there)
			inside = [address for address in range(start + 1, end) if address in labels] if length <= 0x1000 else \
				[address for address in labels if start < address < end]
			ends[label] = min(inside, default=end)
			if inside:
				label = None
	return ends


# an operand that is a label, or a label plus or less a number, in parentheses (memory) or not
LABEL_OPERAND = re.compile(r"\(?\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:([+-])\s*([0-9][0-9A-Fa-f]*[Hh]?))?\s*\)?")
LISTED_SYMBOL = re.compile(r"\s\*?([A-Za-z_][A-Za-z0-9_.]*) :\s+([0-9A-F]+) ")


def operand_labels(listing, symbols):
	"""({an instruction's address: {its operand's position: (label, the label's address, offset)}}, [(address, the
	operand's text)]): the data labels that AS's listing writes in the operands of the cartridge's instructions, as a
	label or a label plus or less a number, in parentheses or not, for the lift to mark their constants by the
	instruction (lift.Lifter.constant, which also checks the value). The label's name is symbols.txt's data name at
	its address. The second list is the operands that name a data label in another way (with a register, or two
	labels): they are not marked."""
	names = {}
	for line in Path(symbols).read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if len(words) >= 3 and words[1] == "data":
			names.setdefault(int(words[0], 16), words[2])
	import listing_map
	text = Path(listing).read_text(encoding="latin-1")
	end = text.index("symbol table (* = unused):")
	listed = {match.group(1).upper(): int(match.group(2), 16) for match in LISTED_SYMBOL.finditer(text, end)}
	found, other = {}, []
	for line in text[:end].splitlines():
		numbered = listing_map.NUMBERED.match(line)
		if not numbered or int(numbered.group(1), 16) not in listing_map.CARTRIDGE:
			continue
		source = numbered.group(2)[20:]
		label = listing_map.LABEL.match(source)
		words = source[label.end() if label else 0:].split(";")[0].split(None, 1)
		if len(words) < 2 or words[0].lower() not in listing_map.MNEMONICS:
			continue
		address = int(numbered.group(1), 16)
		operands, depth, start = [], 0, 0
		for position, character in enumerate(words[1]):
			depth += {"(": 1, ")": -1}.get(character, 0)
			if character == "," and depth == 0:
				operands.append(words[1][start:position].strip())
				start = position + 1
		operands.append(words[1][start:].strip())
		for position, operand in enumerate(operands):
			labels = [word for word in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", operand) if listed.get(word.upper()) in names]
			if not labels:
				continue
			match = LABEL_OPERAND.fullmatch(operand)
			if len(labels) != 1 or not match or operand.startswith("(") != operand.endswith(")"):
				other.append((address, operand))
				continue
			number = match.group(3) or "0"
			offset = int(number[:-1], 16) if number[-1] in "Hh" else int(number)
			at = listed[match.group(1).upper()]
			found.setdefault(address, {})[position] = (names[at], at, -offset if match.group(2) == "-" else offset)
	return found, other


def data_names(symbols):
	"""{address: name} of symbols.txt's data labels without a type in the program's data: the names of the
	tables the C reads where the code reads them from a label's address."""
	found = {}
	for line in Path(symbols).read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if len(words) == 3 and words[1] == "data" and program_data(int(words[0], 16)):
			found.setdefault(int(words[0], 16), words[2])
	return found


def first_fields():
	"""{record: the type of its first field} of symbols.txt's records."""
	found = {}
	for line in (ROOT / "symbols.txt").read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if words[:1] == ["field"] and int(words[2], 16) == 0:
			found.setdefault(words[1], words[4])
	return found


def records_of():
	"""Where symbols.txt says the work RAM's records are: ({address: record}, {record: (the first one's address,
	how many there are)})."""
	records, arrays = {}, {}
	for line in (ROOT / "symbols.txt").read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if len(words) == 4 and words[1] in ("var", "bios") and not re.fullmatch(r"[us](?:8|16|32)(?:\[\d+\])?", words[3]):
			struct, _, count = words[3].rstrip("]").partition("[")
			if count:
				arrays[struct] = (int(words[0], 16), int(count))
			else:
				records[int(words[0], 16)] = struct
	return records, arrays


def object_starts(program, flow):
	"""The game's functions the running object is in XIZ when they start: the objects' routines that the program
	itself puts in an object (game_targets), and nothing else. No other code called by its address is one (a timer's
	callback runs in the interrupt), nor is a function only because nothing calls it. The ones that only a scenario
	puts there (poked_routines) are not: in the game they are code that an object's routine goes on to, so what is in
	XIZ is what it says. The BIOS's code has records of its own in XIZ."""
	return {entry for entry in program.object_routines if entry in flow.functions and 0x200000 <= entry < 0x400000} \
		- set(program.handlers) - {program.hand_over}


def uncalled(program, flow):
	"""The game's functions that no function calls or goes on to, but for the interrupts' handlers and the entry."""
	from v60 import ir
	called = set()
	for function in flow.functions.values():
		for block in function.blocks.values():
			for statement in block.statements + [block.end]:
				# (a Branch's or a Goto's target is a block's label: only the calls name a function)
				if isinstance(statement, (ir.Call, ir.TailCall)) and statement.target is not None:
					called.add(statement.target & 0xFFFFFF)
				called |= set(getattr(statement, "choices", None) or ())
	game = {entry for entry in flow.functions if 0x200000 <= entry < 0x400000}
	return game - called - set(program.handlers) - {program.hand_over}


def object_report(program, flow, typing, fields, names, starts):
	"""Where the Object types come from, a line each, for a person to check: no scenario can tell a wrong field's
	name from the right one.
	  start ENTRY NAME: the object is in XIZ when it starts (object_starts)
	  told ENTRY NAME REGISTER FAMILY by CALLERS silent CALLERS differ CALLERS uses OFFSET:BITS...: no start, so its
	    Object is what its callers say: those that say it, those that do not know (one of them leaves what the
	    others say), and those that say something else, as each call ends up (with none that says it, an earlier
	    guess of the analysis does); with every field its code reaches in any Object
	  left ENTRY NAME NUMBER [uncalled]: a function of the game that is no start: how many of its accesses go through
	    XIZ with no type, and whether no function calls it (those are here with none too)"""
	from decompiler import pointers
	from v60 import ir

	def listed(entries):
		return ",".join(f"{entry:06X}" for entry in sorted(entries)) or "-"

	def through(node):
		"""Whether an address is worked out from XIZ itself, and not from what memory holds."""
		return isinstance(node, ir.Reg) and node.index == lift.XIZ \
			or isinstance(node, ir.Op) and any(through(arg) for arg in node.args)

	said = defaultdict(lambda: defaultdict(set))    # (function, register) -> kind -> the callers that say it
	for caller in sorted(fields):
		for target, told in fields[caller].told:
			for index, kind in told.items():
				said[target, index][kind[:2]].add(caller)
	alone = uncalled(program, flow)
	lines = [f"start {entry:06X} {names[entry]}" for entry in sorted(starts)]
	for entry in sorted(typing.functions):
		for index, kind in sorted(typing.entry_kinds.get(entry, {}).items()):
			if kind[0] != OBJECT or index == lift.XIZ and entry in starts:
				continue
			callers = said[entry, index]
			agree = callers.get(kind[:2], set())
			silent = callers.get(pointers.UNKNOWN[:2], set())
			others = set().union(*(found for other, found in callers.items()
			                       if other not in (kind[:2], pointers.UNKNOWN[:2])))
			family = typing.families.get(entry) if index == lift.XIZ else pointers.family_of(kind)
			uses = " ".join(f"{offset:02X}:{bits}" for offset, bits in sorted(
				{(offset, bits) for struct, offset, bits, _ in fields[entry].touched if struct == OBJECT})) or "-"
			register = f"{lift.NAMES.get(index, index)}+{kind[1]:X}"
			lines.append(f"told {entry:06X} {names[entry]} {register} {family or '-'} by {listed(agree)} "
			             f"silent {listed(silent)} differ {listed(others)} uses {uses}")
	for entry in sorted(typing.functions):
		if entry in starts or not 0x200000 <= entry < 0x400000:
			continue
		number = 0
		for block in typing.functions[entry].blocks.values():
			for statement in block.statements + [block.end]:
				if isinstance(statement, ir.Store) and through(statement.address) and id(statement) not in fields[entry]:
					number += 1
				for value in ir.statement_expressions(statement):
					number += sum(isinstance(node, ir.Load) and through(node.address) and id(node) not in fields[entry]
					              for node in ir.walk(value))
		if number or entry in alone:
			lines.append(f"left {entry:06X} {names[entry]} {number}" + (" uncalled" if entry in alone else ""))
	return lines


def made_up(name):
	"""Whether a function's name is the listing's, made of an address or a number (MADE_UP_NAMES)."""
	first, _, rest = name.partition("_")
	return first in MADE_UP_NAMES or re.fullmatch(r"[0-9A-F]{6}", rest) is not None


def family_lines(path=ROOT / "symbols.txt"):
	"""symbols.txt's family lines (names.txt's, by tools/listing_map.py): {function's name: family}. The core's
	load_names does not read them (typed_symbols leaves them out): object_families does."""
	found = {}
	for line in path.read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if words[:1] == ["family"]:
			found[words[1]] = words[2]
	return found


def state_stores(built):
	"""{routine: the functions that put it in their own object's State}: a 32-bit store of a function's entry at XIZ
	(the State, LD (XIZ),XWA after LD XWA,loc_...), the value a constant or a register a constant was put in earlier
	in the block, in a function none of whose statements writes XIZ, so that XIZ is still the object it runs on. (Its
	callees are not looked at: the data flow's summaries say that PlaySound writes XIZ, which it saves, uses and puts
	back, and so do 1091 of the 1254 functions that store a state. The list of what this finds is families.txt.)"""
	from v60 import ir
	stores = defaultdict(set)
	for entry, function in built.items():
		if any(isinstance(statement, ir.SetReg) and statement.index == lift.XIZ
		       for block in function.blocks.values() for statement in block.statements):
			continue
		for block in function.blocks.values():
			values = {}
			for statement in block.statements:
				if isinstance(statement, ir.SetReg):
					values[statement.index] = statement.value.value & 0xFFFFFF \
						if isinstance(statement.value, ir.Const) else None
				elif isinstance(statement, (ir.Call, ir.Effect)):
					values.clear()
				elif isinstance(statement, ir.Store) and statement.bits == 32 and statement.address == ir.Reg(lift.XIZ):
					value = statement.value
					target = value.value & 0xFFFFFF if isinstance(value, ir.Const) \
						else values.get(value.index) if isinstance(value, ir.Reg) else None
					if target in built:
						stores[target].add(entry)
	return stores


def object_families(names, known, built=None, flow=None, out=None):
	"""{function: its family} for the objects' own variables (OBJECT_OWN), and the families: what comes before the
	first '_' of the function's name in the game's code (Boss6_Main's is Boss6), and those of symbols.txt's scoped
	lines (the longest whose name starts the function's, as emit.py's family_of has it). A made up name gives none
	and is of none (family_of would take Boss6_3A4999 as Boss6's: such a name is refused).
	A family line (family_lines) gives a function its family, over the one its name gives (Plr_TakeHit runs on the
	object that hits the player, not on the player). A function with none takes, with 'built', the family of the
	functions that put it in their own object's State (state_stores): a state of the object the family's code runs
	on is that family's code. Every function that stores it has to have a family, the same one (a state two families
	store is either's: it has none); a family found so goes on to the states it stores. 'out' gets the list of the
	functions whose family is not their names' (families.txt). Returns ({function: family}, {function: how, for
	those})."""
	declared = {family for struct, family in known.scoped if struct == OBJECT}
	if wrong := sorted(filter(made_up, declared)):
		raise SystemExit(f"symbols.txt: scoped lines of a made up name: {' '.join(wrong)}")
	own = {entry: name for entry, name in names.items() if entry < 0xFF0000 and not made_up(name)}
	ordered = sorted(declared | {name.partition("_")[0] for name in own.values() if "_" in name}, key=len, reverse=True)
	if wrong := sorted(name for entry, name in names.items() if entry < 0xFF0000 and made_up(name)
	                   and any(name.startswith(family + "_") for family in ordered)):
		raise SystemExit(f"symbols.txt: functions named after a family and an address: {' '.join(wrong)}")
	found = {}
	for entry, name in own.items():
		family = next((family for family in ordered if name == family or name.startswith(family + "_")), None)
		if family is not None:
			found[entry] = family
	entries = {name: entry for entry, name in names.items()}
	how = {}
	for name, family in sorted(family_lines().items()):
		entry = entries.get(name)
		if entry is None:
			raise SystemExit(f"symbols.txt: a family line for {name}, which is no function of the C")
		if found.get(entry) == family:
			raise SystemExit(f"symbols.txt: {name}'s family line: its name makes it {family}'s already")
		if made_up(family):
			raise SystemExit(f"symbols.txt: {name}'s family line: {family} is a made up name")
		how[entry] = "line" if entry not in found else f"line, over its name's {found[entry]}"
		found[entry] = family
	if built is not None:
		stores = state_stores(built)
		while True:
			added = {}
			for routine, storers in sorted(stores.items()):
				if routine in found:
					continue
				families = {found.get(storer) for storer in storers}
				if len(families) == 1 and None not in families:
					added[routine] = families.pop()
			if not added:
				break
			for routine, family in added.items():
				found[routine] = family
				how[routine] = "stored by " + ",".join(sorted(names[storer] for storer in stores[routine]))
		mixed = sum(1 for routine, storers in stores.items() if routine not in found
		            and len({found.get(storer) for storer in storers} - {None}) > 1)
		print(f"families:   {len(found) - len(how)} functions by their names, "
		      f"{sum(1 for way in how.values() if way.startswith('line'))} by their family lines "
		      f"({sum(1 for way in how.values() if way.startswith('line, over'))} over their names'), "
		      f"{sum(1 for way in how.values() if not way.startswith('line'))} by the states their objects store "
		      f"({mixed} states two families store, which have none)")
	if out is not None:
		out.write_text("".join(f"{entry:06X} {names[entry]} {found[entry]} {how[entry]}\n" for entry in sorted(how)),
		               encoding="ascii")
	return found, how


def pointer_lines(path=ROOT / "symbols.txt"):
	"""symbols.txt's pointer lines (names.txt's, by tools/listing_map.py): [words after 'pointer']. The core's
	load_names does not read them (typed_symbols leaves them out): pointer_hints does."""
	return [words[1:] for words in (line.partition("#")[0].split() for line in
	        path.read_text(encoding="utf-8").splitlines()) if words[:1] == ["pointer"]]


def pointer_sites(lines):
	"""The (instruction address, register) of every pointer line that types a register as an instruction sets it
	(expressions.KEEP_SITES: the cleanup keeps those sets)."""
	registers = {name: index for index, name in lift.NAMES.items()}
	return {(int(place, 16), registers[words[2]]) for words in lines if len(words) == 4 and words[2] in registers
	        for place in words[1].split(",") if place != "entry"}


# --rekey (main sets it): a batch of the typed C moves the webs, and lines of symbols.txt stop fitting. pointer_hints
# keeps here what it makes of its own, which write_c writes with the name lines' (variable_names.write_rekeyed)
REKEY = False
POINTERS_REKEYED, POINTERS_LEFT = [], []    # [(a line's words, [the lines in its place])], [(a line's words, why)]


def pointer_hints(lines, names, known, built, flow, families):
	"""The pointer lines as the analysis takes them, (hints, site_hints, targets):
	  pointer FUNCTION entry REGISTER TYPE          the register's kind as the function starts, over what its callers
	                                                say (a family function's own XIZ is its family's all the same)
	  pointer FUNCTION ADDRESS[,..] REGISTER TYPE   ... as the instruction there sets it (or a call there hands it back)
	  pointer FUNCTION FIELD TYPE                   what the Object's FIELD (a common one, or one of the function's
	                                                family) points at, in that function only (where the register is
	                                                inlined and no instruction in the C's code sets it)
	TYPE: a structure of symbols.txt, or STRUCT.FAMILY (its fields as that family names them). A line none of
	whose places can apply stops the generation; a place of a longer list that the cleaned code no longer sets (the
	register inlined into its uses: there is nothing there to type) is only counted and listed.
	With REKEY, a line that sets nothing becomes the FIELD line its instructions load the register from, or is left
	out: POINTERS_REKEYED and POINTERS_LEFT have them, and none of them is in the unset lines given back."""
	from decompiler import pointers
	from v60 import ir
	registers = {name: index for index, name in lift.NAMES.items()}
	entries = {name: entry for entry, name in names.items()}
	declared = set(families.values()) | {family for struct, family in known.scoped}
	hints, site_hints, targets = {}, {}, {}
	seen, inlined, unset, unset_lines = set(), [], [], []
	for words in lines:
		text = " ".join(["pointer"] + words)
		def stop(why):
			raise SystemExit(f"symbols.txt: '{text}': {why}")
		if len(words) not in (3, 4):
			stop("expected 'pointer FUNCTION WHERE REGISTER TYPE' or 'pointer FUNCTION FIELD TYPE'")
		function, kind_name = words[0], words[-1]
		entry = entries.get(function)
		if entry not in built:
			stop(f"{function} is no function of the C")
		struct, _, family = kind_name.partition(".")
		if struct not in known.structs:
			stop(f"{struct} is no structure of symbols.txt")
		if family and family not in declared:
			stop(f"no function and no scoped line has the family {family}")
		if len(words) == 3:
			found = [(offset, width) for (of, offset), (name, width) in known.fields.items()
			         if of == OBJECT and name == words[1]]
			found = found or [(offset, width) for offset, (name, width)
			                  in known.scoped.get((OBJECT, families.get(entry)), {}).items() if name == words[1]]
			if len(found) != 1:
				stop(f"{words[1]} is no field of {OBJECT}, nor of the function's family")
			offsets, bits = [found[0][0]], int(found[0][1][1:])
			if bits not in (16, 32):
				stop(f"{words[1]} is no 16-bit or 32-bit field")
			key = (entry, "field", offsets[0])
			targets.setdefault(entry, {})[(OBJECT, offsets[0])] = (kind_name, bits)
		else:
			where, register = words[1], registers.get(words[2])
			if register is None:
				stop(f"{words[2]} is no register ({', '.join(sorted(registers))})")
			kind = pointers.link_kind(kind_name)
			# (as a local line's WHERE: 'entry' and instructions' addresses, in one list)
			if not re.fullmatch(r"(entry|[0-9A-F]{6})(,(entry|[0-9A-F]{6}))*", where):
				stop("WHERE is 'entry', instructions' addresses (six hexadecimal digits each), or both")
			applied, dead = 0, []
			for place in where.split(","):
				if place == "entry":
					if hints.get(entry, {}).get(register, kind) != kind:
						stop(f"two types for {words[2]} at {function}'s start")
					hints.setdefault(entry, {})[register] = kind
					applied += 1
				else:
					site = int(place, 16)
					if not any(getattr(statement, "origin", None) == site
					           and (isinstance(statement, ir.SetReg) and statement.index == register
					                or any(variable[:2] == ("r", register) for variable in flow.statement_writes(statement)))
					           for block in built[entry].blocks.values() for statement in block.statements):
						dead.append(place)
						continue
					# (one instruction may be in two functions' code, each with its line: the type has to be one)
					if site_hints.get((site, register), kind) != kind:
						stop(f"two types for {words[2]} at {site:06X}")
					site_hints[(site, register)] = kind
					applied += 1
			if not applied:
				# (all of them are listed at the end, at once: a generation takes a quarter of an hour)
				unset_lines.append((words, dead))
				unset.append(f"symbols.txt: '{text}': no instruction of {function} at {', '.join(dead)} sets "
				             f"{words[2]} in the code the C is written from (a register inlined into its uses: say what "
				             f"the field points at, 'pointer {function} FIELD {kind_name}')")
				continue
			inlined += [f"{function} {words[2]} {place}" for place in dead]
			continue
		if key in seen:
			stop("a line for the same place already")
		seen.add(key)
	POINTERS_REKEYED.clear()
	POINTERS_LEFT.clear()

	def loaded_from(place, register):
		"""(d, bits) where the instruction at 'place' loads 'register' from (XIZ+d), or None."""
		instruction = flow.analysis.instructions.get(int(place, 16))
		if instruction is None or instruction.mnemonic != "ld" or len(instruction.operands) != 2:
			return None
		target, source = instruction.operands
		# (XHL and HL are the lift's xhl0, XIX its xix)
		written = target.reg.lower() if target.mode == "register" else ""
		written = written if written.startswith("x") else "x" + written
		if register not in (written, written + "0") or source.mode != "memory" or source.reg != "XIZ" \
				or source.form not in ("register", "register_disp"):
			return None
		return source.disp if source.form == "register_disp" else 0, instruction.size

	def field_at(entry, offset, bits):
		"""The name a FIELD line of the function gives the Object's field at 'offset', 'bits' wide, or None."""
		common = {name: (at, width) for (of, at), (name, width) in known.fields.items() if of == OBJECT}
		scoped = {name: (at, width) for at, (name, width) in known.scoped.get((OBJECT, families.get(entry)), {}).items()}
		# (the family's name first; a line's name is looked for in the common fields first, as above)
		for name in [*scoped, *common]:
			if common.get(name, scoped.get(name)) == (offset, f"u{bits}"):
				return name
		return None

	if REKEY:
		for words, places in unset_lines:
			function, register, kind_name = words[0], words[2], words[3]
			entry = entries[function]
			loads = {place: loaded_from(place, register) for place in places}
			fields = {None if load is None else (load[0], load[1], field_at(entry, *load)) for load in loads.values()}
			if None in fields:
				others = ", ".join(f"{place} ({flow.analysis.instructions[int(place, 16)].text})"
				                   for place, load in loads.items() if load is None)
				POINTERS_LEFT.append((words, f"no load of {register} from (XIZ+d) at {others}"))
				continue
			if len(fields) != 1:
				POINTERS_LEFT.append((words, "its places load more than one field"))
				continue
			offset, bits, name = fields.pop()
			if name is None or bits not in (16, 32):
				POINTERS_LEFT.append((words, f"no {bits}-bit field at (XIZ+{offset:X}h) of the function's family"))
				continue
			key = (entry, "field", offset)
			if key in seen:
				# (the field has its line already: of the same type, this one only goes)
				if targets[entry][(OBJECT, offset)][0] == kind_name:
					POINTERS_REKEYED.append((words, []))
				else:
					POINTERS_LEFT.append((words, f"{name} has a line with another type in {function}"))
				continue
			seen.add(key)
			targets.setdefault(entry, {})[(OBJECT, offset)] = (kind_name, bits)
			POINTERS_REKEYED.append((words, [f"pointer {function} {name} {kind_name}"]))
		if unset_lines:
			print(f"pointers:   {len(unset_lines)} lines set nothing now: {len(POINTERS_REKEYED)} re-keyed to their "
			      f"fields, {len(POINTERS_LEFT)} left out (--rekey)")
		unset = []
	if unset:
		# (they type nothing, and the generation goes on to the name lines, so that one run lists the problems of
		# both: write_c stops after the names, with these, and writes no C)
		print("\n".join(unset) + f"\n{len(unset)} pointer lines set nothing in the C's code: the generation will stop")
	if inlined:
		print(f"pointers:   {len(inlined)} places of the pointer lines set no register in the C's code (inlined): "
		      + ", ".join(inlined))
	return hints, site_hints, targets, unset


def typed_symbols(widths, out):
	"""symbols.txt with a type on every var line and bios line (its own, with the record it points at; the widest
	access where it has none, a byte where the code never reaches it by address) and on every io line (a byte),
	and its data lines with a type (names.txt's) as table lines: the cartridge's and the BIOS's tables the C reads
	by name."""
	first = first_fields()
	lines = []
	for line in (ROOT / "symbols.txt").read_text(encoding="utf-8").splitlines():
		body, _, comment = line.partition("#")
		words = body.split()
		if words[:1] and words[0] in variable_names.KINDS:
			continue    # (the variables' names are put in the C once it is written: nothing before may know them)
		if words[:1] in (["family"], ["pointer"]):
			continue    # (object_families and pointer_hints read them: the core's load_names has no such line)
		if len(words) >= 3 and words[1] == "bios":
			words[1] = "var"    # (the BIOS's work RAM, 6C00-6FFF, is RAM the program reads and writes as its own)
		if len(words) >= 4 and words[1] == "var":
			# symbols.txt's forms in the decompiler's: a value type stays with what it points at, an array of
			# values is NAME[COUNT] TYPE, a record or the first of several (records_of) a variable as its first
			# field, which the code that reaches it by its address reads
			kind = words[3]
			match = re.fullmatch(r"([us](?:8|16|32))\[(\d+)\]", kind)
			if match:
				line = f"{words[0]}  var  {words[2]}[{match.group(2)}]  {match.group(1)}"
			elif re.fullmatch(r"[us](?:8|16|32)", kind):
				line = f"{words[0]}  var  {words[2]}  {kind}"
			else:
				line = f"{words[0]}  var  {words[2]}  {first[kind.split('[')[0]]}"
			if len(words) == 5:
				line += f"  {words[4]}"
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
	                    help="nothing more: a jump past a switch's targets always stops the program")
	parser.add_argument("--trace-functions", action="store_true",
	                    help="a build for the checks: every function starts with ngp_trace_function(its address)")
	parser.add_argument("--check", action="store_true")
	parser.add_argument("--no-tested-calls", action="store_true",
	                    help="leave a call that returns a flag on its own line (to compare the C with and without)")
	parser.add_argument("--no-return-flag", action="store_true",
	                    help="give a function's one flag back by pointer with its other results (to compare the C)")
	parser.add_argument("--no-return-bool", action="store_true",
	                    help="keep a returned flag as a number, set in its variable before the return (to compare)")
	parser.add_argument("--no-read-once", action="store_true",
	                    help="let a range test have a read of the bus twice (to compare the C)")
	parser.add_argument("--no-tail-globals", action="store_true",
	                    help="leave a tail call's value out of the global variable it is (to see handed_back find it)")
	parser.add_argument("--no-plain-casts", action="store_true",
	                    help="leave the casts tools/plain_casts.py drops (the C tools/check_casts.py compares with)")
	parser.add_argument("--no-enums", action="store_true",
	                    help="leave the numbers tools/enums.py writes by name (the C tools/check_casts.py compares with)")
	parser.add_argument("--no-cache", action="store_true",
	                    help="work the analysis out again, and do not keep it in build/cache/")
	parser.add_argument("--data-set", type=int, choices=(1, 2, 3, 4),
	                    help="for the proof of facts.txt only: every byte of the data that --facts does not name changed "
	                         "(changed_data), in memory; with --out a folder of its own")
	parser.add_argument("--facts", help="the facts.txt --data-set keeps")
	parser.add_argument("--only", metavar="NAME[,NAME]", help="write only these functions, into OUT/only.c, with no "
	                    "checks and no names: to see what a change of the tools writes in a few of them")
	parser.add_argument("--plant", choices=("raw-read",), help="for the proof of facts.txt only: a byte of the data read "
	                    "around the reader, into a comment of table.c")
	parser.add_argument("--ram-records", choices=("on", "skip", "off"), default="on",
	                    help="tools/ram_records.py, the last pass (the RAM's records as pointers and C's storage): on; skip: "
	                         "only leave the regions' names alone in tools/ram_variables.py (the C it is applied to); off")
	parser.add_argument("--snapshot", help="keep a copy of the C there once it is written and before the passes over "
	                    "its text; --from-snapshot runs them again from it")
	parser.add_argument("--from-snapshot", help="no decompiling: copy this snapshot to --out and run the passes over "
	                    "its text (ram_stage, typed_stage)")
	parser.add_argument("--rekey", action="store_true", help="symbols.txt's name and pointer lines that no longer "
	                    "fit: re-key those that can be, leave out the rest, and list both in OUT")
	args = parser.parse_args()
	global REKEY
	REKEY = args.rekey
	if args.data_set and not args.facts:
		parser.error("--data-set needs --facts")
	global PLANT, RAM_RECORDS, PLAIN_CASTS, ENUMS
	PLANT = args.plant
	PLAIN_CASTS = PLAIN_CASTS and not args.no_plain_casts
	ENUMS = ENUMS and not args.no_enums
	RAM_RECORDS = args.ram_records
	if args.from_snapshot:
		out = Path(args.out)
		shutil.rmtree(out, ignore_errors=True)
		shutil.copytree(args.from_snapshot, out)
		ram_stage(out)
		typed_stage(out, args.rom)
		return 0
	program, args.function_banks, args.waits = load_program(args)
	configure()
	from decompiler import emit as core_emit
	# (always: without its default, a switch on a jump's target goes on with an unknown one, and where one case is
	# empty it runs another case's function; the C that is played is the one that is checked)
	core_emit.CHECKED_JUMPS = True
	core_emit.TAIL_CALL_GLOBALS = not args.no_tail_globals
	core_emit.RETURN_FLAG = not args.no_return_flag
	core_emit.RETURN_BOOL = not args.no_return_bool
	core_emit.NARROW_POINTERS = True    # (typed C's batch 7, with the result by value: cleanup.RETURNED)
	# (the structures and fields have Valley Bell's CamelCase names: a local that points at an Object or holds a
	# field's value is object or pos_x, in the case of the C's other locals, not Object or PosX)
	core_emit.LOCAL_CASE = core_emit.snake_case
	from decompiler import pointers as core_pointers
	# (the animation scripts' commands jump to each other: XIZ, which none of them writes, is still the object, of its
	# family, after DoSpriteAnimat; and WriteSRAMOnce pops the XIZ it pushed in another block)
	core_pointers.KEEPS_CYCLES = True
	# (KillObjectTree never comes back: its object ends in KilledObjState; ContSel_Leave's way into it keeps XIZ)
	core_pointers.ENDING_EFFECTS = ("object_end", "restart")
	# (a constant record's address the cleaning keeps in a register, and a link read where it is used, are pointers
	# still: LD XIY,PlayerObject; SUB XIY,XIY; LD IY,(XIZ+8))
	core_pointers.WIDENED_BASES = True
	from decompiler import cprint
	if not args.no_read_once:
		cprint.READ_ONCE = ("ngp_read",)
	from decompiler import tested_calls
	tested_calls.ENABLED = tested_calls.DROP_UNREAD = not args.no_tested_calls
	core_emit.CHECKED_TABLES = True    # (a table by its name only where the index is proved to be inside it)
	# (a switch on a CONSTANT_JUMPS register has every address it can hold: no default; one that shares its targets
	# with a jump that is not one of them keeps it)
	core_emit.CLOSED_SWITCHES = {frozenset(program.computed[jump]) for jump in CONSTANT_JUMPS} \
		- {frozenset(targets) for jump, targets in program.computed.items() if jump not in CONSTANT_JUMPS}
	from decompiler import variables as core_variables
	core_variables.INDEXES_ARE_NO_POINTERS = True    # (a byte added to a table's address is no pointer)
	# (a table read at its address plus an offset: TABLE16(NAME, offset); over the bus only inside the cartridge or
	# the BIOS, whose tables the assets hold: BiosCallTable, BiosIntLvRegs)
	memory.TABLE_OFFSETS = ((0x200000, SAVE_AREA[0]), (0xFF0000, 0x1000000))
	import decompile
	decompile.CONTROLS_FOR_COPIES = False    # (no control variable for results copied back: results.py hands them back
	                                        # as a struct, where the stores before a return are what it returns)
	cprint.LANE_OPS = True    # (a part of a value written with an operation on it: the same of all of it)
	cprint.LANE_PACKS = True    # (a byte put back at its place: a mask of what holds it)
	core_emit.BOUNDS_THROUGH_DEFINITIONS = True    # (way = way & 3u, a statement before the table's read)
	# (a record of the cartridge before or past the one a pointer is at: by its address, ROMBYTE(entry - 0x1u)->Value,
	# as data_at finds each in its own asset; SetScrlBands' [-1] read the byte before the next asset, 10-12-2026)
	core_pointers.RECORDS_BY_ADDRESS = True
	global TRACE_FUNCTIONS
	TRACE_FUNCTIONS = args.trace_functions
	if args.check:
		return check(program, *build_functions(program, args.function_banks, args.waits))
	return write_c(program, args, Path(args.out))


# (entry, register): taken as a parameter though nothing calls the function, so that its code is not cleaned as if the
# register started at 0: FlipTMapMonoPal (dead) counts its tiles and lines in A and W, which it is given
TAKEN_BY_HAND = {(0x23C4DF, 0)}

# What a function needs of a register, (its entry, the register): the bits, that the C does not give it and does not
# have to, read by hand (decompiler/handed_in.py). One that is out of date is a fault.
SETTLED = {
	# the byte the BIOS gives back (RB3). It leaves it as it was with no byte received (byte_6D01 = 0), and every
	# call of Comm_GetData comes after the status says there is one (A = byte_6D01, not 0); only Comm_GetData takes one
	(0x23C6D2, 13): 0xFF00,
	# SWI 1 pushes XHL3 and pops it: the push is only the RAM under the stack, which the next thing here clears
	# (200060-20006E, 4000-6BFF), before any frame
	(0x200040, 15): 0xFFFFFFFF,
	# only ngp_swi(1) gets to it, at 237692 and 2376A5: a development console's (20001F = FFh, which stops the
	# generation)
	(0xFF2772, 12): 0xFF00, (0xFF2772, 13): 0x07FF, (0xFF2772, 15): 0xFFFFFFFF,
	# C is saved around DoPlrMainAction (PUSH C, POP C): the entry's gets through only where PathMove_Exec leaves BC
	# as it was (PathMove_Delay's count), whose carry is clear, so the routine returns without reading it
	(0x39A8B6, 1): 0x000000FF,
	# the bonus comes from TCard_TimeBonus: the entry's XBC would be left only if TCard_TimeLims' first word were
	# FFFFh, and it is 900
	(0x3CE8EA, 1): 0xFFFFFFFF,
	# XWA out (batch 2): Bios_PowerInt's PUSH WA, a save around the handler. (Timer0Int's PUSH XWA, ScrlBands_Int's
	# PUSH XHL and the flash's PUSH XHL and XIX were settled here too while their stack was in memory: now that what
	# they push is a variable of the frame they share with the routine they go on into, the data flow sees that
	# nothing reads it; STACK_PASSES)
	(0xFF1898, 0): 0xFFFF,
	# XDE out of the scratch context (batch 6): AirCollFloor's entry E, the angle its floor sensors are given,
	# goes through ChkPushHbTop unchanged where no hitbox pushes; a sensor whose distance is not 0 has set E
	# (the hitbox's 0, or the tile's angle), and only such a sensor's E is stored in the object's angle
	(0x39BC22, 2): 0x000000FF,
	# TCard_Text, TrClr_Load, Need50_Slide: LoadFontTiles' first tile (DE) is the next free one CopyPalTileSet
	# leaves. The routine's own DE at its start would get there only through a set with no tiles, and the three
	# sets (TCard_SonicPTS, TCard_TailsPTS, Need50_Set) have tiles
	(0x3CE62C, 2): 0x0000FFFF, (0x3D7AAA, 2): 0x0000FFFF, (0x3DE1E1, 2): 0x0000FFFF,
	# XIY out: SaveTop5Time (23B9E8) takes GetTop5Addr's XIY, the save's block, which GetTop5Addr leaves as it was
	# only where GetSRAMAddress finds no save block; the game makes the two blocks at its start, so the entry's XIY
	# (Game_AfterAct's and LvlCS_SaveEnd's, what the routine before them left) is never read
	(0x23B9E8, 17): 0xFFFFFFFF,
}


def fixed_read(program):
	"""(address, size) -> the value of bytes that nothing writes, or None: the cartridge's but its save area, and the
	BIOS's, through the one reader of the dumps (DataReader)."""
	reader = program.dump

	def read(address, size):
		for start, end in ((0x200000, SAVE_AREA[0]), (0xFF0000, 0x1000000)):
			if start <= address and address + size <= end:
				return sum(reader.r8(address + offset) << (8 * offset) for offset in range(size))
		return None
	return read


def early_copy_backs(text):
	"""(lines, runs) of a function's C that write results back before a return that is not its last line: what
	noise_report.py counts as copy_backs by the core's rule, the function's one end left out."""
	from decompile import WRITE_BACK
	lines = text.split("\n")
	found = runs = 0
	for index, line in enumerate(lines):
		if WRITE_BACK.match(line) and not WRITE_BACK.match(lines[index - 1]):
			end = index
			while end < len(lines) and WRITE_BACK.match(lines[end]):
				end += 1
			last = end + 1 < len(lines) and lines[end].startswith("\treturn") and lines[end + 1] == "}"
			if end < len(lines) and lines[end].strip().startswith("return") and not last:
				found += end - index
				runs += 1
	return found, runs


def keep_joined_noted(ways, texts, writers, write_way):
	"""decompile.keep_joined_ways, and what it asked of each way, for JOINED_REASONS: (the entries kept another way,
	{entry: [[the way's writer, (decompile.write_backs of its text, of the text kept then, fewer_write_backs' answer),
	or None where it was never asked: the way was refused]]}). It only looks: every answer is the core's."""
	import decompile
	tried, trying = {}, []

	def noted_way(entry, way):
		writer = write_way(entry, way)
		trying[:] = [entry]
		tried.setdefault(entry, []).append([writer, None])
		return writer

	chosen = decompile.fewer_write_backs

	def fewer(text, other):
		answer = chosen(text, other)
		tried[trying[0]][-1][1] = (decompile.write_backs(text), decompile.write_backs(other), answer)
		return answer
	decompile.fewer_write_backs = fewer
	try:
		return decompile.keep_joined_ways(ways, texts, writers, noted_way), tried
	finally:
		decompile.fewer_write_backs = chosen


def print_joined_reasons(ways, texts, writers, tried, changed, names):
	"""For each function written both ways (JOIN_EXITS) whose C still writes results back before an early return, a
	line: those lines and runs, which way was kept, and each other way as keep_joined_ways found it: refused (the
	structure or the writer did not take it), or decompile.write_backs' (early, control variables, lines) of it
	against the text kept at that moment, and whether fewer_write_backs took it (one it took that is not kept had
	more gotos, or a later way took its place)."""
	left, total = [], 0
	for entry in sorted(ways):
		if entry not in texts:
			continue
		lines, runs = early_copy_backs(texts[entry])
		if not lines:
			continue
		total += lines
		parts = []
		for number, (writer, found) in enumerate(tried.get(entry, ()), 1):
			if found is None:
				parts.append(f"{number} refused")
				continue
			(early, controls, size), (early_kept, controls_kept, size_kept), answer = found
			parts.append(f"{number} {early}/{controls}/{size} against {early_kept}/{controls_kept}/{size_kept} "
			             + ("kept" if writers[entry] is writer else "taken, not kept" if answer else "not fewer"))
		kept = "the first way" if entry not in changed else "another way"
		left.append(f"  {names.get(entry, f'{entry:06X}')}: {lines} lines in {runs} runs, {kept}; " + "; ".join(parts))
	print(f"ways out left: {len(left)} functions, {total} lines "
	      "still written back before an early return (each way: early/control variables/lines against the text kept "
	      "then)")
	for line in left:
		print(line)


def rom_writes(texts, names):
	"""The lines of the C that write a field of a record of the cartridge (a struct of pointers.ROM_STRUCTS, const and
	read through data_at), through its macro (TILEMAP(map_record)->VramMap = ...) or a const pointer of it: all of
	them, so that one run lists them (sub_23E898 sets up a TileMap, 10-12-2026: the build stopped on 7 of them)."""
	from decompiler import pointers
	if not pointers.ROM_STRUCTS:
		return []
	field = r"->\w+(?:\.\w+|\[[^\]]*\])*\s*(?:(?:<<|>>|[-+*/%&|^])?=(?!=)|\+\+|--)"
	macro = re.compile(r"\b(?:%s)\((?:[^()]|\([^()]*\))*\)" % "|".join(sorted(map(str.upper, pointers.ROM_STRUCTS))) + field)
	declared = re.compile(r"\bconst struct (?:%s) \*(\w+)" % "|".join(sorted(pointers.ROM_STRUCTS)))
	written = []
	for entry, text in sorted(texts.items()):
		variables = set(declared.findall(text))
		through = re.compile(r"\b(?:%s)" % "|".join(sorted(variables)) + field) if variables else None
		written += [f"{names.get(entry, f'{entry:06X}')}: {line.strip()}" for line in text.splitlines()
		            if macro.search(line) or through and through.search(line)]
	return written


# the scratch context's registers by name, for the lists (the lift's numbers)
REGISTER_NAMES = {0: "xwa", 1: "xbc", 2: "xde", 3: "xhl", 16: "xix", 17: "xiy"}


def write_handoffs(program, built, flow, path):
	"""What crosses from one routine to the next in the scratch registers (docs/notes-typed-c.md's appendix): the least
	fixed point of what each boundary function and interrupt handler needs where it starts, with nothing assumed live
	where a boundary ends, written to 'path' a line an entry and register: the entries a batch of the typed C reads by
	hand before it takes a register out of the context."""
	from decompiler import context_masks, needs
	from decompiler.needs import FULL
	start = time.time()
	found = needs.Needs(context_masks.copies_of(built), flow, dataflow.INTERRUPT_EFFECTS)
	found.boundary_ends = 0
	found.slot_need = found.interrupt_need = found.context & ~found.scratch
	for entry in found.code:
		found.ask((entry, 0))
	found.settle()
	live_at_end = found.ends()
	starts = set(flow.boundaries) | set(found.handlers)
	lines = []
	for entry, code in sorted(found.code.items()):
		if entry not in starts:
			continue
		bits = found.live(entry, live_at_end[entry])[code.entry] & found.scratch
		for register in flow.scratch:
			if bits >> 32 * register & FULL:
				lines.append(f"{entry:06X} {program.names.get(entry, '?'):24} {REGISTER_NAMES.get(register, register):5} "
				             f"{bits >> 32 * register & FULL:08X}{'  handler' if entry in found.handlers else ''}")
	path.write_text("# entry, function, register, the bits it reads of what the routine before it left\n"
	                + "\n".join(lines) + "\n", encoding="utf-8", newline="\n")
	print(f"handoffs:   {len({line[:6] for line in lines})} entries read {len(lines)} scratch registers the routine "
	      f"before them left ({path.name}, {time.time() - start:.0f} s)", flush=True)


def forget_written(function, results, flow, register):
	"""Adds 'register' to what each call of 'results' (call_results) leaves unknown where the call may write it (a call
	through a slot may), for the constants and the known bits."""
	from v60 import ir
	for block in function.blocks.values():
		for statement in block.statements:
			if isinstance(statement, ir.Call) and (statement.slot is not None or any(
					value[:2] == ("r", register) for target in flow.call_targets(statement)
					for value in flow.summaries[target].writes)):
				results[id(statement)].add(register)


def ram_stage(out):
	"""The first pass over the written C: the RAM's addresses given up where nothing uses them, then the variables
	nothing reaches by address as C's (batches 9 and 10)"""
	# (the RAM's addresses the C wrote as numbers, as what they are: tools/ram_literals.txt)
	print(f"literals:   {ram_literals.apply(out)}")
	if RAM_VARIABLES:
		# (batches 9 and 10: the variables nothing reaches by address are C's; ram.c and, for the check, ram_image.c)
		print(ram_variables.rewrite(out, ROOT / "symbols.txt", listing=out / "ram_variables.txt",
		                            skip=ram_records.skip_ranges(out) if RAM_RECORDS != "off" else ()))


def typed_stage(out, rom=None):
	"""The passes over the written C's text, in their order (batches 11 to 14 and the rest of 10 and 13)"""
	# (batch 11: the objects as pointers, over the C as written)
	print(f"pointers:   {object_pointers.apply(out)}")
	if ROUTINE_NUMBERS:
		# (batch 12: the routines reached by address by number, over the C as written)
		print(f"routines:   {routine_refs.apply(out, ROOT / 'symbols.txt')}")
	# (batch 13, last: the ROM's data by reference)
	print(f"references: {rom_refs.apply(out)}")
	# (batch 8: each variable written by parts split into them, over the C the passes above left)
	if BY_PART:
		print(f"by part:    {by_part.apply(out)}")
	# (batch 14: each value at the width it carries, over the C with its pointers)
	print(f"widths:     {widths.apply(out, ROOT)}")
	# (the rest of batch 13, last of all: the data as const arrays, and the tables read as NAME[i]; needs the pieces
	# tools/data_assets.py builds from the data of the cartridge: with no assets/pieces the C keeps its reads)
	if PIECES.is_dir():
		print(f"arrays:     {rom_arrays.apply(out, PIECES, rom)}")
	else:
		print(f"arrays:     none: {PIECES} is not there (py tools/data_assets.py builds it), the tables stay TABLEn")
	# (the cartridge's structs: one pointer taken once where several fields of it are read, for a banked port)
	print(f"structs:    {rom_structs.apply(out)}")
	# (the RAM's accessors by address are written with the records' storage: no records, no addresses)
	addresses = RAM_ADDRESSES and RAM_RECORDS == "on"
	if addresses:
		# (the rest of batch 10: the RAM's addresses as what they stand for, before the records are typed)
		print(f"addresses:  {ram_addresses.apply(out)}")
	if RAM_RECORDS == "on":
		# (the rest of batch 10: the RAM's records that are not objects as pointers, the ones nothing reaches as C's)
		counts, typed = ram_records.typing(out)
		if addresses:
			print(f"addresses:  {ram_addresses.leftovers(out)}")
			# (what the game reached by number is now by record or by the storage's number: the variables again)
			print(ram_variables.rewrite(out, ROOT / "symbols.txt", listing=out / "ram_variables.txt",
			                            skip=ram_records.skip_ranges(out), again=True))
		print(f"records:    {ram_records.storage(out, counts, typed, listing=out / 'ram_variables.txt', game_bus_done=addresses)}")
		if addresses:
			print(f"addresses:  {ram_addresses.leftovers(out, final=True)}")
			print(f"direct:     {ram_addresses.direct(out)}")
	print(f"literals:   {ram_literals.tidy(out)}")
	missing, absent = ram_literals.check(out)
	print(f"literals:   {len(missing)} numbers of 4000-6FFF that tools/ram_literals.txt does not have"
	      + "".join(f"; {file} {number}" for file, number in missing))
	# (batch 16, over the C everything above left: the results no caller reads out)
	if RESULTS:
		print(f"results:    {results.apply(out)}")
	# (batch 14, second round: what the passes after the first run left in 32 bits typed by what it
	# holds: ROM references as RomRef, routines as RoutineRef, the casts the types make redundant gone, and the shifts
	# of a value by its width or more written as 0)
	print(f"widths 2:   {widths.apply(out, ROOT, final=True)}")
	# (round 7: a read wider than its field, masked or cast to the field's bits, as the field; before the names, whose
	# table, tools/local_names.txt, is made from the text they see)
	print(f"wide reads: {wide_reads.apply(out)}")
	# (batch 16, last of all: the variables still named after a register named after what the C says they hold)
	if NAMES:
		print(f"names:      {use_names.apply(out)}")
	# (the record a reference read again as it steps past it, read as one pointer, the RAM's records by address too,
	# and a table's row by its index; after the names, which are worked out over the lines as the passes before wrote
	# them, and then the structs taken once again)
	print(f"walks:      {rom_walks.apply(out)}")
	if POINTER_NAMES:
		print(f"names:      {pointer_names.apply(out)}")
	# (the RAM's names that are a record's fields as those fields, after the names: the names pass and
	# tools/local_names.txt's fingerprints see the C as before)
	if RAM_FIELDS:
		print(f"fields:     {ram_fields.apply(out)}")
	# (round 8: a table's element the C read as the one member of a record, ROMWORD(src)->Value, as the value it is)
	print(f"values:     {ref_values.apply(out)}")
	# (round 8: the moves within a 64 KB page whose page the value ranges prove is 0, or that never leave it, as the
	# plain values they are; after the names and the walks, which see the C as before)
	if PIECES.is_dir():
		print(f"pages:      {page_links.apply(out, PIECES, find_rom(rom) if rom else None)}", flush=True)
	# (round 9: a local reference that only walks one table of the cartridge as the index of the table's element, and
	# a read at a table's reference plus an offset in place, read by the table's name; after the values, which it reads
	# as ref_u8..., and the page links, which write a step within a table's page as the sum it is)
	print(f"indexes:    {rom_indexes.apply(out)}")
	# (last of all, the form both compilers take, the PC's and a banked port's SDCC: the structs handed back with no
	# compound literal, through a pointer (results.STRUCT_RESULTS); the code table's calls in a file of their own; the
	# arrays of a struct after the struct)
	print(f"form:       {results.finish(out)}")
	print(f"form:       {calls_apart(out)}")
	print(f"form:       {records_after_structs(out)}")
	# (round 10: the values only carried from routine to routine, which nobody in the whole chain reads, out of the C:
	# parameters, arguments, locals and results' members; after the form, before the casts)
	# (round 10's merge: the prototypes as the names left them, before carried.py takes parameters out and pairs.py
	# splits them: tools/local_names.py --final reads a callee's parameters by their place, the place the generation
	# without the names gives them)
	(out / "names_protos.txt").write_text((out / "program.h").read_text(encoding="utf-8"), encoding="utf-8",
	                                      newline="\n")
	if CARRIED:
		print(f"carried:    {carried.apply(out)}", flush=True)
	if PLAIN_CASTS:
		print(f"casts:      {plain_casts.apply(out, ROOT)}", flush=True)
		# (then the values the C reads or writes by halves, held in unions of their parts: tools/halves.py)
		print(f"halves:     {halves.apply(out, ROOT)}", flush=True)
		# (round 10: two 16-bit values that travel in one 32-bit register, each its own variable, parameter or member:
		# tools/pairs.py; tools/check_casts.py reads its pairs.txt)
		print(f"pairs:      {pairs.apply(out)}", flush=True)
	# (round 8, last of all: the numbers a field, a variable or a parameter takes by the names of tools/enums.txt, in
	# enums.h; each the same number, unsigned as it was)
	if ENUMS:
		print(f"enums:      {enums.apply(out)}", flush=True)
	# (round 9: program.h's macros over the RAM of the names no code names left out: the BIOS's object list and the
	# like, which only the Pocket's side reaches by a computed address; after every pass that writes a name)
	if RAM_VARIABLES:
		print(f"ram names:  {ram_variables.unused(out)}", flush=True)
	# (round 8, last of all: the comments inside the long functions, one before each step, tools/block_comments.txt;
	# no pass after it reads a comment inside a function)
	if BLOCK_COMMENTS:
		print(f"comments:   {block_comments.apply(out)}", flush=True)
	# (round 9, after every other pass: the RAM addresses the program works out from an object or a record and reads back
	# as one, as the typed pointer, an object's or a record's: tools/ram_pointers.py)
	if RAM_POINTERS:
		print(f"pointers:   {ram_pointers.apply(out)}", flush=True)


def write_c(program, args, out):
	"""The C: the data flow's results cleaned (decompile_sound.write_c's passes), the names of symbols.txt on the
	console's memory map, each function written by tlcs900/emit.py's Writer, into out/."""
	import disassemble
	from decompile import IDENTIFIER, call_results, global_users, grouped_prototypes, write_sources
	from decompile import keep_joined_ways, ways_out_joined, declared_unread
	from decompiler import cleanup, expressions, knownbits, pointers
	from tlcs900 import emit

	out.mkdir(parents=True, exist_ok=True)
	# (taken away before the first file is written, and written last: a generation that was cut leaves none)
	(out / FACTS).unlink(missing_ok=True)
	start = time.time()
	built, flow = analysed(program, args)
	signatures.GLOBAL_USERS = global_users(built, flow)
	symbols = typed_symbols(flow.access_widths, out / "symbols_typed.txt")
	# (symbols.txt's unread lines: no input of the function, it starts at 0 there; read from the typed copy, whose io
	# lines have their widths, which the core's reader wants)
	import decompile as core_decompile
	core_decompile.SYMBOLS = symbols
	signatures.UNREAD = declared_unread(program)
	# the object loop (OBJECT_CALL, CALL T,XWA) gives each object's routine its own address in XWA: out of the context,
	# a routine that reads XWA where it starts takes it (table.c's wrapper gives it)
	slot_routines = program.object_routines.keys() | program.poked_routines.keys()
	xwa = set() if 0 in SCRATCH_REGISTERS else {("r", 0)}
	signatures.SLOT_GIVES = dict.fromkeys(slot_routines, xwa)
	for entry, register in TAKEN_BY_HAND:
		if register not in SCRATCH_REGISTERS:
			signatures.SLOT_GIVES[entry] = signatures.SLOT_GIVES.get(entry, set()) | {("r", register)}
	write_handoffs(program, built, flow, out / "handoffs.txt")
	found = signatures.compute(flow)
	# (after the signatures and before any cleaning; nothing is solved again after it)
	parts, narrowed, rounds = flow.narrow_passes()
	print(f"analysis:   {time.time() - start:.0f} s; passes by part: {narrowed} of {parts} parts read less ({rounds} rounds)")
	from decompiler import emit as core_emit, handed_in
	original = handed_in.Original(built, flow, fixed_read(program), SETTLED)
	memory.LABEL_ENDS = data_ends(ROOT / "symbols.txt", ROOT / "build" / "asm" / "cartridge_map.tsv")
	memory.ADDED_IN_PARENTHESES = True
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
	# (a register a pointer line types at an instruction stays set there, not inlined into the access it is read in:
	# out of the context since batch 1, XHL's table addresses would be read as bare addresses, ngp_read8(xix + 7u))
	expressions.KEEP_SITES = pointer_sites(pointer_lines())
	whole = set()
	live_after, live_at_start = {}, {}
	# what the callers read of each result: the C returns and hands back that much (nothing is read back of a call by
	# address, and what the BIOS's hand-over runs is called with all of it)
	cleanup.RESULT_BITS, cleanup.RESULT_PARTS = cleanup.result_widths(built, found, flow,
	                                                                  set(signatures.OPEN) | {program.hand_over})
	cleanup.RETURNED = cleanup.returned_registers(built, found, flow, core_emit.RETURN_FLAG)
	cleanup.RETURNED.pop(program.hand_over, None)    # (the hand-over's, which hands nothing back to anyone)
	dead = {int(words[0], 16) for words in (line.split("#", 1)[0].split()
	        for line in UNREACHED.read_text(encoding="utf-8").splitlines()) if words[1:2] == ["dead"]}
	for entry, function in built.items():
		expressions.drop_repacks(function, flow)
		after, begin = cleanup.eliminate(flow, function, found[entry].results, signatures.CONTEXT, arguments)
		expressions.tidy(function, flow, after, whole)
		results_of_calls = call_results(function, found, flow)
		for register in (0, lift.XIY):
			# (XWA or XIY out of the context: after a call that may write it and does not hand it back, the C's variable
			# keeps what it held, but the code before the cleaning may find anything there, as handed_in and
			# sameblocks.py compare it: SetCameraLimits' way into 2910F9 writes IY, so no IY = 0 is known past it)
			if register not in SCRATCH_REGISTERS:
				forget_written(function, results_of_calls, flow, register)
		if expressions.propagate_constants(function, results_of_calls, signatures.CONTEXT) \
				| expressions.fold_kept_constants(function, results_of_calls, signatures.CONTEXT):
			after, begin = cleanup.eliminate(flow, function, found[entry].results, signatures.CONTEXT, arguments)
			expressions.tidy(function, flow, after, whole)
		if expressions.inline_registers(function, flow, after, whole):
			expressions.simplify_function(function)
		if expressions.switch_values(function, flow):
			after, begin = cleanup.eliminate(flow, function, found[entry].results, signatures.CONTEXT, arguments)
			expressions.tidy(function, flow, after, whole)
		# (a function nothing gets to, or with an "unread" line, reads registers no caller sets: one taken out of the
		# context is a local there, known 0, but handed_in compares it with code that has whatever was in it: unknown
		# to the known bits)
		unknown = signatures.CONTEXT
		taken_out = {0, 1, 2, 3, 16, 17} - set(SCRATCH_REGISTERS)
		unknown += tuple(value[1] for value in found[entry].zeroed
		                 if value[0] == "r" and value[1] in taken_out and value[1] not in unknown
		                 and (entry in dead or value[1] in signatures.UNREAD.get(entry, ())))
		knownbits.simplify(function, found[entry], unknown, results_of_calls)
		expressions.simplify_function(function)
		live_after[entry] = after
		live_at_start[entry] = begin
	print(f"cleaned:    {time.time() - start:.0f} s")

	registers = {name.lower(): index for index, name in lift.NAMES.items()}
	known = disassemble.load_names(symbols, registers)
	# the cartridge's data but its save area, which is the flash the board keeps (read over its bus), and the BIOS's
	emit.ROM = ((0x200000, SAVE_AREA[0]), (0xFF0000, 0x1000000))
	records, arrays = records_of()
	emit.use_memory_map(known, arrays, records)
	starts = object_starts(program, flow)
	emit.use_objects(OBJECT, lift.XIZ, 0, starts, SPAWNERS)
	from v60 import ir
	# (the restarts: each one's block goes on to the entry, its tail call, which only they make; the C has
	# ngp_restart() there, and no call of the entry)
	from decompiler import handed_back
	emit.RESTART_ENTRIES = handed_back.UNWRITTEN_TAIL_CALLS = frozenset({program.hand_over})
	ends = {}
	for function in built.values():
		for block in function.blocks.values():
			restart = any(isinstance(statement, ir.Effect) and statement.name == "restart" for statement in block.statements)
			to_entry = isinstance(block.end, ir.TailCall) and block.end.target == program.hand_over
			called = any(isinstance(statement, ir.Call) and statement.target == program.hand_over
			             for statement in block.statements)
			if restart != to_entry or called:
				raise SystemExit(f"{function.name} {block.label!r}: the entry is reached other than by a restart's "
				                 f"tail call (a restart {restart}, a tail call to it {to_entry}, a call of it {called})")
			if restart:
				ends.update((address, function.name) for address in block.addresses if address in RESTARTS)
	if sorted(ends) != sorted(RESTARTS):
		raise SystemExit(f"the restarts found are {sorted(ends)}, not RESTARTS {list(RESTARTS)}")
	no_kind_sites = set()
	for site in sorted(NO_KIND_SITES):
		# (one that is no longer in the code would say nothing: the instruction has to be in a function; the registers
		# are what it writes in the cleaned code, which is what the types are worked out on)
		if not any(site in block.addresses for function in built.values() for block in function.blocks.values()):
			raise SystemExit(f"NO_KIND_SITES: no function has the instruction at {site:06X}")
		written = {(site, statement.index) for function in built.values() for block in function.blocks.values()
		           for statement in block.statements
		           if isinstance(statement, ir.SetReg) and getattr(statement, "origin", None) == site}
		if not written:
			print(f"NO_KIND_SITES: the instruction at {site:06X} writes no register in the cleaned code: nothing to "
			      f"mark", flush=True)
		no_kind_sites |= written
	families, family_ways = object_families(names, known, built, flow, out / "families.txt")
	hints, site_hints, pointers.FUNCTION_TARGETS, unset_pointers = pointer_hints(pointer_lines(), names, known, built,
	                                                                             flow, families)
	if overlap := sorted(no_kind_sites & set(site_hints)):
		raise SystemExit(f"symbols.txt: pointer lines at NO_KIND_SITES' {overlap[0][0]:06X}")
	typing = pointers.Program(built, flow, found,
	                          {entry: call_results(function, found, flow) for entry, function in built.items()},
	                          signatures.CONTEXT, known.targets, hints,
	                          {**dict.fromkeys(no_kind_sites, pointers.NO_KIND), **site_hints},
	                          known.scoped_targets, families)
	fields, accesses = typing.run()
	for family, places in OBJECT_OWN_FIELDS.items():
		# (a place the family's code never reaches would be a line out of date: it stops the generation)
		own_reached = {offset for hits in fields.values() for struct, offset, _bits, owner in hits.touched
		           if struct == OBJECT and owner == family}
		declared = known.scoped.setdefault((OBJECT, family), {})
		for offset, kind in places.items():
			# (names.txt's scoped line names the place, with its width; with none, it is unk_XX)
			if offset not in own_reached or offset in declared and declared[offset][1][1:] != kind[1:]:
				raise SystemExit(f"OBJECT_OWN_FIELDS: {family} at {offset:X}: " + (
					"its code reaches no Object there" if offset not in own_reached
					else f"its scoped line is {declared[offset][1]}, not {kind}"))
			declared.setdefault(offset, (f"unk_{offset:02X}", kind))
	print(f"objects:    {pointers.own_fields(fields, known, OBJECT_OWN)} of the objects' own variables with no name")
	through = [(hit[1], hit[2]) for found_fields in fields.values() for hit in found_fields.values() if hit[0] == "global"]
	reached = memory.accesses_of(built.values()) + through
	named = memory.Memory(known, reached, data_names(ROOT / "symbols.txt"))
	left = emit.name_registers(named, hardware_names(ROOT / "symbols.txt"), reached)
	print(f"registers:  {len(named.hardware)} reached by address, {len(left)} with no name: "
	      + " ".join(f"{address:04X}" for address in left))
	always = {entry: set(summary.always) for entry, summary in flow.summaries.items()}
	emitter = emit.Emitter(built, found, names, named, always, pointers.Layouts(accesses, known), signatures.CONTEXT)
	# (the object a function runs on is the family object_families found, where that is not its name's: the core's
	# family_of reads the name alone, the types the whole of it)
	by_name = emitter.family_of

	def family_of(entry, struct):
		if struct == pointers.OBJECT and entry in family_ways:
			return families[entry] if families[entry] in emitter.layouts.families(struct) else None
		return by_name(entry, struct)

	emitter.family_of = family_of
	# (step B's printing: the marked constants by their labels' names)
	from decompiler import emit as core_printing
	core_printing.MARK_NAMES = DATA_NAMES and DATA_MARKS
	emitter.writes = {entry: set(summary.writes) for entry, summary in flow.summaries.items()}
	emitter.param_pointers = {}
	emitter.flow = flow
	emitter.data_labels = {}
	emitter.code_labels = {}
	emitter.comments = dict(known.comments)
	emitter.param_names, emitter.result_names, emitter.local_sites, emitter.local_names = {}, {}, {}, {}
	emitter.result_bits = dict(cleanup.RESULT_BITS)
	emitter.result_parts, emitter.returned_registers = cleanup.RESULT_PARTS, cleanup.RETURNED
	emitter.start_live = live_at_start
	# (the one register returned by value of a function that hands back several: as wide as its callers read)
	for entry, parts in cleanup.RESULT_PARTS.items():
		returned = emitter.returned(entry)
		if returned is not None and returned[0] == "r" and returned[1] in parts:
			read = parts[returned[1]]
			if 2 not in read:
				emitter.result_bits[entry] = 16 if 1 in read else 8
	report = object_report(program, flow, typing, fields, names, starts)
	(out / "object_types.txt").write_text("".join(line + "\n" for line in report), encoding="ascii")
	lines = Counter(line.split()[0] for line in report)
	print(f"types:      {lines['start']} functions start with the object, {lines['told']} pointers to one come from "
	      f"the callers, {lines['left']} functions with none in XIZ (object_types.txt)")
	texts, problems = {}, []
	selected = list(built)
	if args.only:
		wanted = set(args.only.split(","))
		selected = [entry for entry in built if names.get(entry) in wanted]
		if missing := sorted(wanted - {names[entry] for entry in selected}):
			raise SystemExit("--only: no function of the C: " + " ".join(missing))
	# (the other ways of writing them, made before any function is written: the writer's passes change its blocks)
	ways = {entry: ways_out_joined(built[entry], (live_after[entry], fields[entry])) for entry in selected
	        if JOIN_EXITS and emitter.by_pointer(entry)}
	# (a result pointer is as wide as the callers' variables need, in whichever way they are written: the writers are
	# made again until none of their variables is wider than its pointer)
	while True:
		writers = {entry: emit.Writer(emitter, built[entry], live_after[entry], fields[entry], live_at_start[entry])
		           for entry in selected}
		widest = dict(emitter.pointer_needs)
		for writer in writers.values():
			writer.note_pointer_needs()
		# (a writer publishes its parameters' widths: the ones of the way kept so far stay)
		params = dict(emitter.param_widths)
		for entry, found_ways in ways.items():
			for way, _ in found_ways:
				emit.Writer(emitter, way, live_after[entry], fields[entry], live_at_start[entry]).note_pointer_needs()
		emitter.param_widths.update(params)
		if widest == emitter.pointer_needs:
			break
		print(f"pointers:   {len(emitter.pointer_needs)} result pointers as wide as a caller's variable needs", flush=True)
	# (what each call hands back against what the C keeps of it, whatever runs: a fault ends the generation)
	from decompiler import handed_back
	handed = handed_back.Check(built, flow, found, emitter)
	# (and what each function needs of what it is given against what it gets, from the code before the cleaning)
	given = handed_in.Check(original, built, found, emitter)
	context = {("r", register) for register in signatures.CONTEXT}
	copied = set(COPIED_HANDLERS.values())
	outside = set(code_table(program, flow)) | copied
	unknown = outside - copied - set(flow.boundaries) - set(flow.interrupt_handlers)
	if unknown:
		raise SystemExit("the code table has what is no object's routine or handler: "
		                 + " ".join(f"{address:06X}" for address in sorted(unknown)))
	given.outside(sorted(outside - slot_routines), context, "the runtime")
	given.outside(sorted(outside & slot_routines), context | xwa, "the object loop")
	given.outside([program.hand_over], {("r", register) for register in range(20)} | context, "the BIOS's hand-over")
	for entry, writer in writers.items():
		try:
			texts[entry] = writer.write()
		except Exception as problem:            # (every function's problem is reported, not the first alone)
			problems.append((entry, f"{type(problem).__name__}: {problem}"))
	emitter.shared_results = emit.emit.shared_results(texts.values())
	for entry in texts:
		if emitter.shared_results.get(emitter.names.get(entry)):
			texts[entry] = writers[entry].write()
	if ways:
		write_way = lambda entry, way: emit.Writer(    # noqa: E731
			emitter, way, live_after[entry], fields[entry], live_at_start[entry])
		if JOINED_REASONS:
			changed, tried = keep_joined_noted(ways, texts, writers, write_way)
		else:
			changed = keep_joined_ways(ways, texts, writers, write_way)
		# (and the shared results again, with the texts of the other ways: what they change is written again)
		shared = emitter.shared_results
		emitter.shared_results = emit.emit.shared_results(texts.values())
		for entry in texts:
			name = emitter.names.get(entry)
			if emitter.shared_results.get(name) != shared.get(name) or entry in changed and emitter.shared_results.get(name):
				texts[entry] = writers[entry].write()
		print(f"ways out:   {len(changed)} of {len(ways)} functions that hand results back written with their ways back "
		      f"at one end")
		if JOINED_REASONS:
			print_joined_reasons(ways, texts, writers, tried, changed, emitter.names)
	print(f"tables:     {len(emitter.offset_reads)} reads at a table's address plus an offset as TABLE, of "
	      f"{len(emitter.table_labels)} tables")
	# (listed as soon as the C is written: a run that stops after, as at the name lines, shows them too)
	rom_written = rom_writes(texts, names)
	for line in rom_written:
		print(f"  a write into the cartridge: {line}")
	if args.only:
		if ROUTINE_NAMES:
			labels, routines_used = routine_names.labels(ROOT / "symbols.txt"), {}
			texts = {entry: routine_names.by_name(text, labels, routines_used) for entry, text in texts.items()}
		(out / "only.c").write_text("".join(texts[entry] + "\n\n" for entry in selected if entry in texts),
		                            encoding="ascii")
		for entry, problem in problems:
			print(f"  {entry:06X} {names[entry]}: {problem}")
		print(f"only:       {len(texts)} functions in {out / 'only.c'}, {len(problems)} not, {time.time() - start:.0f} s "
		      "(no checks and no names: not the C of a generation)")
		return 1 if problems else 0
	handed.run(texts, writers)
	print("\n".join(handed.report()))
	given.run(texts, writers)
	print("\n".join(given.report()))
	names_wrong = core_emit.name_faults(texts.values())
	print(f"names:      {len(names_wrong)} that are no name in C")
	for name, what in names_wrong:
		print(f"  a name: {name}: {what}")
	if handed.faults or given.faults or names_wrong:
		return 1
	if TRACE_FUNCTIONS:
		# (a build for the checks: each function says it started, for its order to be compared with the original's)
		for entry, text in texts.items():
			lines = text.split("\n")
			opening = lines.index("{")
			texts[entry] = "\n".join(lines[:opening + 1] + [f"\tngp_trace_function(0x{entry:06X}u);"] + lines[opening + 1:])
	(out / "entries.txt").write_text("".join(f"{entry:06X}\n" for entry in sorted(texts)), encoding="ascii")
	print(f"written:    {len(texts)} functions, {len(problems)} not, {time.time() - start:.0f} s")
	print("tested calls: " + ", ".join(f"{count} {reason}" for reason, count in
	                                   sum((Counter(writer.tested_counts) for writer in writers.values()), Counter()).most_common()))
	reads = list(emitter.table_reads.values())
	unproved = [read for read in reads if read[3] is not None]
	print(f"table reads: {len(reads) - len(unproved)} inside their table, {len(unproved)} by address")
	for function, name, text, why in unproved:
		print(f"  {function}: {text} ({why})")
	(out / "problems.txt").write_text("".join(f"{entry:06X} {names[entry]}: {problem}\n" for entry, problem in problems),
	                                  encoding="utf-8")
	# the stores the C writes as several (the Writer's split_stores), which it cannot tell from the program's own:
	# tools/noise_report.py counts them from here
	(out / "split_stores.txt").write_text("".join(
		f"{entry:06X} {names[entry]} {origin:06X} {bits} {count}\n"
		for (entry, origin, _), (bits, count) in sorted(emitter.split_stores.items())), encoding="ascii")
	# and the changes and tests of bits it writes with another width, on the whole variable (the Writer's whole_bits)
	(out / "whole_bits.txt").write_text("".join(
		f"{entry:06X} {names[entry]} {origin:06X} {bits} {wide}\n"
		for (entry, (origin, _), _, _), (bits, wide) in sorted(emitter.whole_bits.items())), encoding="ascii")
	kinds = Counter(problem.split(":")[0] + ": " + problem.split(":", 2)[-1][:60] for _, problem in problems)
	for kind, count in kinds.most_common(15):
		print(f"  {count:5} {kind}")
	if problems:
		return 1
	entries = sorted(texts)
	# (the files by theme: tools/program_files.py's rule, from the functions' names and addresses)
	files = program_files.source_files(entries, names)
	# the variables' names (names.txt's param, result and local lines), once everything else is done with the text
	variables = {entry: variable_names.variables_of(entry, writers[entry], emitter, texts[entry],
	                                                     {**cpu.current.register_names, **lift.NAMES})
	             for entry in entries}
	(out / "variables.txt").write_text(variable_names.list_text(variables, names), encoding="ascii")
	print("variables:  (variables.txt)\n" + "\n".join(variable_names.summary(variables)))
	name_lines = variable_names.read_lines(ROOT / "symbols.txt")
	headers = variable_names.header_words(
		path.read_text(encoding="utf-8") for folder in (ROOT / "runtime", ROOT / "tools" / "console" / "ngp" / "runtime")
		for path in sorted((folder / "include").rglob("*.h")))
	try:
		taken = lambda name: emitter.local_name(name) is None or name in headers
		if args.rekey:
			chosen, changes, dropped = variable_names.choose_rekeyed(name_lines, variables, names, texts, taken)
			variable_names.write_rekeyed(out, ROOT / "symbols.txt", POINTERS_REKEYED + changes, POINTERS_LEFT + dropped)
			print(f"rekey:      {len(changes)} name lines re-keyed, {len(dropped)} left out; {len(POINTERS_REKEYED)} "
			      f"pointer lines re-keyed, {len(POINTERS_LEFT)} left out (rekeyed.txt, names_left_out.txt)")
		else:
			chosen = variable_names.choose(name_lines, variables, names, texts, taken)
	except SystemExit as stop:
		if unset_pointers:
			raise SystemExit(f"{stop}\nand the {len(unset_pointers)} pointer lines above that set nothing")
		raise
	if unset_pointers:
		raise SystemExit("\n".join(unset_pointers) + f"\n{len(unset_pointers)} pointer lines set nothing in the C's "
		                 "code: nothing was written with them")
	print(f"names:      {len(name_lines)} name lines, {sum(map(len, chosen.values()))} variables named")
	prototypes = grouped_prototypes(files, lambda entry: variable_names.renamed(emitter.prototype(entry), chosen.get(entry)))
	emitter.layouts.drop_unread(texts.values())
	texts = {entry: variable_names.renamed(text, chosen.get(entry)) for entry, text in texts.items()}
	if rom_written:
		raise SystemExit(f"{len(rom_written)} writes into records of the cartridge (struct NAME SIZE rom), listed above: "
		                 "the C would not build, and a record the code writes is in the work RAM")
	context = ", ".join(emitter.context_name(index) for index in signatures.CONTEXT)
	left_out = drop_bios_tables(named, texts.values())
	unused = drop_unused_tables(named, texts.values())
	declarations = list(named.declarations())
	marked_labels = names_printed(out, emitter.printed_marks, "\n".join(declarations))
	# (and the NAME_ADDRESS of the labels that TABLE{bits}(NAME, offset) names, which is not declared elsewhere)
	defined = "\n".join(declarations + marked_labels)
	marked_labels += [f"#define {label}_ADDRESS 0x{address:06X}u" for label, address in
	                  sorted(emitter.table_labels.items()) if f"#define {label}_ADDRESS " not in defined]
	# (a routine's address by the routine's name: after the unused tables are dropped, which the C's words decide, and
	# with no name that program.h has for something else, or that a dropped table had)
	if ROUTINE_NAMES:
		taken = words_of("\n".join(declarations + marked_labels))
		labels = {address: name for address, name in routine_names.labels(ROOT / "symbols.txt").items()
		          if name not in unused and f"{name}_ADDRESS" not in taken}
		routines_used = {}
		texts = {entry: routine_names.by_name(text, labels, routines_used) for entry, text in texts.items()}
		marked_labels += routine_names.defines(routines_used)
		print(f"routine names: {len(routines_used)} routines whose address the C writes by name")
	# (the BIOS's tables by names, from the dump's bytes; the names they need that program.h does not define yet)
	bios_tables, bios_defines = bios_code_tables(program.dump.data, ROOT / "symbols.txt", "\n".join(declarations + marked_labels))
	marked_labels += bios_defines
	check_bios_reads(texts.values(), "\n".join(declarations + marked_labels), emitter.table_labels, bios_tables)
	print(f"BIOS tables: {len(bios_tables)} defined by names in table.c ({sum(len(table.values) for table in bios_tables)} elements)"
	      + (f"; left out of the assets: {', '.join(left_out)}" if left_out else ""))
	(out / "program.h").write_text("#ifndef SPA_PROGRAM_H\n#define SPA_PROGRAM_H\n\n#include \"ngp/game.h\"\n\n"
	                               + f"/* the registers the whole program shares (table.c) */\nextern uint32_t {context};\n\n"
	                               + "\n".join(declarations + marked_labels) + "\n\n" + "\n".join(emitter.layouts.declarations())
	                               + "\n\n" + "\n".join(prototypes) + "\n\n#endif\n", encoding="ascii")
	# (the console's hardware behind its interface, ngp/hardware.h: on the final text, tools/hardware.py)
	by_name = {name: entry for entry, name in names.items()}
	texts, calls = hardware.apply(texts, names, files, {item.name for item in emitter.memory.hardware.values()},
	                              lambda name: emitter.written_mask(by_name[name], lift.SR_REST) if name in by_name else 0)
	print("hardware:   " + ", ".join(f"{count} {call}" for call, count in sorted(calls.items())))
	write_sources(out, files, texts, "program.h")
	write_table(program, flow, emitter, names, entries, out, named, bios_tables)
	check_unused_tables(out, unused)
	if args.snapshot:
		# (the C as it is before the passes over its text: post_passes() starts from here again, to work on them)
		shutil.rmtree(args.snapshot, ignore_errors=True)
		shutil.copytree(out, args.snapshot)
	ram_stage(out)
	left = sum(len(block.statements) for function in built.values() for block in function.blocks.values())
	gotos = sum(text.count("goto ") for text in texts.values())
	print(f"functions:  {len(entries)} in {out}")
	if DATA_MARKS:
		# (the data's marks that the cleaning kept, by part, before anything prints them: step B's measure)
		from v60 import ir
		kept = [node.mark for function in built.values() for block in function.blocks.values()
		        for statement in block.statements + [block.end] for expression in ir.statement_expressions(statement)
		        for node in ir.walk(expression) if isinstance(node, ir.Const) and node.mark is not None]
		parts = Counter(mark.part for mark in kept)
		print("data marks: kept " + ", ".join(f"{parts[part]} {part}" for part in ("whole", "page", "low", "high"))
		      + f" ({len(kept)} constants; {len(set(kept))} by instruction, label, offset and part; "
		      + f"{len({mark.instruction for mark in kept})} of the instructions)")
	print(f"statements: {left} ({before - left} dead ones removed)")
	print(f"branches:   {flow.conditions_recovered} now compare values instead of flags")
	print(f"gotos:      {gotos}")
	typed_stage(out, args.rom)
	if PLANT == "raw-read":
		plant_raw_read(program, out)
	write_facts(program, out)
	return 0


# the work RAM's variables that nothing reaches by address, C's own (tools/ram_variables.py)
RAM_VARIABLES = True
# Whether a variable written by parts is a variable for each part (by_part.py)
BY_PART = True
# the results no caller reads (tools/results.py) and the register names (tools/use_names.py)
RESULTS = True
NAMES = True
# (round 10) the values only carried through, which nobody reads, out of the C (tools/carried.py)
CARRIED = True
# the casts C's own conversions make say nothing, and the variables at the width and sign of their values, on both
# compilers (tools/plain_casts.py; tools/check_casts.py checks it against a generation with --no-plain-casts)
PLAIN_CASTS = True
# the numbers by name: tools/enums.txt's sets, written by tools/enums.py into enums.h and the C (--no-enums: the C
# tools/check_casts.py compares with)
ENUMS = True
# the cartridge's data as the game's runtime loads it (tools/data_assets.py), for the arrays (tools/rom_arrays.py)
PIECES = ROOT / "assets" / "pieces"
# tools/ram_records.py: "on", "skip" (only the regions' names left to it) or "off" (--ram-records)
RAM_RECORDS = "on"
# tools/ram_addresses.py: the RAM's addresses out of the game's C as numbers
RAM_ADDRESSES = True
# tools/ram_fields.py: the RAM's names inside an object or the BIOS's work area as the record's fields
RAM_FIELDS = True
# tools/pointer_names.py: a pointer to a record still named after a register named after the record
POINTER_NAMES = True
# (round 8) the comments inside the long functions (tools/block_comments.py), after every other pass but round 9's
BLOCK_COMMENTS = True
# (round 9) the RAM addresses of objects and records as typed pointers (tools/ram_pointers.py), last of all
RAM_POINTERS = True

# beside table.c: what the generation takes from the data, and the hashes of the C it goes with
FACTS = "facts.txt"
# a planted fault, for the proof of facts.txt only (--plant raw-read): a byte of the data read around the reader, into
# a comment of table.c. (The other planted fault, a line taken out of facts.txt, is made in the file --data-set reads)
PLANT = None


def c_hashes(out):
	"""[(name, SHA-256)] of the generated C (its .c files by theme, table.c and program.h), each with its line ends
	made LF, in the order of their names; and ('all', the SHA-256 of those lines)."""
	names = sorted(path.name for path in out.glob("*.c")) + ["program.h"]
	lines = [(name, hashlib.sha256((out / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()) for name in sorted(names)]
	return lines + [("all", hashlib.sha256("".join(f"{name} {sha}\n" for name, sha in lines).encode()).hexdigest())]


def write_facts(program, out):
	"""facts.txt: the hashes of the C, then the facts the generation took from the data, with no value of it:
	'read ADDRESS LENGTH WHO' (the bytes of the data it read through the reader, and the functions that read them)
	and 'code ADDRESS LENGTH WHAT' (the lines with an address of the code, and the asCalls). The pieces' tool
	(tools/data_assets.py) refuses an edit of any of these bytes."""
	read = program.dump.read
	runs = []
	for address in sorted(read):
		who = " ".join(sorted(read[address]))
		if runs and runs[-1][0] + runs[-1][1] == address and runs[-1][2] == who:
			runs[-1][1] += 1
		else:
			runs.append([address, 1, who])
	lines = ["# The facts the generation took from the data (tools/decompile_program.py): the hashes of the C it goes",
	         "# with, then 'read ADDRESS LENGTH WHO' (what it read of the data, and which functions) and 'code ADDRESS",
	         "# LENGTH WHAT' (the lines of the data with an address of the code, and the asCalls). No value of the data"]
	lines += [f"hash {name} {sha}" for name, sha in c_hashes(out)]
	lines += [f"read {address:06X} {length} {who}" for address, length, who in runs]
	lines += [f"code {address:06X} {length} {what}" for address, length, what in program.code_lines]
	partial = out / (FACTS + ".partial")
	partial.write_text("".join(line + "\n" for line in lines), encoding="ascii", newline="\n")
	partial.replace(out / FACTS)
	print(f"facts:      {sum(length for _, length, _ in runs)} bytes of the data read in {len(runs)} lines, "
	      f"{len(program.code_lines)} lines with an address of the code or an asCall")


def plant_raw_read(program, out):
	"""The planted read around the reader (--plant raw-read): the first byte of the data that nothing reads, taken
	from the dump's bytes as they are and written into a comment at the end of table.c."""
	address = min(program.dump.of_data - set(program.dump.read))
	value = program.dump.everything.r8(address)
	with (out / "table.c").open("a", encoding="ascii", newline="\n") as file:
		file.write(f"/* planted: {address:06X} {value:02X} */\n")


def names_printed(out, printed, declared):
	"""The marked constants the C names by their labels (the core's emitter.printed_marks: {(function, id): (mark,
	bits, value)}): names_printed.txt in 'out', a line each, 'FUNCTION INSTRUCTION LABEL OFFSET PART BITS', for
	tools/check_marks.py; and program.h's '#define NAME_ADDRESS 0x...u' lines of the labels that 'declared' (its other
	lines) does not define. With nothing printed, neither (and no file)."""
	path = out / "names_printed.txt"
	path.unlink(missing_ok=True)
	if not printed:
		return []
	lines = sorted({f"{function} {mark.instruction:06X} {mark.label} {mark.offset} {mark.part} {bits}"
	                for (function, _), (mark, bits, _) in printed.items()})
	path.write_text("# the data's addresses the C names by their labels (tools/decompile_program.py, DATA_NAMES): FUNCTION "
	                "INSTRUCTION LABEL OFFSET PART BITS\n" + "".join(line + "\n" for line in lines), encoding="ascii")
	labels = {mark.label: mark.address for mark, _, _ in printed.values()}
	added = [f"#define {label}_ADDRESS 0x{address:06X}u" for label, address in sorted(labels.items())
	         if f"#define {label}_ADDRESS " not in declared]
	print(f"data names: {len(printed)} constants by name in {len({function for function, _ in printed})} functions, "
	      f"{len(labels)} labels ({len(added)} defined here)")
	return (["", "/* the data's labels the C names the addresses of (DATA_NAMES) */"] + added) if added else []


def words_of(text):
	"""The words of a C text, but its comments'."""
	return set(re.findall(r"\w+", re.sub(r"/\*.*?\*/", " ", text, flags=re.S)))


def drop_unused_tables(named, texts):
	"""Forgets the tables that no function of 'texts' uses by name or by address (NAME, NAME_ADDRESS), so that the game
	does not load them, and gives their names. A row of names.txt with a type makes a table whether the C reads it or
	not. The texts have to be final."""
	words = set().union(*map(words_of, texts))
	unused = [address for address, item in named.tables.items() if not {item.name, f"{item.name}_ADDRESS"} & words]
	return sorted(named.tables.pop(address).name for address in unused)


def check_unused_tables(out, unused):
	"""Stops if a file of the C has a table that was left out (drop_unused_tables): it looks at what was written."""
	for path in sorted(out.glob("*.c")) + sorted(out.glob("*.h")):
		words = words_of(path.read_text(encoding="ascii"))
		for name in unused:
			if words & {name, f"{name}_ADDRESS", f"{name}_data"}:
				raise SystemExit(f"{path.name}: it has the table {name}, which was left out as no function uses it")
	print(f"tables:     {len(unused)} that no function uses, left out" + (": " + ", ".join(unused) if unused else ""))


def drop_bios_tables(named, texts):
	"""Takes the BIOS's tables (BIOS_TABLES) out of the assets' tables 'named': the C defines them (bios_code_tables), not
	the assets (no table of theirs at FF0000 or above). Stops if the C reads another one of the BIOS's by its name.
	[names] of the ones left out that no table of BIOS_TABLES is."""
	words = set().union(*map(words_of, texts))
	mine = {name for name, *_ in BIOS_TABLES}
	left_out = []
	for address in sorted(item for item in named.tables if item >= BIOS_BASE):
		item = named.tables.pop(address)
		if item.name in mine:
			continue
		if {item.name, f"{item.name}_ADDRESS"} & words:
			raise SystemExit(f"{item.name} ({address:06X}): the C reads it from the BIOS's space through the assets, which "
			                 "must not (BIOS_TABLES: the four tables the C defines itself)")
		left_out.append(item.name)
	return left_out


def code_symbols(path):
	"""{address: name} of symbols.txt's routines and code labels (func and code lines; the first name of an address)."""
	found = {}
	for line in Path(path).read_text(encoding="utf-8").splitlines():
		words = line.partition("#")[0].split()
		if len(words) >= 3 and words[1] in ("func", "code") and re.fullmatch(r"[0-9A-F]{6}", words[0]) \
				and re.fullmatch(r"[A-Za-z_]\w*", words[2]):
			found.setdefault(int(words[0], 16), words[2])
	return found


BiosTable = namedtuple("BiosTable", "name address size kind values")    # values: [(C expression, number)]


def bios_code_tables(bios, symbols, header, extra=()):
	"""[BiosTable] of BIOS_TABLES, read from the BIOS's dump ('bios': the image of the whole 16 MB space, or the BIOS's 64 KB)
	with every element a name, and program.h's lines the names need ([str]; 'header' is the text it has so far, 'extra'
	more symbols' files). A routine is NAME_ADDRESS (symbols.txt's func and code lines), a hardware register its name in
	program.h, a RAM variable its NAME_ADDRESS; a value that has none stops the generation: which table, which entry."""
	bios = bytes(bios[BIOS_BASE:] if len(bios) > 0x10000 else bios)
	routines = code_symbols(symbols)
	for path in extra:
		routines.update(code_symbols(path))
	declared = {}
	for name, value in re.findall(r"^#define (\w+)_ADDRESS 0x([0-9A-F]+)u", header, re.M):
		declared.setdefault(name, int(value, 16))
	variables = {}
	for name, address in declared.items():
		variables.setdefault(address, name)
	registers = {}
	for name, value in re.findall(r"^#define (\w+) 0x([0-9A-F]{6})u\s*$", header, re.M):
		if not name.endswith("_ADDRESS") and int(value, 16) < 0x100:
			registers.setdefault(int(value, 16), name)
	needed = {}

	def fail(table, index, what, value):
		raise SystemExit(f"{table} (entry {index}, {what}): the value 0x{value:X} has no name (a routine or code label of "
		                 "symbols.txt, a register or a variable of program.h): names.txt needs a row for it")

	def routine(table, index, value):
		name = routines.get(value)
		if name is None:
			fail(table, index, "a routine's address", value)
		if declared.get(name, value) != value or needed.get(name, value) != value:
			raise SystemExit(f"{table} (entry {index}): {name}_ADDRESS is defined for another address than {value:06X}")
		needed[name] = value
		return f"{name}_ADDRESS"

	def register(table, index, value):
		name = registers.get(value)
		if name is None:
			fail(table, index, "a hardware register", value)
		return name

	def variable(table, index, value):
		name = variables.get(value)
		if name is None:
			fail(table, index, "a RAM variable", value)
		return f"{name}_ADDRESS"

	tables = []
	for name, address, size, kind in BIOS_TABLES:
		data = bios[address - BIOS_BASE:address - BIOS_BASE + size]
		if len(data) != size:
			raise SystemExit(f"{name}: {size} bytes at {address:06X} are not all in the BIOS's dump")
		if kind == "code_words":
			words = [int.from_bytes(data[at:at + 2], "little") for at in range(0, size, 2)]
			value = words[0] | words[1] << 16
			if size != 4:
				raise SystemExit(f"{name}: a code_words table is 4 bytes")
			expression = routine(name, 0, value)
			values = [(f"{expression} & 0xFFFFu", words[0]), (f"{expression} >> 16", words[1])]
		else:
			longs = [int.from_bytes(data[at:at + 4], "little") for at in range(0, size, 4)]
			if kind == "level_registers":
				values = [(register(name, index, value) if index % 2 == 0 else variable(name, index, value), value)
				          for index, value in enumerate(longs)]
			else:
				values = [(routine(name, index, value), value) for index, value in enumerate(longs)]
		tables.append(BiosTable(name, address, 2 if kind == "code_words" else 4, kind, values))
	lines = ["", "/* the BIOS's tables the game reads (table.c's ngp_code_tables: the elements are names) */",
	         f"#define {BIOS_RETURN_TABLE}_ADDRESS 0x{dict((n, a) for n, a, *_ in BIOS_TABLES)[BIOS_RETURN_TABLE]:06X}u",
	         f"extern const uint16_t {BIOS_RETURN_TABLE}[2];"]
	lines += [f"#define {name}_ADDRESS 0x{value:06X}u" for name, value in sorted(needed.items(), key=lambda item: item[1])
	          if name not in declared]
	return tables, lines


def bios_table_lines(tables):
	"""table.c's C of the BIOS's tables: an array of names each (the bytes the BIOS has, by their widths) and the registry
	the runtime serves the program's reads from (ngp/game.h's ngp_code_tables)."""
	lines = ["/* the BIOS's tables the program reads after the BIOS hands over to it, defined here by names: the bytes the",
	         "   BIOS has (each element little-endian, its width), which the runtime serves in place of the BIOS's space",
	         "   (ngp_code_tables); the C reads SysCallRetAddr as the array it is, the others by TABLE32 */"]
	for table in tables:
		kind = {"level_registers": "the hardware register and the BIOS's RAM copy of it, a row each",
		        "code_words": "the routine the system call returns to: its low word, then its high one",
		        "handlers4": "the routines' addresses"}[table.kind]
		ctype = "uint16_t" if table.size == 2 else "uint32_t"
		static = "const" if table.name == BIOS_RETURN_TABLE else "static const"
		array = table.name if table.name == BIOS_RETURN_TABLE else f"{table.name}_values"
		lines += [f"/* {table.name} ({table.address:06X}): {kind} */",
		          f"{static} {ctype} {array}[{len(table.values)}] =", "{"]
		per_row = 2 if table.kind == "level_registers" else 1
		for index in range(0, len(table.values), per_row):
			row = table.values[index:index + per_row]
			lines.append("\t" + " ".join(f"{expression}," for expression, _ in row) + f"    /* +{index * table.size:02X} */")
		lines += ["};", ""]
	lines += ["const ngp_code_table ngp_code_tables[] =", "{"]
	for table in tables:
		array = table.name if table.name == BIOS_RETURN_TABLE else f"{table.name}_values"
		lines.append(f"\t{{ \"{table.name}\", 0x{table.address:06X}u, {table.size}, {len(table.values)}, {array} }},")
	lines += ["};", "", f"const size_t ngp_code_table_count = {len(tables)};"]
	return lines


BIOS_READ = re.compile(r"\b(DATA(?:8|16|32)S?|TABLE(?:8|16|32)|ngp_read(?:8|16|32))\(")


def check_bios_reads(texts, header, table_labels, tables):
	"""Stops if the C would read a place of the BIOS's space (FF0000-FFFFFE) through the assets: a DATA or ngp_read of one of
	its addresses (a number, or the NAME_ADDRESS of something there), or a TABLE of a table of it, but the BIOS_TABLES'. FFFFFF
	alone is the mask of an address."""
	mine = {table.name for table in tables}
	declared = {name: int(value, 16) for name, value in re.findall(r"^#define (\w+)_ADDRESS 0x([0-9A-F]+)u", header, re.M)}

	def inside(value):
		return BIOS_BASE <= value < 0xFFFFFF

	for text in texts:
		text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
		for match in BIOS_READ.finditer(text):
			depth, at = 1, match.end()
			while depth and at < len(text):
				depth += {"(": 1, ")": -1}.get(text[at], 0)
				at += 1
			arguments = text[match.end():at - 1]
			if match.group(1).startswith("TABLE"):
				label = arguments.split(",")[0].strip()
				address = declared.get(label, table_labels.get(label))
				if label not in mine and address is not None and inside(address):
					raise SystemExit(f"{match.group(0)}{arguments}): the table {label} is in the BIOS's space, and the C "
					                 "reads it through the assets")
				continue
			numbers = [int(number, 16) for number in re.findall(r"\b0x([0-9A-F]{6})u\b", arguments)]
			numbers += [declared[name] for name in re.findall(r"\b(\w+)_ADDRESS\b", arguments)
			            if name in declared and name not in mine]
			if any(inside(number) for number in numbers):
				raise SystemExit(f"{match.group(0)}{arguments}): a read of the BIOS's space through the assets, which "
				                 "only the BIOS_TABLES' may have (defined by the C)")


def write_table(program, flow, emitter, names, entries, out, named, bios_tables):
	"""table.c: the registers the whole program shares; the code the runtime calls by address (the interrupts'
	handlers the BIOS's vectors start, the objects' routines the object loop's call finds in the object, and the
	link's interrupt at its copy's address in the RAM), through a wrapper where it takes parameters; the entry, the
	function the BIOS hands over to, with the registers it hands over (ngp_hand_over[], by the lift's numbers: 0-15
	the banks' XWA...XHL, 16-19 XIX, XIY, XIZ, XSP); and the registry of the tables the C reads by name (ngp/game.h's game_tables), which the runtime sets from the
	game's assets."""
	from decompile import file_header
	from decompiler.emit import value_name
	table = {address: address for address in code_table(program, flow) if address in entries}
	for copy, source in COPIED_HANDLERS.items():
		if source not in entries:
			raise SystemExit(f"{source:06X}: no function, and {copy:06X} is its copy")
		table[copy] = source
	# RunObjList's CALL T,XWA leaves the routine's own address in XWA: an object's routine that takes XWA (Boss6_GrabHold's
	# A is GetCameraPos' plane) gets it from its wrapper
	emitter.slot_values = {entry: {("r", 0): entry} for entry in program.object_routines.keys() | program.poked_routines.keys()}
	emitter.slot_note = "the address in XWA, as the object loop's CALL T,XWA leaves it"
	wrappers, rows = {}, []
	CODE_AT_ENTRIES.clear()
	for address, entry in sorted(table.items()):
		wrapper = emitter.wrapper(entry)
		if wrapper is None:
			rows.append(f"\t{{ 0x{address:06X}u, {names[entry]} }},")
		else:
			# (the address the slot's call leaves in XWA is the routine's own: calls_apart writes it CODE_AT(name), last of
			# all, as the passes over the text read table.c's calls by their numbers)
			if entry in emitter.slot_values and f"0x{entry:06X}u" in wrapper:
				CODE_AT_ENTRIES[names[entry]] = entry
			# (named after the routine it calls, not its address: call_Gbl_WaitSignal)
			wrappers[entry] = wrapper.replace(f"call_{entry:06X}(", f"call_{names[entry]}(")
			rows.append(f"\t{{ 0x{address:06X}u, call_{names[entry]} }},")
	start = program.hand_over
	by_value, by_pointer = emitter.by_value(start), emitter.by_pointer(start)
	if emitter.returned(start) is not None or any(value[0] != "r" for value in by_value + by_pointer):
		raise SystemExit(f"{names[start]}: the entry takes flags or returns a value")
	entry = ["/* the function the BIOS hands over to, with the registers it hands over (what it hands back is",
	         "   dropped: it never comes back) */", "void ngp_game_entry(const uint32_t *hand_over)", "{"]
	widths = {value: emitter.pointer_bits(start, value[1]) for value in by_pointer}
	for width in sorted(set(widths.values()), reverse=True):
		entry.append(f"\tuint{width}_t " + ", ".join(f"{value_name(value)} = hand_over[{value[1]}]"
		                                             for value in by_pointer if widths[value] == width) + ";")
	arguments = [f"hand_over[{value[1]}]" for value in by_value] + [f"&{value_name(value)}" for value in by_pointer]
	entry += [f"\t{emitter.context_name(register)} = hand_over[{register}];" for register in SCRATCH_REGISTERS]
	if RESTARTS:
		# (the shared registers stay as the program left them, as the CPU's do; the entry's own are the hand-over's
		# again, which the generation settles as it does the hand-over's: a local the longjmp leaves is never read)
		entry += ["\t/* the program's restart (ngp_restart) comes back here, and runs the entry again */",
		          "\tif (setjmp(ngp_restart_point))", "\t{"]
		entry += [f"\t\t{value_name(value)} = hand_over[{value[1]}];" for value in by_pointer]
		entry += ["\t}", "\tngp_restart_marked();"]
	entry += [f"\t{names[start]}({', '.join(arguments)});", "}"]
	context = ", ".join(emitter.context_name(index) for index in signatures.CONTEXT)
	parts = [file_header("table.c", "the registers the whole program shares, the code the runtime calls by address "
	                     "(the interrupts' handlers, the objects' routines) and the entry"),
	         '#include "program.h"', "",
	         "/* the registers the whole program shares: the runtime sets them from the hand-over */",
	         f"uint32_t {context};", ""]
	parts += wrappers.values()
	parts += ["/* the registers the objects' routines leave to each other (the scratch context): the runtime keeps them",
	          "   around an interrupt's handler, as its pushes and pops do */",
	          "uint32_t *const ngp_game_scratch[] = { " + (", ".join(f"&{emitter.context_name(register)}" for register in SCRATCH_REGISTERS) or "0") + " };",
	          f"const unsigned ngp_game_scratch_count = {len(SCRATCH_REGISTERS)};", ""]
	parts += ["/* the code the runtime calls by address: the interrupts' handlers and the objects' routines */",
	          "const ngp_code_entry ngp_game_code[] =", "{"] + rows + ["};", "",
	          f"const unsigned ngp_game_code_count = {len(rows)};", ""] + entry
	loaded = named.loaded_tables()
	for address, name in loaded:
		if address >= BIOS_BASE:
			raise SystemExit(f"{name} ({address:06X}) is in the registry of the assets' tables: the BIOS's tables are defined "
			                 "by the C (BIOS_TABLES)")
	parts += ["", "/* the tables the C reads by name: each one's pointer, which the runtime sets to its copy of the piece of",
	          "   the game's assets of that name (ngp_game_load_data) */"] + memory.table_registry(loaded, 6)
	parts += [""] + bios_table_lines(bios_tables)
	(out / "table.c").write_text("\n".join(parts) + "\n", encoding="ascii")
	print(f"code table: {len(rows)} addresses ({len(wrappers)} through wrappers), entry {names[start]}")


# table.c's calls of the routines the code table holds that take what a slot's call does not give (call_XXXXXX): in
# a file of their own, table_calls.c (TABLE_CALLS), each with its prototype in program.h. A banked port places them
# as it does the routines (spa-gg: 185 functions, ~4.6 KB, more than its fixed bank has room for); the PC's build
# compiles them as before. None: they stay in table.c, static
TABLE_CALLS = "table_calls.c"
# the routines' own addresses the code table's calls hand on (write_table): what the object loop's CALL T,XWA leaves in
# XWA, by the routine's name; with TABLE_CALLS, calls_apart puts them in program.h
# (calls_apart writes each one CODE_AT(name), the Pocket's address on both builds: the routine may read it as a
# number, where ROUTINE(name) is the form a state stores, a routine's number on a port that numbers them)
CODE_AT_ENTRIES = {}
CODE_AT_NOTE = "/* the routines' addresses on the Pocket that the object loop's CALL T,XWA leaves in XWA, for the code table's calls */"
BRIDGE = re.compile(r"^(static )?void (call_\w+)\(void\)$")


def code_at_names(table):
	"""table.c's calls (its lines, changed in place) with each routine's own address, the one the object loop's call
	leaves in XWA, as CODE_AT(name); the lines of program.h that define them."""
	named = {}
	for name, entry in CODE_AT_ENTRIES.items():
		heads = [f"{static}void call_{label}(void)" for static in ("static ", "") for label in (f"{entry:06X}", name)]
		start = next((table.index(head) for head in heads if head in table), None)
		if start is None:
			continue
		end = table.index("}", start)
		for at in range(start, end):
			if f"0x{entry:06X}u" in table[at]:
				table[at] = table[at].replace(f"0x{entry:06X}u", f"CODE_AT({name})")
				named[name] = entry
	if not named:
		return []
	return [CODE_AT_NOTE, "#define CODE_AT(name) name##_AT"] \
		+ [f"#define {name}_AT 0x{entry:06X}u" for name, entry in sorted(named.items(), key=lambda item: item[1])]


def calls_apart(out):
	"""table.c's calls (write_table's wrappers) moved to TABLE_CALLS, last of all: the passes over the text treat
	table.c apart, and see them there as they always did. Returns what it did."""
	from decompile import file_header
	table = (out / "table.c").read_text(encoding="ascii").split("\n")
	defines = code_at_names(table)
	if defines:
		header = (out / "program.h").read_text(encoding="utf-8").split("\n")
		end = len(header) - 1 - header[::-1].index("#endif")
		header[end:end] = defines + [""]
		(out / "program.h").write_text("\n".join(header), encoding="utf-8", newline="\n")
	if not TABLE_CALLS:
		(out / "table.c").write_text("\n".join(table), encoding="ascii", newline="\n")
		return "kept in table.c"
	kept, moved, names, index = [], [], [], 0
	while index < len(table):
		found = BRIDGE.match(table[index]) if index + 1 < len(table) and table[index + 1] == "{" else None
		if not found:
			kept.append(table[index])
			index += 1
			continue
		end = table.index("}", index)
		start = len(kept)
		if kept and kept[-1].endswith("*/"):
			start = next(at for at in range(len(kept) - 1, -1, -1) if kept[at].startswith("/*"))
		comment = kept[start:]
		del kept[start:]
		if kept and not kept[-1]:
			kept.pop()
		moved += [""] + comment + [f"void {found.group(2)}(void)"] + table[index + 1:end + 1]
		names.append(found.group(2))
		index = end + 1
	if not names:
		return "none in table.c"
	text = file_header(TABLE_CALLS, "the code table's calls (table.c) of the routines that take what a slot's call does "
	                   "not give: each with zeros, or with the address the object loop's call leaves") + '#include "program.h"\n'
	(out / TABLE_CALLS).write_text(text + "\n".join(moved) + "\n", encoding="ascii", newline="\n")
	(out / "table.c").write_text("\n".join(kept), encoding="ascii", newline="\n")
	header = (out / "program.h").read_text(encoding="utf-8").split("\n")
	end = len(header) - 1 - header[::-1].index("#endif")
	header[end:end] = [f"/* the code table's calls of the routines that take what a slot's call does not give ({TABLE_CALLS}) */"] \
		+ [f"void {name}(void);" for name in names] + [""]
	(out / "program.h").write_text("\n".join(header), encoding="utf-8", newline="\n")
	return f"{len(names)} of the code table's calls in {TABLE_CALLS}"


def records_after_structs(out):
	"""program.h's arrays of a struct declared before the struct is (the RAM's records, `extern struct X name[N];`: an
	array of an incomplete type, which MSVC takes and clang and SDCC refuse) moved to the end, after every struct: the
	paragraph they are in whole where it holds only declarations and comments, else the lines alone."""
	header = (out / "program.h").read_text(encoding="utf-8").split("\n")
	defined = {}
	for index, line in enumerate(header[:-1]):
		found = re.match(r"^(?:struct|union) (\w+)\s*$", line)
		if found and header[index + 1].startswith("{"):
			defined.setdefault(found.group(1), index)
	early = {index for index, line in enumerate(header)
	         if (found := re.match(r"^extern (?:const )?(?:struct|union) (\w+) \w+\[", line)) and defined.get(found.group(1), -1) > index}
	if not early:
		return "none before their structs"
	taken, dropped = set(), set()
	for index in sorted(early):
		start, end = index, index
		while start > 0 and header[start - 1].strip():
			start -= 1
		while end + 1 < len(header) and header[end + 1].strip():
			end += 1
		paragraph = range(start, end + 1)
		if all(header[at].startswith(("extern ", "/*", " ", "\t")) for at in paragraph):
			taken.update(paragraph)
			if start > 0 and not header[start - 1].strip() and end + 1 < len(header) and not header[end + 1].strip():
				dropped.add(start - 1)          # (one blank line where the paragraph was, not two)
		else:
			taken.add(index)
	moved = [header[at] for at in sorted(taken)]
	kept = [line for at, line in enumerate(header) if at not in taken and at not in dropped]
	end = len(kept) - 1 - kept[::-1].index("#endif")
	kept[end:end] = moved + [""]
	(out / "program.h").write_text("\n".join(kept), encoding="utf-8", newline="\n")
	return f"{len(early)} arrays of a struct declared after it ({len(moved)} lines moved to program.h's end)"


if __name__ == "__main__":
	sys.exit(main())
