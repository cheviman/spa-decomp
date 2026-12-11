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

As of 2026-12-10 (the push to 99%, its second round):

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
      `tlcs900/function.py`, `profile.py`, `emit.py`; the runtime's `ngp/game.h` and `game.c`): 3117 functions,
      0 gotos. Every target and register bank comes from the code and its data, with no recorded run
      (`tools/static_targets.py`; what is not proved is in `docs/notes-rom.md`). Run from the hand-over on the
      runtime's board with the decompiled sound (`ngpref_decompiled`), it has the same state (but the CPU's registers and
      the stack, which the C keeps in its variables), picture and sound as `ngpref` in every frame of the 66 scenarios
      (10-12-2026, `tools/run_scenarios.py`; `setup` up to the frame before its console goes off).
      **Both sides share the sound's timing model**, so it is checked apart, against MAME's own timing (`docs/plan.md`,
      "The sound's timing model"). Each generation also checks, on many values (not a proof), that each call is given
      all it needs, and that the cleaning does not change what the code does (the core's `handed_in.py`)
- [x] The decompiled C cleaned to 99% of its lines by the faithful rule: 53268 of 53656 (99.3%,
      10-12-2026), each kind of what is left counted by `tools/noise_report.py` and said in "What is left in the C"
- [ ] Every line faithful, the routines' shared registers as parameters and results, and the C free of the CPU:
      it goes on beside the port
- [ ] The C's data from the assets, with no reads of the ROM by address (`tools/data_assets.py`,
      `docs/notes-rom.md`): every byte has an editable form, and the pieces are made with none of the sound
      driver's code (its C runs in its place, since 2-12-2026). The tool takes edits of the same length ("Editing
      the assets"), but a form cannot grow or move yet. A read where the assets have nothing gives 0 (19445 in one
      scenario, the first test stage; 0 in the others)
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
is changed in `names.txt` (which `symbols.txt` takes) and the C is written again.

**The files.** One file for each theme of the game: `system.c` (the start, the frame loop, the interrupts),
`objects.c` (the object list and the level's objects), `player.c`, `player_collision.c`, `hud.c`, `game.c`, a
`zone_*.c` for each zone's objects, `badniks.c`, a `boss_*.c` for each boss, `special_stage.c`, the screens and menus
(`title.c`, `options.c`, `time_trial.c`, `puzzle.c`, `endings.c`...), `sound.c`, `bios.c` (the BIOS's routines the game
goes on using), 56 in all. `tools/program_files.py` decides which file a function goes to, from its name and its
address (the original's code is laid out by theme, but for the screens and objects of its last part). In a file the
functions are in the order of their addresses. `program.h` has the RAM's variables, the records and every function's
prototype, file by file. `table.c` has what the runtime calls by address.

**A function**, as it is in `zone_aerobase.c`:

    /* Aerobase's speed booster's start: its hitbox, its starting X kept, its palette, then its main state. */
    void Obj71_Load(void)
    {
    	OBJECT(xiz)->BodyBox = HbBdy_3D0FD0_ADDRESS;
    	OBJECT(xiz)->Obj71.StartX = OBJECT(xiz)->PosX;
    	OBJECT(xiz)->SprFlags = 0x10u;
    	xwa0 = 0xC0u;
    	xbc0 &= ~0xFFu;
    	AddObjPalette(&xbc0, &xiy);
    	OBJECT(xiz)->SprKey = 0x1FFFu;
    	OBJECT(xiz)->State = Obj71_Main_ADDRESS;
    	Obj71_Main();
    }

- Every function has a comment above it, in the game's terms. The names are Valley Bell's (`Obj71` is object 71h,
  `Plr_` the player, `Boss4_` the fourth boss), or added in `names.txt` in his style.
- `xiz` is the object that runs: the object loop calls each object's routine with the CPU's XIZ register pointing at
  its record, so every routine reads its object through it. `OBJECT(xiz)->PosX` is a field every object has;
  `OBJECT(xiz)->Obj71.StartX` is one of the bytes each kind of object uses its own way (a field of the family `Obj71`,
  one of 225: a routine's family is its name's, or a `family` line's in `names.txt` where its object is another kind's,
  or the family of the objects that store it as their state).
- An object's state is the address of its routine, written by the routine's name (`Obj71_Main_ADDRESS`, which
  `program.h` defines as `0x3D1006u`): the game keeps addresses in its records and tables, and the runtime calls the
  function at that address (`table.c`). A state that ends by going on into the next one is a call at its end
  (`Obj71_Main();`). One number of the C that equals a label of the code is no address, and stays a number:
  `xhl0 = 0x3E0809u;` in `title.c` is a tile map's place (0809h) under what the register had above (3Eh).
- The TLCS-900/H passes values in registers. A value a function takes is a parameter, and one it hands back goes
  through a pointer (`AddObjPalette(&xbc0, &xiy)`), as a function can hand back several. A value that goes from one
  function to another in a way that is not a call's parameter or result stays in a global with the register's name
  (`xwa0`, `xbc0`... in `program.h`). The CPU writes parts of its registers (`xbc0 &= ~0xFFu` clears C, the low byte of
  XBC), and the C writes them the same way.
- The program's RAM is variables by name (`GlobalTimer`, `curPlayerChr`), at the addresses the game uses, as the game
  can reach them by address too. The cartridge's data is tables by name, read from the assets' pieces.
- There is no `goto`. A jump through a register is a `switch` on its target, with a case for each target the code can
  reach. A routine never called says "Unused:" in its comment.

### What is left in the C

`tools/noise_report.py` counts what is left of the CPU and of the decompiler, and fails when a count goes up. **The
numbers below are those of the C of 10-12-2026** (3119 functions: the program's 3117 and two of `table.c`; 53656
lines of code), with the names of 3356 of its parameters, results and local variables (3564 lines of `names.txt`)
and of the objects' own fields (915 `scoped` lines in 225 families). No function or data is named by its address
but the generator's own `call_39E214`, no field by its offset, no RAM is without a name, and every function has a
comment.

It has two measures, by line of code:
- **faithful**, the rule of the other games' decompilations (arcade-decomp's): **53268 lines (99.3%)** and 2589
  functions (83.0%). A line is faithful when all it has left is what the original program does itself: the registers
  it shares between its routines, the parts of a register it writes, the words it reads over two variables.
- **strict**, this project's own: **25703 lines (47.9%)** and 619 functions (19.8%). It also wants no name made of a
  register, a flag, a temporary, a stack slot or an address, and of the shared registers it takes only `xiz`.

**What the original does, and the C does the same way** (faithful by both rules, but the shared registers):

| What | How many | In the C | Why it is there | What would take it away |
|---|---|---|---|---|
| The running object | 12726 lines | `OBJECT(xiz)->PosX--;` | The object loop's routines all take their object in XIZ | Every object routine taking its object as a parameter: all their prototypes change |
| The registers the routines share | 21964 lines | `xhl0 = xix + 0x3Eu;` | The value goes from one routine to another in a register, past a call or a return, in a way that is not a parameter or a result. Each one that stays was read: it does cross | A parameter or result for each crossing, where all who read it are known |
| The CPU's state | 140 lines | `memory_sp = memory_sp - 4u;` | The stack pointer of the routines whose stack another routine reads (`memory_sp`), and the status register but its flags (`sr_rest`, `f_alt_rest`: the interrupt level, the register bank). A stack that is only the routine's own is its local variables | Nothing while the C keeps the original's stack |
| Parts of a register written | 5746 lines | `xbc0 = (xbc0 & ~0xFFu) \| 1u;` | The CPU writes a byte or a word of a register and keeps the rest, and the whole is read later | A variable for each part: a big change of the analysis, for about 1% of the lines |
| Two variables read or written as one | 115 lines | `AS16(OBJECT(xiz)->PowerUp.TrailPos0) = xwa0;` | The original writes a word over two byte fields or variables, or a long over two words | A record with both, where the two are one thing |
| Routines that go on into the next | 848 functions | `Obj71_Main();` as a function's last line | The next routine is an entry of its own, mostly a state an object keeps. Each was followed in the listing: 825 run on into it, 11 jump to it, 10 call it and return, 2 reach it through the animation and special stage scripts' command tables | Nothing: a C function has one entry |
| Routines that work on memory by address | 6 lines, 3 routines | `data_byte = ngp_read8(cursor);` in `CalcSRAMChkSum` | A checksum, a copy and a clear of whatever is there: what they are for | Nothing |
| Block copies | 36 lines, 24 routines | `ngp_write8(dest, ngp_read8(src));` | The CPU's LDIR and LDDR: a copy of whatever is there | Nothing |
| The flash chip's port | 47 lines, 6 routines | `ngp_write8(chip_base + 0x5555u, 0xAAu);` | The chip is driven by writes and reads at addresses of it, and it is one of two | Nothing |
| A stack another routine takes | 31 lines, 12 routines | `ngp_write32(memory_sp, xhl3);` | What is pushed is popped by another routine, or the stack pointer is what the routine works on | Writing the pieces as one function |

**What the decompiler could not say better** (these keep a line from being faithful):

| What | How many | In the C | Why it is there | What would take it away |
|---|---|---|---|---|
| Memory by an address the code works out | 229 lines | `ngp_write32(t1, TILEROWS(src)->Rows & left_mask);` in `DrawLvlBlock` | The video memory, the palettes and the video chip's registers (78: tile maps, tile patterns, the sprite list, colours); tables of the cartridge and records reached through a pointer whose type the C does not know (66); the hit boxes, of the cartridge or built in an object (14); a level object's definition by its type, which the original reads even for types 0 and FFh (12); the sound's and the interrupts' registers whose number a table gives (12); rings and queues in RAM at a place worked out (12: the serial and sound buffers); a byte of an object whose offset a script or a table gives (9); the BIOS's boot hooks and its test of a second flash chip (8); the dev kit's recording of demos, a path a cartridge never takes (6); a byte through XIY, which is the linked object on one path and the palette slot `AddObjPalette` leaves on the other (`NameEnt_Run*`, 5); routines handed addresses of the cartridge and of the RAM alike (5); the Z80's counter and reply byte read in a wait loop (2). Of the C's 663 accesses to the bus, 260 are at a register's name: those are how the C talks to the hardware, and no leftover | Types for the pointers that have one (the 66 tables and records, the video memory as arrays); the rest are the original's own |
| Addresses by number | 8, in the BIOS | `ngp_write8(0x9FFFF6u, 0xAAu);` | The BIOS's test of the cartridge's second flash chip (9FFFF6h to 9FFFF8h), the cartridge's boot hooks (3FFF00h, 3FFF20h) and a buffer of its RAM at 6D80h, which the disassembly never named | Their names in `names.txt` |
| Data read by an address the code works out | 9 | `xde0 = DATA16(xix);` | A pointer into the cartridge's data the C has no type for: `CopyPalTileSet` (3: a loop's head joins a record's start with the value two bytes past its end mark), `Puzzle_CurEntry`, `Puzzle_SlotMap`, `DispLangErrMsg`, and three tables read at an index that wraps in their page of 64 KB (`Obj66_Fly`, `ContScr_Follow`, `DoRoomJump`). The read goes through the assets' index, where the address is the data's identity | Typed pointers to the tables |
| Results handed back | 1073 lines, 36 of them by the faithful rule | `*p_point_x = (*p_point_x & 0xFFFF0000u) \| (point_x & 0xFFFFu);` | A routine hands back values in several registers, and a part of a register it does not write keeps the caller's value. 1073 lines write a result through its pointer; the faithful rule counts the 36 that copy a variable back before an early return (in 11 functions), not those before the function's one end | One result returned by value, and the copies joined where it is safe (never when two results can be the same variable) |
| Parts of a register written from another variable | 37 lines | `stack = (xwa0 & ~0xFFu) \| saved_direction;` | A part written over a value the C keeps in another variable, or a register that holds two things at once (a ring count's low byte and an angle's high byte) | The by-part model above |
| A jump the code cannot make | 69 | `ngp_invalid_jump(jump_target);` | 63 are the `default` of a switch on a jump's target (the animation scripts' 18, the special stage scripts' 10, the BIOS's interrupts and system calls 10, the objects', bosses' and menus' 25): the original jumps anywhere and checks nothing, the C stops with the address. 5 are in `Bios_PowerInt`: its cold start and twice the way out of its sleep, which the runtime does not have (it powers off), and the two boot hooks a cartridge can give at 3FFF00h and 3FFF20h. 1 is `VBlankInt`'s call through `VBlankCallback`, where the program only stores 0 | Nothing: no run reaches them, and a silent jump would be worse |
| Control variables | 14 | `bool L_3A00C2 = false;` | Flow that no loop or if can write without a `goto`: the variable says which way to go. 2 of them (`DoDuelLink`, `SomeLvlDraw`) take the place of an early return that copied the results back | A better structurer, or a copy of the code |

**Names and forms that only the strict rule counts:**

| What | How many | In the C | Why it is there | What would take it away |
|---|---|---|---|---|
| Parameters and variables named after a register | 6879, on 4854 lines | `uint8_t xwa0_2 = 0;` | The register a value was in is the only name it has: a name was given only where the code shows the value's role | A `param`, `result` or `local` line in `names.txt` |
| Flags as variables | 769 lines | `uint32_t carry = 0;` | A flag a routine sets and another reads, or a carry kept across instructions | Conditions and results instead of the flags, where the analysis can prove it |
| Temporaries and stack slots | 130 temporaries (359 lines), 48 stack slots (294 lines) | `} while (t1 != 0u);`, `uint32_t stack = 0;` | The lift's working values, and what the program keeps on its stack, left where they are read | Names, or the values folded into their expressions |
| Names made of an address | 1 | `call_39E214` in `table.c` | The generator's own name for how the runtime calls `Game_DuelStart` from a slot that holds its address | A name from the generator |
| Labels as control variables | 212 lines | `} while (L_3A22CE);` | The control variables above, named after their label | Their names, or the variables gone |
| Switches on a jump's target | 120 lines | `uint32_t jump_target = 0;` | The jumps through a register (the scripts', the interrupts') | Calls through a table of functions, where every target is a function |
| A part of a value read by a shift | 120, on 107 lines | `(uint8_t)(OBJECT(xiz)->SpeedX >> 8u)` | The original reads one byte of a word | Fields for each byte, where the game uses them apart |
| Stores written as several, and bits changed with another width | 15 stores in 14 functions, 32 in 31 | (not in the text: `split_stores.txt`, `whole_bits.txt`) | A word the original stores at once, written as two bytes; a byte's bits changed or tested on a variable of 16 bits | Fields and variables of the right width |

Neither rule counts the casts (8871) or `LINKED()`, `PAGE_ADD()` and `IN_PAGE()` (580: the game links its records by the
low word of their address, and moves a pointer within its page of 64 KB, or of 256 bytes, keeping the rest). Two of the
`IN_PAGE()` are no move in a page: in `NameEnt_KeyCur` the code loads a byte into the low byte of a register that the
routine holds a pointer in elsewhere, and the C writes it as the pointer's new low byte (the same value).

## Thanks

Valley Bell's disassembly and research (2014-2016, released 2023:
[Sonic Retro](https://forums.sonicretro.org/threads/sonic-pocket-adventure-disassembly-and-tools.42039/)) give this
decompilation its names, its comments and the cut of the data.

## License

The code of this repository is BSD 3-Clause (`LICENSE`). Sonic the Hedgehog and the game belong to Sega; the
Neo Geo Pocket Color and its BIOS to SNK.
