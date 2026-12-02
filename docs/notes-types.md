# The types' round (29-11-2026): notes

**Not finished, and nothing here has been run yet.** No C has been written with any of this round's patches (types-1,
types-2, 2b, 2c, types-3 and its 3b and 3c). What was checked is made-up cases, the names against `symbols.txt` and the C,
and that the patches apply. "c1" is `build/r25/c1`, the C with all the names and before this round. The results of
the runs, the records' fields, the families' names and what is left of each count go here when they are known.

## What the C's text can show, and what it cannot

The core writes some accesses with another width than the original's. Each of them is in the plain RAM, or in what the
C takes for a record of it (`ram_at`'s check is what would show one that is not). They still have to be counted.

| What | How it is counted | In c1 |
|---|---|---|
| A wider access, `AS16(x)`, `AT8(x, 1)` | `wide_access`, from the text | 98 |
| Several variables read at once and shifted together | `joined_reads`, from the text: the core writes the shift's count with a `u` | 0 |
| The upper part of a variable read by a shift, `(uint8_t)(x >> 8u)` | `part_reads`, from the text, by the same `u` | 41 |
| A constant stored over several variables, one store each | `split_stores`, from `split_stores.txt`, which the writer makes | 0: the writer of c1 had no code that splits |
| A byte's AND, OR, XOR or bit test written on the whole variable (the core's `whole_bits`) | `whole_bits`, from `whole_bits.txt`, which the writer makes | not known |
| Several variables tested against 0 at once, `(a \| b) == 0` (the core's `all_zero`) | not counted: types-2b turns it off | not known |
| The low part of a variable, `(uint8_t)x` | not counted alone; each is in `casts` | not known |

- **The two lists.** The text of a split store is the same as two assignments of the program's own, and the text of
  `whole_bits` is the same as a word's OR. Only the writer knows, so it lists them, and the meter counts the lines. If
  a C has `program.h` but not the list, the count is `?`, the check fails and `--save` refuses. An empty list is 0.
- **How `whole_bits` is counted.** A line for each instruction of the original, for each address and constant. The
  writer can write a function more than once, and can copy code, so it finds the instructions by the operation (the
  address, the width and the constant) and notes each one once. If one of them was written another way, it would
  still be counted. Places with no known instruction are counted one by one.
- **`(a | b) == 0` cannot be counted in c1**, nor in a C written with types-1 and not types-2b: the program's own OR
  of two values and test has the same text. The core could write it there, so it may or may not be in them.
- **`whole_bits` cannot be counted in c1**, nor in a C written without types-2c, for the same reason.
  `SndCmdRdPos |= 0x800000u` changes one byte (6DA2), but the text does not say how wide the original's access was.
- **The low part, `(uint8_t)x`, has no count.** The text is the same where the original reads one byte and where it
  reads the word and uses the low byte, so counting the text would count both. The writer knows which it is when it
  asks for the text, but it also asks for text it does not write. Its count could be too high, and nothing in the final
  C would show it. A count that cannot be trusted is worse than none. Where a place is used with both widths,
  types-2 gives each its own name (`GlobalTimer` and `GlobalTimerLo`), and that read has no cast.

## Where an Object type comes from (types-1b)

**The 54 scenarios cannot show a false type.** A field with the wrong name is the same access as one with the right
name, so nothing in the state, the picture or the sound changes.

- **The starts** (`object_starts`). XIZ has the Object at the start only of the known routines of the objects: what
  `ngpref --jumps` saw the object loop's call (23774B) reach, and what the data flow has in slot 0. Slot 0 was empty
  in the code read for this, because `decompile_program.py` gives no `pointer_writes` or `pointer_tables`. If that
  changes, check slot 0 first: the core also puts there every table of code that `symbols.txt` describes (unless a
  computed call uses it), and whatever the analysis says is stored at displacement 0. A callback could be among them.
  A target of unknown kind is not a start, and nor is a function only because nothing calls it.
- **The callers.** Any other function has an Object in a register only if its callers say so. If one caller says it
  and another does not know, the Object stays (the core's `gather`, "a guess that only names fields"). If one says
  another kind, the register has none. A call through a slot tells only the starts.
- **The families.** A made up name gives no family and is of none. The forms, from `symbols.txt`'s 6614 func and code
  lines: `loc_ADDRESS` 3413, `locret_ADDRESS` 114, `sub_ADDRESS` 10, `nullsub_N` 7. No other func or code name is a
  word and a 6-digit address, but the data's are (`byte_`, `word_`, `dword_`, `off_`, `stru_`, `unk_`, `asc_`,
  `asLoc_`, `ssLoc_`, `ssSub_`, `AniScr_`, `PAniScr_`, `SomeLUT_`, `HbAtk_`, `HbBdy_`, `HbGen_`, `SSTDat_`,
  `SSTMap_`, `TDat_`, `TMap_`), so a word and a 6-digit address is made up too. `ShowHUD_2` and `TitleWaitA_1` are
  not made up: they number a real name. The core's `family_of` only looks at the families with fields, so it agrees.
  The exception would be a name like `Boss6_3A4999`, which it would take as Boss6's. `object_families` refuses that
  name, and a scoped line of a made up family.
- **The nullsubs.** Of the 7 below FF0000, `nullsub_4` (39E728) is the only one with a row in f7k's `table.c`. f7k's
  rows are the handlers and the call's recorded targets, as slot 0 is empty. The other 6 have no row, so they are not
  starts. All 7 are empty in the C, so none reads a field.

`object_types.txt`, which each run writes next to the C, has a line for each of these:

| Line | What it says |
|---|---|
| `start` | A function that starts with the Object in XIZ |
| `told` | A register with an Object from the callers. Which callers say it, which do not know (`silent`) and which say another kind (`differ`), and every Object field that the function reaches, with its width. `by -` means that no call says it once the analysis has settled: it is left from an earlier step. |
| `left` | A function of the game that is not a start, and how many of its accesses use an address worked out from XIZ and have no type. `uncalled` marks one that no function calls or goes on to: those are listed with 0 too. |

The `uncalled` lines are what the old rule made a start and this one does not, plus any code that is called by address
and is in no slot or table here. An access through a copy of XIZ in another register is not in `left`'s number, and
a `told` line's fields are those of every Object in the function, not only that register's. A new object's type (the
spawners) and one read from a typed field or variable are not in the list.

**What would find a false field without a scenario.** None of these proves that a field is right:

1. `told` lines with `silent` callers or `by -`: those Objects are guesses. A BIOS function there needs a close look,
   because the BIOS's records are not Objects.
2. A field used with widths that cannot be one variable, or a signed and an unsigned use that cannot be the same value.
   That includes accesses across two fields, and a low byte or low word used as a variable of its own.
3. An offset outside 00-4Bh, or an address that is not an Object's start plus the field. Then it is not an Object.
4. A shared field that only one kind of object uses, or that two kinds use for different things: it needs to be scoped.
   A family whose name is not a kind of object (`Obj_` helpers that all of them call) needs the same look.
5. A field read that no code and no spawner's copy ever writes for that kind of object, or one written and never read.
6. What it holds: a field called a pointer that gets a sum or a small number, a field called a speed that is never
   added to a position, a counter that only gets one value, and a routine's field that gets something else than code.
7. Each name's evidence in `symbols.txt`, read in the listing for every kind of object that uses it, by a person who
   did not choose the name.

## The two measures (types-5 and 5b, `tools/noise_report.py`)

**The faithful measure is the core's rule, as in the other games, so that the 99% means the same thing.** It is
`clean_lines`, `faithful_lines` and `faithful_functions`. The core's line rule does not look for names after
registers, temporaries, stack slots or functions with no name. **The strict one** (`strict_lines` and
`strict_functions`) looks for those and more, and shows what is left for the reader. The baseline keeps both, and
neither can go down. Register names and the others have their own counts too. The comment over the meter's code has
every difference and its reason.

On `build/r25/f7k` (58986 lines), the faithful one is 41996 lines (71.2%) and the strict one is 9914 at most (16.8%).
Without `split_stores.txt` or `whole_bits.txt`, only the strict measures are not known. The other games' own numbers
do not have the strict measure, so they cannot be compared with it.

**The core's own code gives 42019 faithful lines on f7k** (with this console's bus and unknown jumps). The meter gives
41996. A line by line comparison finds only two kinds of difference:

- 30 lines less: they write a part of another value that the core cannot see, because it only looks for the low parts.
  This CPU also writes the second, third and fourth bytes of a register and its high half.
- 7 lines more: `CalcSRAMChkSum`, `CopyZ80Data`, `ClearLevelRAM` and `Bios_ClrObjRec` work on memory by its address
  (`MEMORY_ROUTINES`). They are the core's own exception, which needs a list for each game. All four were read in the
  C, the first three in the listing too, and the BIOS's one in a disassembly of the dump.
  (That C was the one before the missing targets. From s2 on the C has no BIOS boot, which the runtime does, so
  `Bios_ClrObjRec` is not there and was taken out of the list on 2-12-2026: the three others are left.)

On the 5427 lines where the core sees a partial write, `in_place` agrees with the core's. It now also reads masks one
after the other and one partial write inside another, as in `x = (((x & ~0xFFu) | y) & ~0xFF00u) | z`. Before this,
types-5 took 35 more lines for mixed ones, and gave 41937 for the core's rule. These are the 82 lines between that and
42019: 57 with a part the core cannot see (27 of them are in place and now counted as such, and the other 30 are the
ones above; 2 of the 57 had a part read too), 30 with only a part read and 2 with a saved `unk_` name (both now only
count in the strict measure), less the 7 of the routines.

The shared registers are told apart from a
function's own variables of the same name. That changes clean lines, not faithful ones. A shared register is never
clean in the core's measure. Only XIZ is faithful in the strict one.

**What could be gained by the core's rule in f7k** (if each kind were all gone and nothing else changed; these are
ceilings, not predictions):

| Gone | Faithful lines | |
|---|---|---|
| nothing | 41996 | 71.2% |
| the bus | 57885 | 98.1% |
| copies back before a return | 42638 | 72.3% |
| data reads, `unk_` names, unknown jumps, mixed parts, control variables, each alone | +113, +86, +73, +64, +18 | |
| the bus and the copies back | 58527 | 99.2% |
| the bus, the copies back and data reads | 58655 | 99.4% |

**The bus's 15889 lines where it is the only leftover**, by what they reach, from the text:

| The line's bus accesses are all | Lines |
|---|---|
| XIZ plus less than 4Ch, in a routine that f7k's `table.c` has | 8149 |
| the same, in another function of the game | 3736 |
| XIX or XIY plus less than 4Ch | 1549 |
| a number of the hardware (429) or a made up name of a register (214) | 643 |
| XIZ in the BIOS, its records | 251 |
| other things, or more than one of these | 1561 |

**A field with no name is still a leftover in the core's rule (`unk_fields`).** So giving Object its type is not
enough: the field needs its name too. Of the game's XIZ accesses, 7749 are to a field with a name (with types-1's
records) and 5947 to each kind's own bytes (18h and 38h-4Bh), which have none. None reaches a shared byte with no
name. If XIZ were an Object in all the game:

- with only the named fields: 48799 lines (82.7%, +6803)
- with each kind's own named too: 53881 (91.3%)
- with the hardware's constants: 54524 (92.4%); XIX and XIY: 56267 (95.4%); the BIOS's records: 56524 (95.8%)

Each figure includes the ones above it. XIX and XIY were counted by their offset alone, without knowing what they
point at. types-1b leaves XIZ with no type in the functions that are not known objects' routines and have no caller
that says so, so its own gain will be less.

**`only_passed` does not fit this CPU as it is, and no measure uses it** (`--passed` gives its count apart). In f7k it
takes 1360 of the 4967 parameters and variables named after a register, and 9 of the 387 named after a flag. It takes
real values too, as it takes any name copied to a variable or given to something that looks like a call:

- `ngp_write16(xbc0, xwa0)` in SetPaletteObj is a store, not a call that passes XWA along.
- `TimeOverOption = xwa0` in SetTimeOverOpt is the option that the caller chooses.
- `*p_xde0 = xde0_2` in ApplyPalettes is how the C hands back a value: most of the pointers it takes are like this.

Real ones look like `CheckGameReset(&xwa3, &xbc3, &xhl3)` and `DoDuelLink(&xwa3, &xbc3, &xhl3)` in Gbl_FrameLoop: bank
3's registers go from one call to the next, for XBC3 at least (the one it was read for), and the code does nothing
else with them. The rule cannot tell those two kinds apart. And a value that a function passes on to one that uses it
can get its name from that one.

## The names of parameters, results and variables (types-6, `tools/variable_names.py`)

None is named yet. The module's own text has the formats and the rules. What is behind them:

- **Why not the core's way.** The core gives its names while it makes the variables. Values of one register with the
  same name and width are one variable there, so a name can join two variables or split one. Its `param` names also go
  on to the callers' variables, a name that something global has is left out with no message, and its `tN` never
  matches our temporaries (the console's lift numbers them across a function). Here the C is written first with no
  names. Each name is then put in its function's text and prototype, and the old names put back have to give the same
  text.
- **A variable is all the instructions that set it**, in `variables.txt`, which each run writes. The line is refused if
  there is one more, one less, or another variable with the same ones. The core takes the number off some variables at
  the end (`xwa0_2` becomes `xwa0`), so `renumbered()` in the core's `emit.py` has to say which. That change is
  spa-flags' to make. Without it the run stops.
- **The analysis does not know the names.** They are in no part of `analysis_key()`, the kept analysis has none, and
  `typed_symbols()` leaves the lines out of what the core reads. So nothing has to be put back when it is loaded.

**What can move, by what comes in:**

| What comes in | What it can do to a line | What happens |
|---|---|---|
| types-1 to 3 | The core's own names for what a pointer reads join values into one variable, or split one | The line is refused: WHERE is another one |
| flags-12, and any pass that keeps or inlines a value | A variable or a temporary comes or goes, or is set by another instruction | Refused |
| The static targets: a label becomes a function | Its instructions are now in another function | Refused in the old function |
| The static targets: new callers and new liveness | A parameter or result comes or goes, or a value now also goes out; variables join or split; a register becomes a shared one | Refused, as an inout needs both lines |
| The callers' register banks | Another register | Refused where the variable's register or WHERE changes |
| A change in the lift | A temporary is worked out another way | Refused if its operator or width changes |
| A function's new name | There is no function with the old one | Refused |
| **Not seen** | The same instructions set the same register, but with another value (what they read or work out changed, for example with another bank), or what a function does with a pointer changes | Nothing: those names have to be read again after such a change |

So the local lines are best written after the types, flags-12, the static targets, and anything decided about the
shared registers and `split_webs`.

**What there is to name in f7k** (from its text: `variables.txt` will have the exact numbers). There are 6564
parameters and variables, in 1729 of the 3099 functions:

| Kind | Number | Functions |
|---|---|---|
| A register's variable | 2610 | 1068 |
| A pointer parameter (a result, or in and out) | 1251 | 461 |
| A temporary | 789 | 544 |
| A stack slot (`stack`, `saved_`) | 747 | 370 |
| A parameter by value | 523 | 391 |
| A flag, with no line | 387 | 316 |
| `ignored` and `jump_target`, with no line | 221 | 173 |
| A control variable, with no line | 35 | 18 |
| `None`, a bug of the generator in f7k | 1 | 1 |

- **1683 of the 2610 register variables are set more than once** (708 twice, 975 three times or more). Often it is one
  value that changes, but it can also be values that have nothing to do with each other, and then no name is true.
  The core's `split_webs` makes each of those values a variable. It is off here. Turning it on changes the C, so it
  needs its own change and its own check with the 54. It would have to come before the names.
- **Rules that need no guess are few:** a `saved_` slot that only keeps one variable or register can follow its name
  (547). A parameter by value that is only passed on, always to one parameter, can take that parameter's name once it
  has one (14). 4 more go to several. A variable only set from one of the game's variables can take its name (14,
  and 15 more from a variable with a made up name).

**How to name one** (the guide for whoever does a batch):

1. Read the whole function and its callers in the C, and the listing where the C is not clear. Find what the value is
   from what the code does with it, not from its register or from the name of the function.
2. Name what it holds at every point where it is set and read (`variables.txt` has both). If two of them are different
   things, there is no true name: leave it and count it. The same goes for an inout whose value in is one thing and
   its value out is another.
3. Use the game's words, and its units where they matter (`speed_x`, `tile`, `frames_left`). A name that would be true
   of any value (`value`, `temp`, `data`, `result`) is no name.
4. Write the evidence in a comment at the end of the line (`# what shows it`). Without evidence there is no line.
5. Take the lines from that run's `variables.txt`. If a line is refused, read the variable again before changing
   the line: it may not be the same one.

## What the writer may do with a store

Only a constant that covers whole variables is split, and the lowest address is written first. `plain_ram()` must say
that every byte of it is in 4000-6FFF, or that it goes to a record of the RAM. Registers' values, copies, and
addresses worked out any other way stay the original's one access. An access to the Z80's RAM, the K2GE, the registers
or the save area is one `ngp_read` or `ngp_write` of the original's width: the split is only in the code for targets
the C reaches as RAM. A pointer wrongly typed as a record is not covered by that. Split or not, `OBJECT(p)` reaches the
host's memory, not the bus, and only `ram_at`'s check can show it.

## The hardware's registers (types-3)

- An access at a constant address below 100h has its register's name. The same number anywhere else stays a number.
- From 100h up, a constant has a register's name only in a function that accesses it, works an address out from it, or
  sets a register to it that it reaches memory through. c1 gave `Boss4_ShotRing`'s parameters 8000h and 8020h the
  names made up for the K2GE's registers.
- **The six K2GE addresses set for later.** types-3 alone prints them as numbers, and types-3c gives them their names
  back. One is `Bios_SetMonoPal`'s: a temporary takes XIX, and the write goes through the temporary. The other five are
  set just before a call, by `sub_23AEA0` (8101, 8109 and 8111, for `LoadMonoPalette`) and `RefreshScroll` (8032 and
  8034, for `RefreshScrReg`). sub_23AEA0 was the end of `Gbl_InitRout2` in c1; the static targets made it a function
  of its own (s6's C). In c1 and in the listing, both callees use that register only as an address, plus
  constants. c1 has no other calls to them, and no other use of their names.
- **How types-3c proves one.** The callee makes no calls. It uses the register at least once as an address and never as
  a number, and changes it only by adding or subtracting constants, in all 32 bits or in the low 16. A temporary may
  take it if it is used the same way. The caller sets it to the constant in the same block as the call, with no other
  call or effect in between. Anything else stays a number, so some real addresses do too. The rule goes by the
  register and not by each value it holds, so it turns down a callee that puts anything else in it. `Boss4_Shot` takes
  8000h and 8020h in XWA, which is no parameter of its C, and uses it for the sprites' flags, so they stay numbers.
- The names are Valley Bell's where there are any. The others are the console's, in console-decomp's
  `tlcs900/emit.py`, with their sources. They are not in `symbols.txt`: `extract_assets.py` writes the data's pointers
  with its names, and rows at low addresses could change the assets.
- **Two sources disagree about A2 and A3.** Valley Bell calls A2 `DAC_Left` and A3 `DAC_Right`. console-decomp's
  `hardware.md`, from MAME's `ngp.cpp`, says A2 is the right DAC and A3 the left. Valley Bell's names stay, with the
  conflict in `names.txt` (`docs/plan.md`'s ninth round has it too). The game cannot settle it: its only DAC sound is
  the SEGA voice, which is mono. It needs a console's recording or SNK's documents.

## The BIOS's seven accesses from 9FFFF6 to 9FFFFE

This is from reading the code and the files saved from earlier runs. Nothing was run for it.

- **What is there.** 800000-9FFFFF is the cartridge's second flash chip. This cartridge has 2 MB, one chip, so there is
  no second one. In both MAME's `flash_w` and the runtime's `flash_write`, a write to a chip that is not there does
  nothing. The runtime also adds 1 to `flash_writes`, which is only a count.
- **What a read gives.** MAME maps a 4 MB area and loads the 2 MB at its start. That the rest is 0 is how MAME's
  allocator works as far as I know: its source is not here, so it was not checked. The runtime gives 0 there, with a
  dump (`no_byte`) or without one. `test_flash` writes to both chips, and compares with an area it fills with 0 itself,
  so it does not check MAME's 0. `ngpref` uses the runtime's board, so a run the same as `ngpref`'s does not either.
- **With no dump, a read is also counted.** The board asks the assets for 5FFFF6 plus the offset from 9FFFF6, and they
  have nothing there. It gives 0, adds 1 to `data_missing` and keeps the first address. So one read of 9FFFF8 would make
  the run's "reads over the bus where they have none" 1, the first at 5FFFF8, for a byte that reads the same.
- **Who makes them** (checked against the BIOS's instructions):

  | Function | Access | When the C can reach it |
  |---|---|---|
  | `Bios_PowerInt` (FF1898) | reads 9FFFF8 (FF191E), then 9FFFF7 (FF1925) | It is the NMI's handler (vector 20h): letting go of the power button, with bit 2 of B3 set. It must first pass the tests of the watchdog, the stack and the battery |
  | `Bios_IdFlash2B` (FF30B5) | two writes and two reads of 9FFFF6 | Through `Bios_PowerInt`, but only if `Bios_GetFlashID` finds a second chip. With this cartridge the ID it reads should be 0, so it should not get there. `Bios_ResetBoot` can reach it too, but the C does not call that |
  | `Bios_InitWork` (FF253D) | writes FFh to 9FFFFE | From `Bios_Boot` and `Bios_ColdStart`, both reached through `Bios_PowerInt` (`Bios_ColdStart` is also vector 0's, in the code table, and nothing found so far raises vector 0) |

- **What was recorded.** Of the 54 scenarios' saved reads, only `setup`'s has reads at 9FFFFx, the two of
  `Bios_PowerInt`. The four at 9FFFF6 include two reads, and no scenario recorded those. The write to 9FFFFE is in no
  file, as only reads are recorded. The file does not say at which frame a read happened.
- **`setup` can reach this in the C, and that is not settled.** It presses the power button at frame 20 and at 2400,
  for 4 frames each. Its hand-over is at 1850, so the second one's NMI, when the button is let go, comes while the C
  runs, if bit 2 of B3 is set. The code says it should be. Which of the two presses made the recorded reads is not
  known: the two old C runs of `setup` (rounds 22 and 23) have no line about missing reads, because they are from before
  the assets, so they show neither.
- **What would settle it.** A run of `setup` with the C built with `--trace-functions`, to see whether `Bios_PowerInt`
  starts after frame 1850. With the assets, its line of missing reads: 2, the first at 5FFFF8, would mean this and not
  missing data. A comparison with MAME needs MAME itself: `ngpref` has the runtime's board.
- **Players.** In `spa`, nothing was found that presses the power button, but a script can press it.
