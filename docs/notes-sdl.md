# spa: the first SDL build (29-11-2026)

Notes of the side session that made the first SDL 3 build of the decompiled game (step 9 of the
descompilado-prolijo standard: the first test of running code is a basic SDL build for Windows). For the main
session to merge into `README.md` and `docs/plan.md`; nothing here has been committed.

## What it is

`spa` is the decompiled C (`build/decompiled`, `build/decompiled_sound`) on console-decomp's runtime, with no MAME,
no reference code and no dump (its data is the game's assets, `assets/pieces`): a window with the picture scaled (SDL 3.4.20, Direct3D 11 on Windows), the sound of the
runtime's T6W28, DACs and mix, the keyboard and gamepads; or, with any hash file asked for, no window at all and
ngpref's hashes a frame.

| File | What |
|---|---|
| `game/CMakeLists.txt` | `spa_program` (the decompiled C), `spa_sound_program` (the Z80's C, or `silent.c` when `build/decompiled_sound` is not there), `spa_console`, `spa`; SDL 3.4.20 from its release's archive by its SHA-256 (the ports' version), static |
| `game/src/machine.c`, `.h` | the console from the hand-over: what `ngpref --timing frames --runtime-board --run-decompiled` does (`decompiled.hxx`, `functions.hxx`, ngpref's main and hooks) without MAME, with the BIOS's boot in C in place of MAME running the BIOS |
| `game/src/sound.c`, `.h` | the sound side: `ngpsound.cpp`'s decompiled path (`run_to`, `catch_up`, `take`, the hashes) on the runtime's chips |
| `game/src/main.c` | the window and the runs with no window |
| `game/src/silent.c` | the Z80 program's ways in when its C is not there: the game runs silent and says so |
| `CMakeLists.txt` | `option(SPA_GAME ...)` adds `game/`; `SPA_CONSOLE_KIT` and `SPA_ARCADE_CORE` (cache paths, default the submodules) so a worktree can build against another checkout's kits |

Build (in this worktree the submodules are empty and the runtime's new files were not committed yet, so the kits,
`frame_waits.c` and the SDL archive came from elsewhere):

```
cmake -S . -B build/sdl -DSPA_GAME=ON -DSPA_REFERENCE_TOOLS=OFF
      [-DSPA_CONSOLE_KIT=<the main checkout>/tools/console -DSPA_ARCADE_CORE=<the main checkout>/tools/core
       -DSPA_FRAME_WAITS_SOURCE=<the main checkout>/runtime/src/frame_waits.c
       -DSPA_SDL_SOURCE=<SDL3-3.4.20.tar.gz>]
cmake --build build/sdl --config Release --target spa
```

Once the main checkout's `CMakeLists.txt` (which defines `spa_frame_waits` and `spa_decompiled`) is merged with this
one, the bracketed options are not needed; `game/` takes `spa_frame_waits` when the top file has it.

## Playing

```
build/bin/spa [--assets DIR] [--save FILE] [--nvram FILE] [--scale N] [--full-screen] [--no-vsync] [--mute]
```

- No dump is read: the program's data is the game's assets (`--assets DIR`, default an `assets` folder beside the
  executable or two folders up, the repository's for `build/bin`; `DIR/pieces` is what `tools/data_assets.py`
  writes), loaded as the game starts (`ngp_game_load_data`). See "The ROM independence" below.
- `--nvram FILE`: a set-up console's NVRAM (MAME's `ngpc.nv`, e.g. `build/setup.nv`): the BIOS's restart path. With
  none, the boot is a first boot's (the console as after its first setup, English, 1999-01-01). The NVRAM is never
  written.
- The save area (3F8000-3FFFFF, `ngp_board.save`, 32 KB) is a save file: `--save FILE`, or in the window SDL's pref
  path (`%APPDATA%\cheviman\spa\spa.flash`); read at start, written at quit by the window only. With none (or none
  yet) it is an erased flash (FF), a cartridge that never saved.
- Keys: arrows or WASD the pad, Z or J = A, X or K = B, Enter = Option; P or Pause pauses (the picture kept, the
  console's time stopped), Esc quits, F11 or Alt+Enter full screen. Gamepads: the D-pad or the left stick, the bottom
  button A, the right one B, Start Option, Back pauses. Up to 8 gamepads, SDL 3's own mappings.
- The console's pace is its own (59.95 frames a second, `wait_for_frame`), with VSYNC on (`--no-vsync` off); a frame
  a frame or more late is not shown, so neither the game nor the sound waits for the screen. The sound goes to SDL at
  192000 Hz (SDL resamples); more than a fifth of a second waiting is dropped.

The window opens at the hand-over (frame 455, see below): the BIOS's logo is not there, the screen is black until SEGA
as on the console. Screenshots of the window (scale 3) in the attract (the title's ring, frame ~1300) and in Neo
South Island act 1 (frame ~2600, `--script tests/controls/neo_south_island.txt` in the window): taken with
PrintWindow, in `build/check/shots/` of the worktree (not in the repo: they are the game's pictures).

What `spa` does not have of the ports' minimum (ports-dispositivos), on purpose, being the decomp's own check and not
the port: OPTIONS (controls, video modes, WIDE, volume), an ini, the embedded controller database and its log, the
touch controls, the pause menu, the other platforms. They go in `spa-port`.

## How it starts without MAME

`machine.c` does at power on what ngpref's main does (`ngp_insert`, the BIOS, `ngp_power_on`, the NVRAM, the
TMP95C061 and K2GE reset, the board's hooks on the runtime's chips), then `ngp_bios_boot` writes what the BIOS
leaves through the board (`ngp_write8`), and the C starts at the hand-over: the registers to `ngp_game_entry`, `xiz`,
`xiy`, `sr_rest`, `memory_sp`, the micro DMA's registers into the chip, `ngp_console_start`.

What depends on how long the BIOS ran and its writes do not say is given in `machine.c`, as ngpref measures it at the
hand-over of the BIOS's restart (frame 455 of every scenario but `setup.txt`; measured with a copy of ngpref that
prints it, in the session's scratchpad, not in the repo):

| What | Value |
|---|---|
| the time | 46506378 master clocks: frame 455, line 156 (VBLANK), dot 333 |
| the clock's next second, the date | 49152000; 2000-01-01 00:00:07 (MAME's date, 7 seconds on) |
| the TMP95C061's prescaler | 12948391 (TRUN 80: the 8-bit timers stopped, their counters 0) |
| TO1, TO3, port A's TO3 | 1, 1, 1 |
| timer 3's request (INTET32 bit 7) | left pending (its level 0) |
| INT4, the K2GE's status 010 | high, bit 6 set (the hand-over is in VBLANK) |
| 6C18 (`ad_frames`) | 01BF; the language from the NVRAM's 6F87 |
| the T6W28 | as the BIOS's Z80 driver leaves it (its chime's tones on port 1, the volumes, every voice's counter and output, the chip off), and its stream last brought up to date at sample 1453250, 75 before the hand-over |

The prescaler shifts the Z80's IRQs (timer 3) by about 40 clocks if it is left at 0. The T6W28's state matters
because the game's driver does not write all of it before its music starts, and a voice whose volume is off counts
on by whole runs: without it the samples differ from frame 796 (inaudibly: a tone's phase). F′'s bits 3 and 5
(`f_alt_rest`) are 0: the boot does not give F′, and nothing in these scenarios showed it read.

**For the runtime:** these belong with `ngp_bios_boot` (the BIOS's leftovers on the restart path), as the boot's
other host-given values; they are in `machine.c` only because this session does not edit the runtime.

## The check

```
build/bin/spa --assets assets --nvram build/setup.nv --script tests/controls/X.txt --state-skip 6B4C 6BFF
              --hashes X.h --video-hashes X.v --sound-hashes X.s [--handover-state FILE]
```

The files are ngpref's: `FRAME HASH` a line (the state: work RAM but the stack, the Z80's RAM, the I/O, the K2GE,
the save area, the flash's writes; the picture's RGB; the T6W28's samples as MAME's floats and the DACs' bytes, then
the Z80's RAM but `--sound-state-skip`). From frame 455 on (the hand-over); `--frames` before it is refused. No
window: neo_south_island 8 s, attract 15 s on this machine.

Compared with two references, from frame 455 (2546 frames of neo_south_island, 6546 of attract):

- **A**: what the task names, `ngpref_decompiled --timing frames --runtime-board --run-decompiled --state-skip 6B4C
  6BFF` (the decompiled C, MAME's BIOS before the hand-over and **MAME's Z80** for the sound): `build/r22/dec`.
- **B**: the same with the decompiled sound program, `--decompiled-sound --sound-timing
  build/decompiled_sound/timing.txt` (ngpref_decompiled of 17:12, the sound C of 17:11). **Without `--sound-timing`
  `--decompiled-sound` does nothing**: ngpsound runs the decompiled program only when the timing table's signature of
  the driver is in the Z80's RAM, so a run without it is MAME's Z80 throughout (it gave A's hashes exactly).

| Run | vs | state | picture | sound samples |
|---|---|---|---|---|
| spa | B, neo_south_island | 2546 of 2546 differ | **0 differ** | **0 differ** |
| spa | B, attract | 6546 of 6546 differ | **0 differ** | **0 differ** |
| spa `--handover-state` | B, neo_south_island | **0 differ** | **0 differ** | **0 differ** |
| spa `--handover-state` | B, attract | **0 differ** | **0 differ** | **0 differ** |
| B | A, neo_south_island | 2546 differ | 0 differ | 2129 differ (from 795) |
| B | A, attract | 6546 differ | 0 differ | 5163 differ (from 795) |

spa against A is B's row (spa's hashes are B's). The counts agree too: neo_south_island 15577 interrupts taken,
32932239 waits' steps, 8 objects ended, 119484141 Z80 cycles from the hand-over, as B's; attract 45639, 84672287,
217, 302544064. (A takes 15576 and 45635 interrupts: B's one and four more come with its decompiled Z80 program, whose
times differ from MAME's Z80; which interrupts they are was not looked at.)
The sound's second column is not compared: A's and B's hash the Z80's registers too (they ran without
`--sound-state-skip`).

**Why the state differs without `--handover-state`**: the bytes the BIOS leaves that the program never writes, and
that the state's hash counts in every frame. At the hand-over (spa against MAME's memories, `--dump 455`): 119 bytes
of the work RAM (the BIOS's variables and stack: 6C55, 6D80, 6DA0-6DA1, 6DA4, 6DD8-6E57, 6E85, 6F84; 42 of them still
differ at frame 1700, and 6A17, a sound group loader's byte, which is B's difference from A), 1364 of the Z80's RAM (the BIOS's sound driver and its stack, 70BC-70BF below its SP 00C0), 1231 of
the K2GE (in its character RAM, 00A020 on: the logo's; none by frame 1700), the I/O's BA (the Z80's NMI port, which
the boot leaves out), and the flash's writes: the board counts the BIOS's 1472 before the hand-over, so A and B end at
26084 where spa ends at 24612. None of it changes the picture or the sound: with all of it put back
(`--handover-state`), every hash is B's in every frame; with only the T6W28 given (the default), the picture and the
sound are B's and only the state's hash differs.

`--handover-state FILE` (a check only) puts in place of the boot's, at the hand-over: the work RAM, the Z80's RAM, the
I/O, the K2GE and the flash's writes, as MAME's BIOS left them (`SPA_HANDOVER_STATE_SIZE` = 32840 bytes, that order,
the count 8 bytes lowest first). The file used here was written by the scratchpad's copy of ngpref; **for the main
session**: `ngpref --handover-state FILE` in `handover.hxx` (write `g_handover_main_ram`, the Z80's RAM, `g_handover_io`,
`g_handover_k2ge` and `ngp_board.flash_writes` at the hand-over) would make it reproducible.

**Why B's sound differs from A's** (not spa's): the decompiled Z80 program against MAME's Z80, from frame 795 (the
first music). It is the main session's work in progress; spa follows B exactly, so it will follow A once B does.

## A fix found on the way (sound.c, from ngpsound.cpp)

The decompiled Z80 program runs ahead of the console (a block, and the whole reset with its LDIR, at once), and its
writes to the T6W28 bring the chip's samples up to the program's time. A frame takes only the samples that start
before its VBLANK (`ngpsound.cpp`'s `take`); the rest wait for the next frame. Taking all of them put 3825 samples in
frame 781 instead of 3203.

## The ROM independence (after the merge of both sessions, 29-11-2026)

`spa` plugs no dump into the board, from power on (ngpref_decompiled takes its dumps out at the hand-over; MAME ran
the BIOS on them before):
- `spa_load(DIR)` is `ngp_game_load_data(DIR)`: the pieces, the registry's tables, the board's `data_at` hook. The
  decompiled C reads `DATA8...`/`TABLE8...`; the board serves the cartridge's and the BIOS's spaces from the pieces.
  `ngp_game_bios` and `spa_rom_set` are gone from `game/`. The entry is `DATA32(0x20001C)`.
- `ngp_insert` reads a dump (`cartridge[save_base + i]` for the save area, `stored_byte` for the flash's IDs), so
  `machine.c` calls it with no cartridge and size 0 and sets what it would have set: chip 0's device ID 2F (a
  Toshiba 16 Mbit, as `load_ngp_cart` gives 2 MB), the save area from the save file or FF, and the flash's 16 bytes
  of IDs (offsets 0, 7C000, FC000, 1FC000 of each chip) from the save area and the pieces, as `machine_start` takes
  them from a dump (`take_flash_ids`; a byte nothing holds is 0, as past a dump). `ngp_board.bios` is NULL;
  `data_missing` is cleared after that set-up, so the run's count is the program's.
- **The save's first contents:** an erased flash. The player's dump here is the erased one (8BD22145: the save area
  FF), so that is what the reference had: no save file is needed for the check. With MAME's other dump (356F0849,
  a default save in the area), the reference starts from that save, and a check needs it as `--save` (its 32 KB
  from 3F8000).
- **For the runtime (suggestion):** `ngp_insert` with a NULL cartridge could do this itself (the device ID by a
  size given, the save area FF, the IDs from `data_at`); then `take_flash_ids` goes.

The check, from the assets: the spa-rom-free worktree's pieces (the main checkout's are being rebuilt after the 54
scenarios' reads), the main checkout's runtime after the merge, its decompiled C regenerated with the ROM tools
(18:22; the spa-rom-free worktree's of 17:26 gave the same), the sound C of 17:13:

| scenario | picture, sound against spa before (from the dumps) | state with `--handover-state` | reads where the assets have nothing |
|---|---|---|---|
| neo_south_island, 455-3000 | 0 of 2546 differ | 0 differ | 0 |
| attract, 455-7000 | 0 of 6546 differ | 0 differ | 0 |

Without `--handover-state` the state's hashes are also spa's before, exactly (the boot's leftovers, as above). An
empty assets folder: the run stops with "pieces/pieces.txt cannot be read". Nothing reads a dump: `spa` links no
reader of them.

## The speaker's DC blocker (29-11-2026, from Sebas playing it)

At the start the sound made a thump and a hum, "like plugging a microphone into a live amplifier". The mix (MAME's
sums, the hashes' and `--sound-wav`'s) has the DACs at byte 00 until the game sets them to 80: MAME's DAC_8BIT_R2R makes
00 -1.0, so the mix sits at -8192 with the sound riding on it, and jumps to about 0 when the game moves the DACs. The
console's output is AC-coupled, so its speaker never hears that DC.

`main.c`'s `speaker_output` puts a first-order DC blocker on each channel of what goes to SDL only: y[n] = x[n] - x[n-1]
+ R * y[n-1], R = 1 - 2*pi*20/192000 (about 20 Hz at the mix's rate), its state taken from the first sample the game
makes (x[-1] = it, y[-1] = 0), rounded and clamped to 16 bits. The mix the hashes are made of is not touched.
`--wav-out FILE` writes what goes to SDL (in a window run or one with no window).

Measured on neo_south_island (the assets, `--sound-wav` and `--wav-out` of the same run; times from the hand-over,
frame 455, which is 7.6 s into ngpref's own WAV), a tenth of a second a row, the left channel (the right is the same
here):

| s | mix min | mix max | mix mean | out min | out max | out mean |
|---|---|---|---|---|---|---|
| 0.0 | -8192 | -6416 | -8186.8 | -1095 | 687 | -86.6 |
| 0.1 to 1.4 | -8192 | -8192 | -8192.0 | 0 | 0 | 0.0 |
| 1.5 | -8192 | 1792 | -4214.4 | -1226 | 8192 | 658.2 |
| 1.6 | -1536 | 1536 | -85.7 | -1564 | 1784 | 0.7 |
| 6.6 to 7.5 (the music) | 0 | 12535 | 3818 to 5086 | -6268 | 8038 | -192 to 276 |
| 9.5 to 10.0 | 0 | 0 | 0.0 | -108 | 0 | -8.6 to 0.0 |
| 11.7 to 14.9 | 0 | 14970 | 2210 to 5490 | -7272 | 12888 | -300 to 385 |

- What goes to SDL starts at 0: its first sample is 0, so the start makes no step.
- In the first tenth the mix's first samples are -7103, the T6W28's BIOS volumes until the game turns the chip off,
  then -8192. Out, that is a dip of 1095 that dies away.
- Over the 15 s the mean of a tenth stays within -300 and 660. The 660 is at 1.5 s; elsewhere within ±390.
- The one step left is the DACs going from 00 to 80 at 1.5 s, a step of 8192 in the mix. Through the blocker it is a
  peak of 8192 that falls away in about 8 ms (the filter's time constant), not a held offset, as on the console's
  coupled output.
- The largest step between two samples, 14341, is the SEGA voice's own, the same as in the mix (14336).

The hashes are unchanged: state, picture and sound, 2546 of 2546 frames, the same as before the blocker.

## Not verified

- Played by hand: only the scripts ran in the window. Sebas plays it (the attract, a game, the pause, a gamepad).
- The sound heard: SDL opened the speakers at 192000 Hz and the samples are B's, but nobody listened.
- Gamepads: no gamepad was plugged in.
- Other scenarios than the two: not run (at most two runs at a time).
- With the first boot's path (no `--nvram`), neo_south_island runs to frame 3000 with the same counts; its hashes
  have no reference (ngpref's first boot is `setup.txt`, whose hand-over is at frame 1850).
