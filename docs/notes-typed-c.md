# The typed C: the CPU's registers out of the C (13-12-2026): analysis, method, proof of concept, plan

**What this is.** The first step of finishing the decompilation so that the C is C and not the TLCS-900/H's registers
carried along: where the C comes from, why the registers are still in it, a method that does it function by function
from the generator, its proof of concept run against the reference, and the work in batches. Nothing under `tools/`
was changed: the proof of concept sets the generator's settings from scripts of its own (`build/typed/`), which say
where each change goes once it is decided. The registers are the first of four ways the C depends on the Pocket's
CPU and console: the other three (the memory as its address space, the widths, the hardware) and their batches are
in "Past the registers" (14-12-2026).

**Why now.** spa-gg (the Game Gear port) takes this C as it is and compiles it with SDCC for a Z80 at 3.58 MHz. Act 1
runs at 84 of spa's steps every 2,000 Game Gear frames; the aim is 667 (20 frames a second). spa's C is 37.5% of the
time, and 27.7% of that goes on writes to a part of a 32-bit register; in the whole game a quarter of the cycles are
accesses to 32-bit values on the stack. A register kept whole in a 32-bit global, with its bytes written by masks, is
the CPU emulated in C. The same C is the PC's: what helps the Z80 here makes it read as C too.

## Where the C comes from

The C is written, never edited: `tools/decompile_program.py` (spa's settings and its writer) runs the listing through
console-decomp's TLCS-900/H code (`tools/console/tlcs900/`: the analysis into functions, the lift of each instruction to
the IR, `emit.py`'s writer) and arcade-decomp's decompiler (`tools/core/decompiler/`: the stack, the data flow between
functions, the signatures, the webs of each register, the structure, the C). It is a decompiler with a data flow
between functions, not a translation an instruction at a time: it already gives each function its parameters, its
results and its own local variables, each typed by the bits that are read of it.

| Where | What it decides about the registers |
|---|---|
| `tools/decompile_program.py`, `SCRATCH_REGISTERS` and `configure()` | Which registers are the program's shared context: XIZ, the SR's rest, `memory_sp`, and the *scratch context*, XWA, XBC, XDE, XHL, XIX and XIY of bank 0 |
| `tools/core/decompile.py`, `global_users()` | For each scratch register, the functions where it is the global variable |
| `tools/core/decompiler/dataflow.py` | What each function reads, writes and hands back, between functions, with the boundaries' ends live |
| `tools/core/decompiler/signatures.py` | Parameters (what callers set before the call) and results (what callers read after it, written through a pointer) |
| `tools/core/decompiler/variables.py` | Each register's webs in a function: a local of the width that is read of it, or the global |
| `tools/core/decompiler/emit.py`, `tools/console/tlcs900/emit.py` | The C: a single result returned by value, the rest through `p_` pointers, partial writes as masks |

So **the change goes into the generator, not into a pass over the C.** A pass over the C would need again what the
generator already has (the data flow between functions, the bits each read needs, the boundaries) and would have to be
proved again from the text. In the generator every change is checked as the C is written (`handed_in`: every call
gets what it needs; the structure test) and then run (the 66 scenarios). It is also the rule of the standard: the
generated C is never edited by hand.

## What is left of the registers, and why

Measured on the C of 10-12-2026, generated again on 13-12-2026 (`build/typed/base`, the same C but for the dates),
with `build/typed/measure_c.py`:

| | Count |
|---|---|
| Functions | 3119 (the program's 3117 and two of `table.c`) |
| Functions that use a register global | 2569, of which 2185 a scratch one |
| Uses of the register globals | 51285: `xiz` 13482, `xwa0` 12844, `xbc0` 7121, `xiy` 5151, `xix` 4710, `xde0` 4550, `xhl0` 3206, `memory_sp` 125, `sr_rest` 96 |
| Uses of the scratch globals (the six) | 37582 |
| Uses of a register's name that is the function's own parameter or local | 4540 (in the functions none of the six is global in: "a register like the rest", named after it) |
| Parameters by value | 479 (310 `uint32_t`, 116 `uint16_t`, 53 `uint8_t`) |
| Result pointers `uint32_t *p_` | 1097, in 401 functions (2 to 6 each); a function with one result already returns it |
| Writes of a part with a mask, `x = (x & ~M) \| ...` | 5558: **4649 on the register globals**, 541 on parameters and locals named after a register, 368 on other locals |
| `LINKED`, `IN_PAGE`, `PAGE_ADD` | 467 (the game's own: links by the low word, moves within a page) |
| Locals named after a register | 1347 |

The data flow, the parameters and the locals typed by width are there. What keeps the registers in the C is one
thing: **the scratch context.** `global_users()` makes each of the six the global variable in

- every *boundary* function: 1662 functions whose address is in the program's data (an object's state, a script's
  command, a handler): "what runs next reads what they leave";
- the 30 that wait for an interrupt and the object loop, which calls through the slot;
- every function a value of it only goes through (166 to 401 by register);
- and every function that calls any of those, up to the top.

That is 2193 to 2276 functions for each register (`build/typed/users.json`, written by `build/typed/dump_users.py`). In
them the register is a 32-bit global whose bytes are written by masks, because another function may read the rest:
93% of the partial writes are there. In the other functions the same register is already a local of its width.

**What really crosses.** The decompiler's own proof of the masks (`context_masks.needed`, the least fixed point from
nothing live where a boundary ends) was run with each place it grows from kept apart (`build/typed/poc.py --needs
--consumed`, `build/typed/base3.consumed.json`). Of the 1662 boundary functions and 9 handlers, **47 read at their start
a scratch register that what ran before them left**, and nothing reads one after the call through the slot. By
register:

| Register | Entries that read what the one before left | Which |
|---|---|---|
| XDE | 23 | 15 of the player's states and 5 of Knuckles' read E (`Plr_Jumping`, `Knux_Hurt`...); 3 screens read DE's low word (`TCard_Text`, `TrClr_Load`, `Need50_Slide`) |
| XIX | 13 | 11 screens read its top byte (`TCard_Text`, `PuzzView_*`, `r06_Rank_Load`...); `Credits_CongIn` its low word; `Bios_PowerInt` all of it |
| XIY | 8 | `Credits_WinOn`, `Credits_SlideIn`, `Credits_SlidOut` its low word (the camera's speed, plan.md's slip); `Game_AfterAct`, `LvlCS_SaveEnd`, `DoSSCheckpoint`, `SSClrMsg1_Init`, `SSClrMsg2_Show` all of it |
| XWA | 5 | `r13_LinkSend` (top byte), `Boss6_GrabHold` (A), `DoSSTubeScript` (bits 8-15, 24-31), and the two BIOS handlers |
| XBC | 2 | `Plr_PathMoving` (C), `TCard_SlideIn` (BC's high word) |
| XHL | 2 | only the BIOS's handlers `Bios_PowerInt` and `Bios_Timer0Int` |

So 47 entries (53 reads, by register) keep six registers global in about 2200 functions each. Every one of them is
listed in the appendix.

## The method, function by function

The aim, for every function: the registers it takes are parameters, the ones it hands back are its results, and each
register of its own is split into variables by the part that is used (A, W, WA, XWA...), each of its width. The
generator does that already wherever a register is not a global. The method takes the globals away, from the outside
in.

### 1. The boundaries: what crosses from one object's routine to the next

The analysis exists (`context_masks.needed`); it only has to be kept apart by entry and by register part, as
`build/typed/poc.py --consumed` does, and printed with each generation (a file such as `build/decompiled/handoffs.txt`).
For each entry that reads a register at its start, and each part, one of:

1. **The object loop's own value.** RunObjList loads XWA with the routine's address before `CALL T,XWA` (237748): a
   state that reads XWA reads its own address. `Boss6_GrabHold`, `DoSSTubeScript` and `r13_LinkSend` take it as a
   parameter, which `table.c`'s call by address gives (the code table's wrappers already pass arguments). XWA's mask in
   `SCRATCH_CONTEXT` is 0 for that reason today, and the register is still global in 2276 functions: it is the
   closure, not the mask.
2. **The top byte of an address.** The CPU's addresses are 24 bits: the 11 screens that "read" XIX's top byte use
   it as a pointer, or pass it to a routine that does. The lift says when a value is only an address; there the top
   byte is no read. Where it is stored whole (a 32-bit field of a record), it is one, and goes to 4.
3. **A handler's save.** The BIOS's handlers push the registers they use and pop them before their RETI, on the stack
   in memory (6B4C-6BFF, which the comparison leaves out, as the stack is the C's own). The runtime keeps the scratch
   registers around an interrupt (`ngp_game_scratch[]`). A save is no read.
4. **A real handoff**: the original reads what another routine left. The credits' camera (`Credits_SlideIn` hands the
   IY the routine before it left to `SetCameraMove`, plan.md's "a slip of the original the C repeats"), and, if the
   review confirms them, the player's and Knuckles' states that read E. These stay faithful with **one named variable
   for that part only** (say `obj_left_e`, a `uint8_t`), written at the end of each boundary function that writes that
   part, read by the consumer. A part, not the register: the rest of the register is a local everywhere.
5. **A path the game never takes**: the read is there, but on a path the consumer only takes when it is entered
   directly, where its caller sets the register. `symbols.txt` says so with an `unread` line and its reason, as it
   already does for other functions (`signatures.UNREAD`).

A register whose parts all fall in 1, 2, 3 or 5 is taken out of `SCRATCH_REGISTERS`: from then on it is a register
like the rest in every function, and the generator gives it parameters, results and locals as it does now outside the
users. A part in 4 is the only global left of it.

### 2. Parameters and results

With the globals gone, what a function takes and hands back is what `signatures.py` already works out: the registers
some caller sets before the call (parameters), and the ones some caller reads after it (results). Today a function
with one result returns it; with several, they go through `uint32_t *p_x` pointers to the caller's variables. Three
steps, in this order:

- **The pointer's width**: a result whose caller reads 16 bits is `uint16_t *`, and the copy back that keeps the
  caller's other bits (`*p = (*p & 0xFFFF0000u) | x`, 1073 lines) goes when no caller reads them (the data flow says
  so per part: `PASSES_BY_PART`).
- **Results by value**: the one the callers use most is the return value, the others stay pointers. A `struct` return
  reads better, but what SDCC 4.5 makes of one for the Z80 (and whether it beats a pointer to a local) is to be measured
  in spa-gg first; until then, one value returned and the rest by pointer.
- **A pointer to a parameter of its own** (`AddSpriteObject(..., p_xix, p_xiy)` that writes through `p_xix`) becomes
  a parameter and a result (`xy = AddSpriteObject(..., xy)`) where the caller does not need the address.

### 3. Each register split by the part that is used

`variables.py` already gives each web of a register the width that is read of it (a web read as a byte is a
`uint8_t`). What it does not do is split one web into its parts when the code writes them apart: `xbc0 = (xbc0 &
~0xFF00u) | (b << 8)` and later `(uint8_t)xbc0` are B and C, two variables, joined only where the code reads them
together (`(uint16_t)(b << 8 | c)`). That is the by-part model plan.md left out (s11: "step B's size for 1% of the
faithful measure"): for the faithful measure it was 1%; for the Z80 it is the difference between a `uint8_t` in a
register and a 32-bit read-modify-write. Steps 1 and 2 do not take these writes away: they move them from the global to
the function's own variables (with XHL out of the context, the proof of concept below, the 370 writes of a part of the
global `xhl0` became 253 of a part of locals and parameters named `xhl0`). Only this step takes them away.

### What the analyses need, and what is new

| Case | Today | What the method needs |
|---|---|---|
| The data flow between functions | `dataflow.Program`, inter-procedural, by register part | Nothing new |
| Calls through a table of functions (scripts' commands, handlers) | A `switch` on the target with a case each; each entry keeps its signature | The entries that share a call site share what the site passes: the union of their parameters (it is what `signatures` does for a call's targets) |
| The object loop's call through the slot | A boundary: passes nothing, takes nothing | The handoff list of step 1 instead of the six registers |
| `longjmp` of the objects (`ngp_object_end`: `LD XSP,(4016); JRL MainLoop_Cont`) and `ngp_restart` | An end of the object's routine | The same as a boundary's end: only the handoff parts are written before it |
| Routines that go on into the next (848 tail calls, jumps into another function) | A call at the end; the callee's results are the caller's (`dataflow.outputs`) | Nothing new |
| Interrupts and waits | Handlers called as functions; the runtime keeps the six scratch registers around them | The runtime keeps only what is left in `SCRATCH_REGISTERS` (`ngp_game_scratch[]` is written from it) |
| The by-part split | Widths per web | New in `variables.py`: a web split at its partial writes, its parts joined where a read takes more than one |

### What is left to read by hand

- The 47 entries of the appendix, each put in one of the five kinds of step 1, with its reason in `names.txt`
  (`unread` lines) or in the profile (the object loop's XWA, the handoff variables). A first reading of each by the local
  model is beside it in the appendix; it is a draft, not a finding.
- The `SETTLED` lines of `decompile_program.py` that name a register taken out of the context.
- Each function where the by-part split joins parts into a wider read: the join must be the original's.

## How each batch is checked

The same as every round of this repository, with the C written by the generator:

1. The generation itself: `handed_in` (every call is given all it needs, every result read is handed back; 0 faults),
   `handed_back`, and the narrowing's own checks. A generation that stops is a fault of the change.
2. `tools/check_structure.py OUT --faults` (what `build/r25/stage.py` runs): 0 problems, every planted fault found.
3. `tools/check_code_targets.py`: every target the C calls by address accepted.
4. `ngpref_decompiled` built with that C, CTest.
5. **The 66 scenarios** (`tools/run_scenarios.py`) against the kept reference (`build/r25/model/ref_62`): the state
   (all the RAM but the stack, 6B4C-6BFF), the picture and the sound, the same in every frame. The CPU's registers are
   not compared (`--state-skip`): they are the C's variables, which is what makes this change possible at all.
6. `tools/noise_report.py` and `build/typed/measure_c.py` before and after: the register globals, the scratch uses,
   the partial writes, the `uint32_t` values, the result pointers.
7. spa-gg takes the C as it is (`tools/extract_spa_objects.py`) and runs its own comparison of `objects_1-1`.

## Proof of concept: XHL out of the context

XHL was taken out of the scratch context, whole, with the generator as it is and nothing in `tools/` changed:
`build/typed/stage_typed.py` imports `decompile_program`, sets `SCRATCH_REGISTERS = (0, 1, 2, 16, 17)` and wraps
what a batch of the plan would change in the generator. It is XHL because only two of the 47 entries read what the
routine before them left in it, and both are BIOS interrupt handlers that save it (`Bios_PowerInt`, `Bios_Timer0Int`).

```
py -u build/typed/stage_typed.py poc_xhl --scratch 0,1,2,16,17 --flag decompiler.dataflow.PASSES_BY_PART=False
    --settled 3E8578:3:FFFFFFFF,FF3097:3:FFFF,FF309C:3:FFFF
```

What it took, in the order the generation stopped on it (each is batch 0's or batch 1's work in the plan):

1. `dataflow.narrow_passes` stops on its own check: `UpdateLvlMap: what it reads for ('r', 3, 2) grew`. The proof ran
   with `PASSES_BY_PART = False`, so it is compared with a base generated the same way (`build/typed/base_nopbp`;
   that switch alone costs 892 more uses of the globals, 52177 against 51285).
2. `handed_in`: 12 faults, all one thing: the BIOS handlers and the routines they call push XHL to the memory stack
   and pop it (`ngp_write32(memory_sp, xhl0)` in `ScrlBands_Int`, `ngp_write16` in `Bios_IdFlash`), which the
   comparison leaves out (6B4C-6BFF). Three `SETTLED` lines, one for each function that pushes it (`ScrlBands_Int`,
   `Bios_IdFlash2`, `Bios_IdFlash`); a settle on a handler too is refused as not needed, since a handler's need was
   only its callee's.
3. `handed_back`: 1 fault, `CheckGameReset`: its restart path (`ngp_restart()`, a tail call into the entry that never
   comes back) was taken for a way out that hands XHL back. The second loop of `Check.own_results` already skips
   `UNWRITTEN_TAIL_CALLS`; the first one (`Check.changed`) now does too.
4. `NO_KIND_SITES`' `(0x23B22F, 3)`: with XHL a local, `InitializeRNG`'s load of the RTC buffer's address is inlined
   into its use, and no instruction writes the register there any more; the entry goes.
5. Names: 265 lines of `symbols.txt` no longer fit a web (170 of them from `PASSES_BY_PART` alone) and 17 `pointer
   ... xhl0` lines point at a load that is now inlined. They are left out and listed (`names_left_out.txt`,
   `pointers_left_out.txt`); re-keying them is the script of batch 0.

Then, checked as every batch would be:

| Check | Result |
|---|---|
| `handed_in`, `handed_back` | 0 faults (8 needs settled by hand: the 5 of today and the 3 above) |
| `check_structure.py --faults` | 3117 functions checked, 0 problems; planted faults: condition 2832 of 2832, statement 4656 of 4656, cases 151 of 151, end 4783 of 4783 |
| `check_code_targets.py` | 187 of 187 things found accepted |
| `ngpref_decompiled` built from `build/typed/poc_xhl` (`build/typed/msvc`, `build/typed/bin`) | built (exit 0, 47 s) |
| The 66 scenarios against `build/r25/model/ref_62` | **66 of 66 the same in state, picture and sound** |

What it changed (`measure_c.py`, the proof against `base_nopbp`; "global" counts only the uses of a register's name
where it is the global, not a parameter or local of the function that has the register's name):

| | `base_nopbp` | `poc_xhl` |
|---|---|---|
| The global `xhl0` in `program.h`'s `extern` line | there | **gone** |
| Uses of the global `xhl0` | 3213 | **0** |
| Uses of all the register globals | 52177 | 49102 (−3075) |
| Functions that use a register global | 2569 | 2561 |
| Parameters and locals named `xhl0` (uses) | 398 | 2505 |
| Parameters `xhl0` by value | 3 | 41 |
| Result pointers `p_xhl0` | 65 | 71 |
| Functions that return a value | 438 | 460 |
| All result pointers `uint32_t *p_` | 1097 | 1064 |
| Writes of a part of the global `xhl0` | 370 | 0 |
| Writes of a part of locals and parameters named `xhl0` | 37 | 253 |
| `uint32_t` parameters and locals | 3320 | 3936 |
| Locals named after a register (`xhl0_2`...) | 1428 | 1683 |
| Lines of C in functions | 62227 | 62970 |

So the register leaves the C as a global and becomes what every function reads and writes of it, but in two
measures the C gets worse before it gets better: 616 more `uint32_t` (each web of XHL is now declared, and the
width typing only narrows a web read as one part), and the writes of a part move from the global to the locals. Both
are what step 3 (batch 8) is for. What it is worth on the Z80 is not measured: spa-gg has not taken this C (a
local SDCC may keep in registers instead of a global in RAM, but a `uint32_t` local written by parts is the same
read-modify-write it was).

The six hot functions (global uses / own uses of a register's name, `base_nopbp` → proof):

| Function | `base_nopbp` | Proof | What is left, and which batch takes it |
|---|---|---|---|
| `BGCollChk3` | 33 / 0 | 3 / 2 | XHL comes in as `uint8_t xhl0` and what `GetCollDataPtr` hands back is the local `xhl0_2`; `xix` 3 (batch 4); its writes of `xhl0_2`'s bytes (batch 8) |
| `GetCollDataPtr` | 3 / 0 | 2 / 0 | `xix` 2 (batch 4); one more result pointer, `p_xhl0` (batch 7) |
| `LoadObjects` | 111 / 0 | 105 / 6 | `xde0` 27, `xiy` 24, `xix` 20, `xbc0` 15, `xiz` 15, `xwa0` 4 (batches 2-6) |
| `AddSprObjFromIZ` | 7 / 7 | 6 / 8 | `xiz` 5 (the running object), `xbc0` 1 (batch 3) |
| `DoSpriteAnimat` | 17 / 0 | 17 / 0 | `xbc0` 8, `xiz` 7, `xwa0` 2 (batches 2, 3) |
| `GetHitBoxCoords` | 0 / 33 | 0 / 33 | no global: its 33 are a `uint32_t xwa0` of its own, written by parts (batch 8) |

`GetHitBoxCoords` shows what the scratch context does not explain: it was never a user of the globals, and its
`xwa0` is a local that the by-part split, not the context, makes into its parts.

## The work, in batches

Each batch is one change of the generator, generated, checked and run as above; it ends with the C regenerated and
the meter saved. What one costs, measured in this proof of concept: a generation whose analysis changes takes about
35 minutes (16 of analysis, 16 of cleaning, the writing and the structure test), the build a few minutes, the 66
scenarios about 7 (781 s of the C's runs, two at a time). The rest is reading.

| Batch | What | Reading by hand | Days |
|---|---|---|---|
| 0. Tools | Into the generator: the handoff list printed with each generation (step 1, from `poc.py --consumed`); `measure_c.py` into `tools/` and its counts into `noise_report.py`; the name lines re-keyed when the webs move (a script that finds each line's new web by its sites, and lists the ones it cannot); `narrow_passes`' check fixed for a register out of the context (it stops on `UpdateLvlMap` with XHL out, see the proof of concept); `handed_back`'s first check skipping the restart's tail call; the `pointer` lines re-keyed with the name lines; `NO_KIND_SITES` given by the instruction, not the register | none | 2 |
| 1. XHL out of the context | **Done (14-12-2026)**, see below. The proof of concept above, made the profile's: `SCRATCH_REGISTERS` without 3, three `SETTLED` lines, `NO_KIND_SITES`' entry gone | the 265 name lines and 17 pointer lines it moves (fewer once batch 0 keeps `PASSES_BY_PART`) | 1 |
| 2. XWA out | The object loop's XWA as the parameter `table.c` gives (`r13_LinkSend`, `Boss6_GrabHold`, `DoSSTubeScript`); the two BIOS handlers | 3 functions | 1 |
| 3. XBC out | `Plr_PathMoving`'s C and `TCard_SlideIn`'s high word: read, then kind 1-5 | 2 | 1 |
| 4. XIX out | 11 screens' top byte (kind 2: needs the lift's "only an address" fact), `Credits_CongIn` (kind 4), `Bios_PowerInt` (kind 3) | 13 | 2 |
| 5. XIY out | the credits' three (kind 4, the known slip), the five that read all of it (`Game_AfterAct`, `LvlCS_SaveEnd`, the special stage's three) | 8 | 2 |
| 6. XDE out | the 20 player's and Knuckles' states that read E: most likely one handoff variable for E, written where a boundary ends | 23 | 3 |
| 7. Results | pointers of the width read, copy-backs gone where no caller reads the rest, the most used result by value | the functions whose prototypes change (401 with result pointers) | 2 |
| 8. The by-part split | **Done (14-12-2026)**, see below: `tools/by_part.py`, a pass over the written C (not `variables.py`) | | 4 |

About **18 days of work** in all, and nothing of it waits for the port: spa-gg takes each batch's C as it comes (its
`extract_spa_objects.py`, `widen_int.py` and `narrow_stores.py` do not change; `narrow_stores.py` will have less to do
with each batch). Batches 1 to 6 are independent of each other once batch 0 is in, and can be done in any order; the
order above goes from the fewest entries to read to the most. XIZ, the running object (13483 uses), is not in the
plan: it is a pointer every object routine takes, a global by design (the standard's "running object" remainder),
and for the Z80 it is 16 bits once typed as a pointer.

### Batch 1 done (14-12-2026)

XHL is out of `SCRATCH_REGISTERS`; its three saves (`ScrlBands_Int`, `Bios_IdFlash2`, `Bios_IdFlash`, a PUSH XHL to
the memory stack) are `SETTLED` lines. What it took past the proof of concept:

- **The name and pointer lines, re-keyed** (`tools/apply_rekeyed.py --left-out comment`): 45 lines re-keyed into 43,
  the rest left in `symbols.txt` and `names.txt` as comments with the reason (`[left out, batch1: ...]`): mostly
  result lines of functions that now hand the value back as their own, and locals that were joined or inlined. Those
  comments are what to read again when a later batch moves the same webs.
- **The pointer lines that type a table's address** (13 of them: `DoRoomSelection`, `Boss4_PanelBrk`,
  `r0F_Top5_Ranks`, ...): with XHL a local, the cleanup put the address into the access that reads it
  (`ROMBYTE(xhl0)->Value` became `ngp_read8(PAGE_ADD(xix + 7u, xbc0))`), and the line had no set of the register left
  to type: the bus accesses went from 663 to 684. The core had the answer already, `expressions.KEEP_SITES` (a
  register set that a pointer line types is not inlined into an address); the generator fills it now from the
  pointer lines (`pointer_sites`), and the 13 lines are back: 667.
- **The 51 functions that take XHL as a parameter now**, all of whose lines were faithful but the parameter's name
  (`xhl0`): named, at the end of `symbols.txt` (`map_size` for CopyTileMap's block, the name `CopyTileMapBlk2` had;
  `jump_table` for the animation script's; `push_distance`, `data_addr`, `camera`, ...). Most callers of
  `CopyTileMapBlk` fill in L and H only: the rest of XHL goes through them, untouched, to the caller's caller, which
  is why they take it at all. `Gbl_FrameLoop`'s is `carried`: what it hands from one call to the next is a different
  thing for each.

Checks: generation with 0 faults, structure 0 problems, every planted fault found; **66 of 66 scenarios the same in
state, picture and sound**. The meter, against the C before (the baseline is saved again with this C):

| | before | batch 1 |
|---|---|---|
| uses of the scratch registers | 37582 | 34530 |
| copy-backs | 1072 | 1022 |
| partial writes | 5738 | 5608 |
| register names | 6879 | 6775 |
| faithful functions | 830 | 832 |
| strict lines | 479 | 480 |
| bus accesses | 663 | 667 |
| names made of an address | 1 | 4 (three `call_` wrappers in `table.c` that hand XHL to a slot's routine) |
| clean functions, per thousand (the older count) | 239 | 228 |
| values held in 32 bits (a measure) | 3322 | 3947 |

The proofs of batches 2 (XWA), 3 (XBC) and 4 (XIX) were made at the same time, each from the tree before batch 1,
each 66 of 66; their reports are `build/batch2/report.md`, `build/batch3/report.md` and `build/batch4/report.md`
(with their diffs). Batch 3 found a bug of the core that gave wrong C (`Boss6_EggBob` indexed a table with 32 bits
of a register where the original takes 16), seen only by the scenarios. Batch 2 makes `table.c` 304 wrappers while
XDE is a global: it lands with batch 6 or after it.

### XWA, XBC and XIX out too (14-12-2026)

Batches 2, 3 and 4 landed together on batch 1: `SCRATCH_REGISTERS = (2, 17)`, only XDE and XIY left in the context.
What went in: the three proofs' diffs (`tools/core`: `needs.py` addresses as 24 bits, `sameblocks.py`, `emit.py`'s
32-bit table index fix and the object loop's XWA in `signatures.py`/`emit.py`; the generator: `LEFT_BEHIND` and
`left_ix`, `BANK_REGISTERS`, the `unread` lines read, from the typed copy of `symbols.txt`), their `SETTLED` lines
(`Bios_PowerInt`, `Timer0Int`, `Plr_PathMoving`, `TCard_GetTimeBn`, the flash's PUSH XIX), the name lines re-keyed
(535) and four counts of `tools/code_targets_accepted.txt`. 66 of 66; structure 0 problems, every planted fault found.

| | batch 1 | four out |
|---|---|---|
| uses of the scratch registers | 34530 | 9257 |
| partial writes | 5608 | 3094 |
| copy-backs | 1022 | 727 |
| faithful functions | 832 | 725 (parameters named after a register, not named yet) |
| `table.c` wrappers | 1 | 318 (XDE still a global: they go with it) |

With every register out, the generation stops on 61 entries of XDE (the player's and Knuckles' states that read E,
three screens DE's low word) and XIY (the credits' camera, the special stage's): the last step.

### All six out (14-12-2026)

`SCRATCH_REGISTERS = ()`: no register is a global of the C but XIZ (the running object) and the CPU's state. XDE's 23
entries were all kind 5: the 20 states read E through `AirCollFloor`, whose stored angle is only ever one a floor
sensor wrote; the three screens' DE would be used only by a tile set with no tiles (`unread` and `SETTLED` lines, and
an `unread` register no longer taken as a known 0). XIY's: the credits' IY is always 4EF8, what `RefreshPalettes`
leaves (`LEFT_BEHIND`, `left_iy`); the special stage's three start with XIY the object itself (`LEFT_OWN_RECORD`:
`xiy = xiz`); `Game_AfterAct` and `LvlCS_SaveEnd` read it only with no save block, which the game always makes
(`SETTLED`); `handed_back`'s check fixed for `Obj_PutOnFloor` (tools/core). The reference's host no longer sets a
global XIY (console-decomp). 66 of 66; structure 0 problems, every planted fault found.

| | before batch 1 | all six out |
|---|---|---|
| uses of the scratch registers as globals | 37582 | 0 |
| partial writes | 5738 | 1456 |
| copy-backs | 1072 | 449 |
| lines of C | 60367 | 59377 |
| faithful functions | 830 | 776 (parameters named after a register: the naming round left) |
| `table.c` wrappers | 1 | 188 |
| values held in 32 bits (a measure) | 3322 | 8256 (batch 14's) |

### Batch 7 done (14-12-2026), batch 8 not

A result pointer is as wide as what the callers read of it, what the callee takes in and what a caller's variable
needs (`emit.NARROW_POINTERS`, `Emitter.pointer_bits`; 39 pointers are widened for a caller's variable, so the writers
are made again until they agree). A function with several results and no one flag returns by value the register most
of its calls read (`cleanup.RETURNED`), whole. The callee's copy back keeps the caller's bits only where the function
writes less than the pointer holds. 121 name lines that no longer fit are commented (57 `result` lines, most of values
now returned: a returned value is named by a `local` line).

| | all six out | batch 7 |
|---|---|---|
| result pointers | 514 | 287 |
| copy-backs | 449 | 371 |
| partial writes | 1456 | 1241 |
| values held in 32 bits (a measure) | 8256 | 7127 |

66 of 66; structure 0 problems, every planted fault found; code targets 173 of 173 (`CopyFontTile` now writes its
indirect call above the loop that sets `FontCopyFunc`, so `check_code_targets.py` looks for the numbers put in a
switch's variable in the whole function).

Batch 8 (the by-part split) is not done. What is left of the partial writes is mostly a 32-bit variable whose two halves
are two values (`PlaceShot`'s `xde0`, `xbc0`, `offset_x`: the low word written and read, the high word read as
`x >> 16`) and that crosses calls: 1150 of 1241 in variables passed, taken or handed back. Splitting them needs
`variables.py`'s webs by (definition, lane), the lane variable printed by the emitter, lanes in the parameters where the
callee takes both halves, and `handed_back` and `handed_in` told of them.

## Past the registers: the TLCS-900 out of the C (14-12-2026)

Sebas (14-12-2026): "tenemos que quitar la dependencia de la arquitectura". The registers are one of four ways the C
still depends on the Pocket's CPU and console. On the Game Gear the four cost together: spa-gg is a 32-bit CPU
emulated on an 8-bit one, each 32-bit operation is four on the Z80, and every access goes through the Pocket's
address space. Batches 0 to 8 take only the first.

Measured on `build/decompiled` (14-12-2026):

| Layer | What is in the C | Measure | Batches 0-8 |
|---|---|---|---|
| 1. The registers | `xhl0`, `xix`, ... as globals, written by part with masks | 51,285 uses (above) | yes |
| 2. The memory as the Pocket's address space | each RAM variable is `RAM16(CollPointX_ADDRESS)` over `ram_at`; the objects and other RAM structs are `OBJECT(xiz)` and the like over `ram_at`, with `xiz` a number; the ROM's structs and tables are `ROMBYTE(address)`, `COLLDEF(address)`, `TABLE32(address)`, `IN_PAGE(...)` over `data_at`; code and data addresses are numbers (`OBJECT(xiz)->State = BadnikExplode_ADDRESS`) | 461 scalars and 7 arrays of RAM; 34 RAM struct macros, 14,752 uses (`OBJECT` 14,301); 72 ROM struct macros, 679 uses, `IN_PAGE` 33; 5,220 `_ADDRESS` constants in the C; `->State` 1,747 | no |
| 3. The widths | values of 16 or 8 bits held in `uint32_t` (`BGCollChk3(uint32_t point_x, ...)`), the struct fields that hold a 24-bit address (`Object`'s `State`, `AniScript`, `LvlData`, `BodyBox`, `AtkBox`) | 3,899 `uint32_t` (5,059 `uint16_t`, 2,957 `uint8_t`) | only the values written by part (batch 8) |
| 4. The console's hardware | the K2GE, the ports and the interrupts written and read by address from the game's C | `ngp_write8` 258, `ngp_read8` 168, `ngp_write16` 88, `ngp_read16` 75, `ngp_write32` 37, `ngp_read32` 37, `ngp_ei` 42, `ngp_sr_written` 12, `ngp_reti` 5 | no |

What layer 2 costs on the Z80: `ram_at` is an array at 0x8000 with the address worked out in 32 bits; `data_at`
pages the cartridge's bank and copies the struct to a buffer (spa-gg's `src/layer.c`), or `extract_spa_objects.py`
rewrites a field's read to page the bank once. Once the addresses are not numbers, most of what layer 3 holds in 32
bits is gone too: a 24-bit address is what needs a `uint32_t` in most of the struct fields above.

### The check first: the Pocket's RAM written from the C

The 66 scenarios hash all the RAM but the stack by its address, every frame. Once the RAM is C variables and the
pointers are pointers, the Pocket's RAM no longer exists in the C, and nothing of layers 2 and 3 could be checked
against `build/r25/model/ref_62`. The way through: the check's build writes the Pocket's RAM image from the C's
variables every frame (a function the generator writes from `program.h`'s layout: each variable at its address,
each object in its slot, each pointer and state written back as the Pocket's address it stands for) and hashes that
image as today. The reference does not change. The image is only in the check's build: neither the PC's nor the Game
Gear's carries it. The picture and the sound are hashed from the K2GE and the sound chip as today, so layer 4's
interface still drives them in the check's build.

### The batches, after 0 to 8

| Batch | What | To decide or read |
|---|---|---|
| 9. The RAM image | the generator writes the image's function; with the C as it is today the image is the RAM byte for byte in all 66 scenarios, before anything moves | none |
| 10. The RAM as C variables | the 461 scalars and 7 arrays as C globals (`uint16_t CollPointX;`); the `_ADDRESS` kept only for the image | what is read by address (tables of RAM addresses, buffers the BIOS or the hardware reads), listed |
| 11. The objects as pointers | `OBJECT(x)` as `struct Object *`, the running object a parameter; `Prev`, `Next`, `Creator` (16-bit RAM addresses today) as links of the pool | decided (14-12-2026, `docs/notes-addresses.md`): C pointers where the code runs; a stored link is a 16-bit `ObjRef`, the pointer on the Game Gear and an index on the PC, so the families' unions keep their layout |
| 12. The code addresses as C | `State = BadnikExplode_ADDRESS` as a function or a state number; the calls by address (`table.c`, the ~1,660 functions reached by address) as a table of functions | decided (14-12-2026, `docs/notes-addresses.md`): one 16-bit number per routine, in a single list; `State` keeps its 4 bytes |
| 13. The ROM's data as C data | the 72 ROM structs and `TABLE8/16/32` as `const` C data, the addresses inside them (scripts, hit boxes, level data) as pointers or indices; `data_at` and `IN_PAGE` gone; the build lays the data out, as spa-gg's `convert.py` does with the graphics | done in part (14-12-2026, below): `RomRef`, its accessors and the addresses in `rom_refs.h`; the layout itself is the port's build |
| 14. The widths | each value at the width it carries: parameters, locals and fields that hold 16 or 8 bits in a `uint32_t` | the joins batch 8 leaves |
| 15. The hardware behind an interface | the K2GE, the sound, the input and the interrupts as calls (video, sound, input); the Pocket's side in `runtime/`, the Game Gear's in spa-gg (its `src/spa_video.c` already stands in for the 9 functions that only copy to the K2GE) | done (14-12 and 15-12-2026, `notes-hardware.md`): the interface's calls and the Pocket's side; the interrupts' levels, the system calls, the vector table and the BIOS's link and save drivers too; what the game's C keeps on the bus is RAM, the cartridge and the stack |

The order: 0 to 8 first (XIZ is a pointer only once the registers are out); 9 before 10 to 14; 15 needs only batch
0 and goes when it fits. None of 9 to 15 is estimated yet: each starts with a proof of concept on one variable, one
family or one table, as XHL's was, and its days are written then.

Done is: no `ram_at`, `data_at` or `IN_PAGE` in the game's C, no `_ADDRESS` outside the RAM image, no `ngp_*`
outside the hardware interface, the 66 scenarios the same in state, picture and sound, and spa-gg building the C
without its `layer.c` standing in for the Pocket's memory.

### Proof of concept: the RAM image and batch 10 (14-12-2026)

131 of the 481 RAM scalars are C globals (`uint16_t CollPointX;`, no `ram_at`), and the 66 scenarios are the same in
state, picture and sound. Nothing under `tools/` or `runtime/` changed, and nothing was regenerated: the C's names
are the same, so `build/ram_poc/stage_ram.py` rewrites `program.h` in a copy of `build/decompiled`, writes
`ram_image.c` beside it, and builds `ngpref_decompiled` with copies of `ngpref.cpp` and `decompiled.hxx` that have the
image's calls (hooked by `CMAKE_PROJECT_spa_INCLUDE`). `build/ram_poc/ref` is a copy of `build/r25/model/ref_62`.

```
py -u build/ram_poc/stage_ram.py census9b --census
py -u tools/run_scenarios.py build/ram_poc/census9b/run --exe build/ram_poc/census9b/bin/ngpref_decompiled.exe
    --reference build/r25/ref_62/ngpref.exe --reference-out build/ram_poc/ref --jobs 10      (SPA_CENSUS_DIR set)
py -u build/ram_poc/analyze.py build/ram_poc/census9b
py -u build/ram_poc/stage_ram.py all131a --move @build/ram_poc/census9b/movable.txt
py -u tools/run_scenarios.py build/ram_poc/all131a/run ...                                   (SPA_ACTIVITY_DIR set)
```

A stage builds in 1 to 1.5 minutes and its 66 scenarios take under 3 with `--jobs 10`.

**The image (batch 9).** At the hand-over the moved variables take what the BIOS left in the RAM; at each frame's end,
before the state's hash, every variable is written at its address; after the hashes the moved variables' bytes are set
to `A5`, so that a read of one by address shows as a difference. A script's `poke` goes into the variable too (61 of
the scripts poke the RAM), and the program's two LDIRs that fill RAM with zeros (the start's, 4000-6BFF, and
`ClearLevelRAM`'s) also clear the moved variables in their range: the generator has to write those as clears.

| Stage | What | The 66 scenarios |
|---|---|---|
| `census9b` | nothing moved, the image on, every access not by name recorded | 66 of 66 |
| `fault9` | (a check of the check) the image writes `GlobalTimer` with a bit changed | `attract` differs from frame 455 |
| `coll10` | the 10 collision variables (`CollPointX`, `CollPointY`, ...) moved | 66 of 66 |
| `coll10_noimage` | (a check of the check) the same, not written back | `attract` differs from frame 456 |
| `all132` | all that the first classification left free | **5 of 66** |
| `all131a` | the 131 movable ones | 66 of 66 |

`all132` failed on one line, `AS16(SndQueueRdPos) = xwa0`: it also writes `SndQueueWrtPos`, and the classification
stopped only the variable named. A wide access by name stops every variable it covers. A RAM dump at the first
frame that differs (`build/ram_poc/dump_diff.py`) showed it.

**What stops a variable** (`analyze.py`, `census9b/variables.csv`; a variable can have several, "first" counts each
once, in this order):

| What stops it | Variables | First | What it takes |
|---|---|---|---|
| In the BIOS's work area, 6C00-6FFF (the BIOS and the hardware write it) | 123 | 123 | batch 15's interface |
| Shares its bytes with another name (`GlobalTimer`/`GlobalTimerLo`, `CommRecv*`, `Setup*`) | 31 | 29 | one variable, the parts as macros over it (`AS8`) |
| It is a field of a record the C reaches by a struct pointer (31 of them of `PlayerObject`) | 202 | 175 | the record as a C struct, the name a member of it |
| Reached by the bus: block copies (the options to and from the save data, `BObj` and window copies) | 77 | 23 | the block written as a struct copy |
| Reached by `RAM8/16/32` or `ram_at` with an address that is not its name | 0 | 0 | none |
| Its `_ADDRESS` used as a value (a pointer to it: `NoObject`, `LinkMenuChoice`, `SeqIDCount`) | 63 | 5 | batch 11's pointers |
| Read or written by name past its own bytes | 6 | 2 | one variable of the wide size |

Of the 481 scalars **131 are free** (219 of the 1148 bytes the variables cover): 36 in 4000-4FFF, 24 in 5000-5FFF and
71 in 6000-6BFF. None of the 7 arrays is: `CommSendBuf` and `MapQueue` only have their address taken, the others are
also reached as records or by the bus, and `PalColEntries` is in the BIOS's area. Their lengths come from
`symbols.txt` (`program.h` has none), and an index past an array's end is checked by nothing here.

**How the generator tells them apart.** It has in the IR what the proof took from the text and the census:

1. Two names whose bytes meet are one storage.
2. An access at a constant address is by name only at the variable's address and width; any other that meets its bytes
   stops every variable it covers.
3. A constant in a variable's bytes used as a value (a `_ADDRESS`, an entry of a table of the ROM) takes its address.
4. A computed address has the base and field its pointer's kind gives. A site whose base has no kind needs a trace of
   the original's accesses, as the jumps do (`ngpref --watch 4000 6BFF FILE --watch-reads`).
5. An LDIR that fills is a clear of the variables in its range; one that copies needs its block as a struct.
6. 6C00-6FFF, a micro DMA's source or destination and a BIOS call's buffer are outside the program.

What this proof does not cover: the census and the `A5` bytes see only the code the scenarios run (the text's checks
see all of it); the census does not see the runtime's micro DMA and BIOS (the `A5` bytes do, when the value matters);
104 of the 131 change between frames in the scenarios, and the other 27 are proven by the C's text alone
(`census9b/movable.txt` against `all131a/changed.txt`). CTest was not run (the runtime is not changed), and what it
is worth on the Z80 is not measured.

**The days, now measured.** About **6 days** for batches 9 and 10:

| Work | Days |
|---|---|
| Batch 9: the generator writes `ram_image.c` and the LDIRs' clears; the reference's host takes the image's calls | 1 |
| Batch 10, the free ones: the classification above in the generator, `program.h`'s writer, the globals | 1.5 |
| Batch 10, the shared and wide names (29 + 2) and the blocks copied by the bus (23): the save's options, `BObj`, the windows | 1.5 |
| Batch 10, the records that are not in the object list (the joypads, the cameras, the palettes, the scroll bands, the setup's) and the arrays | 2 |

The fields of the records in the object list (`PlayerObject`'s 31 and the others) go with batch 11, and the BIOS
area's 123 with batch 15.

### Batches 9 and 10, the part that needs no pointers, done (14-12-2026)

The generator writes it: `tools/ram_variables.py`, run over the C it has just written (`RAM_VARIABLES`). **143 of the
488 names of the RAM are C variables** (233 bytes), in `ram.c`; `program.h` declares them and the C's names stay as
they are. `ram_image.c` is the check's alone (the reference's host, `NGP_RAM_IMAGE`; console-decomp): the hand-over,
the write at each frame's end, A5 after the hashes, a script's poke. The bytes that computed addresses reach are
`tools/ram_reached.txt`, the trace of rule 4, taken from the proof of concept's census of the 66 scenarios.

- The fill of 4000-6BFF also clears the variables there (`spa_ram_fill_4000`); `ClearLevelRAM`'s has none in its range.
- Shared names are one storage (`NextSprPalID` and its low half).
- The options' copies to and from the save data go through `spa_ram_get8`/`set8`, by the Pocket's address: the save's
  layout is by those addresses. They look only among the 12 copied variables.

**What stays in the RAM** (345 names): 123 in the BIOS's work area (batch 15); 208 in a record or reached by a computed
address; 13 with their address taken (`CommSendBuf`, `CommRecv*`, `MapQueue`, `DuelSendBuf`, `LogoLetterPtr`,
`LinkMenuChoice`, `SeqIDCount`...); 1 by a number (`MapQueueCount`). `tools/ram_variables.py OUT --list FILE`, and
`OUT/ram_variables.txt`, say it of each name.

**Not done of the table below: the records that are not in the object list, and the arrays.** Every one of their
accesses is a record's macro over a computed address (`JOYPAD(joypad)`, `PLANECAM(camera)`): to move them, the
variables and fields that hold those addresses have to become C pointers, which is batch 11's work for other records.
It goes after batch 11, with its machinery.

### Batch 11: the objects as pointers (14-12-2026)

`tools/object_pointers.py`, the writer's last pass, over the C once it is written (so `check_structure.py` sees the
writer's trees, not the pass: the compiler and the scenarios check it).

- **The running object is a global, `struct Object *self`**, not a parameter: the object loop calls the routines through
  their address (`call_code`), the interrupts put it aside and back, and 11 functions change it for what they call. As a
  parameter it would be in every signature of the ~1,660 routines reached by address.
- **A variable is typed by its lifetime**, not by its name: a register's name that holds an object in one place and a
  number in another is two variables. A lifetime is a pointer when it is used as one and everything put in it is an
  object (the running one, a link followed, another such variable, a record's address, 0).
- **A stored link is an `ObjRef`** (`Prev`, `Next`, `Creator`, `StandObj`, `SonicLink`, `Owner`), read and written
  through `obj_from_ref` and `obj_ref`. On the PC it is the Pocket's address, so the RAM and its hash are the same.
- **`XIZ_NUMBER`**: in `Bios_IntLvSet`, `INT_LV_SET`, `CopySprites` and `CopySprToVDP` XIZ is no object but a number
  of their own, a local there.

What is left as a number, and whose it is:

- 87 `OBJECT(number)`: the records' addresses (`PlayerObject_ADDRESS` and the like, 26); a record found from the
  address of one of its fields (the animation code's `xiy - 1Eh`, 33); the player's `StandObj` worked with masks in
  `Plr_ChkStandObj` (12); objects kept in a 32-bit field (`LvlData`, batch 13) or handed back through a register that
  also carries a number.
- `self` once holds what is no record: `MergeTop5Act` hands `PickTop5Times` a list's address in XIZ (`OBJECT(xix)`).
- About 100 `obj_addr(object)`: an address inside a record taken as a number (`xiz + 38h` into `BodyBox` or a buffer),
  which goes with batch 13's reference.
- The RAM's names that are fields of the static records (`PlayerPosX` and the like) are still `RAM16(...)`: batch 10's.

### Batches 7, 9-11 and 15 together (14-12-2026)

The four sessions' changes in one generation (the passes in the order hardware, RAM variables, object pointers):
structure 0 problems, every planted fault found, code targets 173 of 173, 66 of 66 scenarios. Against the C of
`63b0922` (all six registers out):

| | before | now |
|---|---|---|
| `OBJECT(` (an object by its RAM address) | 14340 | 87 |
| `xiz` (the running object as a number) | 13524 | 46 |
| `ngp_read/write` in the game's files (the Pocket's side of the interface apart) | 668 | about 180 |
| RAM names reached by `RAM8/16/32` | 461 | 337 (132 variables of C; 143 alone: batch 7's text moves 11 back) |
| result pointers `uint32_t *p_` | 1028 | 568 |
| values held in 32 bits | 8256 | 6654 |
| partial writes | 1456 | 1241 |
| copy-backs | 449 | 371 |

Left: batch 8 (1150 of the partial writes are of variables that cross calls, two values in their halves), batch 10's
records reached by stored addresses (cameras, joypads, palettes, the arrays: they need batch 11's pointers for
records not in the object list), batches 12 to 14. Not measured on the Game Gear: spa-gg needs its side of the
hardware interface and its own `ObjRef` conversions first.

### Batch 12: the routines by number (14-12-2026)

`tools/routine_refs.py`, the writer's last pass (after `object_pointers.apply`, switch `ROUTINE_NUMBERS`), as
`docs/notes-addresses.md` decided: one 16-bit number for every routine reached by address, its row in `table.c`'s
`ngp_game_code` (0 is `NO_ROUTINE`; the rows are by address).

- **In the C:** `self->State = ROUTINE(BadnikExplode);`, `PlayerObject == ROUTINE(Plr_HoldBox)`, and a switch on a
  stored routine is `switch (routine_of(...))` with `case Name_ROUTINE:`. `State` and the other fields keep their width.
- **The PC's build** keeps the Pocket's address (`ROUTINE(x)` is `routine_stored(x_ROUTINE)`, and `routine_of()` a binary
  search of the rows), so the RAM and its hash are unchanged. **A build with `NGP_ROUTINE_NUMBERS`** (the Game Gear's)
  keeps the number, and `routine_of()` is nothing.
- **A call by address** (`call_code`) is `ngp_game_code[number].function`: with no function in the row, the routine is
  only ever switched on, and a call of it stops the program as before.
- **A jump into a table of jumps** (`AniScriptJmpTbl` and the like) is a switch over the offset into the table, which
  is no stored routine: the table's address stays, in the stop of its `default`.

Measured: 1,885 routines in the list, 1,672 of them called by address; `_ADDRESS` in the C's `.c` and `.h` 8,120 ->
3,446, the routines' in the game's `.c` 2,926 -> 18 (the tables of jumps' bases and two places it stops at); structure 0
problems, every planted fault found, code targets 173 of 173.

What the Game Gear's build still has to do with it: its own `call_code` over the number (spa-gg's
`extract_spa_objects.py` reads `table.c`'s rows), and the cartridge's pointers to code written as numbers where the
data is laid out (with batch 13): a `routine_of()` of the Pocket's address read from the ROM gives nothing there.
### Batch 13: the ROM's data by reference (14-12-2026)

`tools/rom_refs.py`, the last pass over the written C (after the object pointers). The C's ROM reads were already
behind macros; what tied it to the Pocket's map was that the addresses were numbers of `program.h`, that part of the
reads went over the console's bus and that moves inside a 64 KB block were written as masks. Now:

- `rom_refs.h` holds the 1037 `NAME_ADDRESS` of the cartridge's data. A port's build gives that file anew.
- `ref.h`: `RomRef` (4 bytes) and `ref_at`, `ref_read8/16/32`, `ref_step` (a move within a block), `ref_link` (a
  2-byte pointer, the sprites'). On the PC a `RomRef` is the Pocket's address, so the RAM holds what it held. A port
  defines `NGP_REF_PORT` and gives `ref_port.h`; a value under 10000h stays the Pocket's RAM (a box inside a record,
  a null pointer).
- The 72 ROM structs are read at `ref_at(ref)`; the fields that hold a reference are `RomRef`, and so are the RAM
  variables given one.
- `data_at` 72 -> 0 (in the game's C; `DATA8/16/32` and `TABLE8/16/32` are the runtime's macros over it). `IN_PAGE`
  14 -> 0: none of the 14 moved a reference, they write a number's low byte and are written out.

The check that no read of the cartridge is left on the bus: a build that reports any `ngp_read*` left that reads the
cartridge, over the 66 scenarios: not run (the batch's run was cut by the merge); `build/rom-data/probe_reads.py` does it.

What a port's build has to lay out: the pieces of `assets/pieces`, each one's `NAME_ADDRESS` in `rom_refs.h`, and the
pointers inside them (their `ref`, `ref24`, `ref16` and `dist16` items: 6594) rewritten to where it put what they
point at. Pieces that follow each other without a gap stay together (a table read past its end, a stream). A `ref16`
is a place in the sprites' 64 KB block (`ref_link`). The data is 1.98 MB of the cartridge's 2 MB: keeping the
Pocket's order costs nothing, and then no pointer needs rewriting, only the references' base.

Not done: the data is not written as C arrays. On the PC it is what the runtime loads from the pieces; on a banked
Z80 a `const` array is read through its bank the same way as a reference. The 267 `TABLE8/16/32` stay reads at an
offset: the generator writes `NAME[i]` only where the index is proved to be inside the table. Locals and parameters
that hold a reference are still `uint32_t` (a register's name often holds a number too): batch 14 must not narrow
them.
### Batch 8 done (14-12-2026): each variable split by the part that is used

One pass over the written C, the last one (`tools/by_part.py`, `decompile_program.BY_PART`), not the change of
`variables.py`, the emitter and the generation's two checks that batch 7's session thought it needed: the writer and
its checks stay as they were, and what checks the pass is the C itself (the compiler's prototypes, the code targets and
the 66 scenarios). A variable, parameter or result pointer written by parts gets a cut at each byte boundary of the
write's mask (and at 16 bits, so that each part is a `uint8_t` or a `uint16_t`); a result pointer and every variable
it reaches share their cuts. A read of one part takes it alone and a read of several joins them. A part nothing reads
goes, and a function takes only the parts it reads, writes or hands on. Parts above 16 bits stay one (`qwa0`); the two
bank writes there stay as masks.

Three things keep the C readable where a plain split did not (each measured before it was added):

- **The values of one name, apart.** The writer gives one variable to values of a register that are never read
  together (an object's routine for `AddObjToGblList` and, further down, a byte). The values written by parts get names
  of their own first (reaching definitions over the function's lines), so that the addresses stay whole.
- **A parameter a caller hands an address keeps its signature**, and its parts are taken at the start of the body.
- **A result pointer that takes a variable holding an address stays whole** (`AddObjToGblList`'s): a split variable
  goes through it joined before the call and parted after it (`passed32`).

What it leaves: joins where a value really is read whole (the animation script's XWA: its command byte and its frame
count are two values, its `AniTimer` store reads both), copy-backs of each part, and temporaries where a call's result
is stored in parts (`split32`).

| | before | batch 8 |
|---|---|---|
| partial writes | 1241 | 59 |
| `u32_values` | 6654 | 6061 |
| `uint32_t` / `uint16_t` / `uint8_t` in the C | 5870 / 6095 / 5145 | 6615 / 10317 / 9360 |
| result pointers (`p_x...`) | 284 | 93 |
| copy-backs | 371 | 622 |
| casts | 7619 | 11529 |
| lines | 59891 | 70254 |
| strict functions (noise_report's own) | 298 of 3306 | 322 of 3306 |

The counts that went up are the price: each part is its own line, and a whole read joins them with casts. The
`uint32_t` count goes up because a join says its width. 1456 variables split (384 kinds), 267 functions' parameters.
A routine is called as many times as before in every function: the pass counts it and stops otherwise (the first
version repeated nine calls, `asJ9_CallCode`'s among them, and neither the compiler nor the structure check says
so). Checked: structure 3117 functions, 0 problems, every planted fault found; code targets 173 of 173, with two
counts moved (an address written by parts is read as no use). Not run alone (4 of 66 when it was cut); in the merge
with batches 12-14 it makes 3 of the 66 differ (`attract`, `boss_2-2`, `objects_3-1`: the player's speed, `PlayerSpeedX`
and `PlayerSpeedY`, from frames 5642, 5172 and 6296), the cause, fixed on 15-12-2026: the pass
masked a value only as far as a C type reaches, so `(uint16_t)(a + b) >> 1` became `(uint16_t)((a + b) >> 1)` and
the sum's bit 16 came into bit 15 (`Obj34_Main`, the spring); other truncations of the kind no scenario reached
(the second boss's `MoveSpeed`), and `ROUTINE(X)` after `routine_refs` taken for a number to split. With batches
12-14: 66 of 66, code targets 173 of 173 (the two counts 1764 and 486). Partial writes 1241 -> 58, values held in
32 bits 5638 -> 3641; the price: lines 59649 -> 67206, casts 7433 -> 11567, copy-backs 371 -> 622.
### Batch 14: the widths (14-12-2026)

`tools/widths.py`, the writer's last pass (after `object_pointers.py`; `ram.c` and `ram_image.c` are left as they are).
A parameter, a result, what a result pointer points at or a local declared `uint32_t` or `uint16_t` takes the width of
min(V, D): V the bits of the values put in it (forward, through calls), D the low bits its reads take (backward). The
variables a caller passes to a result pointer are one storage with it. An emitter's `ignored` takes the width of what
writes it, one for each width. A routine something names without calling it, or that no call reaches, keeps its
signature. Where an operation that was in 32 bits is now in 16 (the Z80's `int`) and the bits read can differ, an
operand is cast back; an unsigned cast to the width its operand now has is dropped. A `bool` reads every bit of what is
put in it: without that rule, 3 of the first 4 scenarios to end differed.

| | before | batch 14 |
|---|---|---|
| `uint32_t` in the C | 5870 | 5415 |
| `uint16_t` | 6095 | 5822 |
| `uint8_t` | 5145 | 5441 |
| values held in 32 bits (`u32_values`) | 6654 | 5632 |
| result pointers `uint32_t *p_` | 284 | 274 |
| casts (the meter's) | 7619 | 7441 |
| functions whose prototype changes | | 84 |

What stays in 32 bits, about 4 in 5 because it is an address or goes with one (the ROM's, the routines', the objects'
as numbers: batches 12 and 13, and the fields `State`, `AniScript`, `LvlData`, `BodyBox`, `AtkBox`); about 1 in 12
is written by parts or holds two values (batch 8); the rest are longs of the game (the score, the clear times, the path
speeds) and the registers the animation interpreter hands around. The struct fields are not narrowed: they are the
records' layout in the Pocket's RAM. Running the pass again after batches 8, 12 and 13 narrows what those free.

### Batches 12, 13 and 14 together (15-12-2026)

The three passes after `object_pointers` (`routine_refs`, `rom_refs`, `widths`), batch 8's `by_part` off: 66 of 66
scenarios (12 and 13 alone, then with 14), code targets 173 of 173, structure 0 problems and every planted fault found
in the merged generation. Against the C of `1e0e237`: `_ADDRESS` 8120 -> 3431 (the routines as numbers), `data_at` 72
-> 1 and `IN_PAGE` 14 -> 0 (the ROM's data by `RomRef`), values held in 32 bits 6654 -> 5638, bus accesses 608 -> 490.
Not done then (the ROM's data as `const` arrays and the routines' pointers inside it: the batch 13 rest, above),
batch 8 (above).

### Batch 14, second round: the widths over the C as it ends (15-12-2026)

`tools/widths.py --final` (`widths.apply(out, ROOT, final=True)`), run again as the very last pass of `write_c`, after
`ram_records`, over the C with its pointers, its arrays and its records. The first run (after `by_part`) is as it was,
byte for byte. What the second one does that the first could not:

- **The structs' fields.** The header's reader did not see a struct whose `{` is on the line after its name, which is
  how `program.h` writes all of them: every `self->Field` was read as 32 bits. They are read now, with `RomRef` and
  `RoutineRef` as field types, and the ROM's reads (`ROM_AT8/16/32`, `ref_read8/16/32`) give their own width.
- **Typed references.** A parameter, a local, a result or a pointee that is 32 bits and holds only ROM references
  (`NAME_ADDRESS`, an element of a `const RomRef` array, a `ref_read32`) or only routines (`ROUTINE(...)`, a `State`
  field) is declared `RomRef` / `RoutineRef` (`program.h` gets `typedef uint32_t RoutineRef;`, or `uint16_t` under
  `NGP_ROUTINE_NUMBERS`). The two classes are a greatest fixpoint (nothing else flows in) proved by a least one (the
  source is there), so a name used for two things stays a `uint32_t`.
- **Casts.** A cast to the type the value already has, or to a wider one in a direct place (an assignment's source, a
  by-value argument, a return) of a value whose bits fit and are not negative, goes; so do the parentheses it held. A
  mask or a truncation stays at the width it cut (batch 8's `(uint16_t)(a + b) >> 1`).
- **Shifts by the width.** `x >> n` of a value of `n` bits or less (or of a variable narrowed to `n` or less: nothing reads
  the bits the narrowing cut, or it would not be narrowed) is written `0u`. They are the 384 MSVC C4333 warnings: 380 a
  value of 8 bits shifted by 8 (the high part of a register that the 8-bit one fills), 3 of 16 bits by 16, 1 in `bios.c`.

| | before | second round |
|---|---|---|
| values held in 32 bits (`u32_values`) | 3542 | 2499 |
| casts (the meter's) | 11467 | 8758 |
| `part_reads` | 115 | 69 |
| C4333 | 384 | 0 |
| `RomRef` / `RoutineRef` locals, params, results, pointees | | 783 + 56 + 5 + 3 / 50 + 3 |

What stays: the casts that join parts (`(uint16_t)(w0 << 8 | a0)`, about 1,250, and `(uint32_t)hi << 16 | lo`, about
1,000) are batch 8's, there because a callee's result pointer or parameter needs the whole; and the `uint32_t` that are
a register chain returned whole, an address that is both a ROM reference and a number, or tied by a result pointer to a
32-bit pointee. Giving every value of a register its own name (`by_part.py`, tried and left out: `build/widths-2/by_part_every_value.diff`)
takes the casts to 8,025 but `u32_values` to 2,636 and the register names from 5,300 to 12,728 (`xwa0_7`...), so it is not
on.

### Batch 13, the rest: the cartridge's data as `const` arrays (15-12-2026)

`tools/rom_arrays.py`, after `widths.apply` and before the facts. It reads `assets/pieces` (`py tools/data_assets.py`
builds it from a previous generation's `table.c` registry); without that folder the pass says so and the TABLEs stay.

- One `const` array per group of pieces, in `rom_data/rom_<theme>.c`: 2988 arrays for 5282 pieces, 1,912,432 bytes.
  A group is a `follows` chain, the pieces a `dist16` spans (the distance has to stay), or the sprites' 64 KB block
  (`ROMBase`, 0xCB34 bytes, the code holes zeroed), so a `ref16` stays a place in that block. A piece alone in its
  group, read only scaled by one width, is typed (`uint16_t`, `uint32_t`, `RomRef`); every other array is `uint8_t`.
- `rom_refs.h`: `#define NAME_ADDRESS ROM_DATA(ARRAY, 0xOFFu, 0xADDRu)`. The PC build keeps the Pocket's address
  (the RAM hash is the same); a build with `NGP_REF_PORT` takes `ROM_REF_IN(array, offset)` from `ref_port.h`.
  `SaveBlock1/2` (the flash save area) stay literal.
- The pointers inside the data (`rom_data.h`): data to data is `ROM_PTR` (a reference to the array), data to code is
  `ROM_CODE` (batch 12's routine number in the port build; 380, `EntryPoint` has none and stays an address), a 2-byte
  link is `ROM_LINK`, a `dist16` is a number.
- The 291 `TABLE8/16/32`: 24 are `NAME[i]` (the index proved inside the table, from literals, masks, shifts, `%` and the
  declared types), 192 are `ROM_AT8/16/32(NAME, i)` (the PC build reads an index past the table from the cartridge, as
  the Pocket's program did: an object of type 0 reads `ObjectPtrList` at `(uint16_t)(-1 * 4)`; a port's is the plain
  index), 67 stay `TABLEn` and are listed in `rom_data/rest.txt` with why: 42 whose offset is not an index scaled by the
  width, 9 of the BIOS's tables, about 12 of tables kept as bytes, 3 others. The 8 `DATAn` are `ref_readN`.
  The 35 registry views of `program.h` (`NAME_data` and its macro) are gone, 9 scalar reads are `NAME[0]`.
- The index of a `ROM_AT` keeps the cast that narrowed the original offset: `(uint16_t)((X) * 4u) / 4u`.

Checks: `tools/check_rom_data.py` builds the PC and the port variants of `rom_data/*.c` and compares: the PC arrays
equal the cartridge but the pad byte after a stretch (197) and the Z80 driver's zeros (1895); 1,892,371 bytes of
non-pointer data are the same in both; the 6534 pointers of the port dump decode to the PC's address. The structure
check (0 problems, every planted fault found) and the 66 scenarios and the probe are in `build/rom-arrays/merge.md`.
`check_code_targets.py` now reads `ROM_DATA(...)` addresses and `ROM_AT(Name, ...)` / `Name[...]` reads: 173 of 173.
Noise: `data_reads` 8 -> 0, casts 11567 -> 11474, clean functions 2562 -> 2564.

### Batch 10, the rest: the RAM's records as C storage (15-12-2026)

`tools/ram_records.py`, the last pass (after `widths`; `--ram-records on|skip|off`), in two layers over the final C.

- **Typing**, as batch 11 does for the objects: a variable, a parameter or a result that is the argument of a record macro
  (`JOYPAD(x)`, `PLANECAM(x)`, `PALSLOT(x)`... the 33 besides `OBJECT`) and is only given a record's address (a constant of
  the RAM, 0, another such variable, a call's result of the same kind, a link field, `such + n`) becomes `struct S *`;
  stepping by a multiple of the record's size is `p + n`; a number made one is `K(number)`, a pointer read as a number
  `rec_addr(p)`. A variable that the C compares with a number that is not an address (`0xFFFF`, the end of a list) stays a
  number: `K(0xFFFF)` is outside the RAM, and `rec_addr` of what `ram_at` gives there is not 0xFFFF. A declared value that is
  the other kind's lifetime's (a register that is a number first and a pointer later) is `= 0` in the pointer, not the
  number converted: a converted value that is not an address is an address outside the RAM, which the check counts.
- **Storage**: the runs in `tools/ram_records.txt` (first name, record, count) that nothing else reaches become
  `struct S NAME_rec[N]` in `ram.c`; the names inside are `AT8/AT16/AT32(NAME_rec, offset)`, a constant of the run is
  `&NAME_rec[i]`, and the macros of the other uses go through `spa_rec(address)`, which looks the run up (`spa_regions` in
  `ram.c`) and gives the RAM's byte (`ram_at`) when it is none: a record's number is still its Pocket address wherever it is
  stored (a link field, `rec_addr`), and `ram_image.c` writes each run back at its address, so the scenarios' hash is the same.
  What stays in the RAM prints its reasons at the generation (`ram_records: NAME stays in the RAM: ...`): reached by address
  at a place the trace calls `bus` (a loop on numbers, a copy), its address is a number in the C (`x = NAME_ADDRESS`), a fill
  reaches it, the number of one of its bytes is in the C, the BIOS area.

Two walks showed what a run must be: the **palettes** (50 slots in one loop over `PalObj_Sprite`, 16+16+16+2, cleared by
count) stay one run, which the bus reaches; and **`LvlObjFlags`**: the level loader's flag pointer is a slot number (up to
255) plus a count (up to 255) from 67E2, so it reads and writes up to 69E0, over `objCnt_*`, the special stage's tiles,
`DecDigits`, the tube's... A 254-flag array as C storage would take those into the C's next variables; it stays in the RAM
with the run that its pointer reaches (the scenario `test_stage1` is the one that sees it: with `SSTiles1_Src` as storage,
`objCnt_Failed` differs from frame 1116 because the pointer reads the RAM's poisoned copy of the tiles' bytes).

### The rest of batches 10, 13 and 15 together (15-12-2026)

`ram_records` (last pass), `rom_arrays` (after `widths`) and `hardware.py`'s rest, merged over 2188a1a: structure 0
problems and every planted fault found, code targets 173 of 173, build with no error, 66 of 66 scenarios in state,
picture and sound. Against 2188a1a: bus accesses in the game's files 88 (the meter now counts only those), `DATAn` 8 -> 0,
the RAM's record reads by number 539 -> 86, RAM names left 356 -> 342, address constants 1540 -> 1527, values held in
32 bits 3639 -> 3542. The cartridge's data is 2988 `const` arrays (`rom_data/`), 380 pointers to code in it as routine
numbers. Not done: 168 records still reached by number (their addresses are numbers in the C: `left_ix =
Plane2_PosX_ADDRESS`), 192 `ROM_AT` reads whose index is not proved inside its table, 67 `TABLEn` left (`rom_data/rest.txt`).
spa-gg's side (its `ref_port.h`, the layout of the arrays in banks, `hardware.h`'s calls, `extract_spa_objects.py`) is the port's.

### The ROM's side: the tables' reads proved or named, the references as data, the structs once (15-12-2026)

Four things over `rom_arrays`, in `build/rom-reads/merge.md` with the numbers.

- **Proofs** (`tools/value_ranges.py`, used by `rom_arrays.py`): an interval analysis over the C itself, not over the
  Pocket's code: the range of every variable, field of a record, global, parameter and result, joined from everything
  that is stored in it (C's promotions and wraps, the guards `if (x < n)` and the casts that narrow, loops widened at
  40/600 steps and the functions run again until their own facts stop moving; 7 sweeps over the program). The functions
  the routine numbers reach by number have unknown parameters. Where the range of an index is inside its table the read
  is `NAME[i]`; where it is not it keeps `ROM_AT8/16/32(NAME, i)` and `rom_data/rest.txt` says why (its range, or that
  it is not known). A record's fields are taken as written before they are read (the objects are recycled, not zeroed):
  `ROM_CHECK_PROVED=1 py tools/rom_arrays.py OUT assets/pieces` writes a variant where each proved read is
  `NAME[ROM_IDX(NAME, i)]`, which notes a read past the array (`ROM_PAST_LOG=file`), so the scenarios can check the proofs.
- **The reads past a table's end that scenarios reach**: `ObjectPtrList[type - 1]` has 7Ah entries and the type is a
  byte. Type 0 reads index 3FFFh, the 4 bytes after the table (the cartridge's 3AF57C: FFF8FFE8h), a reference to nothing,
  through which every read gives 0 (`ngp_read8` of what is not mapped is 0): a type 0 object has a definition of zeros.
  Types 7Bh to FFh read the cartridge's words after the table (indices 7Ah to FEh), and the scenarios reach 18 of them
  (the PC's check variant notes them): of the 133 words, most say an address that is not the cartridge's (a read through
  it is 0), a few say one that is (the indices 184, 191 and 237 give a definition whose flag byte has bit 1 set: such
  an object is made). All of it is `object_def(type)` in `rom_data.h`: inside the table the element, type 0
  `OBJECT_DEF_NONE` (`ObjectDef_None`, 16 zeros), and the rest `ObjectPtrList_Past[index - 7Ah]`, the 133 words as the
  cartridge has them, in `rom_data/rom_extra.c` (`rom_arrays.apply(out, pieces, rom)` reads them from the cartridge).
- **`NAME_ADDRESS` of the ROM** is `ROM_REF(NAME)` in the game's C (1251 uses): the PC's map keeps `rom_refs.h`'s numbers
  (`#define NAME_ADDRESS ROM_DATA(...)`), the port defines `ROM_REF(name)` as what its bank layout needs.
- **The structs once** (`tools/rom_structs.py`, after `rom_arrays`): where a function reads two or more fields of the
  same cartridge struct through the same reference (`ANIWAIT(xix)->Frames`, `->Sprites`), the pointer is taken once
  (`ani_wait = ANIWAIT(xix);`) and the fields are read through it: a banked port maps the bank once.
### Batch 10, the rest: the RAM's addresses out of the game's C as numbers (15-12-2026)

`tools/ram_addresses.py`, between `rom_arrays` and `ram_records`, and a second run of `ram_variables` before
`ram_records.storage`. What it does: the game's `ngp_readN(address)` / `ngp_writeN(address, value)` on the work RAM become
`spa_readN` / `spa_writeN`, the RAM's accessors (`ram.c`): they go a byte at a time and look each byte up where the C keeps
it (`spa_rec`), and take the bus's `ngp_*` for an address that is not the RAM's (the demo's recorder writes to the
cartridge's addresses and nothing changes). A word that straddles two variables, a fill by words (`LoadFontTiles`) and a
walk over a buffer are right by construction. `ref.h`'s `ref_readN` are the same accessors (a reference may point into
the RAM). The objects' addresses given to `OBJECT()` are `ROOT_OBJECT`, `PLAYER_OBJECT` and the others; the stack's
`memory_sp -= 4; ngp_write32(memory_sp, X)` is `stack_push32(X)`; the RAM's addresses left over are `rec_addr(&NAME)`
(the Pocket's address of C's variable, as a number only where one is wanted: a link field, a save-data offset).
The two RAM fill loops (`system.c`, `level.c`) stay as loops, plus a call that clears the variables that are C's.

What stays at its Pocket address, behind `rec_addr`/the accessors: the BIOS's work area (112 names), the objects and the
Pocket-side `Setup*` records, the save data (`SRAMWorkData`, `TrialTimes_*`) and the link buffers (`CommRecvBuf`), and
46 variables a typed pointer steps over (`field`: a pointer that walks leaves its variable's storage, so it stays; the
`BGBorderPal` palette-colour pointer writing past its 2 bytes into `DemoKeys_Delay` is the case that proved it). A run of
records that is C's array has a last element more, so a pointer that steps one past the end is not the next array's first
(`direction`, frame 2094: `Plane2` camera read `PalObj_Sprite_rec`'s end).
Against 4fbfade: `_ADDRESS` of RAM names in the game's files 161 in 42 names -> 0; `ngp_read/write` in the game's files 82
lines -> 2 (the fill loops); bus accesses (meter) 88 -> 12; address constants 1527 -> 1366; RAM names kept 342 -> 316;
the RAM's record reads by number 86 -> 60. Structure 0 problems and every planted fault found, code targets 173 of 173,
build with no error, 66 of 66 scenarios in state, picture and sound.

### RAM addresses, ROM reads, widths 2 and results together (15-12-2026)

The four passes of the fourth round (`ram_addresses`, `value_ranges`/`rom_structs`, `widths` second run, `results` and
`use_names`) merged over 4fbfade, the passes in `typed_stage`: arrays, structs, addresses, records, results, widths 2,
names. Structure 0 problems and every planted fault found, code targets 173 of 173, no C4333, 66 of 66 scenarios.
The merge needed one fix: the second widths run knew a reference to the cartridge only as `NAME_ADDRESS`, and the ROM's
pass now writes `ROM_REF(NAME)` (`widths.py` reads it as a reference: 32-bit values 3079 -> 2533). Against 4fbfade:
address constants 1527 -> 114, bus accesses 88 -> 12, casts 11467 -> 8693, 32-bit values 3542 -> 2533, register names
5300 -> 3405, context registers 250 -> 169, copy-backs 622 -> 589, RAM names left 342 -> 316, ROM struct reads 686 -> 560,
clean functions 77.6% -> 81.7%. Left: the joins batch 8 writes (`w0 << 8 | a0`, about 2250), copy-backs a caller reads,
149 `ROM_AT` and 67 `TABLEn`, and `spa_read`/`spa_write`'s search of the regions by byte (a port's to make fast).

### Batch 8, second round: the cuts of a register by what it costs (15-12-2026)

`tools/by_part.py` cut every register written by parts at every byte boundary of its writes, and joined the parts
again wherever the whole was read (about 1,750 `w0 << 8 | a0` and 1,000 `hi << 16 | lo`). Now the cuts of each group of
variables (the variables that share their parts through a result pointer, as before) are chosen (`choose`): the first
run of the rewriter counts, for each group, which bits its reads take (`Rewriter.reads`), and the pass takes, of the
cuts the writes gave it (8 and 16), the subset that costs least: a read of bits a cut falls inside of is a **join**
(1.0), a part written that the cuts do not bound is a **mask** (0.15, `(x & ~0xFFu) | v`, the C that was there before
the pass), a read of bits that are not whole parts is a cast (0.5), and a 32-bit variable not cut at 16 a **32-bit
value** (6.0: the Z80's two registers, and the count the widths pass keeps). A group written by parts that is read
whole stays one variable; the parts live apart only where each is read alone. A group left with no cuts is not
touched: its lines stay as the writer made them. Tried and left out (`merge.md`): a name for every value of a register
(webs) and cutting the giant groups (644 variables of `xwa0`, joined through the 46 result pointers they share) at
their pointer parameters. What is left is in 32-bit joins (`hi << 16 | lo`: returns, fields, `passed32`) and in the
giant groups: a variable cut as the callee's parameter is cut, because both are one storage. The next step is a
bridge at the call (the callee's parts taken from a variable cut another way), not more cuts in `by_part`.

### Results handed back, the joins, the rest of the RAM and the names together (15-12-2026)

Four passes, each checked alone on 1fca8f3 and then the names again on the other three:

- **Results** (`tools/results.py`, new `tools/pointer_flow.py`): a liveness over the whole program. Each result pointer
  becomes a parameter by value and a field handed back, where the first round could only drop the 12-14 nobody read
  (the register chains are read: DrawAtkBox, DrawHitBoxes). One result comes back as the function's value; two or
  more in a `struct Fn_Result` (139 of them); the animation scripts' family (DoAnimScript, asJ*, as9_*, asCond_*)
  passes its state by value and returns `struct DoAnimScript_Result`. Copy-backs 589 -> 8, result pointers 77 -> 3.
  What is left: CopyNumTiles and CopyNumTilesInv (the Pocket's side), CheckGameReset (called by the hardware) and
  three pointers to `struct Object`. `context_registers` stays at 169: almost all of it is the hardware's side, and
  the rest are passes through the stack, which need the stack modelled in the core. The cost on the Z80 of structs of
  up to 12 fields was not measured: `STRUCT_RETURNS` and `MAX_FIELDS` cut them if spa-gg's bench says they weigh.
- **Joins** (`tools/by_part.py`, the section above): 2756 joins -> 1162.
- **The rest of the RAM** (`tools/ram_variables.py`, `ram_records.py`, `ram_addresses.py`, new `tools/ram_literals.py`
  and its table): names still in the RAM 316 -> 243, the 81 unclassified hex numbers classified, `spa_rec` looks up
  a table by page (at most 7 regions) instead of a linear search. SRAMWorkData stays in the RAM: as a C object the
  scenarios fail from frame 458 (something reaches past its 2,918 bytes; the whole buffer 509A-6679 as one object is
  the next try). What is left of `address_constants` (111) is the cartridge's jump tables, flash blocks and the
  BIOS's and serial port's names, not RAM. A build with `SPA_RAM_GUARD=ON` stops at frame 455 of attract (reads
  0070C3) with 1fca8f3's C too: not looked at yet.
- **Names** (`tools/use_names.py` rewritten, new `tools/local_names.py` and `tools/local_names.txt`): each register
  split into its values where they do not meet, each value named after what is done with it, constants written where
  they are used and flags kept as the condition. The table (3163 lines) holds the names the local worker proposed,
  keyed by function, variable, value and a fingerprint of the lines: a line that no longer matches is dropped and
  listed, never applied to another value. Its check proves the form and that the words come from the function, not
  that a name is right; most of those looked at are fair, some are weak. `check_code_targets` counts a routine
  written straight into an argument (`AddObjToGblList(ROUTINE(X))`), which the results and the names now produce.

Checked on the generation of the four together (the names session's run, and the same C byte for byte generated in
the main tree): structure 0 problems and every planted fault found, code targets 173 of 173, the build with no errors
(the 3 C4305 of before), 66 of 66 scenarios the same in state, picture and sound. The meter, 1fca8f3 -> this:
register names 3405 -> 367, flag names 672 -> 57, temp names 119 -> 11, copy-backs 589 -> 8, result pointers
77 -> 3, 32-bit values 2533 -> 2281, casts 8693 -> 7885, RAM variables 316 -> 243, strict functions 38.7% -> 81.8%.
Up: `partial_writes` 58 -> 162 (the masks of the groups by_part leaves whole) and `wide_access` 118 -> 132, neither
from the names.

### The C a banked port's SDCC takes as it comes (16-12-2026)

spa-gg (the Game Gear's port, SDCC 4.5 on the Z80) rewrote spa's C with its own `tools/extract_spa_objects.py` to get
past what SDCC does not take. The generator now writes that form for both builds, last of all (after the names, so no
pass sees another form and `tools/local_names.txt`'s lines still match):

- **No compound literal** (`return (struct K){a, b};`, 348 ways out): each member is written apart.
- **The structs handed back through a pointer the caller gives** (`results.STRUCT_RESULTS = "out"`, the default):
  `void F(struct K *result_out, ...)`, each way out `result_out->a = a; ...`, the caller `F(&r, ...)` where it had
  `r = F(...)` (3,667 calls) and a tail `G(result_out, x); return;` (187). SDCC 4.5's `__banked` functions read the
  hidden pointer of a struct they return 3 bytes off (spa-gg's "paused" every frame), and it stops (an ICE) on
  `return g(x);` with g returning a struct. `"value"` keeps the struct returned, built in a local `struct K result;`.
  One form for both: the PC's C reads as well (219 lines shorter than the value form) and the scenarios are the same.
- **The members named after a register get a name** where every way out hands back a local or parameter of one name
  (61 of 146: `asJA_CondJump_Result`'s `wa0` is `ani_speed`, `GetCollDataPtr_Result`'s `xix` `pixel_index`); before, the
  compound literal hid them from the meter, and written member by member they would have counted as register names.
- **The code table's calls** (`call_XXXXXX`, 185, ~4.6 KB) in a file of their own, `table_calls.c`, not static, their
  prototypes in program.h: a banked port places them as it does the routines (spa-gg's fixed bank had no room for
  them in table.c). The check tools that read "every .c but table.c" as the program's functions leave it out too.
- **The arrays of a struct declared before the struct** (the RAM's records, `extern struct X name[N];`) at the end of
  program.h: an array of an incomplete type is not C (MSVC takes it, clang does not, and spa-gg's `static __at`
  placement of them needs the type). They were also inside the `#else` of `#ifdef NGP_ROUTINE_NUMBERS` (ram_records
  puts its block before the header's first `#endif`, which is that block's), as `ram_addresses`' stack helpers and
  object macros still are.

What a port still replaces (and the generator does not try): `obj_none` (the PC's 64 KB, a place for each value that is
no RAM address, exact; spa-gg's two records), `object_def` (the PC reads its arrays, spa-gg the cartridge by address),
and table.c's `game_tables` registry and `*_data` pointers (the PC's runtime loads the tables by name, and
`tools/data_assets.py` reads the registry from table.c; spa-gg reads the ROM by address).

### Batch 8, third round: a bridge at the call (16-12-2026)

A caller's variable handed to a callee's result pointer was one storage with it: `by_part` joined both into one group,
and the group took one set of cuts, so one routine that wrote a byte of `xbc0` cut the register for the 249 variables
its group held, and a register read whole in one function was joined there because another function read its bytes.
Now `tools/by_part.py` keeps two unions: the storage (`wide`, every caller's variable and every pointer it is handed
to, as before) and the groups that really have to be cut alike (`groups`: only where the call cannot have a bridge).
Where the cuts of the two sides differ, the call has a **bridge** (`Rewriter.bridge`): a variable for each part the
callee takes (`passed_a0`, `passed_qwa0`...), filled from the caller's bits before the line where the callee may read
them, `&passed_...` handed, and the caller's variable written from the ones the callee may write after it. What the
callee may read and write through a pointer is worked out over the whole program (`pointer_bits`: a partial write
reads the bits it keeps, a pointer handed on reads and writes what the next one does, anything else reads and writes
every bit); a part the callee only writes is handed `0u`, and a whole local nothing reads after the call is not
written back (`dead_after`, a liveness over the function's lines; a local whose address goes anywhere but a call's
argument is never dead). A call can have a bridge only where it can stand around it: a statement, a return or an
`if`, the only call of the line that hands pointers, not under `&&`, `||` or `?:`, and the variable named nowhere else
in the line (`bridgeable`); elsewhere the two sides stay one group.

The choice of the cuts (`apply`) starts where batch 8 left it, so that nothing gets worse by the model: first each
storage as one, as before (the same C byte for byte with `BRIDGE = None`); then each group alone, one at a time
(`SWEEPS` over the groups, `ROUNDS` with a count of the reads between them), takes the subset of its cuts where its
own cost and the cost of its bridges together come down (`bridge_cost`: a part of the callee's that a cut of the
caller's falls inside is a join, one that is not whole parts a cast, a part of the caller's written back from two of
the callee's a join, from part of it a mask, and `BRIDGE` for the bridge's own lines). In this stage a join costs one
for each cut inside the bits read (`(uint32_t)q << 16 | (uint16_t)(w << 8 | a)` is two), which batch 8's choice
counted as one. Two kinds of slots that batch 8 never cut are candidates now, both with the cuts their callers'
storages have and no cost for their own 32 bits (the function reads them whole, cut or not; the cut pays only where
its callers hold the value by parts):

- **the pointers kept whole because a caller hands them an address** (`barrier_parameters`), where every call of
  them can have a bridge: `LoadSoundGroup`, `IsPlrAttacking`, `Plr_TakeHit`, `CheckCollision` and `DrawBodyBox`'s
  are cut at 16 now, and the 44 `passed32 = (uint32_t)qwa0 << 16 | wa0;` before `LoadSoundGroup` are gone; the rest
  (`AddObjToGblList`, `CopyTileMapBlk`, `PrintText`...) stay whole, because their callers hold the address whole;
- **the parameters by value** that callers hand a variable they hold by parts (`value_cost`): 33 functions take the
  halves now (`PlaceShot(offset_x_lo, offset_x_hi, ...)`, `ScatterRings(wa0, qwa0, ...)`, the objects' `bc0, qbc0`),
  where the join moved from each call into the function once, or went.

Tried and left out: groups taking back a cut their storage left out (`ADD_CUTS`: 28 masks fewer, but 29 16-bit and 18
32-bit joins more and the casts the same), and letting a parameter by value that its own writes already cut be
chosen by its callers too (its callers hold it whole more often than by parts; measured before a join was counted
once per cut: 32-bit joins 964 -> 990, `partial_writes` 162 -> 176, casts 7885 -> 7421).

The meter, 2adc6ad -> this: 32-bit joins (`<< 16 |`) 964 -> 777, 16-bit joins (`<< 8 |`) 198 -> 133, 32-bit values
2281 -> 2184, casts 7885 -> 7439, lines 64551 -> 64276; `partial_writes` stays 162: the masks left are in groups
that are read whole and that no call ties to another (each alone already costs least with them, by the model), and
taking cuts back for them is the `ADD_CUTS` above. Up: flag names 57 -> 81 and register names 367 -> 369, which are
the names table's (`tools/local_names.txt`): 142 of its lines no longer match the lines of the functions this changes
(`LoadSoundGroup`'s callers, `Plr_TakeHit`'s `carry`, which was `was_hit`...) and are left out, as the names pass
does by design; a round of the names over the merged C gives them back. Checked on a full generation of this tree:
structure 3117 functions, 0 problems, every planted fault found; code targets 173 of 173; the build with no errors (the
3 C4305 of before); 66 of 66 scenarios the same in state, picture and sound.

### The rest of the RAM: the guard, the save data's buffer, the wide accesses (16-12-2026)

Round 6's RAM piece (`build/ram-sram/merge.md` has the numbers).

- **The guard runs again.** A build with `SPA_RAM_GUARD=ON` stopped in frame 455 of `attract` on a read of 0070C3:
  WaitForZ80Tick reads the Z80 driver's timer byte (`Z80LastTmrVal`, the Z80's RAM) through `RAMBYTE(ram_byte)`, a
  record of the work RAM. Without the guard the read lands right, because the board keeps the Z80's RAM after the work
  RAM as the bus does; the guard closes everything outside 4000-6FFF. `tools/hardware.py` rewrites it as a read of the
  bus, `ngp_read8(ram_byte)`, as it did WriteZ80CmdWait's read of the command counter; WaitForZ80Tick is the Pocket
  side's, whose functions the pass left alone, and its rewrites are now made there too (only those). With it the
  guard's build runs all 66 scenarios with no stop (`run_scenarios.py` reads its log's "none, with the guard" as 0).
- **`SRAMWorkData` is C's**: one array of 4512 bytes, 509A-6239 (`SRAMWorkData_rec`), the game's work buffer and not
  only the save data. The census of 13-12 says who reaches past the old 2918 bytes: the save data and its checksum go to
  5C79 and the flash write takes 0C00h bytes (to 5C99); the level's bitmap of the cells gone (rows of `FGGoneRowLen`
  bytes from 509A) reaches 6211 in the scenarios. Everything up to the font's table (623A) is one object; the BIOS's
  `Setup*` names (5C00-5E06), which the C does not use, are inside it. ClearLevelRAM's fill (509A-6679) clears it. The
  two Pocket-side readers of the work copy read it where the C keeps it: the flash write already by `ref_read8`, and the
  checksum (CalcSRAMChkSum) now by `ref_read8` too instead of `save_read` (its rule is out of `hardware.py`), which takes
  the bus for the flash's blocks. `FontTileTable` stays in the RAM (the Pocket's side reads it by address).
- **The wide accesses as fields** (132 -> 47): where a family reads a field at two widths or a part of it alone, the part
  has a name of its own in `symbols.txt`: an overlay at the same offset (the low byte with a role of its own: `WaitOrPose`,
  `LookTmr`, `BobPhase`...) or a part inside the field (the whole part of an 8.8 word, a record's bytes: `DropYpx`,
  `TubeAnglePx`, `Phase`, `Reel2Strip`, `Trail0Y`...), and the view holds both in a union. The core's `scoped_field` takes
  the narrowest field that holds an offset (it took the first declared), so a part inside a wider field is found. 26
  lines; `part_reads` 69 -> 7 and 83 casts fewer come with them. What is left is listed in the merge notes: indexes into
  an object by a computed offset, Obj3F's two roles at two alignments, the original's own wide reads of byte fields, the
  Object's 8.8 speeds written by byte, and records other than Object.
- **`address_constants` 111**: none is RAM in the game's files. 68 are table.c's BIOS vectors and calls by name, 17 the
  reports of a jump out of the animation scripts' tables (`ngp_invalid_jump(target + AniScriptJmpTbl_ADDRESS)`), 6 the
  flash's two save blocks, 20 the Pocket side's (the serial port's buffers and code, the BIOS's stack and cold start, the
  flash code it copies, the sprite table and the window the hardware's jobs copy from).

### The passes through the stack, modelled in the core (16-12-2026)

`tools/core`'s `decompiler/stack.py` (0.3.0): `slots()` and `analyse()` take the stack pointer a function starts at, and
`handed_starts()` finds, by a fixpoint over the tail calls made with values still pushed, each target's start and the
functions that share one frame (refusing what it cannot prove); `pass_slots()` turns the places handed over into
registers the frontend reserves, so the data flow makes them parameters or drops them where nobody reads them. The
root's glue is `handed_over()` and `STACK_PASSES` in `decompile_program.py`. What it found: Timer0Int and its 11
callbacks (the XWA it saves is dead), PrintNum_Digit -> Do8x8/Do16x8 -> Next (`pushed_dest_lo`, `pushed_digits`),
SSTube_LdTiles1/2 -> CopyTile (`pushed_cursor`, `pushed2`), Bios_IdFlash/IdFlash2 -> IdFlash2B (dead saves); Bios_SysCallInt
stays in memory (it pushes the return address of the BIOS's routine). Of the 169 `context_registers`, 55 were stack
passes and are gone; 108 are the hardware's side and stay (33 `memory_sp`, the CPU's own stack in EntryPoint,
CheckGameReset, KilledObjState, PowerInt, SysCallInt and the push/pop helpers; 74 `sr_rest`, the interrupt level, the
bank and EI/DI; table.c's declarations); 6 are Boss5's PUSH F/POP F (the console's lift keeps F's bits 3 and 5). None
of the 48 `stack_names` was a pass between functions: `use_names` names 29 of a function's own slots `saved_*`/`pushed_*`.
Exact liveness at the interrupt points also drops results nobody read (`SetPaletteList(xwa0, xix, &ignored)` ->
`SetPaletteList(xbc0, xix)`), and by_part then cuts some BC groups at 8 (61 prototypes `uint16_t bc0` -> `c0, b0`):
that is the +8 `partial_writes` of the round (`build/stack/merge.md`).

### The sixth round together (16-12-2026)

Four pieces, each checked alone on 2adc6ad in its worktree (`build/{gg-form,bridge,stack,ram-sram}/merge.md`), applied
together with `git apply --3way` (only this file conflicted: the four sections kept). The names table was then filled
again: the four pieces changed the lines of 213 named values (left out by design). `local_names.py dump`/`merge` must
see the text the names pass sees in a full generation, which since gg-form is not the generated C (the form is written
after the names): `build/round6/gen_nonames.py` generates with `NAMES = False` and the three `form` steps skipped. The
worker named the values of the 78 functions concerned (11 answers refused by the check); the table keeps every old
line that still matches and takes a new one only for a value with none: 3160 - 213 + 114 - 3 (a name twice in one
function) = 3058 lines, 0 left out.

Checked on the generation of the four together (`build/round6/check.sh`): structure 0 problems over 3117 functions and
every planted fault found (condition 2320/2320, statement 3812/3812, cases 131/131, end 3947/3947), 0 lines re-keyed,
code targets 173 of 173, the MSVC build with no errors (the 3 C4305 of before), 66 of 66 scenarios the same in state,
picture and sound. The meter, 2adc6ad -> this: joins `<< 16 |` 964 -> 768, `<< 8 |` 198 -> 131, casts 7885 -> 7298,
`u32_values` 2281 -> 2193, `context_registers` 169 -> 114, `stack_names` 48 -> 17, `wide_access` 132 -> 47, `part_reads`
69 -> 7, `ram_variables` 243 -> 209, register names 367 -> 251, flag names 57 -> 54, clean functions 828 -> 870, strict
functions 81.8% -> 82.6%. Up: `partial_writes` 162 -> 170 (the stack's BC cuts, above) and lines 64551 -> 65588 (the
structs handed back member by member). Left: `address_constants` 111 (none is RAM), 47 wide accesses, the masks of the
groups read whole, the 108 hardware-side context registers; spa-gg has to follow the prototypes of
`build/{gg-form,bridge,stack}/prototypes.txt` and drop its extractor's `out_pointers()`.

### Batch 14, third round: the casts C's conversions make say nothing (16-12-2026)

A new pass, `tools/plain_casts.py`, runs as the very last step of `write_c`, after the names and the form
(`results.finish`, `calls_apart`, `records_after_structs`). `PLAIN_CASTS = True` in `decompile_program.py`;
`--no-plain-casts` leaves it out. It changes no name and no line of a named value (the names table's fingerprints do
not see casts or types).

- **What a cast is.** A cast `(T)e` goes when the program without it is the same on both compilers the C is for: the
  PC's (an `int` of 32 bits) and the Game Gear's SDCC (an `int` of 16, a `long` of 32). The pass walks from the cast up
  to where its value ends, in one of two states: `VALUE` (e's value fits T, only the type changes) or `LOW n` (only the
  low n bits are the same: through `+ - * & | ^ ~`, unary minus and the left side of `<<`), up to a cast to n bits or
  fewer, or a variable, a field, an argument of the program's own function or a result of n bits or fewer.
- **The rules that keep it safe.** An operation whose type changes may not overflow a signed type (C does not say what
  that gives); a shift's count stays below the width of its left side's new type; an operation worked out in fewer
  bits on the Z80 keeps only those bits (`LOW n` is cut to the width of the operation's new type). A comparison is the
  same only where both sides convert to the same type as before. A value put somewhere is compared with what that place
  took before, in the type it had before (not its new one).
- **Where nothing goes.** Nothing is touched in an argument of a macro or of the runtime (the PC's prototypes are taken
  as the contract on both), in a test of a value cut to fewer bits, in the new part of a partial write
  (`(x & ~0xFFFFu) | (uint16_t)(x + 1u)`: the cast says which part it is), in a switch's value (its default's
  `ngp_invalid_jump(value + base)` writes it the same, and `check_code_targets` reads them together), or where a type is
  not known. A cast of a
  number is written as the number it gives: `(uint16_t)0x2200FFFEu` is `0xFFFEu`.
- **The declarations.** The locals, the parameters and results of the program's functions and the members of the
  `*_Result` structs are declared at the width and sign of what is put in them, as a greatest fixpoint per type
  (narrowest first: `int8_t`, `uint8_t`, `int16_t`, `uint16_t`): every place that may take the type takes it, and those
  whose writes do not fit, or whose reads would not give the same program, go back until none does. A variable
  shifted right by its new width or more (`write_cmd >> 8`) keeps the old one: the value is the same 0, but MSVC warns
  (C4333). Signed only where a
  value put in it can be negative (else a `uint8_t` would become an `int8_t` for nothing). Functions and structs that
  the hand-written C names stay as they are. A local that changes type moves into the function's declaration of its new
  type. Then the casts run again over the new types.
- **The check.** `tools/check_casts.py BEFORE AFTER` pairs the statements of each function (initialisers by name) and
  works out every statement whose text or whose places' types differ with random values (the edges and random 32-bit
  ones), by C's rules on both compilers, and compares what each hands on: the value stored, converted to where it goes,
  a test's truth, the arguments, the indices, the results; a signed overflow or a too wide shift in the new one only is
  a difference. It found three errors of the first versions before any scenario ran: `(uint32_t)v * (int16_t)0x600u`
  without the cast is a 16-bit product on the Z80; `(int32_t)` dropped in a comparison whose sides then convert to
  `unsigned`; and a `uint8_t` that went to a `uint32_t` parameter with zeros, taken for an `int8_t` going to an `int8_t`
  one once the parameter had been narrowed.
- `tools/cast_census.py OUT` sorts every cast by where it is (operand, comparison, store, argument, shift, pointer,
  chained, split) and what it does (narrows, widens, changes the sign, the same type), with those the pass would call
  redundant.

| | before | after |
|---|---|---|
| casts (the meter's) | 7298 | 3911 |
| `u32_values` | 2193 | 2095 |
| lines | 65588 | 65790 |
| strict functions | 826 | 827 |

The pass drops 3362 casts and cuts 25 numbers; it narrows 802 locals (440 `uint16_t` -> `int16_t`, 264 -> `uint8_t`,
92 `uint32_t` -> 8 or 16 bits), 45 parameters, 1 result and 9 `*_Result` members (the prototypes spa-gg has to follow:
`build/r7-widths/prototypes.txt`). The lines grow by 202: a local whose new type the function had no declaration of
gets one.

What is left (cast_census): the joins `(uint32_t)hi << 16 | lo` (835, and about 214 more of a 32-bit value) are batch
8's; the sign of a comparison or a shift (`(int16_t)x < y`, about 570) and the cuts a comparison reads
(`(uint8_t)(a + b) < c`, about 500) are what the original does; the cuts inside an expression (`(uint8_t)x * 3u`,
about 580) are the width the original works out; the casts of a macro's or the runtime's value (`tl_lifted_div16`,
`ROM_REF`: the type is the port's or hidden in the macro) stay. `u32_values` stays far from 1,500: of the 2,095, the writes are
32 bits for real: copies between `uint32_t` values (405), the `.ret` of functions that hand back a whole register (275),
joins `hi << 16 | lo` (138), sums of addresses (117), ROM and RAM addresses, routines: batch 8's register chains.

### Round 7, the data read as structs (16-12-2026)

`tools/rom_walks.py`, a pass after the names (`use_names` works its names out over the lines as the passes before
wrote them, so it runs on the C it was made for; with the walks before it, 38 register names came back) and before
the form steps. It first writes `rom_structs`' pointers back as the reads they were made of, then reads each walk
through one pointer a record, then runs `rom_structs` again:

- **A walk**: in one block, a local reference that is only stepped by constants (`src += 4u`, `dac_setup++`) or
  copied (`rom_word = src`) between reads of the same struct is one place plus a known number of bytes at each read.
  The reads of one place are one record: its pointer is taken once before the first of them and each read is its
  field (`dac_setup_2->TrdcAnd` for `DACSETUP(dac_setup - 0x2u)->TrdcAnd` after two steps). A label (`case`) or any
  other change of the reference ends the walk. 54 walks, 143 reads.
- **Never two records through one pointer.** The cartridge's data is in pieces, and the C finds the piece of an
  address (`data_at`); a pointer into one piece does not reach the next. The first try read a walk's rows through one
  pointer (`ani_copy[1].Cmd` for the command after an `AniCopy`), and special_ring differed from frame 1462: the
  signpost's script went on into the next piece (after a label), `asJ7_Copy4` read the bytes after its own piece, and
  the signpost never set `FrontShown`. Each row is looked up again at its own address, as before.
- **A table's row**: where the reference is set to `ROM_REF(Table) + offset` and the offset is a whole number of rows
  whatever its value (`X * size`, `X << k`, or that cut to a width the size divides), the row is
  `ROM_ROW(VIEW, Table, index)` (rom_data.h: `VIEW(ROM_REF(Table) + index * sizeof(struct))`, the same address in 32
  bits, looked up as before), taken right after the reference is set: `hud_func = ROM_ROW(HUDFUNC, GMode_HUDFuncs,
  (int8_t)(game_mode << 3) / 8)`. The offset is not of the reference itself, and calls in it are only reads
  (`SAME_CALLS`). Where the reference is still read after (passed on, say), the row is read through it instead
  (`PALENTRY(pal_entry)`): the index is not worked out a second time. 10.
- **The RAM's records** by address, `OBJECT(obj_anim - 0x1Eu)`, are read the same way where the same place is read
  again: one `struct Object *` taken once.
- The steps, copies and assignments (with only reads in them) of a walk's reference that nothing reads afterwards go
  (a read after them in the block, after the statements around them, or anywhere in a loop around them keeps them:
  31), and so do the locals nothing uses any more (18).
- `table_calls.c`'s 185 calls are named after the routine they call (`call_Gbl_WaitSignal`, was `call_23AE9A`).
- `check_code_targets.py`: a table's name is the first of its patterns that names a datum (a pointer's row,
  `script_byte_2[1]`, came before `ROM_AT32(SSCmdTable, ...)` and hid it).

Meter, e694a62 -> this: `rom_struct_reads` 558 -> 498, `ram_struct_reads` 59 -> 35, `address_names` 185 -> 0,
`page_links` 96 -> 96, `casts` 7298 -> 7298. What is left of the 498: conversions of a reference the code holds as a
4-byte number in the RAM (`self->LvlData`, read in place or once into a local) or gets from its caller, once per
function or per turn of a loop that walks a stream (the animation and special stage scripts, the text, the scroll
bands), each command of a stream read at its own address; reads of a one-field view (`ROMBYTE(x)->Value`,
`ROMWORD`...) of such a stream; tables whose offset is not a whole number of rows whatever its value (a byte that
indexes 4-byte rows, `(int16_t)(CurLevel * 0xEu)`); and the `<< 16 |` joins. None of these is offset arithmetic
inside a record. Taking them down needs the references typed where they are stored (RAM fields and parameters as a
handle per struct) or the streams' loops written over an index: both change the prototypes spa-gg ports, and the
first how the RAM is laid out. The 96 page links are the 16-bit moves inside a register's 64 KB page (`LINKED(dest,
...)` over the video RAM and the work RAM, `ref_step`): writing them as plain 16-bit values needs the value ranges to
prove the page is 0 in a port too (`obj_addr` is the port's), not done.

Not done: the cartridge's tables as `const struct X Table[N]` arrays. The data stays in `rom_data`'s pieces, found by
address, with the pointers inside written as `ROM_PTR`; a typed array per table would have to hold what the game
reads past a table's end (the next piece) the same way.

What spa-gg has to follow: `ROM_ROW(VIEW, Table, index)` (a `VIEW(...)` call, one record), `struct Object *` locals
taken once over `OBJECT(...)`, and the names of `table_calls.c`'s functions.

### The functions that go on into the next one, and the jumps the C checks (16-12-2026)

Round 7's piece on the functions' bounds. The meter's `chained_functions` (853 of 3323) counted every function
whose last statement calls the function at the next address. A census of the 853, by why the next one (B) is an
entry of the program's analysis (`tlcs900/analysis.py`: symbols.txt's functions, every call's target, every
target of a jump through a register), found the pieces already in the form the game's code has:

| why B is a function of its own | functions | the C |
|---|---|---|
| a routine the object loop calls (an object's state) | 709 | A sets `self->State = ROUTINE(B)` and runs B at once (684 with the store the statement before); from the next frame on the object loop calls B |
| other functions jump to it (93), call it (26) or reach it through a register (8) | 127 | a shared tail, or an entry in the middle: one function, which A hands its values to (`DrawMapRowBtm` -> `DrawMapRow(column, map_row, ...)`) |
| A calls it, and its last use is the code running on into it | 16 | A's own helper (`InitAllJoypads` -> `InitJoypad` twice) |
| nothing: a name of symbols.txt on code A runs on into | 1 | `r12_Menu_Cursor`, now code of `r12_Menu_Retry` |

Copying B's code into A would not make the 709 or the 127 the game's own functions: B is still a routine, or
still reached from elsewhere, and A would have its copy. So the meter now tells them apart (noise_report.py
0.1.7): `chained_all` is the old count, `state_runs` the functions whose next one is a routine the program reaches
by address (program.h's `NAME_ROUTINE` enum, tools/routine_refs.py), `shared_entries` those whose next one other
functions name, and `chained_functions` the rest. The first two are the original's own, and accepted. The next function
is the next of symbols.txt's that the C has (a name that only labels code is none). On this round's C the meter
has 852 in all: 716 state runs, 119 shared entries and 17 left; its rule is the C's (the routines of the enum,
and the names in the other functions' code), and 7 of the census's 127 are routines of the enum too (script
commands, a callback).

`decompile_program.py` makes no function of a name of symbols.txt that only labels code (`label_entries`): no
instruction calls it or jumps to it through a register, and the one way into it is the instruction before it, of
the function before, running on into it. In this program that is `r12_Menu_Cursor` (Valley Bell's
`sub_3D6365`, which nothing calls). A name some jump reaches stays a function: `LoadLevelCS`, which
`Game_LoadLvl` jumps to in another part of the program, and `Bios_DIPowerOff`, which `Bios_PowerInt` jumps to
from three places, both were labels by a rule that took any way in from one function, and both read better as
functions.

The 17 `chained_functions` left are the original's helpers, each checked: 15 that A calls more than once, the
last call being the code running on into it (`ResetCameras` -> `ResetPlaneCam`, `PrintBCDNum` -> `PrintBCDDigit`,
`SomePlrCollChk` -> `Plr_GetTileRing` four times, and now `r12_Menu_Retry` -> `r12_Menu_GoAct`, which the merged
label's code ends in), and 2 that A calls once with a `CALR` and then a `RET`, the
routine being only the next one in the program (`UpdBossTileMap` -> `DrawBossTileMap`, `Obj4A_DrawHold` ->
`Obj4A_HoldPlr`): there is no running on into them at all. None is a piece to merge.

`invalid_jump` (69) is two things, each site listed in build/r7-chained/invalid_jump_sites.md:

- 63 defaults of a switch over the targets of a jump or a call through a register (CHECKED_JUMPS): the original
  goes wherever the value says; the C runs the targets the static analysis found and stops on any other. 17 are
  the animation scripts' jump table (16 commands that go on to the next one, and asCondJump), 1 the scripts'
  asCall, 30 a table read by an index (26 with no bound in the code: a byte of a script, of the object's
  definition or of its record, or a level's number; 4 bounded by the code, CheckPauseBtn's two, ShowHUD_2's and
  StartActClear's, whose table is the cartridge's data), 4 a routine in a field of the running object (the HUD's
  two, GenericObjLoop's, BossEscapeEnd's), 2 a routine in a variable (Timer0Int's, CopyFontTile's), 1 the BIOS's
  table of system calls, and 8 the BIOS's handlers through the vectors the game writes in the RAM. None of them
  is closed by the code alone: the index or the value comes from the data, or from RAM the analysis follows the
  stores of but not that one was made before the jump (a vector before the game writes it, a field of a new
  object). The constants' jumps (CONSTANT_JUMPS) are closed already: no default.
- 6 ways the program never takes, which the C has no code for, each with its reason in
  tools/code_targets_accepted.txt's "places with no target" (read from the listing and the BIOS, apart from the
  generator): the BIOS's cold start, with the watchdog mode's bit 4 clear (the C only writes 14h and F0h there);
  the way out when PowerState is not 5AA5h, twice (nothing in the C writes PowerState); the two hooks at 3FFF00
  and 3FFF20, with CCh at 9FFFF7 or 33h at 9FFFF8, in a second flash chip this cartridge does not have; and
  VBlankInt's call through `VBlankCallback`, which is 0 (only `SetVBlankCallbk`, which nothing calls, puts
  anything else there: NO_TARGET). The cold start and the two ways out are POWER_STOPS; the C stops if it gets
  to any of the six.

### Batch 8, fourth round: the registers' cuts by cause (16-12-2026)

A census of the 768 32-bit joins (`(uint32_t)hi << 16 | lo`) and the 170 partial writes of e694a62, before changing
anything (`build/r7-joins/census/`):

- **Where the joins come from.** All of them are `by_part`'s: the C right after the pass has the 768 and 131 the meter
  counts, and no later pass adds or removes one. By the line they are in (763 of them match the census's pattern): 189 stores into 32-bit fields
  (`self->PosX = (uint32_t)qwa0 << 16 | claw_x`), 131 call arguments, 117 `split32 = ...` temporaries, 83 conditions,
  71 `passed32` fills before a call that keeps its pointer whole, 71 assignments, 64 returns.
- **What the joined value is** (the local worker read each of the 320 functions with a join, one answer per join with
  a check of the form; a draft, spot-checked by hand): 595 one number the program uses whole (16.16 positions and
  speeds, addresses, ROM references, counters), 133 two values that travel in one register (an X and a Y, a sprite's
  attribute byte and its palette), 40 an upper half the function never sets, passed through to a call or a result.
- **Why a number used whole is cut.** By `by_part`'s own count (`choose`'s reads, group by group), 163 groups cut at 16
  read their upper half only together with the lower one: 286 joins. They are cut because a write replaces only the
  lower half (the TLCS-900's `LD WA,...` keeps QWA), so the value read whole is made of two writes. Declared whole, each
  of those writes is a mask (`x = (x & ~0xFFFFu) | v`): 181 of them, and `u32_values` up by the variables. The cost
  model already weighs exactly this (`WIDE`), and moving the weight moves the noise from one count to the other
  without taking any away (measured after the two changes below, `by_part`'s output alone): `WIDE` 6 (as is) 675
  joins and 160 masks, 3: 604 and 225, 2: 595 and 261; round 1's `WIDE` 1, before them: 701 and 366, `u32_values`
  +289. A constant upper half (the cut kept for a value whose upper part is always 0) is 1 join, and a parameter
  every caller hands 0 is 12: not worth a pass.
- **Round 6's `c0, b0`.** The 61 BC parameters it split into bytes are whole again at e694a62 (the merge's own
  generation): only `PushPlrOutOfBox` and `SSTube_PutTMap` take `uint8_t c0, uint8_t b0`. Every caller of
  `PushPlrOutOfBox` hands `b0` the number 0 and `c0` a byte (a mask and a zero: two values, the cut is right);
  `SSTube_PutTMap`'s two callers hand both halves of one variable, and its cut comes from its own byte writes
  (left as it is: a parameter cut by its own writes is not chosen by its callers, which round 6 measured as worse).

Two changes in `tools/by_part.py`, each taking joins away without adding masks:

- **A read through a pointer reads only the bits it uses** (`READ_BITS`, `demanded`, `tops`): `pointer_bits` took any
  read of `*p` as a read of every bit, so `uint8_t angle = (uint8_t)*p_xwa0;` (`DoSineLookup`) asked its callers for
  the whole register. Now the bits a read takes go down the expression (casts, `&` by a number, shifts, `+ - *` for
  their low bits, the width of the variable a value goes into) and up through pointers handed on, as before. The
  bridges use it, and so does a pointer kept whole because a caller hands it an address: `through` fills its temporary
  with only the parts the callee may read (and those it writes in part), and writes back only the parts it may write.
  The `passed32` joins go 71 -> 26: before `DoSineLookup` and `CopyTileMapBlk`,
  `passed32 = (uint32_t)qwa0 << 16 | wa0;` is `passed32 = wa0;` now.
- **The parts of one value written each with its own C** (`PART_OPS`, `bitwise`): a variable cut in parts and written
  with one value went through `split32` whenever the value was more than a variable, so
  `split32 = (((uint32_t)qwa0 << 16 | max_fall) & 0xFF00FFFFu) | 0x180000u; shot_spd_grav = split32; qwa0 = split32 >> 16;`
  joined the halves to take them apart again. Where at most one part's C is more than variables and numbers under the
  bitwise operators (so no work is done twice), each part is written alone: `shot_spd_grav = max_fall;
  qwa0 = (qwa0 & 0xFF00u) | 0x18u;`. `split32 =` lines 946 -> 619.

Tried and left out: a cut at 24 as well as 8 and 16 (the bank bytes, `(x & ~0xFF0000u) | 0x180000u`): 16-bit joins
131 -> 106 alone, but with the two changes above it adds 4 32-bit joins and 2 16-bit ones and 6 masks; and the weights,
above.

What is left, and why: the joins of numbers used whole whose lower half is written alone (the 286 above and their
like in the groups whose halves are also read apart), which are as many masks if declared whole. Neither target
(32-bit joins under 400, partial writes under 100) can be reached by the cuts: they are the same writes seen from
the two sides. What would take both away is a way of writing a register's half that is neither a join nor a mask:
for the 16.16 numbers, a struct or union with the integer and the fraction (`pos.whole`, `pos.part.hi`), which both
compilers lay out alike (little endian). That is a change of how the C holds values, not of the cuts, and is left to
decide.

The 8 copy-backs and 3 result pointers are not the cuts': `CopyNumTiles` and `CopyNumTilesInv` are reached by address
(`FontCopyFunc`), so `results.py` keeps their signature (2 pointers `p_src`, 5 copy-backs); `CheckGameReset` is in
`pointer_flow.EXTERNAL` (the third pointer); the other 3 copy-backs hand back a `struct Object *`, which `results.py`
does not take (only the unsigned result pointers).

Checked on a full generation of this tree (`build/r7-joins/report.md`): structure 0 problems over 3117 functions and
every planted fault found (condition 2320/2320, statement 3812/3812, cases 131/131, end 3947/3947), 0 lines re-keyed,
code targets 173 of 173, the MSVC build with no errors (the 3 C4305 of before), 66 of 66 scenarios the same in state,
picture and sound. The meter, e694a62 -> this: joins `<< 16 |` 768 -> 675, `<< 8 |` 131 -> 112, `partial_writes`
170 -> 160, `u32_values` 2193 -> 2176, casts 7298 -> 7134, lines 65588 -> 65144; `copy_backs` 8, `result_pointers` 3,
`split_stores` 15, `whole_bits` 27, `part_reads` 7 the same. Up: register names 251 -> 299, stack names 17 -> 18 and
clean/strict functions 870/826 -> 860/820, the names table's: 149 of its lines no longer match the lines this
changes and are left out by design; a round of the names over the merged C gives them back.

### Round 7: what was left of the TLCS-900 (16-12-2026)

The piece named "rest" (`build/r7-rest/report.md` has the numbers): the CPU's own state, the addresses written by name
and the wide accesses, out of the game's C.

- **The machine behind `ngp/hardware.h`.** `tools/hardware.py`'s new `machine()` pass rewrites what the lift leaves of
  the SR and of XSP as calls of the console's interface, on the game's side and on the Pocket's: an EI's level as
  `irq_off()` (7), `irq_on()` (0) or `irq_level_set(n)`, the RFP as `bank_select(n)`, `sr_rest & ~0xD7u` as
  `irq_save()` and its write back as `irq_restore(x)`; the stack as `stack_push16/32`, `stack_pop32`, `stack_drop`,
  `stack_pointer()` and `stack_pointer_set()`. The runtime (console 0.2.0 of `hardware.h`/`hardware.c`) does what the
  lift did with `sr_rest`, `memory_sp`, `ngp_ei` and `ngp_write16/32`, so the C runs the same. ram_addresses.py's
  `stack()` (32-bit pushes and pops of the game's side only) and its `STACK_HELPERS` go: the machine's pass covers
  both sides and the 16-bit pushes (Bios_SysCallInt's return address, PowerInt's battery voltage). The Pocket's side
  takes `effects()` too (its own system call, `ngp_check` as `irq_point()`). The pass stops the generation if any
  `sr_rest`, `f_alt_rest`, `memory_sp`, `ngp_ei` or `ngp_sr_written` is left in a function.
- **Boss5's PUSH F/POP F** (`x = sr_rest & 0x28u; ... sr_rest = (sr_rest & ~0xFFu) | x;`): F's bits 3 and 5 are
  kept around code that cannot change them. The pass asks the core (`emitter.written_mask(entry, lift.SR_REST)`, the
  dataflow's summary) which bits of the SR each call in between may write; when none writes 0x28 and the text in
  between has no `sr_rest`, the save and the restore go with their variable (2 in boss_gigantic_angel.c).
- **The routines' addresses by number.** table.c's BIOS tables of routines (`BiosCallTable`, `BiosVectors`) become
  `NAME_routines[]`, rows of `ngp_game_code` (a BIOS entry the C has no function for is a row with NULL), and the
  runtime's `ngp_code_table` takes a `routines` array whose element's value is the row's address. The reports of a
  jump out of a table of jumps (`ngp_invalid_jump(subject + TABLE_ADDRESS)`) and the stops at an address
  (`ngp_invalid_jump(X_ADDRESS)`) read `routine_address(X_ROUTINE)`; `routine_refs.restore()` reads it back as the
  address for `check_code_targets.py`, as it does `ROUTINE()`. The Pocket's files take the leftovers' rule
  of the RAM names too (`X_ADDRESS` -> `rec_addr(&X)`, ram_addresses.py's `POCKET_ADDRESSES`), and only that one.
- **The wide accesses as fields** (47 -> 11). `symbols.txt`: Obj3F's pillar at its real offsets (3E PiecePtr, 42
  PieceCur, 46 DropY) and its pieces as a view of their own (`Obj3FPcs`: 38 Heights u32[4], 48 HeightLast); r0C's
  ranks by act (`ActRank u8[0E]` at 3E, after RankSel so the room manager's byte 43 keeps its name); the parts read
  alone (`MarkFrameLo`, `ShowTmrLo`, `ClearBonusW`, `ClearStepW`, `StepX`/`StepY`, `HalfHeight`, `MovedPx`,
  `RecvPtrLo`, Colour's `RgbHi`, SprPiece's `Count` for a column of tiles, r10's `RankSel`), two RAM words
  (`curWindowXY`, `curWindowWH`), and two pointer lines (CalcSoundGroup's list of sequences as RomLong,
  ssobj_ChkSonic's SonicLink as SSSonic). `tools/wide_reads.py` (new, before the names) writes a read wider than its
  field whose mask or cast keeps exactly the field's bits as the field (SoundTest_Main's 6, ChkPushHbTop's Owner).
- **The names table** (`tools/local_names.txt`): 14 lines whose values' lines changed were taken again with the
  names they had (`local_names.py dump`/`merge` on a generation without the names, `build/r7rest/gen_nonames.py`),
  CalcSoundGroup's and Obj_OscInit's with a name the check grounds (`song_offset`, `step_y_word`) and
  ssobj_ChkSonic's two distances named anew; ChkPushHbTop's and r0C_Best_Init's are named by the rules now. Three
  values the new fields made (CalcSoundGroup's `group_data`, CopySprites' `rem_sprite_tiles`, Obj68_Load's
  `half_height`) have lines of their own: 3057 -> 3060 lines, 0 left out. The generation without the names must see
  the text the names pass sees: `wide_reads` runs before the names for that.

Left, and why: `context_registers` 3 is table.c's declaration of the shared registers. `address_constants` 14: the
flash's two save blocks (6, the cartridge's places), the BIOS's table of the interrupt-level registers (6 I/O
places) and the system call's return address (2). `wide_access` 11: the animation scripts' and the sound test's
object bytes at an offset the ROM gives (3 + 6), RoomButton's second palette list (a 24-bit pointer at +3, inside the
first one's 32 bits: C has no field there) and PuzHeld's word read of the two PalSlot bytes (an array of the Object).
`bus_access` 8 are ram.c's. spa-gg has to implement the new calls (`irq_level_set`, `bank_select`, the `stack_*`)
and `ngp_code_table`'s `routines` (`routine_address()`).

### Round 7: the names that were still the machine's (16-12-2026)

What was left of the CPU in the names after round 6: 251 register names, 54 flags, 11 temps, 17 stack slots, 42 code
addresses written as numbers and 209 RAM variables (`build/r7-names/report.md` has the whole account).

- **The RAM inside a record is the record's field.** `tools/ram_fields.py` runs after the names: a RAM name that lies
  inside one of the five objects at fixed addresses (`ROOT_OBJECT`, `NO_OBJECT`, `GLOBAL_OBJECT`, `PLAYER_OBJECT`,
  `POWERUP_OBJECT`) becomes the field of `struct Object` at its offset, of its size and signedness, its own fields
  first and then the kind's member (`PlayerPosX` -> `PLAYER_OBJECT->PosX`, `PlayerInvulTmr` ->
  `PLAYER_OBJECT->Plr.InvincTmr`, `CutsceneStep` -> `PLAYER_OBJECT->Param`); the BIOS's work area (6C00h-6FFFh, 122
  names) becomes `struct BiosWork` at `BIOS_WORK`, its fields at their offsets with pads between them. A name read
  inside a wider access (`AS`/`AT`) or used by `ram.c`/`ram_image.c` stays, and so do the five with no field of their
  size (`ram_fields.txt` lists them with why). The objects' macros are `((struct Object *)ram_at(X_ADDRESS))` now.
  `struct BiosWork` is packed, as `struct Object` is, and its size asserted: unpacked, MSVC moved its 32-bit fields
  and only the scenarios saw it (setup stopped on a Z80 vector read four bytes off). `check_code_targets.py` takes a
  routine stored as `PLAYER_OBJECT->State` as it took `PlayerObject`.
- **The code table's routine addresses by name.** The 41 bridges of `table_calls.c` hand the routine its own Pocket
  address in XWA (the object loop's `CALL T,XWA`; `Boss6_GrabHold` reads it as a plane byte). `calls_apart` writes
  them `CODE_AT(name)`, `#define name_AT 0x......u` in `program.h`: the address, not `ROUTINE(name)`, which is a
  routine number on spa-gg. The one other "code address", `TitleAnim_Frame`'s `0x3E0809u`, is three size arguments
  in one (9 wide, 8 high, 3Eh); `noise_report.py` knows it (`NOT_CODE`).
- **The results' members by what the callers call them.** `tools/member_names.txt` (STRUCT MEMBER NAME, read by
  `results.member_names()` after its own rule): for a member still named after its register, the name most of the
  callers' named reads give it (half of them at least), else the worker's, if a caller uses it.
- **A pointer to a record is named after the record.** `tools/pointer_names.py`: a register parameter or local of
  type `struct S *` is called `snake(S)` in its function and its prototype when that name is free (`struct PalSlot
  *pal_slot`); a `struct Object *` takes the name of the object at a fixed address it is set to (`player`,
  `power_up`, `global_obj`) or the one the callee's prototype gives what it hands back through it (`AddObjToGblList`'s
  `p_child` -> `child`, `CompareMoveDir`'s `p_player` -> `player`).
- **The rest by the table.** Two rounds of `local_names.py dump`/worker/`merge` on the values still named after a
  register, a flag, a temp or a stack slot (the rules grew a paragraph: a value only handed on takes the name of
  what receives it; a flag from a comparison is `cond_equal`, `cond_minus`...; null where nothing says). `--final
  NAMED_OUT` gives the worker the prototypes and calls of a named generation instead of the no-names one.
  `tools/gen_nonames.py` (round 6's) is in `tools/` now. `merge` let an answer replace a line that still matched,
  and the worker, shown the values named before, renamed 333 of them; those lines are back, and an answer now names
  only a value with no line.
- **Headers.** 60 `comment` lines of `symbols.txt`/`names.txt` rewritten (`tools/apply_headers.py` applies a TSV):
  26 that were raw offsets, 14 "command table entry", 2 too short, and those of the 100 largest functions a review
  against the code found wrong (21, two kept for want of proof).

The meter, e694a62 -> this: register names 251 -> 50, flag names 54 -> 0, temps 11 -> 4, stack slots 17 -> 1, code
numbers 42 -> 0, RAM variables 209 -> 52, clean functions 870 -> 919, strict functions 82.6% -> 85.8%; `u32_values`
2193 -> 2197 and lines +2 (values that shared a register, named apart). Left: 14 register names handed through
results (the hardware's context, and `ChkObjInCamX`'s member its callers read as three things), 14 parameters whose callers never name what they hand in, 20 locals the
worker could not ground, 2 pointers whose record's name is taken; the RAM's own areas (the BIOS's object list, the
link's buffers, the sprite RAM, the text window) as records of their own. Checked on its generation: structure 0 problems over 3117 functions and every planted
fault found, 0 lines re-keyed, code targets 173 of 173, the MSVC build with no errors (the 3 C4305 of before), 66 of 66
scenarios the same in state, picture and sound.

### The seventh round together (16-12-2026)

Six pieces, each checked alone on e694a62 in its worktree (`build/r7-{widths,structs,chained,joins,rest,names}/
report.md`), applied together in that order (rest's `console.diff` in `tools/console`); `build/r7-merge/report.md`
has every resolution. Every diff but the first conflicted only here (the six sections kept, in that order), rest's
import and names' two hunks of `decompile_program.py` met structs' and widths' changes (kept both: names' pointers
and fields run after structs' walks, widths' casts stay the last step of all), and the two names tables were joined.

`gen_nonames.py` now skips every step after the names (walks, pointers, fields, form, casts), and the table was made
again on the merged C: joins' cuts left 165 lines out; the worker named the values of the 70 functions concerned,
shown the names they had (43 came back as they were; the rest are no values any more, their parts named by the
rules), then the 44 functions joins' parts left with a register's name: 3058 -> 3179 lines, 0 left out. `merge`
keeps a line that still matches (an answer only names a value with none).

The meter (0.1.8) splits `rom_struct_reads` as decided: `rom_offset_reads` (a view at a constant offset of a
reference) and `rom_ref_reads` (a held reference converted to its struct), the raw total kept. e694a62 -> this:
casts 7298 -> 3714, `u32_values` 2193 -> 2073, `chained_functions` 853 -> 17 (`state_runs` 716 and
`shared_entries` 119 accepted), `context_registers` 114 -> 3, `address_constants` 111 -> 14, `address_names` 185 -> 0,
`code_numbers` 42 -> 0, register names 251 -> 61, flags 54 -> 0, stack names 17 -> 0, `ram_variables` 209 -> 53,
`wide_access` 47 -> 11, `rom_struct_reads` 558 -> 498 (at an offset 71 -> 32, held references 487 -> 466),
`ram_struct_reads` 59 -> 35, clean functions 870 -> 925, strict functions 82.6% -> 92.0%. Up: nothing.
One more resolution came from the check: rest writes a jump's base as `routine_address(X_ROUTINE)`, and widths'
casts pass then took the cast of the stop `ngp_invalid_jump(value + base)` that `check_code_targets` reads with the
switch's value (one switch lost, 170 of 173); the pass leaves the stop as written now. Checked on the final
generation (`build/r7-merge/m4`): structure 0 problems over 3116 functions and every planted fault found, 0 lines
re-keyed, code targets 173 of 173, the MSVC build with no errors (the 3 C4305 of before), 66 of 66 scenarios the
same in state, picture and sound; the meter saved.
`build/decompiled` is this C now (round 6's in `build/decompiled_prev`); spa-gg's list is in the merge's report.

### Round 8: the magic numbers by name (16-12-2026)

A new key of the meter, `magic_numbers` (`tools/magic_numbers.py`, its rule in the docstring): a number other than 0
that is the whole right side of `NAME = N`, `== N`, `!= N`, a `case` of a switch over NAME, a mask into NAME
(`& | ^ &= |= ^=`, `& ~N`) or a whole argument of a call, where NAME holds codes. A name holds codes when the numbers
tested against it (==, !=, case, masks of up to three bits set or clear) are two or more different ones and those
tests outnumber the arithmetic done on it (+ - * / % << >> ++ --, ordered comparisons; a shift by 8, 16 or 24 only
moves a byte); a parameter never tested in its function counts when its callers hand it two or more numbers, it takes
no arithmetic and its name says it is an identity (id, mode, type, flags, sound, pal, act, level...). A switch over
0, s, 2s... is a table's offsets. Loop bounds, sizes, shifts, offsets, 0 and the low runs a mask cuts with (0xFF,
0xFFFF, 0xFF00) are not counted. Each site keeps whose member its name is: `self`, the creator
(`obj_from_ref(self->Creator)->`) or another.

The names live in `tools/enums.txt`: 52 sets of values or of flags, each with a comment saying where its values come
from (the K2GE's sprite and tile map bits and the pad's port in `tools/console/ngp/docs/hardware.md`, the sounds and
groups from `asset_names.txt` and `assets/data/sound.txt`, the rooms from `RoomJumpTbl`, the player's actions from
`assets/scripts/player.txt`, the palettes from the objects and screens that ask for them, the rest from the code
that sets and tests each value, read site by site). A set goes to its targets: a key of the meter, narrowed to a
function or an object family (`KEY@NAME`) and to whose member it is (`/self`, `/creator`, `/other`), the most
particular first; `not` leaves a function out where the same field holds something else (Silver Sonic's panel
counts down in `Boss4.StatFlags`). The local worker drafted the palettes, the special stage's, the bosses', the
menus', the objects', the name entry's, the levels' and the BIOS's sets from dossiers of every site with its code
around it; every name was read against the code before it went in (the drafts named bits no code sets or tests, took
0xEF as three flags, counted loop ends and wraps as values, and swapped the shield and the invincibility: those were
dropped or fixed).

`tools/enums.py` is the last pass of `decompile_program.py` (after the casts; `--no-enums` leaves it out, and
`gen_nonames.py` skips it): it writes `enums.h`, which `program.h` includes after its first `#include`, as
`#define NAME 0x80u`, the number as the C printed it, unsigned, so a site keeps its value and its type on both
compilers (an `enum` constant is a signed int, of 16 bits on SDCC: the comparisons and the masks would change type).
A set of values writes the name where the number is one of its values whole; a set of flags writes the names whose
bits make the number (a name of several bits first, the one marked `mask` in `&`), a field's number as its macro
(`TILE_PAL(n)`), and a mask that clears flags as `~` them, only where the target's type is unsigned and no wider than
the byte or word the mask is (`self->SprFlags &= ~SPR_HFLIP` for `&= 0x7Fu`). The pass works each replacement out
again from the defines and stops if one is not the number it replaced; `check_casts.py` (0.2.0) writes the names out
as their numbers on both sides before it compares, and found 0 differences over the statements that changed.

What is left (699): `Object.Param` (132) and `Object.Signal` (131) are messages whose values each pair of objects
agrees on (a boss's parts, the cutscenes' steps, a fade's speed in its Signal), one or two sites a family; the name
entry's cursor cells (row * 16 or 15 + column) and the act select's link choices are grid positions; the duel's level
states (7 to 0Bh), `PlaySound`'s first argument, the palette slots of `SetPaletteObj`, `SetPaletteList` and
`InitLvlPalAni`, and the timers masked by `GlobalTimerLo` were left as numbers where the code does not say what they
mean.

Measured on the C of 8d1f33e: 3,277 magic numbers under 172 names, out of 10,669 sites the rule looks at; with the
52 sets, 2,675 numbers are written by name (573 names in `enums.h`) and 699 are left under 169 names (-78.7%). The
full check on the regenerated C: check_structure 0 problems and every fault found, apply_rekeyed 0 lines re-keyed,
173 of 173 code targets, MSVC with no errors (the 3 C4305 warnings of `zone_aerobase.c` are the round-7 C's), 66 of
66 scenarios the same in state, picture and sound, and every other key of the meter the same.
### Round 8: the references the RAM keeps, and the page links (16-12-2026)

Round 8's piece on `rom_ref_reads` (466) and `page_links` (94). A census of the 466 (`build/r8-refs/census0.tsv`)
found them already at one conversion per record per function: 318 distinct pairs of function and expression, and
holding one pointer for the whole function would have saved 8. What they convert:

| where the reference comes from | reads |
|---|---:|
| a RAM field loaded into a local (`level_obj = self->LvlData; LEVELOBJ(level_obj)->Arg1`), alone or then stepped | 178 |
| a local stepped through a stream or a table (`src += 2u`), set from a table, a copy or a parameter | 242 |
| an expression in place (a join, a sum) | 46 |

and 173 of them are not records: a register that walks a table of bytes or words is typed in symbols.txt as a
pointer to a record whose one member is `Value` (`RomWord`, `RomByte`, `ScriptByte`...), so the C read each
element as `ROMWORD(src)->Value`.

**Why the references are not typed where they are stored.** A C pointer cannot sit in a 4-byte RAM field: the PC is
64-bit, and the RAM is compared byte for byte with the original's (the scenarios). A port that keeps the Pocket's
4 bytes there needs a conversion where the reference is read, on the PC (`data_at` finds the asset piece that holds
the address, and a pointer reaches only that piece: round 7's trap) and on spa-gg's Game Gear (a ROM struct is a
copy in one of 4 buffers taken in turn, `layer.c`'s `data_copy`, so no pointer may be held across a call or past
3 other reads). Typed parameters (`const struct LevelObj *lvl_data`, the caller converting) were measured: 14
parameters qualify (every use a view of one struct, no call before the last); each is converted once where it is
and has 1 to 10 callers, so moving the conversion to the callers would make 30 of 14, and the pointer would be
held across the call, which is what spa-gg's 4 buffers forbid. Not done.

**The values read as values** (`tools/ref_values.py`, after the walks and the names):

- `VIEW(ref)->Value`, where VIEW's record has the one member `Value`, is `ref_u16(ref)` (ref.h:
  `((uint16_t)ref_read16(ref))`, and `ref_u8`, `ref_s8`, `ref_s16`, `ref_u32`, `ref_s32`): the member's own type,
  so every expression around it keeps its type. 182.
- A walk's pointer to such a record (`const struct RomWord *rom_word = 0; rom_word = ROMWORD(src); ...
  rom_word->Value`) is a local of the member's type that holds the value (`uint16_t rom_word = 0; rom_word =
  ref_u16(src); ... rom_word`): the data is the cartridge's, which nothing writes, so reading it where the pointer
  was taken is the same value. 8 pointers, 16 reads. A pointer used any other way is left (2, `ROM_ROW` rows).
- The records of one member with a name of their own (`PalSpec`'s `PalNum`, `RankTime`'s `Time`, `TileRows`) stay
  records.
- On the PC `ref_read16` is the bus's read by address (ram.c's `spa_read16`), which also reads across two pieces
  where `data_at`'s pointer read past the end of one. The meter counts them as `ref_value_reads`.

**The page links** (`tools/page_links.py`, after the values). `LINKED(base, low)`, `PAGE_ADD(base, offset)` and
`ref_step(ref, offset)` keep the high 16 bits of their base (the TLCS-900 writing a register's low half). With
`tools/value_ranges.py`'s new `pages` rules (obj_addr, obj_ref and rec_addr are addresses of the work RAM in every
port by their definition; a move's value is its base's page plus the low part's range; a fact that grows 25 times is
its type's whole range, so the C at its end settles), each move is written as the value it is where:

- the base is proved under 10000h (page 0): `LINKED(base, low)` is `low` (or `(uint16_t)(low)`), `PAGE_ADD(base,
  offset)` is `(uint16_t)(base + offset)`. Only where the value goes straight into an assignment, a function's
  argument, a return or a declaration: inside arithmetic a 16-bit value is an int, which on SDCC is 16 bits wide,
  and a sum would wrap there where the 32-bit move did not.
- the value goes straight into a cast to 16 bits or fewer: the page is cut away whatever it is.
- the base is a join `((uint32_t)hi << 16 | lo)` with `lo` 16 bits wide: the move is that join with the new low half,
  `((uint32_t)hi << 16 | (uint16_t)(low))`.
- `ref_step(ROM_REF(T), offset)`: the offset's range keeps T's Pocket address inside its 64 KB page, so it is
  `ROM_REF(T) + offset` (a port's `ref_step` is the plain sum already).

55 of the 94 moves: 28 by their base (one of them a `PAGE_ADD`), 11 joins, 1 cast, 15 `ref_step`.

What is left: 8 `ref_link` (the sprites' 2-byte links, the data's own: the base is a reference of the cartridge), and
the moves whose base the analysis cannot bound: a register half of another value passed on (CopySprites,
AddSpriteObject, the u32 piece's pass-through halves), a product of two RAM values (DrawLvlBlock's
`LvlDrawTileY * FGGoneRowLen`), and pointers stepped in a loop whose count the intervals do not relate to the
pointer (ApplyPalettes, CopyScr1Buf).

**Not done: the interpreters by command.** The animation, special stage and boss scripts' handlers each end with the
machine's jump through the command table, which the structurer copies into every handler: the next command's opcode
read (through the handler's own view: `ANIWAIT(ani_script)->Cmd` after `ani_script += 4u`) and a switch calling the
next handler. A loop in the dispatcher that reads each command once would take ~16 of those reads and the copies of
the switch, but it is the structurer's (a shared tail of a jump through a table, as a function of its own, with the
handlers handing back the script's place) and changes the functions' bounds `check_structure.py` checks; it is left
for the flow piece's shared tails. The next command's read is through the wrong view; a symbols.txt `pointer` line
per site would type it `AniCmd`.

Meter, 8d1f33e -> this: `rom_ref_reads` 466 -> 293, `rom_offset_reads` 32 -> 15 (17 were `ROMWORD(x + 2u)`), new
`ref_value_reads` 190 (so `rom_ref_reads` + `ref_value_reads` 483, of which 17 came from the offset reads:
`rom_struct_reads` + `ref_value_reads` stays 498), `page_links` 94 -> 39 (8 of them `ref_link`), casts 3714 -> 3712,
`u32_values` 2073 -> 2073; no prototype changes. `plain_casts.py` knows the readers' types (`ref_u8` is a `uint8_t`):
without it a function whose result came from a `ROMBYTE(x)->Value` (`KeyMask2Dir`) was no longer narrowed to 8 bits.
The names table loses nothing (both passes run after the names; `gen_nonames.py` skips them).

Checked on a full generation: structure 0 problems over 3116 functions and every fault found, 0 re-keyed, 173 of 173
code targets, MSVC 0 errors, 66 of 66 scenarios the same in state, picture and sound. `check_casts.py` differs on the
268 statements the passes rewrote (a macro against a plain read or sum is another call to it), with every store of
the same width and sign.
### Round 8: the numbers' sign and the values read by halves (16-12-2026)

Two passes at the end of `write_c`, both after the names (no line of the names table changes): `tools/plain_casts.py`
grows, and a new one, `tools/halves.py`, runs after it. `--no-plain-casts` leaves out both (the C `check_casts.py`
compares with).

- **Subtractions from 0.** `0u - e` is written `-e` where only the low bits of the result are used and the operand is
  a primary, a cast or a unary operation (`0u - x` and `-x` have the same low bits on both compilers).
- **The Z80's signed overflow.** SDCC 4.5 (`-mz80 --std-c11`) computes `g + 1 > g` for an `int16_t g` instead of
  folding it, and `-g` compiles as `0u - u` does: a signed overflow wraps there (`Z80_WRAPS`). The pass takes that as
  given on the Z80's side, and `check_casts` too; on the PC's side the old rule stays (no overflow).
- **Signed where read signed.** A local, a parameter, a result or a member of a `*_Result` struct may now take a
  narrower type by the bits its reads take (`LOW_READS`), not only by its values: each read walked up uses only the
  low bits of the new type, and every write keeps them (both compilers convert modulo 2^n). Signed only where a read
  casts it to `int<bits>_t` (`SIGNS`), so a counter stays unsigned. A value handed on to other storage tried at the
  same time counts as read by the bits that storage keeps (`LOW_CHAINS`). A comparison with a small constant
  (`x == 2u`) reads only the low bits too.
- **The fields' sign** (`FIELD_SIGNS`). A field of the program's structs whose every read that depends on the sign
  casts it to `int<bits>_t` is declared signed, at the same width: `Object.NameEnt.Page`, `Object.PathMove.PathSpeed`,
  24 of them. A field the C by hand names keeps its type, as does one of a struct the C's data is written in.
- **Joins cut to their low half.** `(uint32_t)hi << 16 | lo` where only the low half of the value is used is `lo`;
  `(x & ~0xFF00u) | e` where only the kept bits are read is `e`.
- **`OUT/read_bits.txt`** lists what was narrowed by the bits its reads take: `check_casts` compares what is put there
  on the bits it keeps.

`tools/halves.py` holds in a union what the C reads joined or writes in part:

```c
typedef union word32 { uint32_t whole; struct { uint16_t lo; uint16_t hi; }; struct { uint8_t b0, b1, b2, b3; }; } word32;
typedef union word16 { uint16_t whole; struct { uint8_t lo; uint8_t hi; }; } word16;
```

(in `program.h`, after `ngp/game.h`). A union lays its members out from its first byte and both the PC and the Z80
are little endian, so `.lo` is the low half on both compilers; SDCC writes `v.lo = e` as a store of two bytes, where
the mask form `(v & ~0xFFFFul) | e` takes more code. Anonymous structs are already used in `program.h`.

- **Parts joined.** A set of locals or parameters that are only ever read joined, each a part of one register
  (`qwa0` the high half, `wa0` the low), is one union: the joins are `v.whole`, the parts `v.hi` and `v.lo`. A
  parameter that is a part is copied in first (`v.hi = qwa0;`): before the first statement, or right after the
  unions' declarations where an initialiser of the other locals reads the union (`uint32_t box = box_lo.whole;`; the
  first generation put the copies after it, the initialiser read 0, and four scenarios went off: the 66 caught it,
  `check_casts` now does too).
- **Written in part.** A variable written `(x & ~0xFFFFu) | e` is a union and the write is `x.lo = e`; `(x & 0xFF00u) |
  e` is `x.lo = e` of a `word16`, `(x & ~0xFF00u) | e << 8` is `x.b1 = e`. A parameter written in part is renamed
  `x_in` in the function's header and copied into the union at its declaration (`word16 x = { x_in };`): its
  prototype in `program.h` follows the new name. A local with an initial value keeps it in the union's declaration
  only where it reads parameters no union has taken (the union is declared before the other locals).
- **Cut to a part.** A cast that keeps one part of a union is written as that part: `(uint8_t)x.whole` is `x.lo` of
  a `word16`, `(uint16_t)(x.whole >> 16)` is `x.hi` of a `word32`.
- **Names.** The union takes the parts' name without its `_lo`/`_hi`/`_b0`, unless a local, a parameter or a global
  of the program has it; then the low part's own.
- **`OUT/halves.txt`** lists each union, line by line: function, union, type, and each part as
  `variable:first bit:bits:how it starts` (`zero`, `init`, `param`, `entry`). `check_casts` reads it: a member is read
  from the old program's variables it holds, a store to a member is the stores of the variables it overlaps, and
  before the copies of the parameters into it, a part that is a parameter reads 0.

`check_casts.py` grew with it: a call's result is drawn by the function and its place in the statement (not its text),
an array's element by its array and the index's value, a place behind a macro (`OBJECT(...)`, `ROMWORD(...)`) by the
address's value, so a join and the union member that holds the same address read the same place. Where the old C
gives the Z80 another value than the PC's and the new gives both the PC's (`(x & ~0xFFFFu)`: `~0xFFFFu` is 0 in a 16-bit
`int`), it is counted apart, not as a difference.

What is left, and why:

- The joins that are left (176 joins of 32 bits, from 673) are mostly a whole register handed to a call or back from
  one, of which one half is a parameter passed through unchanged (round 8's `u32` piece drops those), or halves of
  different widths (a `uint8_t` and a `uint16_t`), or a high half shared by several low ones.
- 16.16 numbers have no type of their own beyond `word32`: in this game the positions are 16.8 (`PosXfct8` and `PosX`)
  and the speeds 8.8; a census by the local worker of round 7's 505 joins called 80 of them 16.16 (unchecked), most
  of them now unions.
### Round 8: the values a register carries whole (16-12-2026)

The piece named "u32" (`build/r8-u32/report.md` has the numbers): the 32-bit values that are there only because a
whole register is carried along, and the high halves that only pass through.

- **What is read of a value, per lifetime** (`tools/widths.py` 0.2.0).
  - A variable named after a register (`qbc0`) holds many values one after another. Before, one of them read whole
    made all of them 32 bits.
  - The demand (the low bits read) is now taken per lifetime. `object_pointers.Webs` gives the definitions that
    reach each read, and each web is a storage of its own (`Program.lifetimes`).
  - The variable is declared as wide as its widest web. A parameter's web from the entry is the parameter's.
- **Result structs' members as storages.**
  - Before widths 2, a function that hands back several values returns `(struct X_Result){...}`. Its callers read
    `local.member`.
  - Each member is now a storage. It is written by the literal of each way out and read where a caller takes it,
    so a member is as wide as some caller reads it (`Program.members`).
  - `struct_types` rewrites the member's type in program.h. The structs the hand-written C names keep their
    members' types.
- **What a callee hands back as it came is paid for by the call.**
  - Take a member that is a parameter handed back whole: copied, or handed back whole by a callee that got it as an
    argument. Its demand goes on that call's argument only, not on every caller's (`Flow.through`,
    `class Through`, the origins of `find_origins`).
  - The callee's own variables along the copy still take those bits for their types (`Flow.carry`).
  - Functions in a ring of tail calls or of member reads (the script commands) are left as they were (`cyclic`).
- **Pointers that no way writes are no results** (`tools/pointer_flow.py` 0.2.0, `compute_may`).
  - Take a pointer the callee never writes, and never hands to a callee that may write it. It gives the caller's
    value back as it came, so it is no result: no member, no copy back. The caller keeps its own value.
  - The liveness no longer counts such a pointer as read at the way out. So a pointer the body does not read
    either goes from the prototype and from every call. Examples are PlaySound's `p_qwa0` and `p_qde0`, in 379
    calls.
  - A routine reached by address, the runtime's routines, and those with a flow the pass cannot follow still may
    write everything.
- **Parameters by value that the callee never reads go** (`tools/results.py` 0.4.0, `unread_values`).
  - They go from the prototype and from every call, where every call gives a plain value.
  - A function the hand-written C names, one reached by address and one unfollowed keep their parameters.
- **A shift past the operand's type keeps its cast** even where nothing reads the value. `(uint32_t)ROM_AT8(t, i)
  >> 16` is 0 either way, but a shift of a `uint8_t` by 16 is no C: MSVC's C4333, and SDCC warns too.
- **The names table** (3181 -> 3324 lines, 0 left out).
  - The values whose lines changed were named again on a generation without the names (`gen_nonames.py`,
    `local_names.py dump`/`merge`). They were shown the names they had.
  - Then the functions whose parameters lost a name they took from a callee were named the same way (the Boss5
    bombs' `bomb_pos_x`).
  - `local_names.py check` now refuses `result_out`, the pointer `results.finish` adds: a parameter named so does
    not build.

**The high halves** (`qwa0`, `qbc0`, `qde0`, `qhl0` and their `_N` forms) went from 913 to 669 declared, counted
one per function and name. That is 27 parameters and 217 locals fewer, and their uses went from 6881 to 5346. What
is left is read:
- `LoadSoundGroup` reads its `qwa0` as part of a group's id.
- `PlaySound`'s `qbc0` and `AddObjPalette`'s `qbc0` come back as the high half of their `ret`.

**What is left in `uint32_t` is read whole.** That means:
- pointers stored in 32-bit fields (`AniScript`, `State`);
- the cartridge's references, moved or read (`LINKED`, `ref_read*`);
- jump targets;
- comparisons of the whole value;
- RAM addresses written through;
- 16.16 positions.

Narrowing those is not faithful. They go when they are typed: `RomRef` and pointers, and a 16.16 type. Those are
r8-refs' and r8-fixed's pieces. That is why the target of under 1000 `u32_values` is not reached.

The address sums as pointer or index arithmetic (the third item) were not done. The 8 copy-backs and 3 result
pointers are round 7's, explained there.

**Checked** on a full generation of this tree (`build/r8u32/g8`):
- structure: 0 problems over 3116 functions, and every planted fault found (condition 2319/2319, statement
  3811/3811, cases 131/131, end 3946/3946);
- 0 lines re-keyed;
- code targets: 173 of 173;
- the MSVC build: no errors (the 3 C4305 of before);
- 66 of 66 scenarios the same in state, picture and sound;
- `check_casts`: 0 differences.

**The meter**, 8d1f33e -> this:

| | 8d1f33e | this |
|---|---|---|
| `u32_values` | 2073 | 1898 |
| casts | 3714 | 3617 |
| register names | 61 | 41 |
| lines | 65338 | 64588 |
| clean functions | 925 | 929 |
| strict functions | 920 | 923 |

Up: nothing. spa-gg must take the new program.h. 200 prototypes and 36 result structs change in type; the list is
in the report's `spa_gg_changes.md`.
### Round 8: the shape of the control flow (16-12-2026)

The meter learned four keys (`tools/noise_report.py`, its block "the shape of the control flow"): it reads each
function back into statements, ifs, loops and switches (the generator's layout) and counts what a person would not
write. `duplicate_tails`: a run of two statements or more that ends a list the same way (the same return, break or
continue, or the same place where an if's sides meet) written again at another such end of the function; the results
stored through `result_out` just before a return are part of that return (two returns of different results are two
ends). `if_chains`: three tests or more of one value against constants as else-ifs, as `!=` ifs nested in each
other's then side, or as ifs one after another that all leave. `loop_forms`: a `for (;;)` whose first or last
statement is `if (c) { ...; break; }`, and a counted loop written as while or do-while. `nested_depth`: functions
with a statement more than five levels deep.

The structurer (`tools/core/decompiler/structure.py`) runs passes over the tree once it is made (`flatter`):

- `join_guards`: two ifs in a row without else whose sides leave and write the same code are one,
  `if (a || b)` (only in a tree with no labels left).
- `share_tails`: where an if's two sides end with the same statements, or one side ends with what comes after the
  if, the common part is written once after it (inverting the if or moving the rest into its else). Two pieces of
  the tree are the same when they are the same objects, or when the writer says they print the same: `structured`
  takes a callback, `ends`, that the writer (`emit.FunctionWriter.end_lines`) answers with the lines a return, a
  tail call or a block of plain statements prints as (none for what holds an inlined value or a call). `If` keeps
  the block its test came from (`source`, not compared) so two copies of one if are known as such.
- `guard_clauses`: an if whose one side is a bare way out (`return;`, `break;`, `continue;`) and whose other side
  holds the rest goes first, the rest after it, where that takes a level away (deeper than `GUARD_DEPTH`).
- `join_nested`: `if (a) { if (b) { x } }` is `if (a && b) { x }`.
- `else_ifs`: an if whose then side is one if and whose else is not goes the other way round, so the inner if is
  written `else if`, without a level of its own.
- `reshape_loops`: `loop_shape` again on the forever loops (a body that now ends `if (c) break;` is a do-while).
- `join_loops`: `do { do { x } while (a); } while (b);` with no break in x is `do { x } while (a || b);`
  (NameEnt_Main had twelve of them inside each other).
- `logical` (also in `gotos.py`): a chain of `||` or `&&` does not test a control variable it has already tested
  (`L || L || x` is `L || x`).

All are rewrites of the tree that keep the same tests in the same order: the structure check runs on what they
give, with no change to its keys. `structured` still picks among its ways of making the tree (the larger copies and
the rest) by the trees as made, before these passes (`flat=False`): measured after them, the usual way looks smaller
than it is beside the others.

The writer (`emit.py`) prints four shapes from the tree: a chain of `==` tests of one value against constants (as
else-ifs, `!=` ifs nested in their then sides, or ifs in a row whose sides leave) as a `switch` (`chain_cases`, three
cases or more, the value not a call and read from RAM or ROM only); `v = K; do/while (...v...) { ...; v step; }` as
`for (v = K; test; step)` when nothing else writes v (`counted_for`; a do-while only when the test holds for K);
`while (f())` for a loop whose body starts by leaving when a tested call fails (`tested_head`); and an if whose then
side writes nothing (what share_tails can leave) with its test turned round and the else as its side. These are text
the check does not see: each keeps the order of the tests, and the scenarios run them.

`tools/code_targets_accepted.txt`: five counts are lower, the copies the shared tails no longer write (the same 2450
function and routine pairs in the C; InitializeObj's two switches over GenericObjPrgs are one), and
Bios_PowerInt's stop at FF1980h is written once. `tools/local_names.txt` was made again where the code changed
(`gen_nonames.py`, `local_names.py dump`/`merge` on the 64 functions that lost lines, then the 13 and the 3 whose
values the first answers left with a register's name, then Boss2_Main): 3179 -> 3120 lines, 0 left out, the values of
the copies that are gone gone with them. by_part cuts some registers otherwise now that fewer copies use them: 11
prototypes take one 32-bit parameter where they took two halves (or the other way), listed in
`build/r8-flow/report.md` for spa-gg.

8d1f33e -> this: `duplicate_tails` 252 -> 83, `if_chains` 23 -> 0, `loop_forms` 7 -> 1, `nested_depth` 16 -> 10,
lines 65338 -> 62952, casts 3714 -> 3664, register names 61 -> 54, strict functions 920 -> 920, control variables
read in the C 208 -> 154. Left: `nested_depth` 10, functions whose depth comes from control variables (CopyFontTile,
r0C_Best_Main, NameEnt_Main, ActSel_MoveCur), from `!=` chains broken by a statement or a loop that never ends for a
value out of range (Obj69_Main), or from game logic tested level by level (r0F_Top5_Main, LoadObjects, CopySprites,
Obj5D_Load); no pass that keeps the tests in order takes those levels away. `loop_forms` 1: KillChildObjs, whose loop
tests a call folded into the test the writer does not move to the head. DoDuelLink took a control variable (its ways
back, written once, make the writer of the function's joined ways take another tree); it is the one function with
more of them than before.
### Round 8: the names and the block comments (16-12-2026)

Round 7's meter counted a name as a register's only when it was one whole (`xwa0`, `bc0_2`), so `saved_xwa0`,
`passed_qwa0`, `xbc3_in` or `palette_c0` passed as named, and a name that only said which half or copy of a value
it was (`pos_x_lo`, `saved_camera_x_2`, `map_addr_hi`) counted as a game's name. `build/r8-names/report.md` has the
whole account.

- **The meter (0.1.9).** `register_names` counts a name when any of its words is a register whole or in part, of any
  bank, or one of its bytes (`register_name`: `saved_xwa0`, `qwa0_3`, `comm_main_get_xhl3`; a value's own byte, as in
  `angle_b0`, is not a register). `bookkeeping_names` counts the names that tell the machine's story instead of the
  game's: saved, save, backup, bak, tmp, temp, hi, lo, high, low, b0-b3 as a word. `long_uncommented` counts the
  functions of 80 lines or more with no comment inside. A block comment (`\t/* ... */`, one line) is not code:
  `function_body_lines`, the temps', flags' and stack slots' counts and the measure by line skip it, and so does
  `check_code_targets.py` (0.3.1), which read the switch after a `default:` with a comment between them as lost.
- **What only carries a value.** `tools/pass_through.py` solves the whole program at once for the parameters and
  locals that only hand a register's value on: every read of one is an argument at a parameter that carries, a copy
  to a local that carries, a parameter handed back unchanged in the result, or a store to a result member no caller
  reads but to carry it. A parameter carries until a read says otherwise (the greatest fixpoint). These have no
  meaning in the game; they are r8-u32's to take out (the parameter and the zeroed half dropped), not to be named.
- **The names.** `use_names.py` (0.3.0) takes the wider register names as candidates and no longer spreads a
  bookkeeping name from one value to the next (`empty()`). The table lost 246 bookkeeping lines and 93 that said
  which half of a register a value is (upper, lower, half, whole); 25 old lines came back where the default would be
  a temp, a stack slot or a flag (`half_carry`, `t1`-`t4`, `stack`). `local_names.py` (0.2.0) dumps only the values
  with no line, its rules refuse hi, lo, high, low, upper, lower, half, whole, saved, backup, tmp and b0-b3 as a word
  and a register's name, and a part the C reads only as a half of a 32-bit value is answered null. Two rounds of the
  worker: the table went 3179 -> 4017 lines, and the values named after what they hold 5999 -> 8215 (6241 written
  where they are used, 5290 before: 809 lines of code fewer).
- **The steps of the long functions.** `tools/block_comments.py` keeps a one-line comment before each step of the
  150 longest functions, in `tools/block_comments.txt` (`FUNCTION KEY@N TEXT`, 854 lines). KEY is a hash of the words
  no pass of the names or the casts changes (keywords, CamelCase names, the functions called; a hex literal is a
  number, not a word) of the statement and of the next two that have any; a statement with none (`qwa0 = 0u;`, which
  the passes may take away) is never an anchor, and `merge` moves a comment from one to the first of its step that
  has words. The pass runs last in `typed_stage`; a line it cannot place goes to `block_comments_left_out.txt` and the
  generation goes on. The worker drafted the comments; 42 functions were read by hand, 101 reviewed by a model of another
  family (52 fixes: 18 taken as given, 5 written by hand), 7 drafted again and reviewed; and `merge` takes only reviewed answers (`WORK/reviewed.txt`, edits from
  `WORK/edits.json`).

The meter, round 7's C (r7-merge m4) -> this: register names by the new rule 1516 -> 1439 (719 of them only carry a
value: r8-u32's; 720 left, 514 of them the upper half of a 32-bit value the C puts together or carries through the
animation script's results, 122 a register's value on entry read again later, 84 bytes, lower halves, whole and
index registers and names with a register word as a suffix), bookkeeping names 2225 -> 953 (-57%; 584 of them only carry, so -83% after r8-u32), long functions with no
comment inside 148 -> 3 (`NameEnt_RunPg0`, `Plr_InitRout`, `CopyTileMap`: 80 lines exactly, outside the 150 chosen),
lines 65338 -> 64529, casts 3714 -> 3706. Down by the old counts: clean functions 925 -> 912, faithful 948 -> 946,
strict 920 -> 915 (per thousand), because names that hid a register behind a half or a copy (`game_mode_lo`,
`pos_x_lo`, `saved_map_addr_lo`) are gone and the register's name shows again: of the 56 functions that left the old
clean count, 37 have only values that carry. `u32_values` 2073 -> 2082: 32-bit locals named apart by their values.
Checked on its generation: structure 0 problems over 3116 functions and every planted fault found, 0 lines
re-keyed, code targets 173 of 173, the MSVC build with no errors (the 3 C4305 of before), 66 of 66 scenarios the same
in state, picture and sound, `check_casts` 0 differences.

### The eighth round together (17-12-2026)

Six pieces, each checked alone on 8d1f33e in its worktree (`build/r8-{enums,refs,fixed,u32,flow,names}/report.md`),
merged in that order (flow's `core.diff` in `tools/core`); `build/r8-merge/report.md` has every resolution. The
conflicts were the pieces' sections here (all six kept, in that order), the rules each piece added to
`plain_casts.py`, `widths.py` and `results.py` (different rules, all kept), the meter's keys (enums' `magic_numbers`,
flow's four), and the tables. In `decompile_program.py` the typed stage ends casts -> halves -> enums -> block
comments; `gen_nonames.py` skips enums and the comments too.

The names table was made again on the merged C (118 functions named again by the worker, 4397 -> 4109 lines, then
4180 after the fix below, 0 left out). The merge found a fault of the names piece: `use_names` 0.3.0 drops a caller
whose variable has a bookkeeping name (`angle_lo`) from the callers' vote, and the one caller left gave its name
alone (`PlaySound`'s sound became `speed_y`, 92 parameters with a game's name changed). In 0.3.1 such a caller votes
against the others without giving a name. enums.txt's targets follow the names (`PlaySound(word)`,
`PushPlrOutOfBox(sides)`, the PAD set's `buttons`...). The block comments keyed on statements flow changed were
re-keyed where the statement kept its kind and its comparisons (79 of 111); an inverted test or an if-chain made a
switch leaves its comment out: 822 placed, 32 out.

8d1f33e -> this: magic numbers 3277 -> 683, casts 3714 -> 2287, register names 1516 -> 731 (418 of them carry a
value through), bookkeeping names 2225 -> 795, `page_links` 94 -> 39, `u32_values` 2073 -> 1846, `partial_writes`
152 -> 59, `rom_struct_reads` 498 -> 306 (held references 466 -> 291, the rest now `ref_value_reads`, a new key, 188),
`duplicate_tails` 252 -> 78, `if_chains` 23 -> 0, `loop_forms` 7 -> 1, `nested_depth` 16 -> 10, long functions with no
comment inside 148 -> 2, lines 65337 -> 62456; strict functions 92.0% -> 92.1%, clean lines 99.3% -> 99.4%.
`clean_functions` (the older count) 925 -> 920: the halves and the registers only handed on keep a register's name on
purpose. Checked on the final generation (`build/r8-merge/m5`): structure 0 problems over 3116 functions and every
planted fault found, 0 lines re-keyed, code targets 173 of 173, the MSVC build with no errors (the 3 C4305 of
before), 66 of 66 scenarios the same in state, picture and sound, check_casts 0 differences; the meter saved.
`build/decompiled` is this C now (round 7's in `build/decompiled_r7`); spa-gg's list is in the merge's report.

### Round 9 (17-12-2026)

Round 9 went in six pieces, each in its own worktree on 6cdadf9 and merged together after: the small leftovers
(`small`), the RAM's addresses as pointers (`pointers`), the cartridge's data by name and type (`rom`), the magic
numbers (`enums`), the shape of the control flow (`flow`) and the names and comments (`names`). Each piece's own
account follows as it wrote it (its numbers are its own, measured on 6cdadf9 with its piece alone); the last part is
the merge. The meter from 6cdadf9's C (as the generator writes it, measured again with this round's meter) to the
merged C is in `build/r9-merge/report.md`.

#### The small leftovers

The piece `small` took each of the meter's small keys at 6cdadf9 and either took it to 0 or left it counted and
explained in the README. Each site was listed first (`build/r9-small/report.md` has the census, site by site).

- **The functions that go on into the next one.** Of the 17 `chained_functions`, 16 are the original's helpers: the
  function calls the next one before its last line too (13), or calls it with CALR and returns (3: `UpdBossTileMap` at
  3A07D7, `Obj4A_DrawHold` at 3D0043, `r18_Menu_Run` at 3D661C, each followed in the listing). The meter (0.2.0) counts
  them apart as `helper_tails`, accepted. The one left was no function: `r12_Menu_GoAct` is reached only from
  `r12_Menu_Retry` (its JR Z at 3D6354 and its code running on), so `names.txt` and `symbols.txt` make it a label of
  the code (`code`), and its comment goes into Retry's. enums.txt's target follows (`Object.Signal@r12_Menu_Retry`).
  `chained_functions` 17 -> 0, the program's functions 3116 -> 3115.
- **The jumps the code cannot make.** The meter splits them like the bus's count: the game's (`invalid_jump`) and the
  Pocket's side, `bios*.c` and `pocket_*.c` (`pocket_jumps`): 67 = 53 + 14. Each table's length was checked against
  the code after it: the animation scripts' command table (15 entries of 3 bytes at 23E50F) is followed by `as0_End`,
  which is what entry 0 runs, but nothing shows a script with a command 15; the conditions' table (10 entries at 23E7F4)
  by `asB_PlaySound`, no entry. The tables reached by an index the code takes from a RAM variable (23BDAE, 23BE29,
  39DA36, 3CE52F) stay open: round 7's reason holds, the variable is not proved before its first store. The 18
  copies of the scripts' dispatch are the flow piece's.
- **The RAM by address.** `bus_access` (8) are all `ram.c`'s own: where its accessors fall back to the bus for an
  address that is not the work RAM. The game's calls of those accessors were counted nowhere: `ram_by_address` (51) is
  new, the RAM the game reaches through an address it holds or works out (the save data's copies, the link's buffers,
  the demo recorder, the sound queue, a field at an offset from a record's address).
- **The RAM's names kept as macros.** `tools/ram_variables.py` (0.1.1, `unused`) leaves out of `program.h` the macro of
  a RAM name no code names: 23 (the BIOS's object list `BObj*` 16, its sprite and map transfers 6, `PalColEntries`),
  each marked in `ram_variables.txt`. `GlobalTimer` and `GlobalTimerLo` were kept because `ClearSprites`' loop count
  (`count = 0x4000u;`, 40h in the register's high byte) read as their address: `ram_literals.txt` says it is a value
  (`ram_literals.py` 0.1.1 does not look for a value of the Pocket's side among the game's numbers), and
  `GlobalTimer` is a C variable now. `PowerUpPosX` and `PowerUpSpeedX` were `u16` where the object's fields are
  `int16_t`: typed `s16`, they are `POWERUP_OBJECT->PosX` and `->SpeedX`. `ram_variables` 53 -> 26.
- **Names and comments.** `SubBCDLong`'s three temporaries are the minuend's bytes 0, 2 and 3 (`local_names.txt`);
  `Bios_VBlankInt` and `Obj29_Main` got their steps' comments (9 lines of `block_comments.txt`, the worker's drafts read
  against the C). `temp_names` 3 -> 0, `long_uncommented` 2 -> 0.
- **Left as they are, and why** (each in the README with its number): `split_stores` 13 and `whole_bits` 27 (a word
  stored as two bytes, a byte's bit tested on its 16-bit field: C's way of saying it), `copy_backs` 8 and
  `result_pointers` 3 (`CopyNumTiles` and `CopyNumTilesInv` move a source pointer their caller goes on with; three
  functions hand back an object pointer before an early return; `CheckGameReset` reads the handle it is given),
  `context_registers` 3 (`table.c`'s interface to the runtime, which no game code reads), `wide_access` 11 (a byte at an
  offset a script gives), `address_constants` 14 (the save blocks' places in the flash, the interrupt levels'
  registers, the system call's return). `ram_struct_reads` (31) is the pointers piece's, `rom_offset_reads` (15) the rom
  piece's, `loop_forms` (1) the flow piece's.

The meter, 6cdadf9 -> this (`build/r9/g2`): the fifteen small keys 275 -> 212 (-23%; with the parts the meter now
counts apart added back, 275 -> 242): `chained_functions` 17 -> 0 (`helper_tails` 16), `invalid_jump` 67 -> 53
(`pocket_jumps` 14), `ram_variables` 53 -> 26, `temp_names` 3 -> 0, `long_uncommented` 2 -> 0, the other ten as they
were. `ram_by_address` is new, 51. Functions 3321 -> 3320, lines 62456 -> 62460, `bookkeeping_names` 795 -> 794.
Up: `partial_writes` 59 -> 62, `magic_numbers` 683 -> 685, `u32_values` 1846 -> 1847, clean lines 994 -> 993 per
thousand, all in `LoadSoundGroup`, which comes out of `by_part` and `halves` in one of two forms: with its group id
in a `word32` (6cdadf9's `build/r8-merge/m5`) or with the id's bytes written by masks and the parameter copied in
(`wa0_in`: these generations, and the one round 8's merge named enums.txt's target after). None of this round's
changes reaches it or its callers. The likely cause is `by_part.py`'s loop over `set(cuts) | set(groups.parent) |
set(wide.parent)`, where the first slot of a group decides its cuts and a set of tuples of strings is ordered by each
process's hash; `sorted()` there, and two generations with different `PYTHONHASHSEED` compared, would settle it.
Checked on the final generation: structure 0 problems over 3115 functions and every planted fault found, 0 lines
re-keyed, code targets 173 of 173, the MSVC build with no errors (the 3 C4305 of before), 66 of 66 scenarios the same
in state, picture and sound (run from the main tree, whose references are kept), `check_casts` 0 differences; the
meter not saved (the merge does).

#### The RAM's addresses as pointers

The piece named "pointers" (`build/r9-pointers/report.md` has the numbers): the 32-bit values that are the address of
an object or of a record of the work RAM, or a place a fixed distance from one.

**The census.** The local worker put each of the 1846 `u32_values` of 6cdadf9 in one class, from its uses in its
function (`build/r9-pointers/census.tsv`, a draft: the report has the check of a sample of each class):

| class | values |
|---|---:|
| two 16-bit values carried in one register (`split32`, `passed32`, a register handed on whole) | 556 |
| an address of the RAM (or of the console's video and I/O: the worker does not tell them apart) | 382 |
| a number | 348 |
| a reference to the cartridge | 268 |
| a 16.16 position or speed (the worker calls many register pairs so) | 161 |
| unknown | 59 |
| a jump's target | 41 |
| a RAM address kept in a 32-bit field | 31 |

So at most about 410 of the 1846 are addresses of the RAM, and the RAM's addresses alone cannot take the count under
1200.

**What is typed** (`tools/ram_pointers.py` 0.1.0, the last pass of all, after the names, the casts, the halves and the
comments, so the names table sees the C as before):

- **An object moved by a distance.** The animation code hands the address of an object's `AniScript` (object + 1Eh)
  from command to command (`DoAnimScript`, `asJ1_SpriteWait`... `asCond_*`) and reads the object back as
  `OBJECT(x - 1Eh)`; the collision routines are given `obj_addr(self)` and read `OBJECT(object)`. A value the C reads
  as `OBJECT(v - K)` and is only given `obj_addr(p) + K`, another such value of the same K, a call that hands one back
  or 0 (K = 0) is a `struct Object *` that holds p: `OBJECT(v - K)` is `v`, `obj_addr(p) + K` given to it is `p`.
- **A record of the RAM, the same way.** A value the C reads as `M(v - d)` with a record's macro (`DEBRIS`,
  `SLOTREEL`, `RTCTIME`...) and is only given such values, a pointer of its type as `rec_addr(q) + d`, or 0, is a
  `struct S *`. Where it is given a place inside an object, `obj_addr(p) + n` (the debris' pieces at 38h, 40h, 1Eh and
  2Eh of the object, a slot machine's reels, the RTC's buffer), the pointer is `IN_OBJECT(p, S, n - d)`, a macro of
  program.h: the record that far into the object.
- **Where the program takes it as a number** (a mask, a comparison, a callee that is not typed, a field it is stored
  in) it is `obj_addr(v) + K` or `rec_addr(v) + d`, the number it was.

Why it is faithful: `obj_addr(OBJECT(a))` is `a` for every address of the work RAM, and the objects are there; that
is the convention `object_pointers.py` has kept since batch 11. A record's macro gives `spa_rec(a)`, which for an
address inside an object is the RAM's byte (the objects stay at their Pocket addresses), the object's own byte n bytes
on: `IN_OBJECT` is that byte. On the Game Gear the RAM is one array (`ram_at`, `spa_ram` at 8000h) and a pointer is
its 16-bit address, so both forms are the same byte there too, with no lookup.

**What stays a number, and why** (`OUT/ram_pointers.txt` lists every value read as a record that stayed one):

- the addresses of the console's video and I/O, the flash chip and the BIOS's registers (not the work RAM);
- the walks over bytes or words (`++`, `+=`) and the plain accessors (`RAMBYTE`, `spa_read8`...): the bus's form,
  which `ram_records.py` keeps as numbers on purpose, since a walked pointer leaves its variable's storage;
- the values handed in or out through a result struct's member: `results.py`'s structs are not typed;
- the link's and the save data's buffers, which may be the RAM or the cartridge (`Comm_Init`'s source);
- a value read as records of two kinds (`DoGlobalScrFade`'s colour at -2 and at 0), or stepped once typed
  (`WriteHitboxData`'s `dest += 2`);
- the prototypes spa-gg writes by hand (`src/spa_hand.c`: `AddSpriteObject`, `CopySprites`, `RefreshPalettes`,
  `GetCollValue`, `GetCollDataPtr`, `GetLevelTileXY`, `WaitSomeFrames`, `BGCollChk1`-`4`), so its own C needs no
  change.

**The numbers.** 85 values (86 lifetimes) are pointers now: 63 objects, 16 debris pieces, 5 slot machine reels and 2
RTC buffers; 33 of them parameters, one in each of 33 functions (the animation commands and conditions,
`SetAnimScript`, `Obj_LoadCollRad`, the debris' and the reels' routines), 52 locals (`InitializeRNG`'s RTC buffers
among them). 50 reads of a record by
number became the pointer, 31 objects' addresses given as the object, 12 records inside an object. `u32_values`
1846 -> 1761, `ram_struct_reads` (`OBJECT(number)` and the like) 31 -> 14, 17 lines more (declarations split); casts
and partial writes as they were. The C is `build/decompiled` with this pass and nothing else. The checks: structure 0
problems with every planted fault found, 173 of 173 code targets, 66 of 66 scenarios the same, `check_casts` 0
differences against a full `--no-plain-casts` generation.

**The word32 unions.** None of round 8's unions that were looked at is there only because the value was an address: the ones a
split address feeds (`asJ5_Copy1`'s `obj_data_addr`, `asJ6_Copy2`'s `obj_field_addr`) get their high half written with
another value after (the jump table's bank), so the union holds a register that is reused, not an address.

#### The cartridge's data by name and type

Round 9's piece on what the C still reads of the cartridge by a reference (rule 6 of the decompilation's standard:
the data is a table or an asset with a name and a type, never a place). A census of 6cdadf9's C, freshly generated
(`build/r9-rom/census*.tsv`, its script beside it), took each site, followed the reference through the function's
locals to where it starts, and found:

| where the reference comes from | views | values | raw reads | page links | all |
|---|---:|---:|---:|---:|---:|
| a table by its name plus an offset (`ROM_REF(T) + ...`) somewhere in it | 43 | 91 | 38 | 15 | 187 |
| identity: a reference the game keeps in its RAM (a field, a variable) | 147 | 32 | 37 | 6 | 222 |
| identity: a reference a caller hands in (a parameter) | 93 | 52 | 36 | 10 | 191 |
| identity: a reference read from the data (a pointer or a link in a record) | 6 | 7 | 6 | 0 | 19 |
| a function's result | 12 | 2 | 9 | 8 | 31 |
| a number | 5 | 4 | 1 | 0 | 10 |
| all | 306 | 188 | 127 | 39 | 660 |

(a view is `VIEW(ref)->Field`, the meter's `rom_struct_reads`; a value `ref_u16(ref)`, `ref_value_reads`; a raw read
`ref_read16(ref)`, which the meter did not count; the first row counts a site where any of the reference's sources
is a table, whatever else is: an index from the RAM added to a table's reference is there.) Every record a view
reads has its struct and its fields in names.txt (57 records; `LevelObj` 82 reads, `LevelHdr` 18, `TileRows` 16,
`ObjDef` and `TubeCmd` 11 each).

**What a reference is.** Two in three sites read a reference that is identity: what the original keeps in its
state (an object's level record `LvlData`, a script's place, a palette list) or hands to a routine. The RAM keeps
the Pocket's 4 bytes (it is compared byte for byte with the original's), so the C converts the reference where it
reads it, as round 8 found (`ref.h`: on the PC the address, in a port with `NGP_REF_PORT` the place in the asset's
array: the index of the assets the standard asks for). They are already one conversion per record per function
(round 8's census); typing them where they are stored is not possible in 4 bytes, and typed parameters move the
conversion to the callers (more of them) and hold a pointer across a call, which spa-gg's copies forbid. So they
stay, and are the most of `rom_ref_reads` (291) and `ref_value_reads`.

**The walks of one table as indexes** (`tools/rom_indexes.py`, after the page links, which turn a `ref_step` into a sum
it can read). A local that is set to a table's reference plus an offset, stepped by constants and read at (nothing else:
not handed on, not stored, not compared) is the place of an element of that table; where its first use is an assignment
at the function's top level and every offset is whole elements (the reads' width or the record's size), it becomes the
element's index and each read the table's element by its name:

    rom_byte = ROM_REF(KeyDirMask) + keys;  direction = ref_u8(rom_byte);
    ->  rom_byte = keys;  direction = ROM_AT8(KeyDirMask, rom_byte);
    entry = ROM_REF(SSObjSizes); ... limit = ref_u16(entry); entry += 2u;
    ->  entry = 0u; ... limit = ROM_ROW(ROMWORD, SSObjSizes, entry)->Value; entry++;

`ROM_AT` where the table's array is of the element's type (the read the table's other readers use: the PC's build notes
a read past the end and reads what the cartridge has there), `ROM_ROW` (round 7's, rom_data.h) where it is not (it now
pastes the table's name as written, `table##_ADDRESS`: a table that is a part of another is a macro,
`(&Font_Tiles[0x1900])`, which `ROM_REF(table)` expanded before pasting). A read in place, `ref_read16(ROM_REF(SineVals)
+ (uint8_t)(phase << 3))`, is the same: `(uint32_t)ROM_AT16(SineVals, (uint8_t)(phase << 3) / 2)` (a raw read of 8 or 16
bits widened back to its 32 bits; the casts pass drops what both compilers do not need). The address read is in every
case the table's reference plus the index times the size, in 32 bits, as before. 17 locals (18 reads) and 11 reads in
place. Of the 176 reference locals it looks at, 147 are handed on whole (to a function, to the RAM, into arithmetic), 8
have an offset that is not a whole number of elements by its form (`(int16_t)(CurLevel * 0xEu)`: a cut the code cannot
show never happens), 2 are stepped by part of an element, 2 are read before they are set at the top level:
`OUT/rom_indexes.txt` lists each. An index is a `uint32_t` (the register's width, so it wraps as the sum did): the
meter's `u32_values` counts the 16 that were `RomRef`, which it does not count. `tools/check_code_targets.py` follows a
jump table read by `ROM_ROW` as one read by `ROM_AT32` (three are: `Obj66_Kinds`, `RoomJumpTbl`, `PuzzView_Modes`,
arrays of bytes read as `ROMLONG` rows).

**The page links.** Two new rules in `tools/page_links.py`, which need no range: a move whose low half is the base's
own low half masked, `LINKED(b, b & 0xF800u)`, is `b & 0xFFFFF800u`; one whose low half is the base or'ed with a
value of 0-FFFFh, `LINKED(b, (uint16_t)(b | v))`, is `b | v` (both the same value whatever b's page and width:
`DoPauseCursor`). `ref_link` is written as its low half where the value ranges put its base in page 0, and a move
that is the left side of a sum with a table's reference counts as converted where it goes (the sum is 32 bits on
both compilers). 39 -> 37. The 37 left: 8 `ref_link`, the sprites' and the title cards' 2-byte links (the data's
own; the title cards' base is `GetCurrentLevel`'s word32, whose range the analysis does not follow through the
union), and 29 `LINKED`/`PAGE_ADD` whose base nothing bounds: a 16-bit step of a 32-bit register in a loop whose
count the intervals do not tie to the pointer (`ApplyPalettes`, `CopyScr1Buf`, `CopyScr2Buf`, `CopySprites`), the
level's gone-cells bitmap at a product of two RAM values (`DrawLvlBlock` 6, `ChkFGCellGone`, `SetFGCellGone`), and
the halves of values passed on (`AddSpriteObject` 4, `Puzzle_DrawSlot` 4). Writing them as 16-bit values would
assume what the code does not show (that the product is under 10000h, that the loop ends before the page does): it
is the original's own move and stays, counted.

**The meter.** A new key, `ref_raw_reads` (`ref_read8/16/32`: a datum read by its place at 32 bits, what was left
uncounted): 127 in 6cdadf9's C, 116 after this round; `ref_value_reads` 188 -> 170, `page_links` 39 -> 37.

#### The magic numbers that were left, by name or with their reason

Round 8 left 699 magic numbers (685 on 6cdadf9's own C, regenerated). This round names the ones the code explains and keeps the rest as
numbers with the reason written down, so the meter splits its key in two: `magic_numbers` counts what is still to name,
and `magic_kept` (new) what `tools/enums.txt` keeps as a number and says why; their sum is the raw count, which stays
in sight. `noise_report.py` 0.2.0 takes both from `enums.split()`.

`tools/enums.py` 0.2.0, what is new:

- `keep`: a set's `keep VALUE...  # why` keeps those values of its targets as numbers (the reason is required), and a
  `keep NAME TARGET...` block, with its comment above, keeps every number of its targets: a register handed on whole
  (`PlaySound`'s first argument is what `CalcZ80SndCmdID` left in it, the volume and the command together;
  `SetPaletteList`'s slot), a local that holds two things in turn (`r07_Dtl_Load`'s rank, then its palette's place;
  `ChkDuelRings`' game mode, then its level), a layout's kind that no code tells apart beyond its steps.
- `KEY&`: a target that applies only where the number masks the name, tried before `KEY`. A local that holds a level
  with the act in its low bit (`ContSel_Run`'s `highest_cleared_level`, `ActSel`'s `CurAct`) takes `LEVEL_ACT_2` at
  its masks and the level's names at its comparisons.
- A mask of more than three bits takes a name only where an entry is that mask whole: `GlobalTimerLo & 7u` is
  `TIMER_EVERY_8F`, never `TIMER_TOGGLE_1F | TIMER_STEP_2F_OF_4`.
- `*.Member` (a record's member through an address, `BIOS_WORK->BattFlags`) gets the member's type where every struct
  that has the member agrees on it, so its masks that clear bits take `~` the flags too.

The sets added (each with a comment saying where its values come from): the BIOS calls' numbers (`SYSTEM_CALL`, from
the BIOS's vector table names), the frame counter's masks (`GlobalTimerLo`: every 8 or 16 frames, the toggles of 1, 2
and 16 frames, the steps of 2 frames in 4 and 4 in 8), the act bit of a level index, the ranks (`RankList`), the
palette slot's fields (`SetPaletteObj`: the line and the plane), the reset combination, the cycled palettes of
`InitLvlPalAni`, the name entry's grid (letters 16 a row and kana 15 a row, from `NameEnt_Alpha`), the text codes of
the kana pages and voicing marks, the font lists of `LoadFontTiles`, the puzzle's parts, the bosses' scripts and arm
commands (Boss 6), the sound test's buttons and rows, the pause modes, the extras, the debug options' cursor, the duel
ring states, the link's ends and the rooms' choices, the puzzle viewer, the camera's limits, the duel's level
progress (7 to 0Bh, which round 8 left), the flash chip's maker and size (`Bios_GetFlashID`, hardware.md), the path
swapper's modes, the triangle bumper's options, the special stage's letters and objects, the angle's quadrants, the
link choices of the duel act select (`Comm_SyncChoice`), the title animation's steps, and more targets for the sets of
round 8 (levels, palettes, pads, tile flags).

A set that names a value where round 8's did keeps round 8's name for it: `TCardAct_None` hands its creator
`SIGNAL_DONE`, and the title card's set, `TCARDSIG`, names that 1 too (`TCARDSIG_PART_DONE`), not the number.

Fixed from round 8: `ChkDuelRings`' local is the game mode and then the level, so level 4 was written
`GAME_DUEL_RINGS`; it is kept as a number now (a name of either would be wrong at the other's sites).

`Object.Signal` and `Object.Param` (254 sites): the local worker drafted a block a family from dossiers of every site
with its code around it, and every block was read again against the code, whole protocols at a time (who sets the
value and who tests it). What came out:

- A parent that waits with `self->Signal != 1` after it made a fade, a menu sprite or a title card is waiting for
  round 8's `SIGNAL_DONE` (the fades end with `obj_from_ref(self->Creator)->Signal = SIGNAL_DONE`): the waits take
  that name (23 functions), not one name a family.
- The fades take the frames between their steps in their Signal (`self->PosYfct8 = self->Signal`): a delay, kept as a
  number in the 17 functions that make a fade (`FADE_DELAY_KEEP`; `ContScr_FadeOut` writes its 3 into its own Signal
  and clears it on the next line, the original's own); `DoDelayedBGM`'s Signal is a sound group (`SNDGRP`).
- Named: the shots' hit (80h, the bosses laugh), the player's in-play flag, the title card's two steps, the end-of-act
  card's options, a boss explosion's sound, the special stage's result and its no-emerald start, the title screen's
  answers (FFh waiting, 2 pressed, 63h the continue select left), the title menu's direct entry, the link's result
  (FFh waiting, 7Fh timed out), the data reset's mode, the puzzle's start, Last Utopia's and Silver Sonic's parts and
  effects, the Grounder's facing, the bumpers' scored flag, the Gigantic Angel switch, the path mover's direction
  bits, the continue screen's answer; the levels (`r07_Dtl_Load`'s Signal, the top five's Param), the rooms (the name
  entry's ends, the game's Param that `Game_End` hands back) and the link's ends where the value is one of those.
- Kept, with the reason in `enums.txt`: timers counted down in Param, Knuckles' cutscene steps counted in the
  player's Param (an ordinal), the duel result's pose index, the room manager's menu row, the trial mode the marks
  hand `GetRankGoalTime`.
- Left as numbers (43): where the receiver's use was not followed this round (the endings' Param to their creator,
  the debug screen's, `r08`/`r17`'s modes 1 to 4, `r07`'s Param, a few objects' own flags).

The block comments are keyed by the words of their statement and the next two, which count a macro call
(`TILE_PAL(n)`): one statement of `r0C_Best_Load` changed its key with the new names, and its line in
`tools/block_comments.txt` has the new key (the statement checked to be the same one, with only numbers turned into
names); every other line of the table lands on the same statement as before.

`check_structure.py` writes into the folder it checks its own generation, made with the references' traces, jumps and
banks, and that one prints three functions otherwise than a generation without them: `LoadSoundGroup`,
`PrintBCDNum` and `DoSomethingVDP` take their parameter as masks (`(palette & ~0xFFu) | ...`, parameter `palette`)
where the plain generation has a union (`word16 palette = { palette_in }`). Both are faithful, but `enums.txt` keys on
the parameter's name, and in the checked C round 8's `LoadSoundGroup(wa0_in)` had lost its 37 sound groups (and the
two others their tile flags): the sets now name both (`LoadSoundGroup(wa0)`, `PrintBCDNum(tile_flags)`,
`DoSomethingVDP(palette)`).

Measured with this meter on 6cdadf9's C regenerated (`build/r9/base`) and on this round's plain generation: the magic
numbers 685 -> 43 still to name, 0 -> 155 kept with their reason (raw 685 -> 198; 3172 numbers by name, 134 sets, 783
names in `enums.h`, against 2661, 52 and 573); every other key the same. The full check on the final generation
(`build/r9/final5`, check_structure's C): structure 0 problems over 3116 functions and every planted fault found, 0
lines re-keyed, code targets 173 of 173, MSVC with no errors (the 3 C4305 of `zone_aerobase.c`, from before), 66 of
66 scenarios the same in state, picture and sound, names 0 left out, block comments 34 left out as on 6cdadf9.
`check_casts.py` stops on 6cdadf9's own C (a `KeyError` in `check_file` for 55 functions whose statements it does not
pair, the same on that C compared with itself): with those functions skipped it reports the same 2,310 differences on
6cdadf9's C against itself as against this round's, so it says nothing of this piece either way; every line of this
round's C is the base's once the names of `enums.h` and the numbers are folded (0 lines differ), and `enums.py` works
every replacement out again from the defines.

#### The shape of the control flow, second pass

Round 8 left four things in the flow: functions nested more than five levels (10), a loop that tests a call in a
form the writer did not take to its head (KillChildObjs), the tails written again before the same end (78), and
DoDuelLink, which took a control variable and stopped being faithful. This round:

- **Guards that leave, in the deep functions** (`structure.py`, `guard_clauses`/`guard_in`, `NEST_LIMIT`). In a
  function whose statements nest deeper than five levels (the meter's `nested_depth`), an if with no else whose then
  side leaves (return, break, continue) and nests three levels or more, with a shallower rest after it that leaves
  too or goes on into a bare way out, is written the other way round: "if (c) { deep; leave; } rest; return;" is
  "if (!c) { rest; return; } deep; leave;". The same tests in the same order, the same statements on each way: only
  which side is written first changes. Only in those functions, so the rest of the C does not move.
  CopyFontTile's dispatch after its reading loop (five control variables tested level by level) is now five ifs in a
  row; CopySprites and r0F_Top5_Main lose the level they had over.
- **`while (f())` past an empty block** (`emit.py`, `tested_head`): KillChildObjs' loop body was the call's block,
  an empty block (where the loop's label was) and the test; the empty block no longer stops the call from going to
  the loop's head: `while (ChkNextIsChild(&child))`.
- **DoDuelLink**: the cause was `decompile.CONTROLS_FOR_COPIES`, which `decompile_program.py` turned on in an earlier
  round: `fewer_write_backs` took a way of writing a function with one control variable more where it wrote two
  fewer results back before a return. DoDuelLink's joined way wrote them back before 2 returns with `L_23F454`, its
  usual way before 4 with no variable: 2 + 1 < 4, the joined way won. But `results.py` hands those results back as
  a struct (`result_out`), where the stores before a return are what the return hands back, not copies: the trade
  bought nothing and cost the function its faithfulness. It is off now; DoDuelLink is faithful again, and so is one
  other function the trade had given a variable (asJ1_SpriteWait loses `L_...`). `copy_backs` does not move.
- **The long shared tails as functions of their own** (`names.txt`, `symbols.txt`): where the original keeps a run
  of code once, at a label several jumps go to, and the structurer wrote it again at each, a func row at the label
  makes it a function, and each jump a call of it: `Puzzle_OptSwap` (3D52F3, Option leaves, B swaps the view: written 5
  times in Puzzle_Buttons, up to 15 statements each), `Obj41_OffScrn` (3E0430, twice 8 statements in Obj41_WaitPlr)
  and `Obj62_FrameHit` (3E0E00, twice 7 in Obj62_Frame).
- **Names and comments again.** The tails written once and DoDuelLink's way change the values of 11 functions, so
  `tools/local_names.txt` lost 22 lines and `block_comments.txt` 17 comments. The names were drafted again by the local
  worker (`gen_nonames.py`, `local_names.py dump/check/merge`) and read against the code (r0F_Top5_Main's three act
  values had come back crossed; a value written only as 0 gets no name), and `tools/local_names.txt` has 0 lines left
  out. One name needs `tools/enums.txt` with it: LoadSoundGroup's group is `requested_sound_group_in` now, and
  `enum SNDGRP` is keyed to that parameter (without it the 36 `SNDGRP_*` at the calls go back to numbers). The
  comments of the six functions were put again from the ones they had, before the statements they are on now
  (`block_comments.py merge`); the ones that told the code now in Puzzle_OptSwap and Obj62_FrameHit are gone, since
  those functions' own comments say it.
- **The meter**: `duplicate_tails` counts a copy only where the run it shares with an earlier one is longer than
  `FLOW_SHORT_TAIL` (4) statements (an if, loop or switch counting with what it holds): a few statements written
  again before a way out is C as a person writes it. `duplicate_tails_all` keeps the count of every copy (round 8's
  measure), so the raw total stays in sight.

6cdadf9's tables generated again (`build/r9-flow/base0`) -> this: `nested_depth` 10 -> 7 (CopyFontTile 7 -> 5,
CopySprites and r0F_Top5_Main 6 -> 5, DoDuelLink 8 -> 7), `loop_forms` 1 -> 0, `duplicate_tails` by the new rule
15 -> 9 (every copy, `duplicate_tails_all`: 78 -> 68), faithful functions 3150 -> 3157 of 3321 -> 3324 (948 -> 949 per
thousand; DoDuelLink, Obj41_WaitPlr, Obj62_Frame and Obj62_PrepClaw faithful again), strict 3060 -> 3070 (921 -> 923),
register names 731 -> 714, lines 62460 -> 62244, `u32_values` 1847 -> 1844, `casts` 2286 -> 2285. Up: `rom_struct_reads`
and `rom_ref_reads` +3 and `bookkeeping_names` +1, all in asJ1_SpriteWait and asJ3_Wait: without its control variable
asJ1's loop reads the wait command where it is (`ANIWAIT(ani_wait)->Frames`, four reads more, where one pointer was set
at the top of the old loop), and asJ3_Wait, which asJ1 hands its script pointer, takes the name from it
(`ani_wait_2`, and the pointer it sets `ani_wait_3`). The control variables' reads (`L_...` read, not written) 80 -> 78.

What is left, and why:
- Nested deeper than five: NameEnt_Main 11 (control variables tested level by level), LoadObjects 10 (three loops,
  rows, columns and the objects of a cell, with the tests of each object inside: no side leaves the function),
  Obj5D_Load and r0C_Best_Main 7, DoDuelLink 7, Obj69_Main
  6 (a chain of `!=` cut by an endless loop), ActSel_MoveCur 6. Their deep sides do not leave, so turning them round
  would put a goto or a copy in; a named function for the deep body is the next step where check_structure allows it.
- The 9 long copies: NameEnt_RunPg0/Pg1/ABC/Del/End (6 statements before the shared draw: each a run of its own page),
  SkipTop5Dup, Obj_PltfrmMain, SpcStg_Object, r0C_Best_Main; the 59 copies of four statements or fewer are C as written.
- The control variables: NameEnt_Main 26 reads, CopyFontTile 20, Obj32_Main 10, ActSel_MoveCur 6, r0C_Best_Main and
  Boss2_Main 5, PathMove_Roll 3, SndTest_CharRun 2, SSSonic_Slip 1: no shape the structurer has (guards, switch,
  joined ways) takes them out without a copy or a goto.
- A fault of the checks, found here: `check_structure.py OUT` regenerates the C into OUT, and what it writes is not
  what `decompile_program.py` writes (no halves of the parameters written in part, so `DoSomethingVDP(palette_in)`
  and `LoadSoundGroup(..._in)` are no enum targets there: 52 `TILE_PAL(...)` and 16 `SNDGRP_*` back to numbers, 3 more
  partial writes). Round 8's `build/decompiled` and the saved meter are that C. This piece ran the structure check on
  a copy (`OUT_struct`) and built, ran and measured the generator's own C.

#### The names, the comments

Round 8's names, read again: the eight functions the worker named wrong, the 69 parameters left with a name of their
callers, the 32 block comments out, every block comment and every function comment checked against the C, and the
register names by option C. `build/r9-names/report.md` has the whole account.

- **Read by hand.** The eight functions the worker got wrong in round 8 (`Boss4_ChkHit`, `Boss5_Main`,
  `Plr_ChkBalance`, `r0C_Best_Main`, `asCond_LE`, `ChkFloorSens`, `AirCollWallR`, `asJ6_Copy2`) and the 69 parameters
  of `param_names_left.txt` were read value by value. A line read by hand carries a `!` before its fingerprint in
  `tools/local_names.txt`: `use_names` applies it before any rule, and `NAME` `-` keeps the value unnamed. The table's
  other line for the same value goes. `tools/local_names.py` (0.3.0) keeps those lines on a merge and never asks the
  worker for them.
- **Where a name comes from (`use_names` 0.4.1).** The 69 parameters had one cause: a callee's parameter named after
  one caller handed the name to the other callers, and they voted it back (AddSpriteObject's attribute was
  `ani_timer`; a palette `speed_y`, from 21 callers of `Coll_AtkPlrHurt`). The evidence is now weighed in tiers, and
  the first with any decides: the value's own uses (fields, globals, macros), then the table, then the parameter of a
  callee whose name is its own, then a bookkeeping name's stem, then a callee's parameter or result this pass named,
  last the callers (two at least, and not the name coming back from this very function). A name taken from the callers
  is not handed on to the callees. The table goes after the value's own uses and before the guesses: in between, a
  single callee's parameter had overruled the line read for the value (`ShowRingCounter`'s ring count was `digit`,
  after `AddObjectSprA`).
- **Option C: what only carries has no name.** `use_names` names the values, finds on the C it would write the ones
  that only carry a register's value through (`pass_through.py`), and names again without them: their webs keep the
  register's name and count as such. `pass_through.py` (0.1.2) took every line up to the first that does not end in
  `;` as declarations, so in a function with no `if` or loop the whole body was, and every value of it carried: round
  8's "418 of 731 carry" was 186 by the same C. It also sees a piece handed on (`(uint16_t)v`, `(v >> 16)`) and a
  declaration's initialiser as the copy it is.
- **The BC of the boss states.** Silver Sonic's and the Last Utopia boss's state routines hand BC on from one frame's
  routine to the next: what the last call left there (the camera's limits, a sound's result), which the sound driver
  then reads as a volume. The table had 76 names for it (`boss4_self`, `hit_state`, `attack_selector`...), none true;
  they are `-` lines read by hand.
- **The block comments.** The 32 left out in round 8 were placed again by hand: 28 on their step, 4 dropped as the
  copies of a comment already there. The worker read every block comment and every function comment against the C of
  6cdadf9 and flagged what it found wrong; each flag was read: 30 block comments and 18 function comments of
  `symbols.txt` corrected (a room's name, a flag's, what a test checks), the rest false (most of them turned up and
  down around: the game's Y grows upward). 850 lines, 0 out.
- **The names the table did not have.** The values the new tiers left with no name were asked of the worker again
  (2109 values, with the function's C and the uses of each): 321 came back with a name, 1788 with none, and 14 answers
  were refused by `local_names.py`'s check. 301 lines are new in the table. Four samples of 100 values whose name
  changed from 6cdadf9 were read against the C; what each found wrong was fixed in the tool or by a `!` line (the
  third: 5 wrong, among them two old lines of the table and one of the worker's). The last one is below.
- **`enums.txt` follows two renamed targets.** `PlaySound(word)` is `PlaySound(sound_number)` and
  `AllClear_EmrRun:ani_timer` is `AllClear_EmrRun:spr_attr` (the value is the sprite's attribute), and
  `ExecMonitorItem`'s first parameter keeps `item_type` by a line read by hand: no number named in 6cdadf9's C lost
  its name (2686 names in the C before, 2704 now).
- **What option C costs the meter, said as it is.** Against 6cdadf9: `register_names` 731 -> 1065, `bookkeeping_names`
  795 -> 447, `clean_functions` 920 -> 812, `faithful_functions` 948 -> 901, `strict_functions` 921 -> 831. Of the
  1065, `pass_through.py` finds 355 that only carry a value through (before: 186 of 731, by its fixed rule); the other
  704 are values whose evidence is no longer enough (543 before). 397 functions are no longer clean, 383 of them for a
  register name alone (`xbc0` in 93, `bc0` 84, `wa0` 77, `xde0` 61: the BC and DE a routine hands to the next, as the
  animation scripts' `xde0`), 11 for a `carry` handed on (`flag_names` 0 -> 35), and 12 are clean now that were not.
  Before, those functions were clean because their registers wore a name of a caller or a callee (`speed_y` on a
  palette, `ani_timer` on a sprite's attribute): what the meter counted as clean was a wrong name. With the values
  that carry renamed apart (as round 8 measured), `clean_functions` would be 844 (923 before): the rest is the
  evidence rule, not the carrying. The other keys that went up follow the names: `context_registers` 3 -> 9 (a value
  left as `xiz`), `partial_writes` 59 -> 63 and `casts` 2287 -> 2295 (a register left with its name is written through
  its halves: `(bc0.whole & ~0xFF00u) | ...`), `magic_numbers` 683 -> 722 (`LoadSoundGroup`'s group was `wa0` and is
  `grp_id_in` now, so the 36 numbers its callers hand it are counted; a set of names for them is `enums.txt`'s),
  `temp_names` 3 -> 5, `stack_names` 0 -> 1, `duplicate_tails` 78 -> 80.
- **The fourth sample.** 100 values whose name differs from 6cdadf9's (seed 31, of 1905), read against the C: 3 are
  wrong (`GoalMarkB_Main`'s `act_number` on the top half of a 32-bit act counter, and the BC that `Knux_StandMain`
  hands to `Knux_DoFrame`, named `speed_y_2_in` in one and `angle_lo` in the other) and 17 doubtful, nearly all of
  them the BC or DE that `DoSpriteAnimat`, `Coll_TouchPlr` and the hit box routines leave for the next call
  (`fist_angle`, `body_angle`, `object_angle` for the same value in three objects). The meta was 0: not reached. The
  three are lines of the table (one of round 8, two of this round's merge of the worker's answers) that no sample had
  read; they are not values that only carry for `pass_through.py`, as a callee down the chain reads them (`DrawAtkBox`
  hands its BC to `DrawHitBoxes`), so option C keeps them. They go to the next round's reading, with the BC and DE
  chains.
- **The checks, on the last generation.** `check_structure.py --faults`: 3116 functions, 0 problems, every fault
  planted found (conditions 2319, statements 3811, cases 131, ends 3946); `apply_rekeyed.py --left-out comment`: 0
  lines; `check_code_targets.py`: 173 of 173 accepted; MSVC (Visual Studio 18 2026, `ngpref_decompiled`): no error,
  the three C4305 of `zone_aerobase.c` as before; `run_scenarios.py --jobs 8`: 66 of 66 the same in state, picture and
  sound; `check_casts.py` against a generation with `--no-plain-casts`: 11521 statements, 0 differences; the names: 0
  left out, 7346 values named; the block comments: 850, 0 out.

#### The merge

The six pieces were applied on 6cdadf9 in the order small, pointers, rom, enums, flow, names (flow's change of the
core first, in `tools/core`). What they disagreed on, and how it was settled:

- **The generator gave two forms of C.** `LoadSoundGroup`'s and `DoSomethingVDP`'s parameters came out as
  `wa0`/`palette` in one generation and `wa0_in`/`palette_in` in another (flow, rom and enums each saw it). Two
  generations into new folders were identical (with different `PYTHONHASHSEED`s too), and so was a generation with
  `check_structure`'s own arguments; only a generation into a folder that already held a C of an earlier generation
  differed. The cause: `halves.py`'s `global_names` read every header of the output folder for the names a union may
  not take, `enums.h` among them, and `enums.h` is written after `halves.py` runs, so what it read was the previous
  generation's, whose comments name those parameters as that generation printed them (`LoadSoundGroup(wa0_in)`):
  with `wa0_in` taken, the parameter was not renamed. `halves.py` 0.1.1 leaves `enums.h` out. Two generations in a row
  into the same folder are now byte-identical, and the structure check's C (`check_structure.py` regenerates in its
  folder) is the generator's: the merge ran it on a copy and the two folders differ only by `structure.txt`.
- **`noise_report.py`** 0.2.1: small's 0.2.0 (`helper_tails`, `pocket_jumps`, `ram_by_address`) with rom's
  `ref_raw_reads`, enums' `magic_kept` and flow's `duplicate_tails_all`.
- **`code_targets_accepted.txt`**: 3118 functions, s2's less 2 (small's `r12_Menu_GoAct` and round 8's
  `r12_Menu_Cursor`) plus flow's 3 tails.
- **The names table**: where flow and names named the same value, flow's line where flow had re-read the function
  after its change (`LoadSoundGroup`'s group is `requested_sound_group_in`, `enums.txt`'s `SNDGRP` names it: the 36
  numbers its callers hand it are `SNDGRP_*`), a line read by hand (`!`) over one that was not. Flow's lines on
  `Obj41_WaitPlr` and `Obj62_Frame` whose values the merged C no longer has were left out by the merge.
- **The block comments**: flow's re-placed keys; `DoDuelLink`'s HUD comment, whose statement the merged C keys
  differently, goes on the `ShowDuelHUD` call.
- **`enums.txt`**: enums' 134 sets with names' and flow's changes. Eight targets named variables the names piece had
  renamed (`ActSel_RushRun:sync_choice` is `cur_act`, `ContSel_Run:highest_cleared_level` is `level_idx`,
  `r0C_Best_Load:tile_flags_2` is `act_row`, `Coll_TouchPlr`'s first argument is `wa0`, `Obj69_Main`'s frame is
  `timer_phase`), and two named the form of `LoadSoundGroup`/`DoSomethingVDP` that no generation gives now: the
  targets follow the merged C, and the generation names 3159 numbers (3144 before).
- **Nine names read again** (`build/r9-merge/names/hand_merge.txt`, `!` lines): the three the names piece's fourth
  sample found wrong (`GoalMarkB_Main`'s `act_number` on the top half of a 32-bit act counter, always 0; the BC
  `Knux_StandMain` hands `Knux_DoFrame`, named `speed_y_2_in` in one and `angle_lo` in the other) keep their
  register's name, and so do four that enums found holding more than one thing (`PlaySound`'s first argument, the
  caller's whole register, which CalcZ80SndCmdID reads as volume and command; `Plr_InitRout`'s local, palette 27h and
  then the level, the lamp post and the character; `ChkDuelRings`'s, the game mode, the rings and the level;
  `r07_Dtl_Load`'s, the rank and then the flags `AddObjPalette` takes); `Bios_GetFlashID`'s two bytes were crossed:
  the byte at the chip's base is the maker (`maker_id`, `FLASHMAKER`), the one after it the device (`device_id`,
  `FLASHDEV`). `enums.txt`'s targets follow them. (`Obj69_Main`'s `speed_y` was already `timer_phase`.)
- **The names table again, with the worker.** `local_names.py dump` on the merged C asked 596 functions; 94 of them
  had a value no earlier batch had asked about (125 values), and only those were sent (the rest were asked in the
  names piece and answered null, by option C). The answers' check let through names with a register inside them
  (`taken_qbc0`, `cond_taken_palette_bc0`): `local_names.py` 0.3.1 refuses a register anywhere in the name. Of the 149
  names the merge then gave, the 101 on a register's upper half (`qwa0`, `qbc0`, `*_hi`: `compare_rank_time_arg1`,
  `spr_attr_pad1`, `cond_jump_pal_slot`) and 7 others that name the machine's handing on (`sound_ret`,
  `set_tmr0_input`, `call_arg_byte`, `result_y`) were dropped (`build/r9-merge/names/dropped.txt`): the prompt
  already says a half read only as a half has no name, and nearly all of them were wrong. 41 stay. The table:
  4623 lines, 0 left out.

### Round 10 (17-12-2026)

Round 10 went in five pieces, each in its own worktree on 52bcde7 and merged together after: the data's layout and
rule 6 (`layout`), the value ranges, the page links and the jumps' defaults (`ranges`), the pairs of 16-bit values in
one 32-bit register (`fixed`), the values handed from routine to routine (`chains`) and the check of the worker's
names (`namecheck`). Each piece's own account follows as it wrote it (its numbers are its own, measured on 52bcde7
with its piece alone); the last part is the merge. The meter from 52bcde7's C (as the generator writes it) to the
merged C is in `build/r10-merge/report.md`.

#### The data's layout

Rule 6 of the decompilation's standard asks that the ROM be only the source of the assets, and never their layout: no datum found by where the cartridge had it (its place, its page, a region the size of a chip). This round's `layout` piece is a census of what still depends on the layout, a plan by class of data, and a first class out of it: the tile sets. The C of the game does not change.

##### The census

**The loader** (console-decomp, `ngp/runtime/src/data_assets.c` and `game.c`). `spa` reads `assets/pieces/` and no dump (`ngp_game_load_data` → `ngp_assets_load`). It does not reassemble a ROM image: each piece is its own `malloc` (`end_section`), and `pieces[]` is only an index sorted by address. But the cartridge's address is the key of everything: `pieces.txt` is `NAME ADDRESS FILE` (5282 pieces, 1,912,432 bytes), and every read of the C is resolved by address: `data_at(address)` → `ngp_assets_data_at` → `piece_at` (a binary search of the piece whose `[address, address+size)` contains the byte). The 16- and 32-bit reads go byte by byte, so a read that passes the end of a piece goes on into the one the cartridge has after. `follows.txt` (358 pairs) is the layout made rule: the loader requires those pieces to be stuck together by address (`check_follows`), because the game reads from one into the next. The pointers inside the data go by name (`ref`, `ref24`: 4213 names; the loader computes the address), except `ref16` (2322: the low half of an address of the 64 KB page of the sprites, 200000-20FFFF) and `dist16` (59: the distance in bytes between two names). 65,148 `hex` lines are the bytes without a type. What nobody has: `test_stage1` reads 19,445 times past the end of the cartridge and 222,691 where there is nothing (level 0F reads beyond its tables; `run_scenarios.py`, `PAST_CARTRIDGE`/`NOTHING_THERE`).

**The data compiled into the executable** (`tools/rom_arrays.py`). Besides the pieces it loads, the generated C carries all the cartridge's data as C arrays (`build/decompiled/rom_data/rom_*.c`, ~11 MB of C): 2988 arrays, 1,912,432 bytes, which `rom_map.c` (always linked: `rom_past_note` brings it with any `ROM_AT`) references all. They are grouped by layout: 228 arrays join several pieces (the ones that follow, the ones a `dist16` spans, and the whole page of the sprites: `ROMBase`, 1878 pieces of 200000-20CB34 in one array). `rom_arrays.py` also reads the dump to generate: `ObjectPtrList_Past` (132 words that the program reads past the end of `ObjectPtrList`) comes from `rom/` and not from the assets.

**How the C reads** (52bcde7):

| what it reads | sites | how it reaches the datum |
|---|---:|---|
| `ROM_REF(NAME)` (837 names) | 1187 | `NAME_ADDRESS` of `rom_refs.h` = `ROM_DATA(array, offset, address)`: on the PC the Pocket's address |
| views `VIEW(ref)->Field` (`rom_struct_reads`) | 306 | `ref_at(ref)` → `data_at`: by address, in the pieces |
| values `ref_u8..ref_s32(ref)` | 170 | `spa_read8` → the bus → `data_at`: by address |
| raw `ref_read8/16/32(ref)` | 116 | same |
| `ROM_AT8/16/32(T, i)` | 158 | the compiled array `T[i]`; past the end, `ref_read(T_ADDRESS + i·n)`: by address |
| `ROM_ROW(VIEW, T, i)` | 23 | `VIEW(T_ADDRESS + i·size)`: the name and the index are there, and it reads by address |
| `TABLE8/16/32(T, offset)` | 65 | `data8(T_ADDRESS + offset)`: by address (offsets that are not an index, or that pass the end) |
| page links `LINKED`, `PAGE_ADD`, `ref_link` | 37 | the 64 KB page of the base plus 16 bits |
| numbers that are data addresses of the cartridge | 0 | (`0x2000E7u`, a code address, and the flash at 3FFFxx, are left) |

Where each reference comes from (round 9's census, `build/r9-rom/census_summary.md`, over the 660 sites of views, values, raw reads and page links): 432 are identity (222 a reference the game keeps in its RAM, 191 a parameter, 19 a link of the data), 187 a table by name plus an offset (constants: already `ROM_REF(T)`), 31 the result of a function, 10 a number.

**What is identity and what is layout.** The rule lets the numbers the original keeps in its state be resolved with an index of the assets: the 4-byte RomRef in the RAM is the Pocket's address, it is compared byte for byte with the reference, and the index of the pieces resolves it. That stays. What is layout (the datum found by where it was in the cartridge, not by its name) is:

| | what | how much |
|---|---|---:|
| L1 | reads that go from one piece into the next (`follows.txt`) | 358 pairs |
| L2 | arrays that join pieces by being stuck together (with the page of the sprites) | 228 arrays, 2522 pieces |
| L3 | 16-bit links inside the 64 KB page (`ref16` in the data; `LINKED`/`PAGE_ADD`/`ref_link` in the C) | 2322 + 37 |
| L4 | distances between two names (`dist16`) | 59 |
| L5 | reads past the end of a table (`ROM_AT` not proved, `TABLE`) and the one taken from the dump | 144 + 65 + 132 words |
| L6 | reads where there is no piece (`test_stage1`) | 19,445 + 222,691 |
| L7 | the data compiled into the executable (`rom_data/`) | 1,912,432 bytes, 2988 arrays |
| L8 | reads of a table by its name that go through its address (`ROM_ROW`, `TABLE`) | 23 + 65 |
| L9 | the range: an inner address is resolved by the piece that covers it, so no piece can grow | all |

**By class** (`census_layout.md`):

| class | pieces | bytes | follows (inside + to another) | joined arrays (pieces) | ref/ref24 | ref16 | dist16 | sites of the C (`ROM_REF` / `ROM_AT` / `ROM_ROW` / `TABLE`) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| levels (`levels_*`) | 91 | 1,068,964 | 5 | 2 (7) | 39 | 0 | 0 | 0 / 0 / 0 / 0 |
| tiles (`tiles*`) | 321 | 320,918 | 18 | 1 (19) | 0 | 0 | 0 | 92 / 0 / 1 / 0 |
| sprites (`sprites_*`) | 1872 | 226,015 | 0 | `ROMBase` (1871) | 0 | 0 | 0 | 1 / 0 / 0 / 0 |
| maps (`maps_*`) | 543 | 158,517 | 0 | 0 | 0 | 0 | 0 | 140 / 0 / 0 / 0 |
| sound (`sound`, `music`, `effects`, `voices`) | 128 | 39,712 | 1 to tables, 126 from `data` | 128 (128) | 0 | 0 | 0 | 1 / 0 / 0 / 0 |
| data (`data`) | 306 | 39,257 | 126 to sound | 131 (132) | 2051 | 566 | 55 | 50 / 60 / 6 / 43 |
| tables (`tables`, `listing`) | 677 | 29,230 | 16 + 1 | 10 (72) | 904 | 46 | 4 | 257 / 98 / 16 / 11 |
| animation scripts (`script`) | 961 | 24,874 | 98 | 68 (177) | 1219 | 1710 | 0 | 544 / 0 / 0 / 2 |
| texts (`text`) | 383 | 4,945 | 91 + 2 | 25 (116) | 0 | 0 | 0 | 79 / 0 / 0 / 0 |

(The 126 `data -> effects/music` are the header of each song or effect, which is in `data`, followed by its sequence: they are of the sound. The sites that name something that is not a piece: 23 `ROM_REF` and 9 `TABLE`, of the BIOS.)

The conclusion of the census: the C no longer reads any datum by a number of address, and `spa` does not build a ROM image. But the cartridge is still the place of the data: the index is by address and by range, 358 reads cross from one piece into the one the cartridge has after, 2359 links depend on the 64 KB page, and the executable carries all the data compiled, grouped by how they were stuck together. The decompilation is not finished by rule 6.

##### spa-gg

- `tools/pack_spa_rom.py` reads the dump (`rom/sonic.ngc`) and copies the 16 KB banks of spa's cartridge (390000-3FFFFF, plus the ones of the level; with `--all`, the 128) into Game Gear banks, at spa's addresses; `spa_bank_gg[]` gives, for each spa bank (`address >> 14` − 80h), the Game Gear one. It zeroes the code of the Z80 driver (`z80_code.txt` of the pieces) and applies `assets/gg_edits.txt` (reads sprite pieces by name of `assets/pieces`).
- `src/layer.c`: `data8/16/32` and `data_copy` (a ring of 4 copies of 34 bytes) translate a spa address into bank + offset (`rom_paged`, `ROM_FAST`): spa-gg is anchored whole to the layout, more than spa.
- `tools/extract_spa_objects.py` rewrites `rom_data.h` (it keeps only the `_COUNT`; `ROM_AT` and `NAME[i]` become `dataN(NAME_ADDRESS + i·n)`), uses `rom_refs.h` as is and changes the views for `data_copy(address)`. It does not define `NGP_REF_PORT`. It has no rule for `ROM_ROW` (pending since round 9).
- For spa-gg the address as identity has to stay: the RAM of the objects and the data keep spa's addresses. What this work gives it is the same as to spa: pieces by name that are not read one inside another, and arrays that do not exist (spa-gg already drops them). What the Game Gear would need to drop the dump: build its banks from `assets/pieces` (by name, with the address as identity) instead of copying the cartridge, which is step 1 of the plan for spa-gg (below).

##### The plan by class

What is missing for no datum to live in its position, from the cheapest to the dearest. Each step: tools (`data_assets.py`, `rom_arrays.py`, sometimes the loader of console-decomp), regenerate, `data_assets.py --check` byte for byte against the dump, the 66 scenarios.

Two mechanisms serve all the classes and are first used in this round, on the tile sets:
- An asset is what the game reads in a row (L1, L2, L4): if a reader goes from one piece into the other, they are not two pieces stuck in the cartridge but one asset with named places inside. `data_assets.py` stops cutting there.
- Classes that the game loads and the C does not compile (L7): `rom_arrays.LOADED`. A class enters when the C does not read it as an array (`ROM_AT`, `NAME[i]`); its names stay in `rom_refs.h` and in the ids of the port.

| order | class | what is missing | cost |
|---:|---|---|---|
| 1 | tiles | the font in 19 chained pieces (L1, L2); compiled in the exe (L7) | done in this round (below) |
| 2 | maps | only L7 (0 follows, 0 joined arrays, 0 pointers, 0 reads as array) | minimum: `maps` in `LOADED` and the check |
| 3 | texts | 91 follows (credits and menus that go from one text to the next: 25 strings) → one asset per string, like the font; 2 that go into a table (`DuelRingsZones` → `ActSel_CurX`, `aOptionExit` → `SndTest_NumPos`): see in the code whether the reader reads them or it is only the byte after; then L7 | low |
| 4 | levels | 5 follows: `LoadLevelTiles` copies 447 tiles and goes on into the collision and the blocks of the level (5-1 and 7, `tools/forms/follows.txt`); it is what the game does, so the asset that copy loads has to be the one the copy reads (the C with a named copy, or the asset of the level's load with its three parts); 39 `ref24` inside; then L7 (1 MB out of the exe) | medium |
| 5 | sound | 126 headers (in `data`) followed by their sequence, the image of the Z80 driver (`SndDrvData`, 16 pieces copied at once into the Z80's RAM), 2 follows with tables → one asset per song/effect (header + sequence) and one for the driver; the driver's tables the Z80's C reads by name | medium |
| 6 | tables and data | they are read as arrays (`ROM_AT` 158, `ROM_ROW` 23, `TABLE` 65): to load them, the loader has to give the C the pointer of each table by name (the `game_tables` registry already does it for 39) and `ROM_ROW` read `T` by its index and not by `T_ADDRESS`; the reads past the end (L5: 144 `ROM_AT` not proved, 65 `TABLE`, `ObjectPtrList_Past` taken from the dump) have to name what they read (an asset with that, not "what the cartridge has after"); 16 follows; 59 `dist16` (tables of distances: an asset with its places) | high |
| 7 | animation scripts | 98 follows (animations that go on into the next: one asset each) and 1710 `ref16`: they point to sprite frames by the low half of their address | high, goes with the sprites |
| 8 | sprites | the whole 64 KB page is one array (`ROMBase`, 1871 pieces, with code gaps in zeros) because the links are 16 bits inside it (2322 `ref16`, 37 `LINKED`/`PAGE_ADD`/`ref_link` in the C). The identity (the 16-bit link the RAM keeps) stays; what changes is how it is resolved: a link index → frame by name, instead of the page. Only then `ROMBase` stops being an array | the highest |
| 9 | all | L9: the index by range does not let a piece grow (an inner address falls in the one that covers it). With all the above done, the index can be (asset, offset) from the beginning of each asset and a piece can grow (today `data_assets.py` accepts only edits of the same length); and L6, the reads where there is nothing, as named data | medium, at the end |

spa-gg, in parallel: (a) build its banks from `assets/pieces` by name instead of copying the dump (`pack_spa_rom.py`; the address stays the identity, so `layer.c` does not change), which takes it out of reading the ROM; (b) the `ROM_ROW` rule in `extract_spa_objects.py`; (c) when step 8 changes how the sprites' links are resolved, the same index in `layer.c`.

##### The tile sets out of the layout

The class: the tiles (321 pieces, 320,918 bytes). It is the simplest that was read by position: 302 of its pieces were already a whole tileset each (a PNG of `assets/tiles/`), without pointers, and the C does not read them as an array (0 `ROM_AT`, 0 `TABLE`). The only positional thing was the font: a single PNG (`tiles/fonts/Font_Tiles.png`, 8704 bytes) that `data_assets.py` cut into 19 pieces at the labels the code uses (`Font_Tiles`, 17 `SmallFnt_*`, `Txt_Continue1`), chained by 18 pairs of `follows.txt`, because the game reads it by the letter's code from any of them and goes on into the next:
- `CopyPauseChars`: `src = ROM_REF(SmallFnt_Space)` and 0x30 words in a row (passes by `SmallFnt_A`, `SmallFnt_E`...);
- `LoadPause_Duel`: `ROM_ROW(ROMWORD, SmallFnt_Cursr, font_src)` 0x58 times;
- `CopyFontTile`: `(letter << 4) + ROM_REF(Font_Tiles)`, any letter.
And all the tiles went compiled into the executable (`rom_data/rom_tiles*.c`, 26 files).

What changed:
- `tools/data_assets.py` 0.13.0: a tileset is one piece, with the labels it has inside (the sections of a run of `tiles` of the listing no longer start a piece, unless the runtime's registry reads it as a table). The font is one piece, `Font_Tiles`; `SmallFnt_Cursr` is `Font_Tiles+0x1900` (the index resolves it, like any place inside a piece). 5282 → 5264 pieces, `follows.txt` 358 → 340 (the 18 of the font). Only `pieces.txt`, `tiles.txt` and `follows.txt` change; `code.txt` the same.
- `tools/rom_arrays.py` 0.2.0: `LOADED = ("tiles",)`, the classes that the game loads from its assets and the C does not compile: their pieces are not arrays (neither `rom_data/rom_tiles*.c`, nor `extern`, nor the `NAME`/`NAME_COUNT` macro, nor rows in `rom_map.c`); they keep their line `ROM_DATA(Font_Tiles, 0x1900u, 0x240ECAu)` in `rom_refs.h` (the address on the PC, the port's reference with `NGP_REF_PORT`) and their place in `port_test/rom_ids.h`. A `TABLEn` read of one of them would stay `TABLEn` (there is none), and an array that mixes loaded and compiled pieces stops the tool. The log's `arrays:` line counts only the arrays the C holds.
- `tools/rom_indexes.py` 0.1.2: a table the game loads (a name of `rom_refs.h` whose array `rom_data.h` does not declare) is read by its rows, `ROM_ROW`, never by `ROM_AT`. Without it the local of `LoadPause_Duel` that walks `SmallFnt_Cursr` went back to a reference (`ref_u16(font_src); font_src += 2u;`): faithful, but a change of the C nothing asked for. With it the game's C is the one of before.
- `tools/check_rom_data.py` 0.2.0: the dumps have to have exactly the pieces the C has (the others, counted apart).
- `tools/noise_report.py` 0.2.2: two keys of the layout, `rom_by_address` (a table read by its name through its address of the cartridge: `ROM_ROW`, `TABLE`) and `rom_array_bytes` (the bytes of the cartridge that the program has as C arrays).
- README (Status: rule 6 as pending, with its numbers; `rom_data.h`; "The cartridge's data"), `docs/notes-typed-c.md` ("Round 10").

The game's C does not change: the font's reader reads the same, at the same address, now inside one piece.

Checked on a new generation of 52bcde7 with these tools: `data_assets.py --check` 5264 pieces, 1,912,432 bytes, 0 failures; the game's C identical to 52bcde7's (only `rom_data.h`, 348 lines less, `rom_data/rom_map.c`, 322 rows less, and the 26 `rom_data/rom_tiles*.c`, gone; `rom_refs.h`, `facts.txt` and `rom_indexes.txt` the same); `check_structure.py` 3118 of 3118 functions, 0 problems, every planted fault found; `apply_rekeyed.py` 0 lines; `check_code_targets.py` 173 of 173; MSVC 0 errors, `ngpref_decompiled.exe` 17,028,608 → 16,695,296 bytes; `check_rom_data.py` 0 bytes differ, 4961 pieces in arrays and 303 loaded, 6534 pointers where the cartridge's are; 66 of 66 scenarios the same in state, picture and sound (run in the tree whose pieces changed), no read past an array's end; `check_casts.py` 0 differences.

The meter's keys of before do not move. Its two new keys: `rom_by_address` 88 → 88, `rom_array_bytes` 1,913,581 → 1,592,663 (the tiles' 320,918 bytes out of the program).

Left open: rule 6 is not met. In the program still: 1,592,663 bytes of the cartridge in 2685 arrays, 340 pairs of `follows.txt`, 2322 `ref16` within the sprites' 64 KB page, 88 reads by address (`ROM_ROW` 23, `TABLE` 65) and the 132 words of `ObjectPtrList_Past` taken from the dump. Next by the plan: the maps (only `LOADED`), then the texts.

#### The value ranges, the page links and the jumps' defaults

The piece `ranges` took `page_links` (37) and `invalid_jump` (53) with what `tools/value_ranges.py` can prove. Measured
on 52bcde7's C generated again (`build/r10-ranges/g0`) against this piece's (`g2`): `page_links` 37 -> 28,
`invalid_jump` 53 -> 51, `casts` 2287 -> 2273, every other key the same. The targets (under 15 and under 30) are not
reached; what is left is counted below with why.

- **`value_ranges.py` 0.2.0.** Four things it did not follow:
  - *a loop's turns.* A loop whose test the ranges decide every turn (a counter from a number to a number) is unrolled
    turn by turn, up to 4096 turns for one outermost loop; a pointer the loop advances by K over N turns is its start
    plus N * K, not its type's range. A loop whose test is not decided is iterated and widened as before.
  - *a small function's result for its arguments.* A function of at most 12 statements, no loop and no call but the
    pure ones is followed with each call's argument ranges (`GetGameMode(mode, 0)` gives `mode`'s byte, not the word).
  - *the work RAM the check's image copies.* `ram_image.c` takes the address of every RAM variable of 4000h-6BFFh to
    copy it to and from the Pocket's image; that made each of them escaped (its whole type). That copy is the check's
    own, and the game's entry clears 4000h-6BFFh (the LDIR at 20006Eh) before anything reads it: those variables keep
    their facts now.
  - *bitwise operations.* `&`, `|`, `^` of exact numbers are exact, `x | 0` is x, and `x & m` is at most `m` and at
    most the power of 2 above x.
- **`rom_arrays.py` takes more reads as the table's own** (it asks the same ranges): 12 `ROM_ATn(T, i)` are `T[i]`
  now, with their casts (`AllClear_Angles`, `AllClear_Pals`, `Top5_MarkY` 5, `ActClear_ByMode`, `DuelRes_MapIdx`,
  `DuelRes_Titles`, `GModePtrs_HUD`, `PMenuTbl_Show`), and their casts with them (14 fewer casts in all). No other
  key moved.
- **`page_links.py` 0.2.0**, besides the ranges' own gains (`ShowTitleCard`/`GetTCardTileMap`'s `ref_link`, three
  `LINKED` of `pocket_video.c`): a `LINKED` whose page the masks after it clear is its low half
  (`PuzzView_PicGfx`: `& ~FF0000h`, `| bank << 16`, `& FFFFFFh`); and the data's proof for `CopySprites`' steps:
  `ref_link(p, (uint16_t)(p + K))`, K 1-4, is `p + K` where `sprite_proof` shows, from `build/asm/sprites/*.spr` walked
  as CopySprites walks them (the tile count's low byte, pieces of 4 bytes that take a tile, strips of 8 that take their
  count), that every walk ends at its layout's last byte, that the 1871 layouts lie in 200296h-20CB33h (one page, with
  room after it), and that a strip's tile numbers stay under 2AA3h. The data's own links (`->Layout`, `->Tile`) stay
  `ref_link`: their 16 bits are the data's. Without `build/asm`'s sprites the proof is None and the three steps stay.
- **`jump_defaults.py` 0.1.0 (new)**, called by page_links with the same ranges: a switch over `routine_of(v)` whose v
  was read right before from a table of longs (`ROM_AT32`, `T[i]`, `ROM_ROW(ROMLONG, ...)`, `TABLE32`, `ref_u32`/
  `ref_read32` of `ROM_REF(T) + offset`) loses its `default: ngp_invalid_jump(v)` where every entry the index can reach
  is, in the cartridge's bytes, a routine the switch has a case for (an entry of 0 or FFFFFFFFh keeps it; an offset in
  bytes must be a whole number of entries by its form). Closed: `ShowHUD_2` (`GModePtrs_HUD` by 0-4) and
  `CheckPauseBtn`'s first (`PMenuTbl_Show` by 0-5). `StartActClear` (`ActClear_ByMode` by 0-4) is proved too, but its
  switch ends a function that returns a value, each case a `return`: without the default its C would run off its end
  (MSVC's C4715), so it keeps it, and so does `DoSpring`. `check_code_targets.py` still follows the two (the table is
  read through `followed`); its switches with no stop in their default are 6 (`code_targets_accepted.txt` says
  which): 173/173. `OUT/jump_defaults.txt` lists the 19 switches and why each stayed.
- **The 28 page links left.** Products and sums of RAM values no store bounds (`ChkFGCellGone`/`SetFGCellGone`'s row
  times `FGGoneRowLen`, `DrawLvlBlock` 6, its map address from the caller's arithmetic); a page that is used as such
  (`CopyPalTileSet` 2, the bank of the tiles; `Puzzle_DrawSlot` 4, the slot map's page handed on as `>> 16`;
  `LoadFontTiles`, a routine's address); a parameter whose high half is the caller's leftover (`AddSpriteObject` 4);
  `CopySprites`' pointer into the sprite RAM through the unbounded sprite loop (4) and the data's own links (2);
  `RoomMenu_GetBtn`'s step by `CurBtn << 2` (the field is not bounded); `DoRoomSelection`'s `PAGE_ADD`;
  `SSTube_CopyTile`'s, inside an expression that is not converted where it goes.
- **The 51 jumps left, by kind.** 29 are a script's command (the animation scripts 18, the special stage's tube 5 and
  stage 5, `DoTextCtrlCode`): the index is a byte of the script, the original does not check it, and they stay, as round
  9 said. `StartActClear`'s is proved and kept (above). 10 are tables whose index the ranges cannot close: a field or
  RAM value of 0-FFh or -80h-7Fh where the table is shorter (`Obj66_Fly`, `DoSpring`, `DoRoomJump`, `Boss4_NextMove`),
  an index read from the cartridge through a reference (`Boss6_PickAtk`, `Boss2_PalScript`, `PlayLevelBGM`), a field
  shared by several objects (`PathMove_Init`, `PathMove_Exec`) and `CheckPauseBtn`'s second table, whose `CurPauseMode`
  holds 0-5 or FFh: an interval cannot leave out 6-FEh (a domain of small sets of numbers would). 11 are other forms
  jump_defaults does not read: an object's routine in a field (`InitializeObj`, `GenericObjLoop`, `BossObj_Wait`,
  `BossEscapeEnd`, `DoHUD_Frame` 2, `PuzzView_Load`, `CopyFontTile`), a long read whole through a held reference
  (`Obj68_Main`, `Obj26_PathPos`) and `VBlankInt`'s callback in RAM.
- **Names and comments.** The reads by name changed eight values' lines: their names in `local_names.txt` keep their
  words and get the new fingerprint (the names were read against the C: `emerald_index`, `act_clear_screen_index`, the
  Top 5 marks' y; `CheckPauseBtn`'s `pause_mode`, which its rule's `cur_pause_mode` names before it, as at 52bcde7);
  two block comments (`CopySprites`' strip, `r19_Res_Load`'s first) are keyed again. 0 left out. `gen_nonames.py`
  stubs page_links with its new argument.

#### The pairs of 16-bit values in one register

The TLCS-900's registers are of 32 bits, and its code keeps two values of 16 in one of them: BC and QBC handed down
a chain of an object's states, a routine's result in WA with what QWA held beside it, a sprite's X in the low half
and its Y in the high one. Where the data flow had the whole register go from one place to another, the C held it in
a `uint32_t` and took it apart where it was used (`(uint16_t)v`, `v >> 16`). The meter counted 1775 such values
(`u32_values`: `uint32_t` parameters, result pointers and locals).

**The census.** Each of the 1775 went to the local worker with its function (122 tasks, each answer checked for one
class per value): pair 815, carry 302 (a value handed on unchanged: the `chains` piece's), RAM address 236, cartridge
reference 217, I/O address 85, number 55, fixed point 30, code 26, unknown 9. A sample of each class read by hand:
the classes of addresses, references, code and carry are mostly right; "fixed point" is mostly wrong (BCD times, the
`ground_accel` pair, flags passed as `1u`): the true fixed-point values are the 16.8 positions `Obj26_SetPos` and
`Obj26_SetPos2` add in 32 bits and take apart by bytes, and `DoSineLookup`'s product.

**`tools/pairs.py`** (new, called after `halves.py`, in the casts' block: `--no-plain-casts` leaves it out, and so
does `gen_nonames.py`). A storage is a `uint32_t` local or parameter, a `uint32_t` member of a `*_Result` struct, or
one lifetime of `by_part.py`'s temporaries (`split32`, `passed32`). A storage can be split when every read takes one
half (a cast to 16 or 8 bits, `>> 16`, a mask, a store or a parameter of 16 bits or less, or a sum, difference or
bitwise operation only such a read takes) or copies the whole to another storage; every write must give each half
its own value (a join of two values, a number, an unsigned value of 16 bits or less widened, a union's halves, another
storage). Storages joined by whole copies are components. A component is split only where the program takes its
halves apart somewhere (the high half read alone, two values written side by side, a union read by halves): one that
never does is one number of 32 bits, an address or a time, and stays whole ("its halves are never taken apart",
113 storages). Then a cost: a join `(uint32_t)H << 16 | L` for each copy into a storage left whole, a read of
the halves for each copy out of one; and the components that add the most casts for what they take out stay whole
until the casts taken out are 10 more than the ones put in. `OUT/pairs.txt` lists every storage, split or whole, and
the first reason it stayed whole.

What a split looks like: `uint32_t ground_accel` becomes `uint16_t ground_accel = 0u, ground_accel_hi = 0u`, the
write `ground_accel = 0x200800u;` two (`0x800u`, `0x20u`), and `Plr_GroundAccel(uint32_t skid_accel, uint32_t
max_speed)` takes `uint16_t max_speed, uint16_t max_speed_hi` (its `friction_rate = saved_xix >> 16` reads the high
half: `saved_xix_hi`). A register's halves are named as the CPU's: `xbc0` is `bc0` and `qbc0`. A split temporary has
no statement left: `split32 = copy_tile_map_blk_result.ret; l0_2 = split32; map_flags = split32 >> 16;` is
`l0_2 = copy_tile_map_blk_result.ret; map_flags = copy_tile_map_blk_result.ret_hi;`.

Three faults found on the way, each fixed in the tool: a write that was the body of an `if` without braces became two
statements, the second out of the `if` (`Plr_WalkState`'s `ground_accel = 0x400F00u` under `if (SpeedUpTmr != 0u)`:
45 scenarios differed; found by bisecting the components on `test_stage1`); such a body now gets its braces. A
parameter named like a temporary (`CopyTileMapBlk`'s `passed32`) was split in the prototype and read whole in the body
(found by the worker's review of the C's diff, 78 tasks); it is a parameter now. A field read as unsigned when some
field of that name is `int16_t` would have given a negative value a high half of 0 (found reading the tool); a field
of any signed width is signed.

**`tools/check_casts.py` 0.3.0** works out the splits too (from AFTER's `pairs.txt`): a half is read as the old
storage's bits, the two statements of a split write are one (worked out in order), a split parameter's two arguments
are its old argument, a split member is the old member of its struct, a split temporary's write is left out of BEFORE
and its reads there are the value it was written. It found what the scenarios did not: a member half named like an
existing member of another struct (`bc0_in`), and the lifetimes of a temporary `pairs.txt` did not list (a write
whose value is a 16-bit field was not registered).

**The names.** Each split storage has one more name, its high half's (`*_hi`, or a register's `q` half), and the
meter counts them: register_names 1054 -> 1149, bookkeeping_names 442 -> 758. A batch
of the local worker drafted names for the halves by their uses (`tools/pair_names.txt`, which `pairs.py` reads, is
the place for them), but a sample read by hand was as wrong as round 9's names of upper halves (`bottom_left_y` and
`current_bottom_left_y` for one boss's x and y, `play_sound_ret_second`, `param_one`/`param_two`): none went in. The
drafts are in `build/r10-fixed/pair_names_candidates.txt` for a names piece that reads them against the code.

**What stays whole, and why** (1278 values; by the census class, and by `pairs.txt`'s reason):
| census class | before | after |
|---|---:|---:|
| pair | 815 | 452 |
| RAM address | 236 | 236 |
| cartridge reference | 217 | 210 |
| carry (handed on) | 302 | 195 |
| I/O address | 85 | 85 |
| number | 55 | 47 |
| code | 26 | 26 |
| fixed point (census) | 30 | 18 |
| unknown | 9 | 9 |
| **total** | **1775** | **1278** |

| why it stays whole (pairs.txt) | values |
|---|---:|
| written with a value of 32 bits | 675 |
| copies cost more than they take out | 150 |
| handed whole to a macro or the runtime | 135 |
| its halves are never taken apart: one number of 32 bits | 97 |
| given a 32-bit value by a caller | 79 |
| arithmetic or a comparison on the whole | 50 |
| initialised with a 32-bit value | 24 |
| read whole | 19 |
| not a storage pairs.py splits (result pointer, by-address, other) | 15 |
| stored whole to a 32-bit place | 13 |
| step ++/-- or compound | 10 |
| a temporary's reads not right after its write | 9 |
| unary & | 1 |
| assign += | 1 |

The largest reason, a write of a 32-bit value (675), is a function's result by value in 139 (the `chains` piece's:
a function that hands back its parameter's halves), an address or a 32-bit read of the runtime in 161 (`rec_addr`,
`ref_read32`), a macro in 48, and sums of 32 bits (positions in 16.8, times), 32-bit fields and joins in the rest.

**For spa-gg (SDCC).** The prototypes of 150 functions change (156 parameters): a `uint32_t x` parameter is two, `uint16_t x,
uint16_t x_hi` (low first), and every call passes both; 35 members of `*_Result` structs are two
`uint16_t` members. No struct by value and no new struct result: a split value is two `uint16_t` in the same
places. A join is `(uint32_t)H << 16 | L` (the cast before the shift, so a 16-bit int does not lose it);
`check_casts.py` works every changed statement out with an int of 16 bits too.

**The checks** (on a full generation with `--rekey`): `check_structure.py --faults --rekey` (on a copy: the C it
regenerates is the same byte for byte, but `structure.txt`): 3118 of 3118 functions (3954 trees, 90762 runs), **0
problems**, 41518 of 41518 places of the trees and 28036 of 28037 ways (the 1 as before); faults: condition 2321/2321,
statement 3813/3813, cases 131/131, end 3948/3948 found. `apply_rekeyed.py --left-out comment`: 0 lines.
`check_code_targets.py`: 171 of 171 accepted: the two numbers `code_targets_accepted.txt` kept as "two bytes after a
pointer to 3Exxxx in XHL" (3E0511 and 3E0809, which would be `r19_Res_Load` and `TitleAnim_Frame`) are pairs now, `0x511u` and `0x3Eu`, and
their lines go. MSVC (Visual Studio 18 2026, `ngpref_decompiled`): no error, the three C4305 of `zone_aerobase.c` as
before. `run_scenarios.py --jobs 8` (from the main tree, this exe): **66 of 66** the same in state, picture and sound.
`check_casts.py` against a full generation with `--no-plain-casts`: 13023 statements, 200 samples on each compiler,
**0 differences** (58 not worked out and 27 where the old C was the PC's only, as the casts gave). The names: 0 left
out (4623 lines); the block comments: 862, 0 out (12 new, for the three functions the splits took past 80 lines:
`Comm_Init`, `CopyTileMap`, `SSTube_CopyTile`, drafted by the worker with `block_comments.py dump`/`merge`).

| meter | before (52bcde7) | after |
|---|---:|---:|
| u32_values | 1775 | **1278** |
| casts | 2287 | 2273 |
| partial_writes | 62 | 62 |
| register_names | 1054 | 1149 |
| bookkeeping_names | 442 | 758 |
| long_uncommented | 0 | 0 |
| duplicate_tails_all | 70 | 68 |
| lines | 62229 | 62326 |

#### The values handed from routine to routine

The piece `chains` of round 10, on 52bcde7: the values one routine hands the next in a register (BC, DE, WA, XBC...)
that still had a register's name. Its rule: a value's name comes from where it is used, and goes along the whole chain
of routines it is handed through; where the chain reaches uses that say different things, it is not named; a value that
is only carried, and nobody uses, is no parameter of the C; and a name never comes from a neighbour that does not use
the value.

- **What only carries goes** (`tools/carried.py` 0.1.1, after `records_after_structs`). pass_through.py (0.1.3) finds
  the values whose every read is an argument at a parameter that carries too, a copy to such a local or a store in a
  result's member that carries; `carried.py` takes them out of the prototype, every call, the declarations, the writes
  and the result's structure, and solves again with what cannot go (a pointer, a parameter of a function the
  hand-written C calls, a write that is the only statement of an `if`) pinned, until the rest can all go. The two halves
  of a joined result handed back as the function's own value stay: the caller reads them. pass_through's comment regex
  took `*p_child = child;` for a comment line (an out pointer looked carried): fixed. In this generation: 422 values
  taken out (29 parameters, 395 locals, 1 result member), with 300 arguments, 517 writes and 2 stores; 954 kept where
  they could not go. A write of a call's result keeps the call as a statement (`carry = Obj_AirBGColl();` is
  `Obj_AirBGColl();`; 0.1.0 kept the line whole where the call lost no argument, and MSVC found `carry` undeclared).
- **The census of the chains** (`tools/chains.py` 0.4.0, called by use_names.py 0.5.0 once its names are given). The
  places of a function are its integer variables' webs, its calls' arguments, the members of the results it takes and
  the members of its own result; a copy, an argument, a member taken or handed back joins two places, and a call to a
  routine that hands a parameter back as it came joins the argument and that member of the call (each routine's
  summary, solved over the program). Every other occurrence is a use, and says what the value is where it says it (the
  field or global it is stored to, the structure whose macro reads it, the table it indexes). A chain's name is what its
  uses say, its own and those down the calls it goes to; only where those say nothing, what the callers' uses say. The
  census is written beside the C, `chains.txt`: 13568 chains; named 6422 (7100 places), conflicting 1209 (1631 places),
  unsaid 3808 (4146 places), unused 2129 (2452 places).
- **When the uses say different things.** The worker was asked, for each set of up to four names a chain's uses say,
  whether they are one thing and which name says it (`tools/chain_senses.py` 0.1.0 dumps the sets, checks each answer
  against the set and merges them into `tools/chain_senses.txt`): 445 sets, every answer right by its check at the first
  try; 39 one thing, 406 different, one read again by hand (the camera's limits: `camera_right_limit` is not
  `cs_limit_left`). Otherwise a name said at least three times as often as any other names the chain, as use_names
  counts its votes. A line read by hand (`!`) says it before the counts: five were added for ChkPushHbTop's `edge`, a
  word that holds the angle pair it was handed and, for a while, a push box's top, and whose four uses as the top
  named `edge` the angle BGCollChk4 and its callers hand on (`!angle <- angle2 edge top` and its kin; `!-` where the
  chain says nothing of the angle).
- **What the samples read by hand found, and the rules that came of it** (twelve samples of 100 chain names, a
  different seed each, the rules fixed after each one): 6, 2, 1, 1, 1, 1, 2, 0, 2, 1, 1 and 1 wrong; the last, drawn
  once the code was frozen, is left as it was found, and its one name (a wrong line of the table, below) was fixed in
  the table.
  - a variable's own name (its use, the table's name where it uses the value, its stem, a line read by hand) is never
    replaced by its chain's;
  - a chain that values made in two routines come into is conflicting where one of them says nothing
    (`return asJ*(...)` in DoAnimScript joined the palette's place of asJD_ChgPalette with the BC the other commands
    hand back), and one that takes the results of two routines (GetRankGoalTime's rank, AddSpriteObject's entry)
    names itself by its own uses only: neither hands a name on;
  - the table's name counts as a use's only where the variable holds that value alone (not `tile = tile * 0x10 +
    0xA000`);
  - a name from above, for a value handed down by two calls or more, needs two callers whose uses say it, and the
    callers to say one name: Coll_AtkPlr's DE is a sprite's key to one caller and a position to Obj36_Flat;
  - a half of a joined value (`out_colour_hi` of `out_colour`) takes no chain name but its value's;
  - a `return` of a structure a function shares with others (the `asJ*` commands hand back `DoAnimScript_Result`)
    hands its members back: it was read as a use, and the worker's names of what the commands only hand on (`angle`
    for the QWA) went down the chains;
  - a web that holds two values says nothing to the chains, and they are cut there: one that takes a routine's value
    computed from the web's own (`xwa0 = GetCurrentLevel(xwa0, ...)` after `xwa0` held the routine AddObjToGblList
    handed back: Game_StartPlay's `routine` was compared with the levels' numbers), one that holds what its function
    was handed and what a routine it calls hands back without being given it (r0C_Best_TimeRw's DE, the trial mode on
    entry and the last character's code PrintText hands back in its loop, which named PrintTextChars' value
    `trial_mode`), and one whose value a routine is given and hands back as something else by what that routine's own
    uses say of each (Top5_KeepRanks' DE, the trial mode CompareRankTime takes and the byte of a time it hands back);
    and so is a routine's value that is a parameter it wrote into (GetCurrentLevel's `wa0 = (wa0 & 0xFF00u) |
    CurLevel;`);
  - the table's line `YesNo_ShowPick xde0@2 spr_key` named the end of the source CopyTileMap hands back up the chain
    (a byte only handed to DoAnimScript, which does not use it): it is `!end_src_addr` now.
- **The places of a conflicting chain** (the parent session's choice, B with a condition). use_names gives them the
  name its rules give by the votes of the neighbours (B) only where that name is the place's own or agrees with what
  at least a quarter of the chain's uses say (it is one of them, or one ends in the other); else the register's name.
  Of 100 such places named by B alone, read by hand, about 30 were wrong (`object_angle`, `slide_angle`,
  `spike_count` for the BC DoSpriteAnimat and Coll_TouchPlr hand on, whose uses say `spr_entry`, `pos_y`, `pos_x`): 28
  said nothing the uses said. With the rule, five samples of 100: 0 wrong (3, 2, 1, 0 and 0 doubtful).
- **The meter** (`noise_report.py` 0.2.1, from 52bcde7's generation), the four ways measured on the same C before the
  names: 52bcde7 register_names 1054, bookkeeping_names 442, clean_functions 811, faithful_functions 901; only what
  carries taken out, no chains, 739 / 354 / 844 / 906; A (every place of a conflicting chain keeps its register's
  name) 996 / 301 / 804 / 897; B (the votes' names kept) 717 / 281 / 851 / 907; this, 851 / 300 / 825 / 901. The
  goal was register_names under 600 and clean_functions 900 per thousand: not reached. The registers left are the
  conflicting chains' places (1631) and the unsaid chains' (4146), whose uses say nothing (a comparison, a sum, a
  count) or which no use reaches; by the rule a neighbour that does not use a value cannot name it. The C without the
  chains measures better than this one: it keeps the votes' names on the places of conflicting chains, which this
  gives back their register's name (134 against B), and some 30 in 100 of those names are wrong.
- **The same C on every run.** Two generations differed (FlashWriteByte's `flash_status` and `flash_status_2`
  crossed, one of DbgOpt_ShowVals' values named in one and not in the other): the chains' count took, for a name
  that ends in two others, the first in the order of a set of roots, which the process's string hashes decide; and
  the chains' names were given in the order of their webs' roots, which use_names' union picks by the order of a set
  (52bcde7's own names never depended on the root: it orders the webs by their first write). The count now goes in
  the names' order and takes the longer name; the names are given, and `chains.txt` written, by the webs' first
  writes. Generations with PYTHONHASHSEED 1, 2, 3 (the names, on one C), 5, 6 and 19, 20 (the whole generator) are
  byte-identical.
- **What C written by hand must follow**: the parameters `carried.py` takes out change prototypes (a call to a
  function of the generated C from hand-written C passes one argument less where the value was only carried); the
  functions that the hand-written C names keep theirs.

#### The check of the names

The worker's names (`tools/local_names.py`) went into the table through a check nobody had measured against answers
known good and bad. This round measures it, hardens it and runs it over the whole table.

- **The labelled set** (`tools/names_labelled.tsv`, made by `build/r10-namecheck`'s `make_labels.py`): 322 bad names
  (the 108 round 9's merge dropped, the 128 its hand corrected, the 68 parameters round 8 left out, 2 of merge 9 and
  the 16 its samples found wrong: `speed_y` on `PlaySound`, `ani_timer` on `AddSpriteObject`, the crossed
  `device_id`/`manufacturer_byte`), 271 good ones (round 9's 132 hand lines and the 139 its four samples read and
  kept), and 50 doubts the C does not settle, which the test skips. Each row carries its value's fingerprint: a row
  whose value's lines changed is stale and measures nothing. `tools/test_local_names.py --out NONAMES --final
  build/decompiled` runs it, and fails when a bad name passes, when more than 6% of the samples' good names are
  refused or when more than a tenth of the rows are stale.
- **The check before** (0.3.1: snake_case, no register, no filler, and a word of the name said somewhere in the
  function): 290 of 309 bad names passed it, and it refused 4.5% of the good. It looked at the function, not at the
  value.
- **The check now** (`judged()`): each word of a name that says what the value is has to come from what the code does
  with that very value (a field it is read from or written to, a callee's parameter it is handed to, the function it
  is the result of, what the callers hand in), from its own lines or from the function's name; the function's comment
  may add one word when the uses already say another. A value no line reads has no name; a value that only carries a
  register through (option C) has none; the result of more than one function, and the upper half of an address
  (`ROUTINE(..) >> 16`), have none; a half read only as a half has none; bookkeeping and filler words (`saved`,
  `temp`, `value`, `data`...) do not count as meaning; x is not y when the uses say only the other axis; a pointer is
  not a count and a flag is not a quantity; no register, a byte register included (`duel_palette_c0`). The evidence
  (`evidence()`, `evidence_all()` in 16 threads) is the same the worker's spec now carries (`values` in each task), so
  the worker sees what the check will ask for.
- **Measured** on the set: the 322 bad names, 0 pass; of the 139 good names of the samples, 8 refused (5.8%; the aim
  was 5%), and of all 271 good, 51 (18.8%: 43 of them are round 9's hand lines with deep readings, already `!` lines
  that the check does not touch). The 8 refused: `mark_x_uncleared`, `swing_offset_x`, `x`, `player_pos_x` on an upper
  half, `system_call_ret`, `ceiling_reach`, `ring_drop_amount`, `goal_time_ptr`; six of them are kept as `!` lines,
  read again.
- **The table with the check** (`local_names.py merge`, which now judges the table's own worker lines too): of the
  4295 worker lines at 52bcde7, 2866 were refused; the values they named were asked again (795 tasks, 3755 values, the
  worker with the evidence in each spec and the check as `--check`) and what the check accepted went in. Where a
  refused line's value then took a chain's name (tier c or w) that the check refuses too, the merge writes a block,
  `FUNCTION MARK - =FINGERPRINT` (66 of them): the value keeps its register's name (`use_names.py` 0.4.2 reads `=` as
  `!` for a `-`). Two merges in a row changed 2 or 3 lines (`Boss6_FistLoad`'s `ani_speed` on a register no line of
  the function writes, which came and went, is now a `-` hand line); now a merge changes none.
- **Merge 9's 41 names nobody had read**: 28 the check refuses; of the 13 it passes, the 10 `hl0` lower halves of jump
  tables agree with the samples' `jump_table`, `CalcBumpSpd`'s `push_angle`, `CheckPauseBtn`'s `pause_menu_state` and
  `Obj67`'s `screen_pos_y` read right, and `BGCollChk4_10`'s `second_angle` was taken out (nothing says which).
- **The last sample**: 200 of the 1614 worker names, at random (seed 10), read by hand against their C. 13 were wrong
  (6.5%): a register carried into a callee whose parameter has a meaningless name (`Knux_LockCam`'s `end_y`,
  `PuzzleRoom_Load`'s `obj_pal_tile_data`, `Puzzle_BoardCam`'s `cam_x`), a name taken from a neighbour
  (`Comm_Receive`'s data called `comm_send_byte`, the byte it is compared with), half of a pair named as the whole
  (`BadEnd_Fall`'s `grow_x` on GrowX | GrowY << 8) or as the other half (`SSSonic_Slip`'s `speed_y_frac` on SpeedY's
  upper half), a register for two things (`TCard_SetAni`'s palette 4Dh and then the level), and `duel_palette_c0`.
  They are corrected as `!` lines (18 lines with their neighbours: `DoHUD_Main`'s other two `*_palette_c0` and the
  palette id it called `game_mode`, `DoRoomJump`'s `ClearPlanePals` result, which is a palette slot's address), and
  the test keeps them as `residual` rows: the check refuses 1 of them (the register), and 12 still pass. So about one
  worker name in fifteen the check lets by is wrong, and the check cannot see it: what is wrong there is the reading,
  not a word.
- **The numbers by name.** `enums.txt`'s targets name locals and parameters (`PlaySound(sound_number)`,
  `LoadSoundGroup(requested_sound_group_in)`, `SYSTEM_CALL(bios_call_number)`, `SaveActResult(game_mode)`...): a name
  the check refuses takes its numbers' names with it (the first generation lost 411 of the C's 5304 upper-case names:
  every `SE_`, `BGM_`, `SND_`, `SNDGRP_`, `VECT_` and `DBGCUR2_` number, and `PlaySound`'s second parameter came back
  as `speed_y`, the chains' name round 9 had taken off). The nine values those targets need, which round 9's enums and
  flow pieces read, are `!` lines, and `PlaySound`'s `qbc0` is a `-` one: the generation names the same 5304 as
  52bcde7's. After any change of the table, count the numbers by name in the C (a parameter renamed only in the
  prototype is not seen by a search of the bodies).
- **The table**: 2025 lines (1596 the worker's, 363 read by hand, 66 blocks), against 4623 (4295 the worker's).
- **What it costs.** The C names fewer values: `register_names` 1054 to 1812, `flag_names` 35 to 447 (the
  table named 191 carries and zeros, now 51: `shot_added`, `move_switched`, `is_colliding` and the like had nothing
  of the code saying so), `temp_names` 2 to
  86, `stack_names` 2 to 33, `bookkeeping_names` 442 to 505; the clean and strict functions go down
  with them. Round 9's four samples had found about one worker name in ten wrong (16 of 155 read, with 47 doubts
  besides); the names that are left are wrong about one in fifteen. A wrong name is worse than a register's, which
  says it does not know: the round keeps the register where nothing in the code says the name.
- **The checks**, on the last generation: `check_structure.py --faults --rekey`: 3118 functions, 0 problems, every
  fault planted found (conditions 2321, statements 3813, cases 131, ends 3948), the structure's C the generator's but
  for `structure.txt`; `apply_rekeyed.py --left-out comment`: 0 lines; `check_code_targets.py`: 173 of 173;
  `check_casts.py` against `--no-plain-casts`: 11516 statements, 0 differences; MSVC: no error, the three C4305 of `zone_aerobase.c`;
  `run_scenarios.py --jobs 8`: 66 of 66 the same in state, picture and sound; `test_local_names.py`: exit 0.
- **Open.** 451 chain names (tiers c and w) in the generation are ones the check refuses (363 of them already at
  52bcde7): they are the chains' (round 10's other piece), and this one blocks them only where it took a worker line
  out. The check cannot see a reading that is wrong with words that are right (the 12 residual rows); the next sample
  of the table, read by hand, is still the measure of it.

#### The merge

The five pieces were applied on 52bcde7 in the order layout, ranges, fixed, chains, namecheck; none touches the
submodules. What they disagreed on, and how it was settled:

- **`noise_report.py`** 0.2.2 (layout's `rom_by_address` and `rom_array_bytes`): the other pieces add no key.
- **`use_names.py`** 0.5.1: chains' 0.5.0 (`decide_chains`, the tier `h`) with namecheck's 0.4.2 (a `-` line with
  `!` or `=` before its fingerprint blocks the value; `=` lines are seeded with the `!` ones). They touched different
  lines; only the version conflicted.
- **`code_targets_accepted.txt`**: ranges' six no-stop switches, fixed's removal of 3E0511 and 3E0809: 171 of 171.
- **`assets/pieces`** again with `data_assets.py --exact` (the font one piece): 5264 pieces, 1,912,432 bytes, 0 failures.
- **`gen_nonames.py`**: ranges' page-links stub, and `CARRIED` off (carried.py runs after the names).
- **The names table, strict for every name** (Sebas's choice): `local_names.py` 0.4.1's merge judges, besides the
  worker's lines, every name the rules give a value only from its callees, its callers or a chain (tiers `c`, `w`,
  `h`), with the same check; a name it refuses becomes a `=` block and the value keeps its register's name. A block
  takes a name away from the values that had their evidence from it, so the merge regenerates the names and judges
  again until no new block appears (4 turns: 554, 19, 9, 0), and a table that only adds blocks still drops the
  worker's lines that leaned on a name now blocked (`angle` for the BC handed to `DrawBodyBox`, whose
  `object_angle` is blocked): table, generation, merge, until a merge changes nothing (three merges). 582 rule
  names are blocked (375 of chains, 138 from callees, 69 from callers); the table has 2578 lines (1551 of the
  worker, 377 read by hand, 650 blocks; 4623 at 52bcde7). Kept: namecheck's and chains' `!` lines, ranges' 8 lines re-fingerprinted. `SSSonic_GetPad`'s `buttons` in
  ten callers is a `!` line: the check refused it (a callee's name) and `enums.txt` names the `PAD_*` numbers by it.
  The numbers `enums.h` names: 3137 uses, the same as 52bcde7's name by name. Fixed's `pair_names_candidates.txt`
  is not applied.
- **The callees' parameters by their place.** `local_names.py --final` read a callee's parameters by their place in
  the named generation's `program.h`; in the merged C, `pairs.py` splits some parameters in two and `carried.py`
  takes some out, after the names, so a place no longer matched (159 functions' prototypes have another count of
  parameters), and the check read the next parameter's name (`hitbox1` for `hitbox2`). `decompile_program.py`
  0.16.1 writes `names_protos.txt`, the prototypes as the names left them, and `load_final` reads it: its 3127
  functions have the places of the generation without the names. It changed 4 lines of the table.
- **The check after the first table (m6)**: `test_local_names.py` failed. 3 bad rows passed: `asJ4_SprFlgPos`',
  `asJ8_SprFrame`'s and `asJE_SpriteFlg`'s DE, `sprite_flags`, which the chain's name of what `as_AddSprFlgPos`
  hands back now supported. 20 of the 139 sample goods were refused (14.4%). A sample of 100 of the table's worker
  lines (seed 1010, read by hand) found 9 wrong and 15 doubtful.
- **Four rules more in `judged()`** (`local_names.py` 0.4.2, `R10M`), one for each pattern of those wrong names:
  - *lent*: in `trust()`, a name the rules lent a value (tiers `c`, `w`, `h`) is no evidence for another value, even
    where it passes the check there. This was the 3 bad rows.
  - *axis*: an axis or `frac` in the name of a speed must be said by the value's uses, its lines or its function's
    name, or by its twin with the other axis among the function's names (`speed_x_frac` for a turning speed,
    `left_shot_speed_y` for a speed handed with an angle).
  - *multi*: a value handed to callees under three names with no word in common between any two holds several
    things (`shot_anim_speed` for `offset_x`, `speed` and `max_fall`; `sound_code` for `angle`, `pal_slot` and
    `cond_sound_id`).
  - *pred*: an `is_`/`has_` name goes only on a value of 8 bits or a flag (`is_game_mode_normal` on the game mode).
  
  They refuse 7 of the 9 wrong names and the 3 bad rows. Measured and left off: a rule for the words of side and
  order (`left`, `next`, `first`), which refused 16 goods and 1 of the 9; and the comment's one free word, whose
  removal refused about 200 more worker lines and 4 goods (`pal_slot` and `obj_plr_spr_flags` stay past the check
  through it). With them the table went round again (merges of 288+7, then 8, 1 and 0 names) to 2816 lines: 1494
  of the worker, 377 read by hand, 945 blocks; with the four `!` lines below, 1490, 381 and 945.
- **`strict` rows in `names_labelled.tsv`** (`test_local_names.py` 0.2.0): 14 sample goods are right names whose
  only evidence the strict check blocks:
  - 12 leaned on a callee's parameter blocked there (`DrawBodyBox`'s and `DrawAtkBox`'s first parameter for the
    `body_angle`s and `object_angle`s, `DrawHitBoxes`', `j_DoSineLookup`'s, `SYSTEM_CALL`'s);
  - 2 leaned on a chain's name (`spr_flags_pair`, `pal_id`).
  
  Each row says why. They stay in the samples' count and the test does not fail on them. With them: 0 of 322 bad
  rows pass; 8 of 139 sample goods are refused (5.8%), namecheck's same 8.
- **A second sample of 100**, with the code frozen (seed 1812, of the 1494 worker lines): 4 wrong, 16 doubtful, 80
  right. No pattern of the first sample is among them. The four are `!` lines now:
  - `Bios_GetFlashID`'s return value is `flash_id` (`no_flash_id` read as "no flash");
  - `CheckBG1`'s first `CollPlane` is `current_path`, the name its chain gives it (`path_angle_right_top`: no
    angle);
  - `PrintText`'s value is `last_char_code`, the field it comes from (`chars_left`);
  - `Obj4E_ChkGrab`'s upper half handed to `GetSavedPlrPos`' `pos_x_hi` keeps its register's name: with `hi`
    refused, it has no right name (`obj_pos_x`).

## Appendix: the 47 entries that read what the routine before them left

From `build/typed/base3.consumed.json` (the least fixed point, kept apart by entry). The last column is the local
model's first reading of where the value is used (`build/worker/typed/consume/`): `HANDED_TO_CALLEE` means the value
goes on into a call before the function writes it, and the reading has to go on there. It is a draft for the review,
not a finding.

| Entry | Function | Register | Part | First reading |
|---|---|---|---|---|
| 23F2E2 | `r13_LinkSend` | XWA | top byte | HANDED_TO_CALLEE |
| 39991A | `Plr_GA2Fall` | XDE | low byte | HANDED_TO_CALLEE |
| 39A356 | `Plr_BoosterShot` | XDE | low byte | HANDED_TO_CALLEE |
| 39A37A | `Plr_FanStart` | XDE | low byte | USED_IN_FUNCTION |
| 39A39E | `Plr_FanFloat` | XDE | low byte | USED_IN_FUNCTION |
| 39A40B | `Plr_WindStart` | XDE | low byte | HANDED_TO_CALLEE |
| 39A422 | `Plr_WindBlown` | XDE | low byte | USED_IN_FUNCTION |
| 39A52E | `Plr_PlnJumpOff` | XDE | low byte | HANDED_TO_CALLEE |
| 39A8B6 | `Plr_PathMoving` | XBC | low byte | USED_IN_FUNCTION |
| 39A98A | `Plr_SpringJump` | XDE | low byte | HANDED_TO_CALLEE |
| 39A9A3 | `Plr_SpringJump2` | XDE | low byte | HANDED_TO_CALLEE |
| 39A9AE | `Plr_SpringJump3` | XDE | low byte | USED_IN_FUNCTION |
| 39AA54 | `Plr_Hurt` | XDE | low byte | HANDED_TO_CALLEE |
| 39AA86 | `Plr_Jumping` | XDE | low byte | HANDED_TO_CALLEE |
| 39AAC6 | `Plr_LeaveGround` | XDE | low byte | HANDED_TO_CALLEE |
| 39AAEB | `Plr_JumpState` | XDE | low byte | HANDED_TO_CALLEE |
| 39AAF7 | `Plr_Floating` | XDE | low byte | HANDED_TO_CALLEE |
| 39E534 | `Game_AfterAct` | XIY | all | HANDED_TO_CALLEE |
| 39EE81 | `LvlCS_SaveEnd` | XIY | all | HANDED_TO_CALLEE |
| 3A4684 | `Boss6_GrabHold` | XWA | low byte | HANDED_TO_CALLEE |
| 3C941F | `DoSSTubeScript` | XWA | bits 8-15, 24-31 | USED_IN_FUNCTION |
| 3CE62C | `TCard_Text` | XDE | low word | HANDED_TO_CALLEE |
| 3CE62C | `TCard_Text` | XIX | top byte | HANDED_TO_CALLEE |
| 3CE66F | `TCard_SlideIn` | XBC | high word | HANDED_TO_CALLEE |
| 3D2172 | `Knux_Hurt` | XDE | low byte | HANDED_TO_CALLEE |
| 3D21A6 | `Knux_HurtFall` | XDE | low byte | HANDED_TO_CALLEE |
| 3D229F | `Knux_KOFall` | XDE | low byte | HANDED_TO_CALLEE |
| 3D22CF | `Knux_KOLand` | XDE | low byte | HANDED_TO_CALLEE |
| 3D2394 | `Knux_Drop` | XDE | low byte | USED_IN_FUNCTION |
| 3D43B0 | `DoSSCheckpoint` | XIY | all | USED_IN_FUNCTION |
| 3D449E | `SSClrMsg1_Init` | XIY | all | HANDED_TO_CALLEE |
| 3D451D | `SSClrMsg2_Show` | XIY | all | HANDED_TO_CALLEE |
| 3D4CAA | `r06_Rank_Load` | XIX | top byte | HANDED_TO_CALLEE |
| 3D4D06 | `r03_Duel_Load` | XIX | top byte | USED_IN_FUNCTION |
| 3D7AAA | `TrClr_Load` | XDE | low word | HANDED_TO_CALLEE |
| 3D7AAA | `TrClr_Load` | XIX | top byte | ADDRESS_TOP_BYTE |
| 3DB230 | `ShowContinueScr` | XIX | top byte | HANDED_TO_CALLEE |
| 3DE1E1 | `Need50_Slide` | XDE | low word | HANDED_TO_CALLEE |
| 3DE1E1 | `Need50_Slide` | XIX | top byte | HANDED_TO_CALLEE |
| 3E4302 | `PuzzView_Load` | XIX | top byte | HANDED_TO_CALLEE |
| 3E43D1 | `PuzzView_Redraw` | XIX | top byte | ADDRESS_TOP_BYTE |
| 3E4416 | `PuzzView_FadeIn` | XIX | top byte | HANDED_TO_CALLEE |
| 3E4491 | `PuzzView_Show` | XIX | top byte | HANDED_TO_CALLEE |
| 3E4A07 | `ContSel_Draw` | XIX | top byte | HANDED_TO_CALLEE |
| 3E6BDF | `Credits_WinOn` | XIY | low word | HANDED_TO_CALLEE |
| 3E6BEA | `Credits_SlideIn` | XIY | low word | HANDED_TO_CALLEE |
| 3E6DA7 | `Credits_SlidOut` | XIY | low word | HANDED_TO_CALLEE |
| 3E6E3D | `Credits_CongIn` | XIX | low word | HANDED_TO_CALLEE |
| FF1898 | `Bios_PowerInt` | XWA | low word | (handler) |
| FF1898 | `Bios_PowerInt` | XHL | low word | (handler) |
| FF1898 | `Bios_PowerInt` | XIX | all | (handler) |
| FF22A5 | `Bios_Timer0Int` | XWA | all | (handler) |
| FF22A5 | `Bios_Timer0Int` | XHL | all | (handler) |
