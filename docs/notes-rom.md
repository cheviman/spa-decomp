# ROM independence: the census, the named tables and the index of the assets (29-11-2026)

Notes for the main session to merge into `docs/plan.md` and the README (this session did not edit either).

## What is true now

After the hand-over, the decompiled C reads no cartridge or BIOS dump. `ngpref_decompiled --run-decompiled` takes
the program's data from `assets/pieces/` (`--assets DIR`, `assets/` by default). Up to the hand-over, MAME's core
runs the BIOS on the dumps. Once it has loaded the pieces, it sets `ngp_board.cartridge` and `ngp_board.bios` to
NULL: the board then serves both spaces from the pieces, while the save area and the flash's IDs stay its own.
Run this way, the three scenarios give the reference's hashes:

| scenario | frames | hashes | reads over the bus where the assets have nothing |
|---|---|---|---|
| neo_south_island | 3000 | the same | 0 |
| zone1 | 5721 | the same | 0 |
| attract | 7000 | the same | 0 |

The reference is `ngpref --timing frames --state-skip 6B4C 6BFF`; the decompiled run is
`ngpref_decompiled --timing frames --runtime-board --run-decompiled --state-skip 6B4C 6BFF --assets assets`.
Two negative tests:
- One byte of the `SndDrvSize` piece changed: the hashes differ from frame 455, the hand-over.
- `--assets` pointing at a folder with no pieces: the run stops with "the game's data in build/none: … cannot be
  read".

`py tools/extract_assets.py --check`: 0 failures. `py tools/data_assets.py --check`: 5343 pieces, 1921741 bytes,
0 failures.

## The meter (`py tools/noise_report.py`)

| key | before | now | why |
|---|---|---|---|
| rom_names | 18 | 0 | each table has a name (below) |
| rom_reads | 76 | 0 | `ROM8/16/32` and `rom_at` are gone from `game.h` |
| data_reads (new) | — | 70 | the data read by an address the program works out, through the index of the pieces (`DATA8...`, `data_at`) |
| bus_access | 18226 | 18232 | +6 reads that went to the bus (below) |

The +6 bus reads:
- `ngp_read32(0x3FFF00u)` and `ngp_read32(0x3FFF20u)` were `rom_3FFF00` and `rom_3FFF20`. They are in the
  cartridge's save area, which is the flash the board keeps: its bus is the right way to read it, and the old
  `rom8()` went through `ngp_cartridge_byte` for the same byte.
- Four reads of `WAVE_OUT`'s `xiy` (the SEGA voice). The pointer analysis no longer shows them below 3F8000, so
  they go over the bus, which the pieces serve.

`data_reads` is a new key: the meter fails until the baseline is saved with it. Nothing was saved here
(`--save` not run), since the baseline is the main session's.

## 1. The census

`tools/rom_census.py` (new) writes the report (`--out`, `docs/rom_census.txt` by default; this round's copies are in
`build/census_base.txt` and `build/census_new.txt`, 1026 lines). It reads:
- `ngpref --rom-reads` files (`build/runs/*.reads`). The board's `data_read` hook now reports the BIOS's bytes too
  (machine.c), so `--rom-reads` lists both spaces.
- the functions' entries;
- symbols.txt, assets.txt and the listing's map;
- the decompiled C.

**What the program reads (the 3 scenarios): 170533 bytes, read by 445 instructions in 181 functions.**

| kind | bytes |
|---|---|
| binary files (binclude) | 141824 |
| the listing's data | 13926 |
| the BIOS | 8292 |
| the save area (the board's flash) | 6277 |
| code | 214 |

The 214 code bytes:
- 3F1F79-3F1FEB, read by 3F1F54, and 3F2195-3F21F6, read by 3F2032: the code the program copies to RAM 6E00
  (tools/recompile.py's overlays).
- 3E3B9A, read by 23E5C0.

The largest readers:

| function | bytes | what |
|---|---|---|
| LoadLevelTiles | 24168 | the levels' TileData.bin and Coll.bin |
| sub_291AE2 | 23680 | the levels' BlkTileMap.bin |
| loc_23ED1F | 23167 | the art's tile sets (.til) |
| CopySprToVDP | 22080 | sprites/Tiles.bin |
| DoDACStream | 13031 | sound/SegaSound.bin |
| CopyTileMap | 11820 | the art's maps (.map) |
| CopyZ80Data | 9396 | the Z80 driver and the songs |
| SomeLvlDraw, GetLevelTileXY | 7108, 6512 | the levels' BlkPlane1/2 |
| CopySprites | 6689 | the sprites (.spr) |
| (RAM 6E5A), CalcSRAMChkSum, SRWorkRefresh | 6144, 6072, 2800 | the save area (word_3F8000, word_3FA000) |
| sub_FF3491, sub_FF8DA1, sub_FF574D... | 4096, 2048, 1088... | the BIOS's own data (30 of the readers are the BIOS's or in RAM) |

**What the C read by address and by name before this round:**
- 76 `ROM8/16/32` in 66 functions. The most: sub_3CAD12 8, sub_FF2E77 7, sub_3DAFA9 4, sub_3DCF3D 4,
  FadePalLine 3, InitializeObj 3.
- 18 `rom_` tables.
- 8335 `ngp_read8/16/32` (reads only).

Almost all of the 76 were reads through a pointer the analysis knew to be in the ROM (`ROM16(xhl0)`), not fixed
addresses. They are now `DATA16(xhl0)`: 70 reads in 40 functions, plus two `TABLE32`. The full lists by function
are the report's last section.

## 2. The named tables

The decompiler's output is what changed, not the generated C:
- **`tools/console/tlcs900/emit.py`**: `ROM_MACRO` is `DATA`, `ROM_FUNCTION` is `data_at`, and `LOADED_TABLES` is on.
  A table is read by its name from its pointer (`NAME_data`), and `TABLE8/16/32(NAME, offset)` reads at a width
  other than its elements'.
- **`tools/decompile_program.py`**:
  - symbols.txt's untyped data labels name the tables the code reads at their addresses (`data_names()`, passed
    to `memory.Memory`).
  - A data line with a type becomes a `table` line (`typed_symbols`).
  - The cartridge's data ends at the save area (`SAVE_AREA`, 3F8000): the save area is the board's, read over the
    bus.
  - `table.c` gets the registry (`game_tables`, core's `memory.table_registry`).
- **`names.txt`**: 10 new rows, in a section of their own at the end. I regenerated `symbols.txt` with
  `tools/listing_map.py --names names.txt`; it changed by exactly these lines (11 lines). No other name changed.

  | address | name | type |
  |---|---|---|
  | 200022 | HdrVersion | u8 |
  | 200023 | HdrSystemCode | u8 |
  | 271DB4 | (TMap_271DB4 kept) | u8[2] |
  | 3E863D | SndDrvSize | u16 |
  | FF279E | SysCallRetAddr | u16[2] |
  | FF5741 | word_FF5741 | u16 |
  | FFE1DA | BiosHdrStart | u32 |
  | FFE242 | BiosHdrCatalog | u16 |
  | FFE244 | BiosHdrVersion | u8 |
  | FFFFFF | byte_FFFFFF | u8 |

  Each row's comment says what it is and which function reads it. The BIOS has no listing, so its rows are `data`
  lines at FFxxxx. symbols.txt's header still says data lines are the cartridge's: listing_map.py writes that
  header, and it was not touched.

The registry's 18 tables:
- the cartridge: ROMBase, off_20001C, word_200020, HdrVersion, HdrSystemCode, off_23EFC7, TMap_271DB4,
  ObjectPtrList, TimeTr_NumL, SndDrvSize, SndDrv_CmdData, SeqBufSize;
- the BIOS: SysCallRetAddr, word_FF5741, BiosHdrStart, BiosHdrCatalog, BiosHdrVersion, byte_FFFFFF.

`rom_3FFF00` and `rom_3FFF20` are gone: they were the save area.

## 3. The index of the assets (the first working step)

- **`tools/data_assets.py`** (new) writes `assets/pieces/`.
  - **Where the bytes come from.** Each binary file of assets.txt is built from its form (PNG, text, WAV), as
    `extract_assets.py --check` builds them, and the listing's palettes, scripts, texts, tables and tile data from
    theirs. The bytes with no form come from the dump, and are counted:
    - 21077 bytes of the listing's data;
    - 214 bytes of code read as data;
    - the BIOS's 8764 bytes.
  - **Which bytes are data.** In the cartridge: the listing map's data and binclude rows below the save area. In
    the BIOS, which has no listing:
    - FFFE00-FFFFFF (the system calls' table and the vectors);
    - what `--rom-reads` saw read in the scenarios run;
    - the registry's tables.
  - **The pieces.** A piece starts at every label, binary file and table of the registry, and takes the name
    there; otherwise it is called after the last named piece and its offset (`SndDrvData_8F`), or `bios_ADDRESS`.
  - **The files.** `pieces.txt` lists each piece (NAME ADDRESS FILE), and each subject has its file of hex lines:
    sprites, art, level, sound, script, text, data, tiles, listing, bios. They are a build of the forms for the
    runtime, not a form to edit: an edited PNG reaches the game when data_assets.py runs again.
  - **`--check`.** The forms build the dump's bytes, and the pieces are what the forms build. Every registry table
    is a piece of its name. No piece is in the save area.
- **`tools/console/ngp/runtime/src/data_assets.c`** and **`include/ngp/data_assets.h`** (new) read the pieces. They
  are the Mega Drive's loader (Spinball's), with the TMP95C061's byte order, and `code.txt` is optional.
  - `test/test_data_assets.c` (new) checks:
    - the items' bytes;
    - the order;
    - the refs;
    - the runs;
    - an overlap and a missing section, which are refused.
  - It is not in CMake yet. `.cranker/rom/check_data_assets.py` builds it and runs it: all checks pass.
- **`ngp/game.h`**:
  - `rom_at`, `rom8...` and `ngp_game_bios` are gone.
  - `data_at()`, `DATA8...` and `TABLE8...` are in their place, with `game_table` and `ngp_game_load_data()`.
- **`src/game.c`**:
  - `data_at()` reads the cartridge's space through `ngp_cartridge_place()` (its IDs, its save area, else the
    pieces) and the BIOS's through the index. A byte no piece holds stops the program (`fault`).
  - `ngp_game_load_data()` loads the pieces and copies each table of the registry (its piece and the ones that
    follow it with no gap, 4 bytes of zeros after). It then sets `ngp_board.hooks.data_at`.
  - The interrupts' vectors are read with `DATA32`.
- **`ngp/machine.h`, `src/machine.c`**:
  - the `data_at` hook, and `ngp_cartridge_place()`;
  - `data_missing` and `first_missing`, which count the bus's reads where the assets have nothing (they read 0);
  - a program of the flash outside the save area compares with `stored_byte`;
  - the BIOS's reads call `data_read` too.

  With a dump plugged in, nothing changes.
- **`ngp/reference/decompiled.hxx`, `ngpref.cpp`**:
  - `--assets DIR`;
  - the dumps taken out of the board at the hand-over;
  - the summary line: "the program's data: N pieces of the assets, B bytes; M reads over the bus where they have
    none".
- **`runtime.cmake`**: `data_assets.c` is in `ngp_game`.

## What is left

1. **The BIOS's data comes from three scenarios' reads.** The BIOS has no listing. A BIOS byte that is read in
   another scenario and that no piece holds stops the C (`data_at`), or reads 0 over the bus and is counted. Next
   step: run `ngpref --rom-reads` on the 54 scenarios (two at a time) and rebuild the pieces; better, a static
   classification of the BIOS's bytes (the analysis already knows its instructions).
2. **21077 bytes of the listing's data, and the 214 code bytes, have no form and are copied from the dump.**
   - The 21077 bytes are the readers step 7 translates (plan.md, the seventeenth round).
   - The code bytes are the copy the program makes to RAM 6E00: the C calls the copy's source, and the bytes
     exist only for the RAM's state to be the same. That is an explained remainder.
   - The BIOS's 8764 bytes are copied from the BIOS dump, as hex.
3. **The pieces are a build of the forms (hex), not the forms themselves.** The runtime reading the PNGs and texts
   directly would remove `data_assets.py` as a step.
4. **Up to the hand-over, MAME's core runs the BIOS on the dumps** (that is the reference). The boot in C
   (`ngp/bios.h`) is for the port: the SDL build has to call `ngp_game_load_data("assets")` before
   `ngp_game_entry`, and plug in no dump.
5. **The save area's first contents come from the dump** (`ngp_insert` copies 3F8000-3FFFFF into the board's
   RAM). For the port, they have to come from a save file, or from an erased flash.
6. **The table copies end where the pieces do.**
   - TABLE32 on `off_23EFC7` and `ObjectPtrList` with an index past the data would read zeros, where the original
     read the code after it.
   - No scenario does, and the hashes match.
7. **Of the 54 scenarios, only the three named above ran.**
8. **`tools/rom_census.py`'s function of a PC is the nearest entry below it.** A function split into parts by the
   analysis is listed under the part's entry.

## The files this round changed

- Repository:
  - new: `docs/notes-rom.md`, `tools/data_assets.py`, `tools/rom_census.py`;
  - changed: `names.txt`, `symbols.txt` (11 lines), `tools/decompile_program.py`, `tools/noise_report.py`.
- console-decomp (tools/console):
  - new: `ngp/runtime/include/ngp/data_assets.h`, `ngp/runtime/src/data_assets.c`,
    `ngp/runtime/test/test_data_assets.c`;
  - changed: `ngp/runtime/include/ngp/game.h`, `ngp/runtime/src/game.c`, `ngp/runtime/include/ngp/machine.h`,
    `ngp/runtime/src/machine.c`, `ngp/runtime/runtime.cmake`, `ngp/reference/decompiled.hxx`,
    `ngp/reference/ngpref.cpp` (`--assets`, and the `--rom-reads` comments), `tlcs900/emit.py`.
- Not in the repository: `assets/pieces/`, the build (`build/decompiled` regenerated, `build/runs/*.reads`,
  `build/ref`, `build/dec`).

## How to repeat it

```
py tools/decompile_program.py --trace .../r20/ref2/*.trace --jumps .../r20/ref/*.jumps .../r22/ref/*.jumps --banks .../r21/banks/*.banks
py tools/extract_assets.py
build/bin/ngpref --nvram build/setup.nv --script tests/controls/SCENARIO.txt --timing frames --state-skip 6B4C 6BFF --hashes build/ref/SCENARIO.h --rom-reads build/runs/SCENARIO.reads
py tools/data_assets.py
py tools/data_assets.py --check
build/bin/ngpref_decompiled --nvram build/setup.nv --script tests/controls/SCENARIO.txt --timing frames --runtime-board --run-decompiled --state-skip 6B4C 6BFF --assets assets --hashes build/dec/SCENARIO.h
py tools/rom_census.py
```

The decompile reads the main checkout's traces, jumps and banks (about 17 minutes here).
