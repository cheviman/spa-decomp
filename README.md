# Sonic Pocket Adventure — decompilation

A decompilation of Sega's 1999 Neo Geo Pocket Color game *Sonic the Hedgehog Pocket Adventure* (a TLCS-900/H
program, with a Z80 running its own sound driver) into readable C that does exactly what the original does,
checked frame by frame against MAME's cores.

**This repository contains no game data.** You bring your own cartridge dump (and, for the reference tool only,
the console's BIOS); the tools check them, and everything they take from them stays on your computer.

Work in progress: just started (`docs/plan.md`).

## Status

As of 2026-11-28 (the nineteenth round):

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
- [x] The scenarios (`tests/controls`, 54): the attract, the debug menu, the endings, every zone and act, every
      act's star posts and one object of each kind in each act (`tools/object_scenarios.py`), every boss beaten and
      its act ended, the special stage from an act's ring, the rooms (a time trial to its signpost and the ranking,
      duel, puzzle, options), the true ending by play to its credits: 73.64% of the program's instructions run
      (`tools/listing_coverage.py`), what never runs (mostly the link's screens) written down in `docs/plan.md`
- [x] The TLCS-900/H decoder (console-decomp's `tlcs900/disassembler.py`): MAME's text and length at every offset of
      the cartridge, of the BIOS and of an image of every opcode, with each instruction's operands and flow
- [x] Every byte of the cartridge a line of the disassembly (`tools/listing_map.py`): `symbols.txt` (functions,
      labels, the registers and RAMs by name, Valley Bell's comments) and `assets.txt`, the 2942 binary files
- [x] The binary files cut from your dump (`tools/extract_assets.py`): tile sets as PNG and tile maps as text,
      each built back to the cartridge's bytes by `--check`
- [x] The sprites, palettes, levels and the SEGA voice in editable forms (`tools/forms/`): each sprite as text and
      a picture, the palettes, block layouts, block maps and collision as words, the object layouts by screen, the
      tile data with no count as PNG, the voice as a WAV, all built back by `--check`
- [x] The scripts and tables in editable forms: the animation, special stage and boss 6 scripts, the hit boxes,
      the objects' definitions, the collision lines, the level table and headers as a command a line, and the
      objects' paths as words, all built back by `--check`
- [x] The sound in editable forms: the Z80 driver's listing (`tools/sound_driver.py`, its decoder the same as
      MAME's at every offset), the songs and effects as a channel and an event a line, read as the driver reads
      them, and the sound groups, all built back by `--check`
- [x] The listing's texts, font and tables in editable forms: the texts as PrintText prints them, the font block as
      PNG, the pointer tables by the names of what they point at, the single hit boxes, built back by `--check`
- [x] Sonic Pocket Redux's names checked against the listing (`names_redux.txt`): its notes' names for the
      routines, the RAM and the records' fields, with the widths the code reads and writes them with
      (`tools/ram_refs.py`), and where it and Valley Bell's disassembly disagree (`docs/plan.md`)
- [x] The names in `symbols.txt` (`names.txt`, which `tools/listing_map.py` applies over the listing's): the
      checked names of `names_redux.txt` in Valley Bell's style, with their types and the records' fields
      (the objects, the pads, the sprite list), and the four of Redux's names the code and `ngpref --watch` show
      wrong
- [ ] The RAM's names with their types for the rest, from the code that reads them
- [x] The program translated to C an instruction at a time (`tools/recompile.py`, console-decomp's
      `tlcs900/translate.py`): every instruction the scenarios run gives the same registers, flags, cycles and
      bus accesses as MAME's core (`ngpref_translated --check-translated`)
- [ ] The translated program's functions on the runtime's board, the same as the reference in every frame; then
      the decompiled C

## Layout

- `tools/core/`: [arcade-decomp](https://github.com/cheviman/arcade-decomp), the decompiler's core (submodule)
- `tools/forms/`: the text and WAV forms of the cartridge's data (sprites, words, object layouts, the voice, the
  scripts and tables, the texts, the pointer tables and sound groups, the songs and effects)
- `tools/sound_driver.py`: the Z80 sound driver's listing, and its decoder's check against MAME's (`oracle_z80`)
- `tools/console/`: [console-decomp](https://github.com/cheviman/console-decomp), the TLCS-900/H and the Neo Geo
  Pocket Color (submodule)
- `runtime/`: the reader of your cartridge and BIOS (`rom_set.c`), for the tools that run the original code
- `tests/controls/`: the scenarios, controls scripts for `ngpref` (format in console-decomp's `ngp/script.h`)
- `tools/ram_refs.py`: the instructions that read and write a RAM address or a record's field, with their widths
- `tools/recompile.py`: the program translated to C an instruction at a time, into `build/generated/`
- `symbols.txt`, `assets.txt`: the program's names and the binary files' places (addresses only, no game data)
- `names.txt`: the names and types `symbols.txt` takes over the listing's (`tools/listing_map.py` applies them)
- `names_redux.txt`: names proposed from Sonic Pocket Redux's notes, each checked against the listing
- `assets/`: the binary files cut from your dump by `tools/extract_assets.py` (ignored by git)
- `rom/`: your dumps (ignored by git)
- `external/`: other people's work read for reference (ignored by git)

## Building and running

With `rom/sonic.ngc` and `rom/ngpcbios.rom` in place (any name: they are known by their CRC32), CMake 3.20, a
C++20 compiler and Python 3:

    cmake -S . -B build/msvc
    cmake --build build/msvc --config Release --target ngpref
    build/bin/ngpref --script tests/controls/setup.txt --save-nvram build/setup.nv
    build/bin/ngpref --nvram build/setup.nv --script tests/controls/neo_south_island.txt --video-dump 1700 --video-dir build

The first run sets the console up as a new one is (its BIOS asks once) and keeps its NVRAM; the second plays to
Neo South Island and writes frame 1700 as `build/frame_1700.bmp`. `ngpref --help` lists the rest.

    py tools/extract_assets.py
    py tools/extract_assets.py --check

cut the cartridge's binary files into `assets/` (tile sets as PNG; maps, sprites, palettes, block layouts,
object layouts, paths, songs and effects as text; the SEGA voice as WAV; the sound driver as it is), and the
scripts, tables, texts and font the listing holds as text and PNG, and build them back, byte for byte.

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

## Thanks

Valley Bell's disassembly and research (2014-2016, released 2023:
[Sonic Retro](https://forums.sonicretro.org/threads/sonic-pocket-adventure-disassembly-and-tools.42039/)) give this
decompilation its names, its comments and the cut of the data.

## License

The code of this repository is BSD 3-Clause (`LICENSE`). Sonic the Hedgehog and the game belong to Sega; the
Neo Geo Pocket Color and its BIOS to SNK.
