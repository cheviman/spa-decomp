# Sonic Pocket Adventure — decompilation

A decompilation of Sega's 1999 Neo Geo Pocket Color game *Sonic the Hedgehog Pocket Adventure* (a TLCS-900/H
program, with a Z80 running its own sound driver) into readable C that does exactly what the original does,
checked frame by frame against MAME's cores.

**This repository contains no game data.** You bring your own cartridge dump. Extracting the assets and playing
`spa` need only that. The tools that run the original program (the reference, generating the C and the checks against
the original code) also need the console's BIOS dump, and "Building and running" says which. The tools check the dumps,
and everything they take from them stays on your computer.

Work in progress. What is verified and what is not is in `docs/plan.md` ("What the twenty-fourth round found",
"Where it was closed" and "Before the port: 99% faithful").

## Status

As of 2026-12-17 (the typed C, its ninth round):

- [x] Cartridge verification: the World release, CRC32 356f0849 (MAME's `sonic`) or 8bd22145 (the same with its
      save area erased)
- [x] The disassembly's labels checked against the original: the same addresses (`docs/plan.md`)
- [x] Reference: the original program and the console's BIOS on MAME's TMP95C061 (TLCS-900/H) core, with MAME's
      Z80, T6W28 and K2GE ([console-decomp](https://github.com/cheviman/console-decomp)'s `ngpref`), from the
      BIOS's first setup to the title and Neo South Island (`tests/controls/`)
- [x] `ngpref --jumps` and `--rom-reads`: where each JP or CALL through a register went, and the cartridge's
      bytes read as data, under the instruction that read them
- [x] The runtime's K2GE (console-decomp's, in C, a line at a time): the same pens as MAME's in every line of
      both scenarios
- [x] The runtime's board (console-decomp's, in C: memory, I/O, clock, pad, flash, NVRAM, the cartridge read in
      place): the reference runs on it with the same hashes, and its flash matches MAME's on random commands
- [x] The runtime's K2GE registers and timing, T6W28 and TMP95C061 devices (timers, interrupts, micro DMA,
      A/D), each run beside MAME's in the reference with no difference in either scenario, and each against
      MAME's on random operations
- [x] The sound's mix: MAME's DACs and the speaker's sum in integers, the same as MAME's in every value of
      both scenarios and on every T6W28 value with every DAC byte
- [x] What the program takes from the BIOS (`ngpref --handover`): the bytes it reads of what the BIOS left at the
      hand-over, the BIOS's routines it goes on using, and the registers the BIOS set
- [x] The BIOS's boot in C (console-decomp's `ngp/bios.h`): put in place of the BIOS at the hand-over
      (`ngpref --boot`), the console it leaves is the BIOS's in every register and byte the program reads, and
      the pictures, the sound and the program's bus are the same in every frame of both scenarios
- [x] No BIOS for the player (10-12-2026): extracting the assets and playing `spa` need only the cartridge's dump. The
      four tables of the BIOS's that the program reads after the hand-over (the system calls' routines, the interrupts'
      handlers, their levels' registers and the system call's return) are written in the C by names (`table.c`), and
      the boot's palette is the boot's constants (`ngp/bios.h`), which `ngpref --boot` checks against the BIOS's dump.
      The developer's tools that run the original code still need it ("Building and running")
- [x] The scenarios (`tests/controls`, 66): the attract, the debug menu, the endings, every zone and act, every
      act's star posts and one object of each kind in each act (`tools/object_scenarios.py`), every boss beaten and
      its act ended, the special stage from an act's ring, the rooms (a time trial to its signpost and the ranking,
      duel, puzzle, options), the true ending by play to its credits, the pause menus, the level select, a name
      entered, two whole special stages, the game restarted with A, B and Option: 39108 of the listing's 49979
      instructions run in the first 65 (78.25%, `tools/scenario_coverage.py`). What never runs (mostly the link's
      screens) is in `tests/coverage/groups.txt`, by how the game gets to it. The comments of four of them say more than they do (`docs/plan.md`)
- [x] The TLCS-900/H decoder (console-decomp's `tlcs900/disassembler.py`): MAME's text and length at every offset of
      the cartridge, of the BIOS and of an image of every opcode, with each instruction's operands and flow
- [x] Every byte of the cartridge a line of the disassembly (`tools/listing_map.py`): `symbols.txt` (functions,
      labels, the registers and RAMs by name, Valley Bell's comments) and `assets.txt`, the 2942 binary files
- [x] The binary files cut from your dump (`tools/extract_assets.py`): tile sets as PNG and tile maps as text,
      each built back to the cartridge's bytes by `--check`
- [x] The sprites, palettes, levels and the SEGA voice in editable forms (`tools/forms/`): the sprites in a sheet
      an object, as text and a picture, the palettes, block layouts, block maps and collision as words, the object layouts by screen, the
      tile data with no count as PNG, the voice as a WAV, all built back by `--check`
- [x] The scripts and tables in editable forms: the animation, special stage and boss 6 scripts, the hit boxes,
      the objects' definitions, the collision lines, the level table and headers as a command a line, and the
      objects' paths as words, all built back by `--check`
- [x] The sound in editable forms: the Z80 driver's listing (`tools/sound_driver.py`, its decoder the same as
      MAME's at every offset), the songs and effects as MIDI files with a text beside each, read as the driver
      reads them, and the sound groups, all built back by `--check`
- [x] The listing's texts, font and tables in editable forms: the texts as PrintText prints them, the font block as
      PNG, the pointer tables by the names of what they point at, the single hit boxes, built back by `--check`
- [x] The assets by name and theme (`asset_names.txt`, `tools/asset_names.py`): a level's files under its zone and act,
      the screens' tile maps and tile sets, the sprites in a sheet an object, the songs and effects by what plays them,
      the scripts, texts and tables a section a label; no file or section is named by its address (10-12-2026)
- [x] Sonic Pocket Redux's names checked against the listing (`names_redux.txt`): its notes' names for the
      routines, the RAM and the records' fields, with the widths the code reads and writes them with
      (`tools/ram_refs.py`), and where it and Valley Bell's disassembly disagree (`docs/plan.md`)
- [x] The names in `symbols.txt` (`names.txt`, which `tools/listing_map.py` applies over the listing's): the
      checked names of `names_redux.txt` in Valley Bell's style, with their types and the records' fields
      (the objects, the pads, the sprite list), and the four of Redux's names the code and `ngpref --watch` show
      wrong
- [x] Every function's name and comment, and the RAM's and the data's names, in `symbols.txt`
      (`docs/notes-names.md`): no name made of an address is left in the C (10-12-2026: the last 98 `sub_` routines,
      7 `nullsub_` and 676 names of data and RAM). The names were written from the code, most of them not checked one
      by one in the game; the 207 routines of 1-12-2026 were read again against their C. 3356 of the parameters,
      results and local variables have names (3564 lines of `names.txt`)
- [x] The program translated to C an instruction at a time (`tools/recompile.py`, console-decomp's
      `tlcs900/translate.py`): every instruction the scenarios run gives the same registers, flags, cycles and
      bus accesses as MAME's core (`ngpref_translated --check-translated`)
- [x] The translated program alone as the console's CPU from the hand-over on, on the runtime's TMP95C061
      devices (`ngpref_translated --run-translated`): the state, picture, sound and bus hashes the reference's in
      every frame of the scenarios; the BIOS's routines the program goes on using and the code it copies to RAM
      translated with it
- [x] Frame timing (the program's instructions take no time, the time passes where it waits: `runtime/src/frame_waits.c`)
      and the program as C functions (`tools/recompile.py`, console-decomp's `tlcs900/analysis.py` and
      `functions.py`): `ngpref_translated --timing frames --run-functions` gives `ngpref --timing frames`'s state,
      picture, sound and bus hashes in every frame of the scenarios
- [x] The lift of every instruction to the decompiler's IR (console-decomp's `tlcs900/lift.py`): each form of the
      program's instructions the same as MAME's operation on random states (`tools/lift_check.py`)
- [x] The decompiled C (`tools/decompile_program.py`, arcade-decomp's decompiler with console-decomp's
      `tlcs900/function.py`, `profile.py`, `emit.py`; the runtime's `ngp/game.h` and `game.c`): 3118 functions,
      0 gotos. Every target and register bank comes from the code and its data, with no recorded run
      (`tools/static_targets.py`; what is not proved is in `docs/notes-rom.md`). Run from the hand-over on the
      runtime's board with the decompiled sound (`ngpref_decompiled`), it has the same state (but the CPU's registers and
      the stack, which the C keeps in its variables), picture and sound as `ngpref` in every frame of the 66 scenarios
      (17-12-2026, `tools/run_scenarios.py`; `setup` up to the frame before its console goes off).
      **Both sides share the sound's timing model**, so it is checked apart, against MAME's own timing (`docs/plan.md`,
      "The sound's timing model"). Each generation also checks, on many values (not a proof), that each call is given
      all it needs, and that the cleaning does not change what the code does (the core's `handed_in.py`)
- [x] The decompiled C cleaned to 99% of its lines by the faithful rule: 55702 of 55944 (99.6%, 17-12-2026), each kind of
      what is left counted by `tools/noise_report.py` and said in "What is left in the C"
- [x] The CPU out of the C (the typed C, `docs/notes-typed-c.md`, nine rounds since 13-12-2026): no register, flag or
      stack of the TLCS-900 left as a variable; values passed as parameters and handed back as results (several in a
      struct), the objects as pointers (`self`), the RAM as C variables and records, the cartridge's data as C arrays
      read through references, the routines by number, the numbers that mean something by name (`enums.h`), and a
      comment before each step of the long functions
- [ ] Every line faithful by the strict rule too: what is left is in "What is left in the C"
- [ ] The C's data from the assets, with no reads of the ROM by address (`tools/data_assets.py`,
      `docs/notes-rom.md`): every byte has an editable form, and the pieces are made with none of the sound
      driver's code (its C runs in its place, since 2-12-2026). The tool takes edits of the same length ("Editing
      the assets"), but a form cannot grow or move yet. A read where the assets have nothing gives 0 (19445 in one
      scenario, the first test stage; 0 in the others)
- [ ] No datum where the cartridge had it (`docs/notes-typed-c.md`, "Round 10"): the game finds every piece of its
      assets by the Pocket's address (its identity, which the RAM keeps), and still reads 340 pieces on into the
      one the cartridge has after them (`follows.txt`), 2359 links within the sprites' 64 KB page, and the data the
      C reads as arrays from arrays built into the program. The tile sets are out of it (17-12-2026): each one piece,
      loaded, in no C array
- [x] The Z80's sound program in C, in place of MAME's core (`tools/decompile_sound_program.py`): the scenarios above
      are run with it. In all 65 scenarios its functions start in the same order and at the same times as the
      reference's Z80's (4-12-2026, with the sound's fix of 30-11-2026; `docs/plan.md`, "Where it was closed")
- [x] `spa`, the game on SDL 3 for Windows (`game/`, `docs/notes-sdl.md`): built from a clean checkout of this
      repository (4-12-2026), with its hashes the reference's, and played

## Layout

- `tools/core/`: [arcade-decomp](https://github.com/cheviman/arcade-decomp), the decompiler's core (submodule)
- `tools/forms/`: the text, MIDI and WAV forms of the cartridge's data (sprites, words, object layouts, the voice,
  the scripts and tables, the texts, the pointer tables and sound groups, the songs and effects)
- `tools/sound_driver.py`: the Z80 sound driver's listing, and its decoder's check against MAME's (`oracle_z80`)
- `tools/console/`: [console-decomp](https://github.com/cheviman/console-decomp), the TLCS-900/H and the Neo Geo
  Pocket Color (submodule)
- `runtime/`: the reader of your cartridge and BIOS (`rom_set.c`), for the tools that run the original code (they need
  `rom/ngpcbios.rom`)
- `tests/controls/`: the scenarios, controls scripts for `ngpref` (format in console-decomp's `ngp/script.h`);
  `tests/scenarios.txt`, their list and order; `tests/coverage/`, what they leave, by how the game gets there
- `tools/run_scenarios.py`: runs them on the reference and on the C, and compares the two (its checks:
  `tools/test_run_scenarios.py`, `tools/power_off_rule.py`)
- `tools/check_structure.py`: the structure test (each function's control flow, before and after it is written);
  `tools/check_code_targets.py`: the targets that the C lacks; `tools/scenario_coverage.py`: what the scenarios run
- `tools/ram_refs.py`: the instructions that read and write a RAM address or a record's field, with their widths
- `tools/recompile.py`: the program translated to C an instruction at a time, with the BIOS's code it uses and the
  code it copies to RAM, into `build/generated/`
- `tools/decompile_program.py`: the program decompiled to C, into `build/decompiled/`, a file for each theme of the
  game (`tools/program_files.py` says which; `tools/check_program_files.py` shows where each function goes)
- `tools/decompile_sound_program.py`, `sound_symbols.txt`: the Z80's sound program decompiled to C, into
  `build/decompiled_sound/`, with its timing model
- `tools/data_assets.py`: the data the C reads, from the assets, into `assets/pieces/`
- `tools/rom_census.py`: what of the cartridge and the BIOS the C reads (needs `rom/ngpcbios.rom`)
- `game/`: `spa`, the game on SDL 3
- `tools/noise_report.py`: what is left of the CPU and of the decompiler in the decompiled C, against
  `tools/noise_baseline.txt`
- `symbols.txt`, `assets.txt`: the program's names and the binary files' places (addresses only, no game data)
- `names.txt`: the names and types `symbols.txt` takes over the listing's (`tools/listing_map.py` applies them)
- `names_redux.txt`: names proposed from Sonic Pocket Redux's notes, each checked against the listing
- `asset_names.txt`: the names the levels' files, the screens' tile maps and tile sets, the sprites, the songs and
  the effects are extracted under, by theme, level, object and song, each sheet's animations and the theme of the
  listing's data at each address (names and places only), written by `tools/asset_names.py` from the listing
- `assets/`: the binary files cut from your dump by `tools/extract_assets.py` (ignored by git)
- `rom/`: your dumps (ignored by git): the cartridge's, and the console's BIOS where a tool says it needs it
- `external/`: other people's work read for reference (ignored by git)

## Building and running

**What needs which dump.** Only `rom/sonic.ngc` (any name: it is known by its CRC32): `tools/listing_map.py`,
`tools/asset_names.py`, `tools/extract_assets.py` (and its `--check`), `tools/data_assets.py` (and its `--check` and
`--exact`), and so running `spa`, which reads `assets/pieces/` and opens no dump. The assets hold nothing of the
BIOS. `rom/ngpcbios.rom` (also known by its CRC32) is needed by the tools that run or read the original code, the
developer's: the reference `ngpref` and every run that uses it, `tools/recompile.py`, `tools/lift_check.py`,
`tools/decompile_program.py` (generating the C: building `spa` needs that C), `tools/run_scenarios.py` and the checks
that run the original code, and `tools/rom_census.py`. To extract the assets, skip to "Editing the assets".

With `rom/sonic.ngc` and `rom/ngpcbios.rom` in place, CMake 3.20, a C++20 compiler and Python 3, the reference is:

    cmake -S . -B build/msvc
    cmake --build build/msvc --config Release --target ngpref
    build/bin/ngpref --script tests/controls/setup.txt --save-nvram build/setup.nv
    build/bin/ngpref --nvram build/setup.nv --script tests/controls/neo_south_island.txt --video-dump 1700 --video-dir build

The first run sets the console up as a new one is (its BIOS asks once) and keeps its NVRAM; the second plays to
Neo South Island and writes frame 1700 as `build/frame_1700.bmp`. `ngpref --help` lists the rest.

The decompiler, the assets' tools and the checks read AS's listing of Valley Bell's disassembly (Thanks, below),
which is not in this repository. Extract his release into `external/spa-disassembly`, then (on Windows: its `asw`
is a Windows program; this is its `build.bat` with `-L`, the listing):

    cp -r external/spa-disassembly/disassembly build/asm
    cd build/asm
    AS_MSGPATH=win32 USEANSI=n win32/asw -xx -c -A -L -E error.log Main.asm
    cd ../..
    py tools/listing_map.py

`build/asm/Main.lst` is the listing, and `listing_map.py` writes its map, `build/asm/cartridge_map.tsv`. It also
writes `symbols.txt` and `assets.txt`, which come out as they are committed; then

    py tools/asset_names.py

writes `asset_names.txt` from the listing (again after a name changes), which also comes out as it is committed.

    py tools/extract_assets.py            (again after symbols.txt changes: the pointer tables name functions)
    py tools/extract_assets.py --check

cut the cartridge's binary files into `assets/` (tile sets as PNG; maps, sprites, palettes, block layouts,
object layouts and paths as text; the songs and effects as MIDI; the SEGA voice as WAV), and the
scripts, tables, texts and font the listing holds as text and PNG, and build them back, byte for byte. A level's
files are under `levels/ZONE[/actN]/` (its planes' block layouts, its blocks, collision, palettes, objects and paths,
and its tiles), the screens' tile maps in `maps/THEME.txt`, a section a map, and their tile sets in
`tiles/THEME/NAME.png` (the font's in `tiles/fonts/`), named after what reads them. The sprites are in a sheet an
object, `sprites/THEME/OBJECT.txt`, a section a frame, and its picture `OBJECT.png`, a row of frames an animation
(drawn from `sprites/tiles.png`, where the pixels are edited; the sheet's picture is not read back). A character the
game draws in two layers has a frame a layer. The sprites nothing names are in `sprites/unowned/`. The PNGs are
grey: their palettes are not in them yet.

The listing's scripts, texts and tables are by theme too, a section a label: `scripts/THEME.txt`, `texts/THEME.txt`
and `data/THEME.txt` (a boss has its own, `scripts/bosses/NAME.txt`). The theme is that of the objects or the
functions that use the data, so a renamed label changes its section's name and no file's.

A song is `music/NAME.mid` and an effect `effects/NAME.mid`, named by what plays it. The MIDI file plays it as the
driver does (a track a channel, a MIDI tick a step of the driver, loops run out, a loop that goes on forever once)
and has every note, time, instrument, pitch, pan, volume and tempo. `NAME.txt` beside it has what MIDI cannot hold:
the streams, the loops and subroutine calls and which values repeat. A note that a loop plays more than once is
changed in every pass, or the build says which one differs. A note, tempo, controller or marker that the text has
no line for is refused, not dropped; a value the driver does not have is rounded to the nearest it has. The SEGA voice is `voices/sega.wav`.

    py tools/sound_driver.py --compare-mame
    py tools/sound_driver.py --entry 0454 --entry 04BA --entry 034A --entry 033C --entry 03E8 --entry 03FB --entry 0504 --entry 03C3 --table 05BA:4

check the Z80 decoder against MAME's (`oracle_z80`, built with the reference tools) and write the driver's listing
to `build/sound/SoundDriver.lst`, the sequence commands' handlers among its entries.

    py tools/recompile.py
    cmake -S . -B build/msvc
    cmake --build build/msvc --config Release --target ngpref_translated
    build/bin/ngpref_translated --nvram build/setup.nv --script tests/controls/neo_south_island.txt --check-translated build/translated.txt

translate the program from your cartridge into `build/generated/` (which stays on your computer) and run it beside
MAME's core, an instruction at a time: the run ends saying how many instructions were the same, and the file lists
any that were not.

    build/bin/ngpref --trace build/nsi.trace --nvram build/setup.nv --script tests/controls/neo_south_island.txt --hashes build/nsi_ref.txt
    py tools/recompile.py --trace build/nsi.trace
    build/bin/ngpref_translated --nvram build/setup.nv --script tests/controls/neo_south_island.txt --run-translated --hashes build/nsi_tr.txt

translate with it the BIOS's code a scenario's trace ran, and run the translated program alone as the CPU from the
hand-over on: its hashes (`--hashes`, `--video-hashes`, `--sound-hashes`, `--bus-hashes` with `--bus-data-only`)
are the reference's, frame by frame.

    build/bin/ngpref --nvram build/setup.nv --script tests/controls/neo_south_island.txt --timing frames --banks build/nsi.banks --jumps build/nsi.jumps --hashes build/nsi_frames.txt
    py tools/recompile.py --trace build/nsi.trace --jumps build/nsi.jumps --banks build/nsi.banks --lifted
    build/bin/ngpref_translated --nvram build/setup.nv --script tests/controls/neo_south_island.txt --timing frames --run-functions --runtime-board --hashes build/nsi_functions.txt

run the reference with frame timing, write the program as C functions (their data instructions the lift's C), and
run them from the hand-over on the runtime's board (its K2GE, its TMP95C061's devices, its frames; MAME's Z80 still
plays the sound): the hashes are the reference's, frame by frame.

    build/bin/ngpref --nvram build/setup.nv --script tests/controls/neo_south_island.txt --timing frames --state-skip 6B4C 6BFF --jumps build/nsi.jumps --hashes build/nsi_frames.txt
    py tools/decompile_program.py --trace build/nsi.trace --jumps build/nsi.jumps --banks build/nsi.banks
    build/bin/ngpref_decompiled --nvram build/setup.nv --script tests/controls/neo_south_island.txt --timing frames --runtime-board --run-decompiled --state-skip 6B4C 6BFF --hashes build/nsi_decompiled.txt

decompile the program (what it can reach, its targets and its banks come from the code; the trace, the jumps and the
banks given are only checks of that: every scenario's, for the whole game) and run the C from the hand-over on the
runtime's board: the hashes, without the CPU's registers and the stack (`--state-skip`), are the reference's, frame by
frame. With `py tools/check_structure.py OUT` in its place (the same options), the structure test runs on each
function as it is written; `--faults` plants a fault of each kind and looks for it. A jump to a target with no code
always stops the program, and `--trace-functions` with `NGP_TRACE_FUNCTIONS=FILE` writes each function as it starts, to
compare with the function entries of `ngpref --log`. `py tools/noise_report.py` counts what is left to clean.
CMake makes `ngpref_decompiled` only when it finds the C in `build/decompiled` and the translation
(`py tools/recompile.py`, above) in `build/generated`, whose runtime's board it uses. Configure again after writing
either one.

    py tools/run_scenarios.py build/scenarios/c --jobs 2
    py tools/scenario_coverage.py report build/scenarios/*/*.trace

run every scenario of `tests/scenarios.txt` on the reference and on the C with the decompiled sound, with all the
options they need, and compare them in state, picture and sound (a run is kept, and used again only while everything
it comes from is the same). Then say what their traces run, function by function. They need `build/setup.nv`, the
decompiled sound with its `timing.txt` and the C's data in `assets/pieces/`, made with
`py tools/data_assets.py --exact`, which needs only the cartridge's dump too (with no `--from-dump`: the pieces have
zeros where the Z80's driver has its code, and both sides are told where).

## Editing the assets

The game reads its data from `assets/pieces/`, which `tools/data_assets.py` builds from the forms in `assets/`. An edit
is a change to one of those forms: a picture, a map, a script, a table, a text, a song.

**Extracting.** `py tools/extract_assets.py` needs only the cartridge's dump, with no BIOS. It writes the forms, and
`assets/extracted.txt` last: each file it wrote, with its size and SHA-256, and the versions of the tools that wrote it
(nothing of the dump). It never writes over an edit. If a file in `assets/` is not as that list says it was extracted,
nothing is written and it names the file. That also happens when there is no list and a file is not the same as the new
one: an `assets/` from before the list, which a newer version of the tools writes otherwise, stops the first extraction
even with no edit. Extract it into another folder (`--out`), compare the two (only the files the new tools write
otherwise may differ), and put the new one in the place of `assets/`. Once there is a list, a file that is as it says is
written over, whatever the new version writes. To extract again after an edit, for example with a newer version of the
tools, extract into another folder (`--out`) and carry your edited files over by hand. A form that changed can read an
old file wrongly, or give it another meaning, and the checks below do not see all of that.

**Building the pieces with edits.** `py tools/data_assets.py` (with no `--exact`) takes edits. It needs:
- `assets/extracted.txt`, from the same versions of the tools. It is how an edited file is told from a form that the
  tools read wrongly. A byte that differs from your dump is an edit when its file is not as it was extracted, and a
  failure when it is;
- `facts.txt` beside the C's `table.c` (`build/decompiled/`), which `tools/decompile_program.py` writes. It holds what
  the generation took from the data, and the hashes of the C it goes with. These have to match the C there.

It prints the edits by file, section and place, and writes them to `assets/pieces/edits.txt`. It says "no edits"
when the pieces are your dump's. When anything fails, nothing is written.

**What is refused**, each time with its place, file and section:
- a form, or a section of a script, a text or a table, that builds another number of bytes than the cartridge has for
  it, or two forms that build the same byte. A form cannot grow or move yet;
- an address of the code in the data: an object's routine, a table of routines, a script's jump into code. The
  exception is an asCall to another routine that the scripts already call (`tools/forms/bounds.py`'s `CALLED`), as
  the C has a case for each of them;
- any byte that the generation took a fact from (`facts.txt`);
- the sound driver's tables, as its C is made from them;
- the numbers that give another table its bound: Demo_LevelList, SndTst_IDStart, SndTst_IDEnd and SndDrv_CmdData;
- an index that goes past its table (`tools/forms/bounds.py`);
- a file missing, a file that the list of the extraction does not have, or tools of other versions.

**An edit that is accepted is not proved to be safe.** An address of other data can be changed to another piece or
place of the same kind. Its reader may then read another length, a list with no end, or data of another kind, and the
tools cannot see all of that. A reader that goes past its piece into the next one is not stopped. One that reaches a
place where there is no piece reads 0 there, and the run counts it among its reads with no data.

**`--exact`** asks for every byte to be your dump's, and refuses any edit. The stages, the tests and the scenarios
always use pieces built with it: a run with edits proves nothing against the reference. `--check` works as `--exact`,
and also asks `edits.txt` to say "no edits".

## Reading the C

The C is written by `tools/decompile_program.py` into `build/decompiled/`, never by hand: a name, a type or a comment
is changed in `names.txt` (which `symbols.txt` takes) or in the tables under `tools/` (named below), and the C is
written again.

**The files.** One file for each theme of the game: `system.c` (the start, the frame loop, the interrupts),
`objects.c` (the object list and the level's objects), `player.c`, `player_collision.c`, `hud.c`, `game.c`, a
`zone_*.c` for each zone's objects, `badniks.c`, a `boss_*.c` for each boss, `special_stage.c`, the screens and menus
(`title.c`, `options.c`, `time_trial.c`, `puzzle.c`, `endings.c`...), `sound.c`, and the Pocket's side: `bios*.c` (the
BIOS's routines the game goes on using) and `pocket_*.c` (the console's video, link and timers as the game drives them).
`tools/program_files.py` decides which file a function goes to, from its name and its address (the original's code is
laid out by theme, but for the screens and objects of its last part). In a file the functions are in the order of their
addresses. Beside them:

- `program.h`: the types, the RAM's records and variables, every function's prototype, file by file.
- `enums.h`: the numbers that mean something, by name (`SPR_MIDDLE`, `PAL_SHARED_OBJ_A`, `SNDGRP_SECRET_PLANT_1`):
  52 sets, written from `tools/enums.txt`. Each name is a `#define` of the number the C had, unsigned as it was.
- `rom_data.h` and `rom_refs.h`: the cartridge's data as C arrays, from the assets (`tools/rom_arrays.py`), but
  for the tile sets, which the game loads and the C reads only through their references.
- `ref.h`: what reads the data through a reference (below).
- `ram.c`: the work RAM's variables, and what reaches them by an address the game works out; `ram_image.c` loads and
  saves them as the Pocket's RAM for the checks' state hash.
- `table.c`: the routines by number, and what the runtime calls by address.

**A function**, as it is in `zone_aerobase.c`:

    /* Aerobase's speed booster's start: its hitbox, its starting X kept, its palette, then its main state. */
    void Obj71_Load(void)
    {
    	struct AddObjPalette_Result add_obj_palette_result;

    	self->BodyBox = ROM_REF(Obj71_Body);
    	self->Obj71.StartX = self->PosX;
    	self->SprFlags = SPR_MIDDLE;
    	AddObjPalette(&add_obj_palette_result, PAL_SHARED_OBJ_A, 0u, 0u);
    	self->SprKey = 0x1FFFu;
    	self->State = ROUTINE(Obj71_Main);
    	Obj71_Main();
    }

- Every function has a comment above it, in the game's terms, and the long ones (80 lines or more) have a comment
  before each step too (`tools/block_comments.txt`). The names are Valley Bell's (`Obj71` is object 71h, `Plr_` the
  player, `Boss4_` the fourth boss), or added in `names.txt` in his style. The parameters and local variables are
  named after what they hold (`tools/use_names.py`'s rules, and `tools/local_names.txt` for the rest).
- **The objects.** `self` is the object that runs: the object loop sets it to each object's record before it calls
  its routine. `self->PosX` is a field every object has; `self->Obj71.StartX` is one of the bytes each kind of object
  uses its own way (a field of the family `Obj71`: a routine's family is its name's, or a `family` line's in
  `names.txt`). Another object is a `struct Object *` too (`parent->PosX`), and the five the RAM keeps at a fixed place
  are `ROOT_OBJECT`, `NO_OBJECT`, `GLOBAL_OBJECT`, `PLAYER_OBJECT` and `POWERUP_OBJECT`. The records link to each other
  by the low word of their address, as the game keeps them.
- **The states.** An object's state is a routine, written `ROUTINE(Obj71_Main)`: on the PC the routine's address, in
  a port its number in `table.c`'s list. A state that ends by going on into the next one is a call at its end
  (`Obj71_Main();`).
- **Parameters and results.** A value a function takes is a parameter. One it hands back is its result, and several
  are a struct, `struct AddObjPalette_Result`, which the caller passes a pointer to (`result_out`) and reads after the
  call (`add_obj_palette_result.ret`). A function's parameters and results are only what its callers give and read.
- **Halves.** A value the program reads whole and writes in part, or the other way, is a `word32` (`.whole`, its
  halves `.lo` and `.hi`, its bytes `.b0` to `.b3`) or a `word16` (`.whole`, `.lo`, `.hi`): `program.h`'s unions, laid
  out the same on the PC and on a Z80.
- **The RAM** is C variables by name (`uint16_t GlobalTimer;`, `curPlayerChr`), its records structs (`struct
  BiosWork`, the objects). Where the game reaches the RAM by an address it works out, `ram.c`'s `spa_read8()` and
  `spa_write8()` find the variable that is there.
- **The cartridge's data** is C arrays by name, read from the assets (the tile sets are loaded from them, and are no
  arrays). A place in the data the game keeps in its RAM
  or in a table is a `RomRef` (`ref.h`): `ROM_REF(Obj71_Body)`, the Pocket's address on the PC and the place in its
  array in a port (`NGP_REF_PORT`). What it points at is read by its width, `ref_u16(src)`, or as the record it is
  (`LEVELHDR(level_hdr)->SizeY`, a view of a record of the data).
- There is no `goto`. A jump through a register is a `switch` on its target, with a case for each target the code can
  reach, and a `default:` that stops with the address (`ngp_invalid_jump`). A routine never called says "Unused:" in
  its comment.

### What is left in the C

`tools/noise_report.py` counts what is left of the CPU and of the decompiler, and fails when a count goes up. **The
numbers below are those of the C of 2026-12-17** (3323 functions, 55944 lines of code). No function, variable
or field is named after its address or an offset, and every function has a comment.

It has two measures, by line of code:
- **faithful**, the rule of the other games' decompilations (arcade-decomp's): **55702 lines (99.6%)** and
  2995 functions (90.1%). A line is faithful when all it has left is what the original program does itself.
- **strict**, this project's own: **53691 lines (96.0%)** and 2762 functions (83.1%). It also wants no name made of a register
  or of the machine's bookkeeping, no temporary and no stack slot.

**What the original does, and the C does the same way:**

| What | How many | In the C | Why it is there | What would take it away |
|---|---|---|---|---|
| The flash chip's port | 40 lines, 6 routines | `ngp_write8(chip_base + 0x5555u, 0xAAu);` in `FlashEraseBlk` | The cartridge's flash chips are driven by writes and reads at addresses of the chip, and there are two | Nothing |
| Parts of a register written in place | 29 lines | `sound_group_id = (sound_group_id & ~0xFFu) \| 0xC7u;` | The CPU writes a byte or a word of a register and keeps the rest, and the whole is read later | A `word32` or `word16` where the halves pass can prove the parts (`tools/halves.py`) |
| Block copies | 16 lines, 10 routines | `ngp_write16(dest, ngp_read16(src));` in `CopyScr1Buf` | The CPU's LDIR and LDDR: a copy of whatever is there, mostly into the video memory | Nothing |
| A byte at an offset a script or a table gives | 11 (`wide_access`) | `entry_value = AT8(*self, (int8_t)sound_entry_offset);` | The animation scripts and the sound test read and write a byte or a long of the object at an offset their data gives (9); a room button's palettes and a puzzle piece's held palettes are read as one long or word over several fields (2) | Nothing: the offset is the data's |
| A memory routine | 1 line | `ngp_write8(dest, ref_u8(source));` in `CopyZ80Data` | The sound driver's copy into the Z80's memory, of whatever the caller hands it | Nothing |
| The RAM by an address the game works out | 51 calls (`ram_by_address`) | `spa_write8(dest, save_read(src));` in `save_data.c` | Places the game reaches through an address it holds or works out: the save data's copies (10), the link's buffers (8), the demo recorder's keys (5), the crumbling pieces of Aquatic Relix (5), the name entry's parent object (5), the sound queue (3), and fields of objects and records at an offset from their address (15): `ram.c` finds the variable at that address. `ram.c` itself goes to the bus in 8 places (`bus_access`), for an address that is not the work RAM's | Typed pointers, where the address only ever names one kind of record |
| RAM names kept over the RAM | 26 macros (`ram_variables`) | `#define curWindowXY RAM16(curWindowXY_ADDRESS)` | Places of the Pocket's RAM that something reaches by their address, as the original does. 17 are the console's side's: the hardware and the BIOS calls (`pocket_*.c`, `bios*.c`) read and write the sprite table (`SpriteRAM`, `SpritePalIDs`), the sprite list (`SprObjRAM`, `SprObjRAM_Key`, `SprObjList`), the window (`curWindow*`, 6), the link's receive buffer (`CommRecv*`, 5) and `FontTileTable` at their addresses. 6 are records the objects are linked to by address: the BIOS's work area (`BIOS_WORK`, a `struct BiosWork`) and the five fixed objects (`PLAYER_OBJECT`, `POWERUP_OBJECT`...). 3 (`CSBoss*`) are bytes of the power-up object's record that Chaotic Space's boss keeps its hits in | The console's side going through `ram.c`'s variables instead of the bus, a change of the runtime the ports share |
| Numbers that are addresses | 14 (`address_constants`) | `SaveBlock1_ADDRESS` | The save blocks' places in the flash, handed to the BIOS (6); the interrupt levels' registers in `table.c` (6); the system call's return (2) | Nothing: they are places outside the C's memory |
| Stores written as several, and bits tested on a wider variable | 13 stores, 27 tests (`split_stores`, `whole_bits`; listed in `split_stores.txt` and `whole_bits.txt`, as a split store does not show in the text) | `(player->SpeedY & 0x8000u) == 0u` (a test) | A word the original stores at once over two fields, written as two; a byte's bit tested on the field of 16 bits it is part of (the sign of a speed) | Nothing: the C's way of saying it |
| Results written back before an early return, and in-out pointers | 8 (`copy_backs`), 3 (`result_pointers`) | `*p_src = src;` in `CopyNumTilesInv` | `CopyNumTiles` and `CopyNumTilesInv` move a source pointer their caller goes on with; `AddObjToGblList`, `ChkNextIsChild` and `CompareMoveDir` hand back an object pointer before an early return; `CheckGameReset` reads the serial handle it is handed | Nothing: what the original hands back |
| Pointers kept in their page | 37 (`page_links`) | `tileset_data_ptr = LINKED(tileset_data_ptr, ref_read16(tile_set_entry));` | The game links its records by the low word of their address, and moves a pointer within its page of 64 KB, keeping the rest | Nothing where the page is not proved |
| The runtime's interface | 9 (`context_registers`) | `uint32_t sr_rest, f_alt_rest, memory_sp, ...;` in `table.c` | What the runtime keeps of the CPU for the interrupts and the BIOS's calls, which no game code reads (3); and 6 values the game only hands on in a register the runtime keeps (`xiz`), which keep its name | Nothing while the runtime calls the program as the CPU would |
| A jump the code cannot make, on the Pocket's side | 14 (`pocket_jumps`) | `ngp_invalid_jump(routine_address(Bios_ColdStart_ROUTINE));` | The BIOS's interrupts and system calls (switches on a table's target, 10), its cold start and boot hooks, which the runtime does not have (`Bios_PowerInt`, 4) | Nothing |
| Routines that go on into a helper | 16 (`helper_tails`) | `UpdBossTileMap` ends with `DrawBossTileMap();` | The next routine is a helper the function calls before its last line too (13), or calls and returns from (3: `UpdBossTileMap`, `Obj4A_DrawHold`, `r18_Menu_Run`) | Nothing: a C function has one entry |

**What the decompiler could not say better:**

| What | How many | In the C | Why it is there | What would take it away |
|---|---|---|---|---|
| The bus at an address worked out | 98 lines | `ngp_write32(map_row1_addr_masked, TILEROWS(src)->Rows & left_mask);` in `DrawLvlBlock` | 90 on the Pocket's side: the video memory, the palettes and the tile maps (`pocket_video.c`), the sound's and the interrupts' registers whose number a table gives, the BIOS's serial buffers, its test of a second flash chip and boot hooks; 8 in `ram.c`, where an address is not the work RAM's | Types for the video memory as arrays; the rest are the hardware's |
| A jump the code cannot make | 53 (`invalid_jump`) | `ngp_invalid_jump(jump_target);` | The `default` of a switch on a jump's target: the animation scripts' 18, the special stage scripts' 10, the objects', bosses' and menus' 24; and `VBlankInt`'s call through `VBlankCallback`, where the program only stores 0. The original jumps anywhere and checks nothing; the C stops with the address | Nothing: no run reaches them, and a silent jump would be worse |
| Values of 1 bit kept in a `bool` | 43 lines | `bool passed;` | 31 hold a result the function tests later (`passed`, `ret_value`), 12 are control variables for flow no loop or if can write without a `goto` (`L_3A22CE`) | A better structurer for the 12 |
| Parts of a register written from another value | 39 lines | `self->PosX = (pos_xfct8.whole & ~0xFF00u) \| ((pos_2_hi) << 8);` | A part written over a value the C keeps in another variable, or a register that holds two things at once | A variable for each part, where the analysis can split it |

**Names and forms that only the strict rule counts:**

| What | How many | In the C | Why it is there | What would take it away |
|---|---|---|---|---|
| Values named after a register or a flag | 1054 names (`register_names`) and 35 flags (`flag_names`) | `result_out->angle_lo = bc0;` | A value with no role the code shows: mostly the upper half of a 32-bit value the C puts together, or carries through the animation scripts' results, and a register's value on entry read again later | A name in `tools/local_names.txt`, or the value gone where it only carries |
| Control variables named after their label | 126 lines in 10 functions | `bool L_3DC41F = false;` in `NameEnt_Main` | The control variables above, named after the label they stand for | Their names, or the variables gone |
| Switches on a jump's target | 119 lines | `uint32_t jump_target = 0, jump_target_2 = 0;` | The jumps through a register (the scripts', the interrupts', the menus') | Calls through a table of functions, where every target is a function |
| Names of the machine's bookkeeping | 442 (`bookkeeping_names`) | `saved_act`, `saved_entry_number` in `best_times.c` | A name that says which copy or half of a value it is (saved, hi, lo, b0) rather than what it is | A name of what the value is |

**What the meter counts beside the measures** (other rounds' work; each is C that does what the original does):

| What | How many | In the C | Why it is there |
|---|---|---|---|
| Numbers that a name would say | 48 (`magic_numbers`); 141 kept on purpose (`magic_kept`) | `if (PLAYER_OBJECT->Param != 3u)` | A code a field or variable holds, with no set of names in `tools/enums.txt` yet; the kept ones are numbers `tools/enums.txt` gives a reason for (a register handed on whole, a count, a tile) |
| The data's records read through a view | 308 (`rom_struct_reads`): 294 through a held reference (`rom_ref_reads`), 14 at an offset of a reference (`rom_offset_reads`) | `LEVELHDR(level_hdr)->SizeY` | The game keeps a reference to a record of the cartridge in its RAM or walks a table with it |
| A value of the data at a reference | 170 (`ref_value_reads`); 116 read at 32 bits by its place (`ref_raw_reads`) | `ref_u16(src)` | A table's element read at the place a reference holds |
| Objects reached through a number | 14 (`ram_struct_reads`, after the pass that types the rest as `struct Object *`) | `if (OBJECT(parent.whole)->NameEnt.Page != NAMEPAGE_LETTERS)` | An object's address the C cannot hold as a pointer, because the original treats it as a number too: kept in a field that holds a cartridge reference for other objects (`LvlData`, 2), put together from two halves (the name entry's parent, 5; `Coll_AtkByPlr`, 3), masked (`Plr_ChkStandObj`, 2), or held by a variable or a parameter that holds a number elsewhere (2) |
| Parts of a value written | 62 (`partial_writes`) | `sound_group_id = (sound_group_id & ~0xFFu) \| 0xC7u;` | See the parts of a register above |
| 32-bit values | 1775 (`u32_values`) | `uint32_t player_dist_x = 0;` | A whole register the original carries, a reference, a position in 16.16, a routine |
| Tails written again | 13 of 5 statements or more (`duplicate_tails`), 70 in all (`duplicate_tails_all`) | | A run of statements that ends two ways out the same, written at each |
| Deep nesting | 7 functions (`nested_depth`) | | A statement nested more than five levels |

Neither rule counts the casts (2287) or the 32-bit values (1775: a whole register the original carries, a
reference, a position in 16.16, a routine), nor the functions that go on into the next one when the next one is an
entry of its own (851: 716 run a state they have just set, 119 go on into a routine other
functions call or jump to as well, 16 into a helper they have called before, or that they call and return from).

## Thanks

Valley Bell's disassembly and research (2014-2016, released 2023:
[Sonic Retro](https://forums.sonicretro.org/threads/sonic-pocket-adventure-disassembly-and-tools.42039/)) give this
decompilation its names, its comments and the cut of the data.

## License

The code of this repository is BSD 3-Clause (`LICENSE`). Sonic the Hedgehog and the game belong to Sega; the
Neo Geo Pocket Color and its BIOS to SNK.
