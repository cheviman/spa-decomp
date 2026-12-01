# spa: the SDL build (29-11-2026)

The first SDL 3 build of the decompiled game (step 9 of the descompilado-prolijo standard: the first test of running
code is a basic SDL build for Windows), and what the second session on it changed: the boot's leftovers and the
cartridge with no dump in the runtime, `ngpref --handover-state`, one CMake for the reference tools and `spa`, and
the faults found reading `game/src/`. The tables of "The check" are the first build's.

## What it is

`spa` is the decompiled C (`build/decompiled`, `build/decompiled_sound`) on console-decomp's runtime, with no MAME,
no reference code and no dump (its data is the game's assets, `assets/pieces`): a window with the picture scaled (SDL 3.4.20, Direct3D 11 on Windows), the sound of the
runtime's T6W28, DACs and mix, the keyboard and gamepads; or, with any hash file asked for, no window at all and
ngpref's hashes a frame.

| File | What |
|---|---|
| `game/CMakeLists.txt` | `spa_console` (with `silent.c` when there is no `spa_decompiled_sound`), `spa`; SDL 3.4.20 from its release's archive by its SHA-256 (the ports' version), static |
| `game/src/machine.c`, `.h` | the console from the hand-over: what `ngpref --timing frames --runtime-board --run-decompiled` does (`decompiled.hxx`, `functions.hxx`, ngpref's main and hooks) without MAME, with the BIOS's boot in C in place of MAME running the BIOS |
| `game/src/spa.manifest` | (Windows) the paths and the command line in UTF-8, as SDL's are: a folder whose name has an accent in it |
| `game/src/sound.c`, `.h` | the sound side: `ngpsound.cpp`'s decompiled path (`run_to`, `catch_up`, `take`, the hashes) on the runtime's chips |
| `game/src/main.c` | the window and the runs with no window |
| `game/src/silent.c` | the Z80 program's ways in when its C is not there: the game runs silent and says so |
| `CMakeLists.txt` | the one place of `spa_frame_waits`, `spa_decompiled` and `spa_decompiled_sound` (`SPA_DECOMPILED_DIR`, `SPA_DECOMPILED_SOUND_DIR`: `build/decompiled*` by default), which `ngpref_decompiled` and `spa` both link; `SPA_GAME`, `SPA_REFERENCE_TOOLS`, `SPA_TESTS`. `spa` alone needs neither `tools/core` nor Python nor a reader of dumps |

Build, from a checkout with its submodules, the C written (`tools/decompile_program.py`,
`tools/decompile_sound_program.py`) and the assets' pieces (`tools/extract_assets.py`, `tools/data_assets.py`):

```
cmake -S . -B build/sdl -DSPA_GAME=ON -DSPA_REFERENCE_TOOLS=OFF
cmake --build build/sdl --config Release --target spa
```

SDL's source comes from its release's address when it is configured the first time;
`-DSPA_SDL_SOURCE=<SDL3-3.4.20.tar.gz>` names a copy of it (the same hash is checked).

The runtime's checks that need no MAME, no dump and no assets are CTest's (`ngp/runtime/test/test.cmake`, on by
default: `SPA_TESTS`): `test_data_assets` (the assets' loader), and `test_insert`, `test_ram`, `test_copies`,
`test_tables` and `test_game` (below):

```
cmake --build build/sdl --config Release --target test_data_assets test_insert test_ram test_copies test_tables test_game
ctest --test-dir build/sdl -C Release --output-on-failure
```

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
  path (`%APPDATA%\cheviman\spa\spa.flash`); read at start. Only the window writes it, when it changed: a second
  after the game's last write to the flash, and at quit, into `FILE.new`, which then takes its place. With none (or
  none yet) it is an erased flash (FF), a cartridge that never saved. A file there that is not 32768 bytes, or that
  cannot be read, stops the start: it is never written over.
- Keys: arrows or WASD the pad, Z or J = A, X or K = B, Enter = Option; P or Pause pauses (the picture kept, the
  console's time stopped), Esc quits, F11 or Alt+Enter full screen. Gamepads: the D-pad or the left stick, the bottom
  button A, the right one B, Start Option, Back pauses. Up to 8 gamepads, SDL 3's own mappings.
- The console's pace is its own (59.95 frames a second, `wait_for_frame`), with VSYNC on (`--no-vsync` off); a frame
  a frame or more late is not shown, so neither the game nor the sound waits for the screen. The sound goes to SDL at
  192000 Hz (SDL resamples), with 50 ms of it waiting; more than a fifth of a second waiting is dropped.
- What stops the start (no assets, a save that cannot be read, no window) and what stops the program are said in the
  console and in a message box, as a double click may leave no console to read.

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

What depends on how long the BIOS ran and its writes do not say are values the host gives with the boot's others
(`ngp_boot.run`, `ngp/bios.h`'s `ngp_boot_run`), which `ngp_bios_leave` puts in the chips after the boot. `machine.c`
has this cartridge's (`bios_run`), as ngpref measures them at the hand-over of the BIOS's restart (frame 455 of every
scenario but `setup.txt`; measured with a copy of ngpref that prints them, in the first session's scratchpad, not in
the repo). The status's VBLANK and INT4 are not given: where the time falls in its frame says them, and so does the
hand-over's frame (`spa_handover_frame`).

**With no NVRAM (a first boot) the values are the restart's too: nothing has measured the first boot's.** So `spa`
cannot run `setup.txt`, whose hand-over is at frame 1850: it starts at 455, with another time, clock, prescaler and
T6W28. It plays from a first boot, but no reference checks it.

`ngpref --handover-run FILE` writes the hand-over's time, clock and every member of the runtime's TMP95C061 devices
and T6W28 (`ngp/handover_values.h`), and `spa --handover-run FILE` writes its own in the same form, so a comparison of the
two files says what the boot leaves unlike the BIOS, and the first boot's values can be taken from `setup.txt`'s.
Neither has been run yet.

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
the count 8 bytes lowest first). The first session's file was written by a scratchpad copy of ngpref; ngpref writes it
now (`handover.hxx`), before the cartridge's first instruction runs, with either timing. The frames it runs after that
do not matter, so any run past frame 455 writes the same file, and `--frames 456` is enough:

```
build/bin/ngpref --nvram build/setup.nv --frames 456 --handover-state build/handover.state
```

**Why B's sound differs from A's** (not spa's): the decompiled Z80 program against MAME's Z80, from frame 795 (the
first music). It is the main session's work in progress; spa follows B exactly, so it will follow A once B does.

## `spa` as a quick check of the scenarios: what it can say and what it can hide

Read in the code (`state_hash` and the options in `ngpref.cpp`, `ns_state_hash` in `ngpsound.cpp`,
`spa_state_hash` in `machine.c`, `spa_sound_state_hash` in `sound.c`), not run:

- **`--state-skip FIRST LAST` with `--sound-state-skip FIRST LAST` is the same hash in both.** FNV-1a, from the same
  start, over the work RAM but the first pair's bytes (both ends are left out), the Z80's RAM but the second pair's,
  the I/O, the K2GE's 16 KB (the runtime's in both, after the hand-over), the save area's first 16 KB and the
  flash's writes. The addresses are checked the same way. `--sound-state-skip` takes its bytes out of the state hash
  too, and the second hash of the sound's file is then the Z80's RAM without them, the same in both.
- **Without them they are not the same**: without `--state-skip`, ngpref adds the CPU's 23 registers, and without
  `--sound-state-skip` the Z80's registers to the sound's second hash. `spa` has neither. A run compares only when
  both have both options.
- **One hand-over state does for the 53 scenarios with the NVRAM**: none of their scripts has an event before frame
  456. `setup.txt` is the only one that has, and the only one `spa` cannot run (above): it stays with
  `ngpref_decompiled`. The events before the hand-over are applied before the run: a button held then is held at
  the hand-over, and their pokes are lost.
- `spa` has no frame before 455. A comparison must have every frame from there to the script's end: a run that stops
  early has none of the missing ones to differ.
- `spa` exits with 0 whatever "reads over the bus where they have none" and "addresses of the C outside its RAM"
  say: what runs it must read both lines.

What it can hide, that `ngpref_decompiled` shows:

1. **The start.** `ngpref_decompiled` runs the BIOS on MAME's core each time, and the C goes on from all of what it
   left. `spa` goes on from `ngp_bios_boot` and this file's values. With `--handover-state` the memories are MAME's
   again, so a fault of the boot's writes to the RAM, the I/O or the K2GE is covered up; and the TMP95C061's devices,
   the T6W28, the registers and F''s bits 3 and 5 (0) are the boot's in any case. A change to the boot, the NVRAM,
   the clock's date or the dump is not seen until the state file and the values are measured again.
2. **What the BIOS leaves in the flash.** `spa` starts with an erased save area (or `--save`'s), without the byte the
   BIOS programs past 3FC000, and that half of the save area is in neither hash. A program that read it would do
   something else in `spa` (it would be seen then), but a wrong write there is seen by neither.
3. **When the Z80's C runs.** ngpref runs the decompiled program only while the Z80's RAM holds the game's driver, by
   its first 64 bytes; otherwise MAME's Z80 runs what is there. `spa` always runs the C: a start of the Z80 with
   something else in its RAM, or before the driver is there, is played as if it were the driver.
4. **The checks beside MAME.** ngpref compares the runtime's T6W28 and mix with MAME's in every sample of the run,
   and the runtime's K2GE, its registers and the TMP95C061's devices with MAME's up to the hand-over. In `spa`, the
   runtime's are all there is. The hashes against the reference say that the result is the same, not which chip
   was wrong.
5. **Two sound sides.** `sound.c` does what `ngpsound.cpp` does with the decompiled program, written again. A change
   to one only is seen when both run.
6. **The recorders**: `--trace`, `--jumps`, `--rom-reads`, `--log`, `NGP_TRACE_FUNCTIONS` and `NGP_TRACE_SOUND` are
   ngpref's only. A difference in `spa` has to be looked at there.

`ngpref_decompiled` on the 54 stays the check at the end of the work.

## The code the program copies to the RAM (`ngp/copies.h`, `--copied-code`)

Nothing of this has been built or run. The program copies three pieces of its code to the work RAM and runs them
there. The C has that code as functions and none of its bytes. Where the original's LDIR is, it calls
`ngp_code_copied(to, length)`, which leaves zeros there and counts the copy, with no time and nothing on the bus. A
place that is not all in 4000-6FFF, or no bytes, stops the program. So the state's hash can only be the same if the
copied bytes mean the same on both sides, and a fixed `--state-skip` cannot do that. 6DD8-6E57 is the BIOS's
palette buffer, and 88 of its bytes are in the copies' 6E00-6E72: they would be out of every frame.

`--copied-code PC TO LENGTH`, again for each copy (up to 8), is off by default. It is the same code
(`copies.c`) in `ngpref`, `ngpref_decompiled` and `spa`. PC and TO are hexadecimal, and LENGTH is decimal. The LDIRs'
addresses and lengths are only in the options, not in the code:

```
--copied-code 3F1CD9 6D26 89 --copied-code 3F1F54 6E00 115 --copied-code 3F2032 6E00 98
```

| Who runs the program | What its hash has in 4000-6FFF |
|---|---|
| MAME's core | a byte whose **last write** was by one of those copies is hashed as 0. Every other byte is hashed as it is |
| the C (`ngpref_decompiled` from the hand-over, `spa`) | every byte as it is, zeros where the last write was `ngp_code_copied`'s |
| both, at the end of the hash | how many copies have been made, and a hash of the place and the length of each one, in order |

- **No byte is left out of any frame.** Anything else that writes a byte makes it an ordinary one again: another
  instruction, the BIOS, the micro DMA, an interrupt's pushes, a script's poke. The instruction that writes is known
  from its start (the debugger's hook) to its end (`tlcs900_handle_ad`, the first thing the core calls after it). The
  pushes of an interrupt come before the hook, and the micro DMA comes after the end, so neither is taken for the
  LDIR's, even with the PC on it. An LDIR that is in the middle has only the bytes it has written. With `--timing
  frames` it is never cut by a frame's end.
- **Why the copies are counted too**: zeros alone do not say that there was a copy. Where a copy already was, or the
  bytes were 0, one more changes nothing, so one that the C left out or made in another frame would not show. With
  them in the hash, a missing copy differs from that frame on, and a late one differs until it is made.
- **So with the option every hash of the state is another number**, from the first frame on, even before any copy
  (there are none, and that is hashed). The references have to be made again with it, and a run with it only compares
  with a run that has the same option, in the same places (the order of the options is nothing to the hash). Without
  it, every hash is today's, by the code: the bytes go to the hash as they are, and nothing is added at its end.
- **`--state-skip 6B4C 6BFF` stays as it is**, on top of it. `--dump` still writes the bytes that are there: the
  original's code on one side, zeros on the other.
- **Refused**: an argument that is not a whole number, a place that is not all in 4000-6FFF, the same PC twice, a 9th
  one; `--run-translated` and `--run-functions`, where MAME's core does not run the LDIRs. A copy by the C that the
  option does not list stops the program. On the original's side, when one of those instructions writes the work RAM
  in another way (another place, longer, or a new one started before the last one ended), the run says so and exits
  with 1.
- **The hand-over**: the three LDIRs are in the cartridge, and the hand-over is before the cartridge's first
  instruction, so no copy can come before it. `ngpref` checks that at the cartridge's first instruction, when
  `--run-decompiled` takes over or `--handover-state` writes its file: if a copy was made, or a byte is marked, the run
  stops (status 2). So the C always starts with none, and with `--handover-state`, `spa` starts from the same bytes and
  the same count. The state file is the same one with the option and without it.

At the end of a run, every program prints `copied code: ` with the option as it took it, or `not given`. With the
option, or when the C runs, it then prints this line, **which must be the same on both sides**:

```
copies of code made: 6E00 (98) 1, 6E00 (115) 2: 3 copies, 328 bytes, order 0123456789abcdef
```

(those numbers are an example), or `none`. When MAME's core runs the program, it then prints, for each PC, how many
copies it made and how many times one of their bytes was written by something else, and how many bytes are hashed as
0 in the last frame. **The C cannot print these three**: it has no mark of which of its zeros are a copy's. So
they have nothing to be compared with. What stands for them is each frame's hash, which would differ if one byte
were put back on one side only. For the same reason, the C's side cannot tell a copy's zero from a 0 that something
else wrote there. A write of 0 that only one side makes over a copied byte is not seen. It is seen over any other
byte. If it is the original that makes it, its run prints it as a byte put back.

`--copied-code-wrong N missing|late` (the C's two programs only; `ngpref_decompiled` needs `--run-decompiled`) is there
to see the check fail. The C's copy number N, 1 the first, is not made, or is made after the frame's hashes are taken.
The run says whether it came to that.

`test_copies` (CTest's `ngp_copies`) has both sides as small models. It goes through 4000 copies and other writes made
up at random, which must hash the same at each one. It then makes a copy go missing, be late, in another order, of
another length and to another place, over other bytes and over zeros, and each must differ. It writes over each of
the 115 bytes of a copy, by the program, by the BIOS and by no instruction, and each must be compared again. It also
checks each byte of the work RAM, the wrong options, what is refused, no option, and the texts.

## An address outside the work RAM (`ngp/ram.h`)

The C reaches its variables and records through `ram_at`, which had no check: an address outside 004000-006FFF, where
the original's access went over the bus, read or wrote whatever this process had there. Nothing of this has been
built or run.

**The normal build**: one compare in `ram_at` (none when the address is a constant, as a named variable's is). An
address in 004000-006FFF is what it was, so nothing that is in range changes. 007000-007FFF is the Z80's RAM, which
follows the work RAM in the board as on the bus; it was already there by the board's layout, and now a static
assertion keeps it there. So a record or an access that starts in the work RAM and runs past 006FFF reaches what the
original reached, up to 007FFF, and past that 256 bytes that are nobody's. Any other address is 256 bytes of 0 apart
from everything else, cleared each time; a write to it is lost. It is counted (`ngp_board.ram_outside`, and the
first address), and `spa` and `ngpref_decompiled` print the count when the run ends, as they do `data_missing`.

What the bus does there (`ngp_read8` and `ngp_write8`, which are MAME's map), and whether the 0s are 1:1:

| Address | The bus | The 256 bytes of 0 |
|---|---|---|
| 000000-00007F | the TMP95C061's registers: some reads and every write do things | not 1:1 |
| 000080-0000BF | the I/O | not 1:1 |
| 0000C0-003FFF, 00C000-1FFFFF, 400000-7FFFFF, A00000-FEFFFF | nothing: reads 0, a write is lost | 1:1, while the record or the index stays in there |
| 007000-007FFF | the Z80's RAM | (not used: `ram_at` gives that RAM: 1:1) |
| 008000-00BFFF | the K2GE | not 1:1 |
| 200000-3FFFFF, 800000-9FFFFF | the cartridge's chips: reads its bytes; a write is a flash command | not 1:1 |
| FF0000-FFFFFF | the BIOS: reads its bytes; a write is lost | a read is not 1:1, a write is |

`ram_at` gives a place before it is known whether it is for a read or a write, so it cannot do what the bus does. An
access that is counted has to be found (the guard) and go over the bus in the C, which is the writer's.

- **The cost**: a subtraction that was there, one compare and a branch for an address that is worked out, and a call
  where it is outside. It has not been measured: neither its time nor how much code it adds, at one for each access
  through a record. The bar allows one compare an access. If the code's size is too much on the ESP32, that has to be
  measured there.
- **Known limits of the normal build, accepted (the coordinator, 29-11-2026)**, as an access is to take one compare.
  Neither is counted, so a run that ends with "addresses of the C outside its RAM: 0" can have both. **Only the
  guard's build finds them, and only in code that runs**: in code that no scenario runs, nothing does.
  1. **An index that goes past its array.** `NAME[i]` and `OBJECT(p)->array[i]` are C arrays, past `ram_at`, which sees
     only where they start. An index far enough out reads or writes the board's other members, or other memory of
     the process. The named arrays had this before the records. A second compare (of the index) would cover it, or
     a writer that puts the index in `ram_at`'s address, which makes `NAME[i]` unreadable. The guard finds one that
     leaves the work RAM and lands in its 16 MB and 64 KB, and not one that is past its array and still in the
     work RAM.
  2. **A record, or an access, that starts below 008000 and ends past 007FFF.** On the bus its end is the K2GE. Here it
     is 256 bytes that are nobody's: they are 0 from power on, they keep what is written there, and no chip sees
     it. A record longer than 256 bytes would reach past them: the ones named are at most 4Ch. The guard finds all of
     these, as it stops any access past 006FFF.
- **It holds because the C keeps no pointers.** With arcade-decomp's `memory.STATE` at None, as it is here, the
  writer makes no pointer variables, and calls `ram_at` at each access. If that changes (`address_of`), an address
  that is only held, and never reached, would be counted, and would come back from the 256 bytes as another number:
  this has to be changed with it.

**The checks' build: `-DSPA_RAM_GUARD=ON`** (off by default; `NGP_RAM_GUARD` in the code), in a build folder and an
`SPA_BIN_DIR` of its own. It compares nothing: the work RAM is in the board between two areas that take the
places of the rest of the 24 bits and 64 KB more, and their pages are closed (`VirtualProtect`, `mprotect`) before
the program's first instruction. The first access of a byte outside 004000-006FFF ends the process with status 3 and
says the address, if it reads or writes (on Windows), the frame, and the function that started last when the C is
written with `--trace-functions`. The access itself is what fails, so it finds **a record or an access that starts
inside and ends past 006FFF**, and an index within the 16 MB. It needs no size, and no change to what the writer
prints. It needs 4 KB pages (x64 has them; some arm64 systems do not, and it says so). It stops at 007000-007FFF too,
which the normal build gives 1:1: what stops there is an access to look at, not a fault by itself. It does not find
an index that goes past the 16 MB and 64 KB, or one inside the work RAM but past its array. Only what runs is checked.

`test_ram` (CTest's `ngp_ram`) checks the first build, and in the second, with the guard closed, the whole work RAM
and eight accesses that must stop it (`ngp_ram_guard_*`: a long across 006FFF, a record's field past it, an index, a
null record, a write).

## The tables the C reads by name (`game_tables`, `TABLE8/16/32`)

Nothing of this has been built or run. The registry has 32 tables. As the game starts, each one gets a copy on the
heap: the piece of its name, what follows it with no gap (up to 64 KB), and 4 zeros. `NAME` and `NAME[i]` are C reads
of that copy, **and nothing checks them**. `TABLE8/16/32` were reads of it too.

**`TABLE8/16/32(NAME, offset)` now read by the address**, as `DATA8/16/32(NAME_ADDRESS + offset)` do, with the type they
had (`uint32_t`). Past the table they give the byte the program has there. Where no piece has it, they stop the
program. `program.h` has the `NAME_ADDRESS` of all 32, in f1, so the writer has nothing more to print. It does print
them with `memory.UNREAD_ADDRESSES` at True, its default: with False it would take out one that only a TABLE macro
uses, and the C would not compile.

**`NAME[i]` is the writer's** (`flags-6-tables-core`): by name only where the index is proved to be in the table, and
by `DATAn(address)` everywhere else. **Until the C has that, the normal build still reads out of the copies.** No change
in the runtime can stop it there, as `NAME[i]` is plain C.

### Every read of a copy, in f1 (flags-1 to 3)

Found by each table's name in all of the C. f2k has the same ones. The copy's length is worked out from the 5402
pieces of `assets/pieces` as `ngp_assets_run` does, without the 4 zeros. "Can be" is what the C lets the index be. It
does not say what the game gives it.

| Table | The index can be | Elements | Leaves the table? | Leaves the copy? (bytes) |
|---|---|---|---|---|
| `ObjectPtrList` (InitializeObj) | 0 to 254, or 3FFFh for number 0 | 122 | **yes** | **yes** (602): 150 is half in the zeros, and 151 on end past them |
| `off_23EFC7` (DoTextCtrlCode) | 0 to 15: its two callers test < 10h (its mask lets 63 by) | 8 | **yes** | **yes** (32): 8 is the zeros, 9 on is past them |
| `byte_3CEA58` (TCard_SetAni) | 0 to 255, the level | 14 | **yes** | **yes** (122): 122 to 125 are the zeros |
| `off_3CEA50` (the same) | 0 to 127, the byte above; that table's own 14 are 0 to 3 | 4 | **yes**, if the level leaves its table | **yes** (130): 65 and 66 are the zeros |
| `SndTst_BnkName` | 0 to 255, the object's +3A | 33 | **yes** | **yes** (328): 82 is the zeros |
| `TimeTr_NumL` (Draw16x24Num) | 0 to 255 | 10, and a byte (21) | **yes** | no (2067) |
| `byte_3E46E5` (PuzzView_SprDat) | 0 to 255 | 12 | **yes** | no (710) |
| `off_3E15AC` (Obj5A_Load) | 0 to 63 | 2 | **yes** | no (333) |
| `rom_3D5F15` (u8, with `PuzParts_Ofs2` below) | 0 to 765: a byte by 3 | 382 | **yes** | no (795) |
| `TABLE16(PuzParts_Ofs2, ...)` | the same offset | a piece of 2 bytes, with the one above | by the address now | no more (it was in its 797) |
| `rom_291294` | 0 to 255: a byte of memory | 256 | no | no |
| `TMap_271DB4`, `SysCallRetAddr` | 0 and 1 | 270 and 2 | no | no |
| the 11 read with no index (`ROMBase`, `off_20001C`...) | - | - | no: each is as long as its type or more | no |

So **five reads can leave their copies, and one is known to, in a scenario**: test_stage1's objects A0, A8 and AA read
`ObjectPtrList` at bytes 636, 668 and 676, in a block of 606. It is what spa-assets found. The program has code
there, at 39F7FC, 39F81C and 39F824. `assets/pieces` has those three pointers as pieces of their own, so by the address
they are the original's values. The four that leave the table but not the copy read the program's own bytes, as they
follow there with no gap. That is right today, and only because those pieces come one after another.
Another 8 tables are in the registry and are only named by their address (`off_3CE563`, `SndTst_MusName`,
`SndTst_SFXName`, `RankList2`, `off_3DE46D`, `byte_3E0BC2`, `word_FF5741` and `byte_FFFFFF`).

**The 4 zeros hide short reads past the end**: the elements above. No read in f1 that is inside its table needs them.

### The guard: `-DSPA_RAM_GUARD=ON` closes the tables too

Each copy is there **its own piece only, with no zeros**. Its last byte is the last one of a page, and 128 KB of closed
pages come after it: more than any of these indices goes (64 KB). Another 64 KB are closed before its first page. The
copy can only be read. The first access that ends past the piece ends the process with status 3, and says
which byte of which table:

```
The program reads the byte 636 of the table ObjectPtrList (39F580), which has 488, in frame N, after ...
```

It stops **more than what is read out of the copy**: an index that goes past the table into the piece that follows
(the four above) stops it as well. With f1 those are reads whose value is right. They are also what flags-6 has to
write by the address, so after it none can be left. What it does not see: a read between the first page's start and
the copy, which an index that is never negative does not do, and code that does not run. The copy ends
where the page does, so it may start at an odd address, as `TimeTr_NumL`'s. x64 and arm64 take those reads.

**AddressSanitizer is not enough here.** It finds a read in the closed bytes it puts around a block, but
InitializeObj's reads start 30, 62 and 70 bytes past the end of one, and may be in another block. The pages do not
depend on that.

**The cost**: a `TABLE` read is now a search of the 5402 pieces for each byte, as every `DATA` read was: 13 steps at
most for a byte, 26 for two and 52 for four (and `ngp_cartridge_place` before it). f1 has one `TABLE` read (a
puzzle part being placed) and 125 `DATA` reads. flags-6 would add the ones above, except those it can prove. They
come when an object starts, with a digit, a title card, a control code or a line of a text: none is in a loop over
pixels, tiles or sprites. It has not been measured, on this computer or on an ESP32. If it is too much there, the
piece that was found last can be kept, and looked at first, with no change to the C.

`test_tables` (CTest's `ngp_tables`) makes a game of two tables: each byte of one with the three macros, what is past
them after a gap, across two pieces and before one, and five reads that must stop the program, each at the address
of the first byte no piece has. With the guard, six accesses of the copies must end it (`ngp_tables_guard_*`): the
first byte past one, a long across its end, the element 3FFFh, the piece that follows, what is before, and a write.

## The console going off, and what never comes back (`ngp_power_off`, `ngp_unreachable`)

Nothing of this has been built or run.

**`ngp_power_off()`** is what the C calls where the original goes on to the BIOS's shutdown or sleep (assets-4's
`POWER_OFF`: FF27A2 and FF1074). It never comes back. It keeps the frame that was running, whose end never comes
(`ngp_game_power_off_frame`), and calls the host's `power_off`, which ends the run by the same `longjmp` as its end:
- **`ngpref_decompiled`** ends with status 0, and its hashes are those of the frames before that one.
- **`spa`** ends as when the player closes the window: the flash is kept (only with a window, as always), and the status
  is 0. With a window it closes with no message, as the console's screen goes dark. No key is the power button there,
  and the battery is always full, so what can turn it off is the BIOS's count of 36000 frames (ten minutes) with no
  button, if that option is on. Nothing starts the game again, but a new `spa` does, with the save.
- **`spa` keeps no image of the RAM, here or anywhere**: it reads `--nvram FILE` and writes no such file. What it writes
  is the save area, its files of hashes, dumps and sound, and the checks' hand-over file.

All of them print `power off: frame N`, or `power off: none`, at the end. **`ngpref --power-off PC`**, again for each
PC, prints the same line for the original: the frame in which the first of those instructions started after the
hand-over. It also prints which one it was, and the run goes on. Without the option it prints neither, and it is
refused with `--run-translated` and `--run-functions`. For this game:

```
--power-off FF27A2 --power-off FF1074
```

Both sides count the frames the same way: the frame is the one after the last that ended. The comparison of `setup` is
of the frames before that one, and **the two lines must be the same**. In the rest of the scenarios both must say
`none`.

**`ngp_unreachable()` and `ngp_invalid_jump()` never come back either**, and are declared so: `__declspec(noreturn)` with
MSVC, `__attribute__((noreturn))` with GCC and Clang, in C11, C23 and C++. With that, the functions that return a value
and end in one of them need no `return` (MSVC's C4715). **The call is still made**: the compiler takes it that nothing
runs after it, and not that it never happens. So it only holds if it really never comes back:
- **The hosts' `fault`s**: `functions_fault` (`ngpref`'s, for the function form and the decompiled C) writes its text and
  does `longjmp(g_fn_jump, 2)`: the run ends with status 2. `program_fault` (`spa`) does the same with `longjmp(run_jump,
  2)`: `spa` says what happened and ends with status 2. Nobody else sets one, but the tests. All of them end the run.
- **And if one did come back, or there were none**, `stop()` in `game.c` says so and ends the process with status 3, in
  every build. The power off does the same when its host has no function for it.

**The name did clash**: C23's `stddef.h` has `unreachable()` as a macro over `__builtin_unreachable()`, which tells the
compiler that it never gets there, so **the C would go on into anything, with no warning**. It was seen in devkitA64's
GCC 16.1 (`stddef.h`, line 468). Windows' SDK 10.0.26100 `stddef.h` has none. This project is C11, where it is not
there. A port built as C23 would have it, and that is the default of recent GCC versions (15 on), so a port that says
no standard is enough. The function is now `ngp_unreachable`. `ngp/game.h` defines `unreachable()` as a call to it, in C
only and after taking out the one from `stddef.h`, so the C that is written today stays right. It is there until
the writer prints the new name.

`test_game` (CTest's `ngp_game`) checks that each of them reaches the host, with its address or its frame. Five
runs more (`ngp_game_*`) have a host that comes back or is not there: the process must end at the call.

## The pointers by name and what follows what, in the loader (assets-5)

Nothing of this has been built or run. `data_assets.c` reads the rest of what `tools/data_assets.py` 0.3.0 writes
(`docs/notes-rom.md` has the format), so `--no-refs` is not needed. It works each one out as the tool's `worked_out()`
does, and refuses what that refuses. Nothing is cut to fit:

| Item | Refused when |
|---|---|
| `ref` (4 bytes) | the address does not fit in 32 bits |
| `ref24` (3) | it is over FFFFFF |
| `ref16` (2) | it is not in 200000-20FFFF |
| `dist16 NAME FROM` (2) | NAME is before FROM, or more than FFFF after it; or there are not two names |
| any of them | a name is no piece and no code place; or there are no names; or what follows its `+` is not `0x` and hexadecimal digits |

The last is stricter than the tool in two ways, which are in nothing it writes: it takes `NAME+` as `NAME+0x0`, and
digits with no `0x`. A `ref` with no names, and one with other text after its `+`, used to be taken.

**`follows.txt`** is read when all the pieces are. Each line must be `SECOND FIRST`, two pieces, and SECOND must start
at the byte where FIRST ends. Anything else stops the load: another number of words, a name that is no piece (a
code place is none), or a gap. **It may be missing**, as `code.txt` may, as the pieces written before it, and the
`--no-refs` ones, must load. So a `follows.txt` that was lost is not seen by the game: `data_assets.py --check`
sees it.

`test_data_assets FOLDER refused` (CTest's `ngp_data_assets_refused`) has 34 wrong lines, 24 of them items and 10 of
`follows.txt`. Each must be refused with its own message, and the same folder with nothing wrong must load before all of
them and after each one. The good folder has the three new items, with the first and the last low word, the
longest distance and a distance of 0.

**Can a table's copy be its own piece, with no 4 zeros?** Not with the C of today: the four tables above that
read on into the next piece would read past the copy. **With the C of flags-6, yes**, by what it says it does. It only
reads a table by its name inside the length `symbols.txt` gives it, or one element, and those of f1's that have one are
each inside their own piece (they were compared with the 5402 pieces). Everything else goes by the address, and the
zeros are read by nothing. The guard's build has had such copies since the tables' piece: with flags-6's C, the 54
scenarios in it, with no stop, show it for what they run. After that, the copy can go as well. Each table's pointer
can be its piece's bytes, which are in memory already. With `assets/pieces`, the 32 copies take 145699 bytes
more today (three of them are 137016 of those), which matters on an ESP32. That change is not made: it has to come
after flags-6.

## A fix found on the way (sound.c, from ngpsound.cpp)

The decompiled Z80 program runs ahead of the console (a block, and the whole reset with its LDIR, at once), and its
writes to the T6W28 bring the chip's samples up to the program's time. A frame takes only the samples that start
before its VBLANK (`ngpsound.cpp`'s `take`); the rest wait for the next frame. Taking all of them put 3825 samples in
frame 781 instead of 3203.

## setup's frame 2405: the TLCS-900/H's writes to the T6W28, in the reference's timing model

With the decompiled sound, `setup` differs from the reference (MAME's Z80 with `--sound-timing`) only in the samples
of frame 2405. **What follows is from reading the code and the files of kept runs. Nothing was built or run.** Each
part says if it is seen in those files or worked out. The cause of the samples is worked out: the checks that would
prove it are below.

**It is not the hand-over to MAME's Z80: in that run there is none** (seen, in round 25's first runs):
- The Z80's RAM changes in each frame up to 2404, and not once from there to the last one, 2600, on either side. So the
  BIOS's driver does not go in.
- The C's log has 17565231 Z80 cycles. `ns_z80_cycles` gives the decompiled program's count while that program has the
  driver, and MAME's Z80's if not. The reference has 110918208 for both parts, so MAME's Z80's part (the boot's) is
  93352977, and the C's log does not have that one. So at the end the decompiled program still had the driver, and
  no start of the Z80 had found another one in the RAM.
- 2405 is the last frame with sound: from 2406 on, the samples have the two hashes of silence (frames differ in how many
  samples they have). So the sound goes off in 2405.

**What runs there is the BIOS's way out for a low battery, not its shutdown.** This is seen in round 21's reference
(`build/r21/ref`, whose log says it had frame timing), in its trace and in its register banks. Today's reference has
no trace, but it ends at the same address (FF1128), and what its hashes show (above) fits. In order:
1. The script presses the power button at 2400 for 4 frames. The board raises the NMI when it is **let go**
   (`ngp_set_controls`, as MAME's `power_callback`): at the end of 2404, so it is taken as 2405 starts.
2. `Bios_PowerInt` reads the battery (`Bios_ReadBatt`), which starts the A/D and looks for its result 2FFFFh times at
   most. **With frame timing no time passes in that loop** (it is none of `frame_waits.c`'s), so the conversion never
   ends: the BIOS takes the battery as 0 and goes off (`Bios_DIPowerOff`, `Bios_Sleep`, `Bios_SoundOff`). **In the
   banks' file, bank 0 has just that way, and no other**: FF1898 to FF18B3, the loop (FF1E8C to FF1E9A), its way out with
   no result (FF1EA7 to FF1EB7), FF18B6 and FF18BC, FF1E5C and FF1E5E, FF1074, FF3384 and FF33B4. Its way out with a
   result (FF1E9C to FF1EA6) and what follows FF18BC are only in bank 3, which the boot's code (FF23E0, FF3491) is in
   too. FF27A2 and 2001FC are in neither the banks nor the trace. The trace alone is not enough for this: it has
   the two ways out, as the boot also reads the battery, with the console's own timing.
3. Round 20's reference does something else. Its log has no line about frame timing, so I take it as the console's own.
   There FF1EA7 to FF1EB7 and FF1E5C did not run, and 2001FC and FF27A2 did. The Z80's RAM goes on changing up to 2436,
   and once more at 2439. The frame in which FF27A2 ran is not in those files. It fits `Bios_PowerHold`, which counts 31 frames while 0B1's bit 0 is 0, and the
   board has it at 0 while the button is **not** pressed: so it counts from when it is let go.

**So with frame timing, both sides do the same wrong thing, and the comparison cannot see it.** It is a fault of the
timing, not of the C or of the sound, and no hash says so. It is to be decided apart (below).

**What makes the samples differ** (worked out). In one instant of the console's time, T, `Bios_SoundOff` stops the Z80,
turns the T6W28 off and on, writes to it at A0 and A1 (`Bios_PSGMute`: the volumes at 0) and turns it off again. Of
those, only A0 and A1 bring the samples up to the present first (`catch_up(now())`). `set_enable` does not, as in
MAME's `t6w28.cpp`, so after the last turning off, every sample not yet made is 0.

Both sides' Z80s stop only at the top of their main loop, at the same time, C, which is T or later. But with the Z80
stopped, `now()` was:
- in the decompiled path, the console's time, T (`spa`'s `sound.c` takes T too);
- in the reference's model, **the model's clock, C**.

So at the first write to A0, the reference makes the samples up to C, with the chip on. The C makes them up to T, and
makes those from T to C later, with the chip off: they are 0. **Those samples are the difference**, if there is at
least one between T and C (there is one each 32 master clocks) and it is not silent.

**Why only there** (from the C). It takes a write by the TLCS-900/H at A0 or A1 while the model's clock is ahead, with
something that sounds. By the addresses that can be read in the C, only `Bios_PSGMute` writes there. Only
`Bios_SoundOff` calls it, for the power off and the sleep. A write through a pointer that the code works out some other
way would not show. The DACs' writes are not like it: `ns_dac_write` uses its own `time` on both sides.

**Which one is right**: the console's time. The write is the TLCS-900/H's, at T. The model's clock is where the Z80's
next block starts, and it is only ahead because of where the model stops. MAME brings a stream up to the time of the
CPU that writes. So **the reference's model was wrong there**, and its `now()` is now the console's time with the Z80
stopped. While the Z80 runs, and without `--sound-timing`, it is as it was.

### How to prove it, in this order

1. **Before the change**, run `setup` on both sides with `--sound-wav`, and compare the two files
   (`runtime-14-wav_diff.py`, which says where they differ and nothing of what they have). If this is the cause, there is
   **one run of samples, in frame 2405, near its start, and the C's file has one value in it**. Its length times 32 is
   how far the model was ahead, to a sample (C - T). The files are the game's sound: they stay under `build/`.
2. **After it**, build `ngpref` alone. In its run of `setup`, frame 2405's first hash must be **873e138543e99c25**, the one the
   C's had before the change. It was never the reference's, so a hash said beforehand proves more than both being the
   same. **No other hash of the 54 may change**: samples, Z80's RAM, state or picture.
3. Without `--sound-timing`, none of `ngpref`'s hashes may change.

If any of the three is not so, this is not the cause, or not all of it, and the change must not be taken. They have
to be done **before assets-4**, which takes that frame out of the comparison.

### The battery, which needs a decision

With frame timing, `Bios_ReadBatt` always ends with no result. So in the C and in `spa`, the power button's NMI
always goes off through the low battery. **For assets-4**:
- With frame timing, the reference never runs FF27A2. **A check that only looks for FF27A2 would find no power off.** With
  both PCs (`--power-off FF27A2 --power-off FF1074`), `setup` should say `power off: frame 2405`, and its first
  instruction, FF1074. It is worked out from round 21's trace and today's hashes, not from a run.
- The frames before 2405 are what would be compared. The way out it compares is the wrong one.

Two ways to go, and neither is started:
- **Add that loop to the frame waits** (FF1E8C to FF1E9A: `runtime/src/frame_waits.c`). Time would pass in it, so the
  conversion would end. It is what fixes it. It changes the C of `Bios_ReadBatt` (a `ngp_frame_wait`) and both sides' runs
  wherever that function runs after the hand-over. So the C is written again, and the reference run again. In `setup`,
  the power off should then be the BIOS's shutdown, some 31 frames later. Other loops of the BIOS that look at
  the chips may have the same problem (`Bios_WaitVBJob`, in the shutdown, which assets-4 leaves out).
- Leave it, and write it down as a known difference of the frame timing.

## The ROM independence (after the merge of both sessions, 29-11-2026)

`spa` plugs no dump into the board, from power on (ngpref_decompiled takes its dumps out at the hand-over; MAME ran
the BIOS on them before):
- `spa_load(DIR)` is `ngp_game_load_data(DIR)`: the pieces, the registry's tables, the board's `data_at` hook. The
  decompiled C reads `DATA8...`/`TABLE8...`; the board serves the cartridge's and the BIOS's spaces from the pieces.
  `ngp_game_bios` and `spa_rom_set` are gone from `game/`. The entry is `DATA32(0x20001C)`.
- `ngp_insert` with no cartridge and its size (2 MB) sets up what it sets up from a dump: the chips and their device
  IDs by the size, an erased save area (FF), and the flash's 16 bytes of IDs (offsets 0, 7C000, FC000, 1FC000 of
  each chip) from the save area and the pieces (`data_at`), as `machine_start` takes them from a dump (a byte
  nothing holds is 0, as past a dump, and is not counted in `data_missing`). `ngp_insert_save` puts a kept save in
  and takes the IDs again: four of them (1FC000) are in the save area. `ngp_board.bios` is NULL. `test_insert`
  checks all of it against the same bytes plugged in as a dump, for the four sizes of cartridge: the chips, every
  byte the program reads, with a save and without, and after a block's erase and a program. `ngp_power_on` starts
  `data_missing` from 0 with the other counts.
- **The save's first contents:** an erased flash. The player's dump here is the erased one (8BD22145: the save area
  FF), so that is what the reference had: no save file is needed for the check. With MAME's other dump (356F0849,
  a default save in the area), the reference starts from that save, and a check needs it as `--save` (its 32 KB
  from 3F8000).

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

## A jump the decompiled Z80 program does not have (`sound_invalid_jump`)

Nothing of this has been built or run. **Until now `sound_invalid_jump()` was empty**: where the sound C calls it, the
program went on as if the jump had come back, in every build and with both hosts. So the sound C written with
`--checks` never stopped anything.

**Now it never comes back.** It gives the host's `fault` (`ngp_sound_host`) the target and the time of the block that
jumps. The frame is in the hosts' message.
- **`ngpref_decompiled --run-decompiled`** ends as with a fault of the program's C (`functions_fault`: `longjmp` to
  `decompiled_run`), with status 2. It is safe from inside the sound side: the frames it leaves are the Z80's C,
  `sound_cpu.c`, `ngpsound.cpp`'s entries, the step of the console's time and the TLCS-900/H's C. Where they run the
  Z80's program, none of the C++ ones has anything to destroy (`ns_end_frame` runs it before it makes its vector).
  It is the way out of the end of the run as well. After it, nothing runs the sound again: only its counts are read.
- **`ngpref_decompiled --decompiled-sound` with MAME's TMP95C061** (no `--run-decompiled`) has nowhere to jump to, and a
  C++ exception must not go through the program's C. It says the same and ends the process, with status 2. The last
  lines of its files may not be written: a run that stops does not count in any case.
- **`spa`** ends by `ngp_game.fault` (`longjmp` to `spa_run`), with status 2. The Z80's program only runs inside `spa_run`.
- If a host came back, or had no `fault`, the process would end there, with status 3.

MAME's Z80 does not call it, with the timing model or without. The model has a stop of its own for `JP (HL)`: "goes
to ..., where the timing model has no block". `NGP_SOUND_JUMPS` turns that one off.

**It stops nothing that has no call to it: a normal C has none.** Without `--checks`, its two switches (the call at 02D2, in
`sound_02BA`, and the `JP (HL)` at 05E5, in `sound_05E0`) have no default. An unknown target does nothing in them, and the
program goes on after the switch. The runtime cannot see it: the sound C has to be written with a default.

`test_sound` (CTest's `ngp_sound`) makes the jump in the main loop, the IRQ and the NMI of a small program. Each one
must reach the host once, with its target and its block's time, and nothing may run after it. In two runs more
(`ngp_sound_back`, `ngp_sound_nothing`), the host comes back or has no `fault`: the process must end at the jump.

Since 30-11-2026 it also checks when the NMI and the IRQ are taken: while the Z80 is stopped, in a turn that ends well
after the console's time (two NMIs and three IRQs, each one taken once), a restart from an NMI's handler, and an IRQ
asked for before and at the time of the start's write to its port. With each of 11 faults planted in a copy of
`sound_cpu.c`, it fails; one of them never ends, and is stopped after 20 s.

### The other places of the sound side that say nothing

| Where | What it does | As the original? |
|---|---|---|
| `z80_read8`, outside 0000-0FFF, 8000 and F000-F007 | 0 | as the reference's (`ngpsound.cpp`) |
| `z80_write8`, outside 0000-0FFF, 4000-4001, 8000, C000 and F000-F007 | nothing | the same |
| `z80_read8` and `z80_write8`, F000-F007 | the main loop's registers between its turns, which the C keeps there | **no**: there is nothing at those addresses. If the driver used them, it would change those registers |
| `port_in` | 0, for any port | as the reference's |
| `port_out` | a write to any port clears the IRQ and INT5 | the same |
| `SOUND_RAM8`, `SOUND_RAM16` (`support.h`) | the address taken modulo 1000h. At 0FFF, the 16-bit one takes the board's next byte | **no**: past 0FFF is not the RAM. The C of today only uses them for variables at fixed addresses below 1000 |
| an unknown command (the NMI's, the streams') | what the C does with it, as the driver: only the two switches above can have no place to go | - |
| `z80_block` with the IRQ's line never lowered, or a main loop that never ends | it goes round for ever. It does not go on in silence | as the driver's, but for the time |
| `ngp_sound_start` | forgets an NMI that was asked for with the Z80 stopped | as MAME's reset |
| `ngpsound.cpp`, `--decompiled-sound` | **with no `--sound-timing`, or with a driver that is not the game's in the RAM, MAME's Z80 runs, and it says nothing** | a run can be taken for the C's and not be (assets-6's part) |
| `ngpsound.cpp`, `--sound-timing` with another driver | MAME's Z80 with no model, with no message: the BIOS's driver | as it must for the BIOS's |
| `spa`, the Z80's start | the C runs, whatever is in the RAM | **no**, when it is not the game's driver |
| `spa`, with no sound C | no sound. It says so as it starts | - |
| `spa`, over 65536 samples in a frame, or a run of samples too long for the chip | cut | MAME's would differ there too. A frame has some 3200 |

The call at 02D2 and the two F000-F007 rows were read in the C. Whether the driver ever gets to the last one was
not looked for with a run.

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

## The faults found reading `game/src/` (29-11-2026)

None is in what the hashes compare: they are the window's, and the start's.

- **The save could be lost.** A save file that could not be read, or of another size, was taken as an erased flash,
  and written over at quit. Quitting wrote straight into the file, with no check that it was written; a run that was
  cut kept nothing. Now as "Playing" says. Nothing is written when the save did not change.
- **The sound queue had nothing waiting.** A frame's 16.7 ms of sound went to speakers that take it in pieces that
  may be longer, so they ran out until the silences they put in themselves added up; and nothing made up for the
  difference between the computer's clock and the speakers'. `queue_sound` starts with 50 ms of silence (again
  whenever nothing is left), and plays up to 0.5% faster or slower as the average of what waits goes over or under
  that.
- **The controls were a frame late.** They were read at VBLANK, before the frame's wait, for the frame after it; they
  are read again after the wait. A script's are as they were.
- **Alt+Enter also pressed Option.**
- **The graphics device reset** (a driver's update) left the window with a texture that was gone: it is made again.
- **With no sound device or driver the window did not open**; it plays in silence. A gamepad or a device with no
  name printed a NULL name.
- **What stopped the start was only in the console**, which closes with the program: message boxes.
- **A path with an accent** (the assets' folder, `--save`) went through Windows' code page on one side and UTF-8 on
  the other (`spa.manifest`).
- **The boot read the assets before the program's faults could be reported**: a piece missing there was a jump to
  NULL. `spa_run` is ready to stop from its first read on.
- The pause stopped and started the speakers every frame, paused or not; now only a pause does.

Read and left as they are: the pace (`wait_for_frame`), gamepads plugged in and out (8; a pad opened twice closes
twice; what it held is let go), the sound side's frame (`spa_sound_end_frame`).

## Not verified

- Played by hand: only the scripts ran in the window. Sebas plays it (the attract, a game, the pause, a gamepad, a
  save kept after quitting).
- The sound heard: SDL opened the speakers at 192000 Hz and the samples are B's, but nobody listened, before or
  after the queue's change. Nobody measured how much waits in it on this computer.
- Gamepads: no gamepad was plugged in.
- The graphics device's reset, a computer with no sound, a save that cannot be written, a path with an accent: the
  code was read, not run.
- The decompiled C on Linux or macOS: only MSVC has built it. The static libraries call each other both ways (the
  runtime's `sound_cpu.c` and the Z80's C), which some linkers need told.
- Other scenarios than the two: not run (at most two runs at a time).
- `--copied-code` and `ngp_code_copied`: not built or run.
- `ref24`, `ref16`, `dist16` and `follows.txt` in the loader: not built or run, and no pieces that have them were read.
- `TABLE8/16/32` by the address, and the tables' guard: not built or run.
- The power off, `--power-off` and what never comes back: not built or run. With a window, nobody has seen it go off.
- With the first boot's path (no `--nvram`), neo_south_island runs to frame 3000 with the same counts; its hashes
  have no reference (ngpref's first boot is `setup.txt`, whose hand-over is at frame 1850).
