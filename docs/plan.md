# Sonic Pocket Adventure in C, on every platform: the plan

Sonic Pocket Adventure (Neo Geo Pocket Color, 1999-2000) decompiled to C that does what the original does, checked
frame by frame against MAME's cores, and ported with SDL 3 to every platform the other ports have. Started
26-11-2026 from Valley Bell's disassembly (2014-2016, released 2023:
<https://forums.sonicretro.org/threads/sonic-pocket-adventure-disassembly-and-tools.42039/>).

## Decided (Sebas, 26-11-2026)

- The C version, as the other decompilations (the kit, the descompilado-prolijo standard), not an emulator.
- The port with SDL 3, on every platform; **64-bit executables only** (x64, arm64: no armeabi-v7a, so Android Go
  phones with a 32-bit system are left out).
- **The resource bar is an ESP32-class machine** (and a thin client, a low-end phone, a Raspberry Pi 3), designed for
  from the first build: the console's state in fixed small RAM, no allocation per frame, assets read in place in their
  2-bit format, video a line at a time, no threads and no stack switching, integers only.
- **Nothing of the NGP in arcade-decomp**: the TLCS-900H frontend (`tlcs900/`) and the console (`ngp/`) go in
  console-decomp; arcade-decomp gives only the core without a CPU (the decompiler), as for Spinball.
- **The BIOS** (27-11-2026): its boot in C in the runtime (step 3); its routines the program goes on using are
  translated and decompiled with the game (steps 5-7), from the player's BIOS dump as the game from the cartridge.
- **Game Gear: phase 2**, after the C and the port: a demake with the C as its specification, its ROM built by a tool
  from the player's NGPC ROM, never distributed.
- **Frame timing** (Claude, 28-11-2026, for Sebas to review): the translated and the decompiled program run with
  frame timing (`ngp/frames.h`: instructions take no time, the time passes where the program waits), as the kit's
  other consoles do, and the reference compares in that mode (`ngpref --timing frames`); the cycle-exact run of the
  twentieth round stays the proof that the translation is MAME's. It keeps the decompiled C free of the CPU's time
  and fits the resource bar; the game is the same game, a few frames ahead where the cycle-exact one lags.
- **The sound's timing model** (Claude, 29-11-2026, for Sebas to review): the Z80's program runs as decompiled C that
  keeps the Z80's time itself, with the rules of arcade-decomp's sound runtime (SegaSonic's, `ngp/sound_cpu.h`:
  each block's time and accesses at its start, the NMI and the IRQ taken where a block starts, the main loop a turn
  at a time while the Z80's time is behind the console's), and the reference keeps the same rules around MAME's Z80
  (`ngpref --sound-timing`), only while the shared RAM holds the game's driver (before, the BIOS's code runs freely
  on MAME's core). **Since 30-11-2026 (the user's choice), an NMI and an IRQ are also taken when the console asks for
  them, between two turns**: before, they waited for the next turn, which made the music slower and restarted the
  driver (the twenty-fourth round, "The sound's timing model"). An IRQ asked for before the driver's start writes to its
  port is lost, as with MAME's own timing. The writes to the T6W28 still move from where the free core puts them,
  which changes the sound hash.

## What is here

| Path | What |
|---|---|
| `rom/sonic.ngc`, `rom/ngpcbios.rom` | the cartridge and the NGPC BIOS (the BIOS for the reference only) |
| `external/spa-disassembly/` | Valley Bell's release, extracted (the download, its 7z: `D:\vs-cheviman\spa-port`) |
| `build/asm/` | `external/spa-disassembly/disassembly` assembled with its `asw` (0 errors): `built.npc`, `Main.lst` (address and bytes of every line) |
| `tests/controls/` | the scenarios, controls scripts for `ngpref` (console-decomp's `ngp/script.h`) |
| `symbols.txt`, `assets.txt` | the program's names and comments, and the binary files' places (`tools/listing_map.py`) |
| `tools/listing_map.py` | every byte of the cartridge as a line of the listing; writes `symbols.txt`, `assets.txt`, `build/asm/cartridge_map.tsv` |
| `tools/extract_assets.py` | the binary files cut from the player's dump into `assets/` (tile sets as PNG, maps as text), `--check` |
| `tools/listing_coverage.py` | the share of the listing's instructions the scenarios' traces run, and what never runs |
| `tools/object_scenarios.py` | the objects of every level, read from the cartridge, and the `objects_*` scenarios |
| `tools/console/`, branch `ngp` | MAME 0.289's sources, all BSD-3-Clause, in `tlcs900/mame/` (core, 900 and 900/H tables, disassembler, TMP95C061) and `ngp/reference/mame/` (ngp.cpp, K1GE/K2GE, T6W28); `external/mame/ngpc.xml` (ignored by git) |

`rom/`, `external/` and `build/` are ignored by git.

## What the first round found

- **The ROM**: `rom/sonic.ngc` is CRC 8bd22145; MAME's `sonic` (CRC 356f0849, SHA-1 3fe15d43...) is the same with the
  flash's save area (3F8000-3FBFFF, 16 KB) holding the disassembly's default save instead of FF: with that block put
  in, the SHA-1 is MAME's. The program is the same: the first run accepts both.
- **The labels hold**: against `build/asm/built.npc`, outside that area, only 5 `LD (mem),(mem)` differ (AS's other
  encoding, the same length: 23E196 twice, 291C27, 39C75B, 39C761). The 8855 labels are the original's addresses:
  they go to `symbols.txt` as they are.
- **The BIOS**: `rom/ngpcbios.rom` is MAME's `ngpcbios.rom` (CRC 6eeb6f40, SHA-1 edc13192...); No-Intro names it
  "[BIOS] SNK Neo Geo Pocket (Japan, Europe) (En,Ja).ngp". The game calls it 5 times (SWI 1): VECT_SHUTDOWN,
  VECT_CLOCKGEARSET, VECT_RTCGET, VECT_FLASHWRITE and debug call 0F0h; and it reads what the BIOS leaves in RAM
  (6C00-6FFF: `NgpOSMode`, 6F83, the pad at 6F82...).
- **One frame wait**: `MainLoop` calls each object of a circular list; only the global object waits, in
  `WaitSomeFrames`, called from one place. The frame can end there and return to the port's loop: no tasks.
- **The hardware it uses**: timers 0 and 1, the watchdog, the interrupt levels; micro DMA only cleared
  (`SYS_PATCH`); the PSG, DACs, pad, power button, link, Z80; the whole K2GE in colour mode; the flash by the BIOS and
  by its own commands (3F21xx). The detail: console-decomp `ngp/docs/hardware.md`.
- **Sound**: its own Z80 driver, loaded into the Z80's RAM; Valley Bell's hand C port (`external/spa-disassembly/sound-driver/spa_drv.c`)
  gives the names. arcade-decomp's Z80 frontend decompiles it.

## What the second round found (`ngpref`, 26-11-2026)

- **MAME's sources build unchanged**: the TLCS-900/H core, the TMP95C061 and dasm900 on a stand-in for MAME's
  emu.h (console-decomp `tlcs900/stub`: PAIR, the devcb callbacks, the TMP95C061's internal registers as an
  address map the host reads its table from), the K2GE on another (`ngp/reference/video/stub`: timers the host
  fires, the screen's beam from the host's present, MAME's indirect palette), the Z80 and the T6W28 on
  arcade-decomp's sound stand-in (`konami/reference/sound/emu.h`). ngp.cpp's flash commands are copied as they
  are (`flash.hxx`); the rest of the driver (the memory map, the I/O, the Z80's lines, the clock, the NVRAM) is
  `ngpref.cpp`, and a review of it against ngp.cpp found no difference.
- **A console never set up turns itself off**: with no NVRAM the BIOS fills its RAM, sets the clock to 1998 and
  jumps to its power off (FF1074): a white screen, then HALT at FF1127 with the power button's NMI enabled (I/O
  B3 bit 2). MAME's power_callback raises the NMI when the button is let go; then the BIOS asks for its first
  setup (the language, the colours for monochrome software, the date and time: Jan. 1, 1999 0:00 AM).
- **The NVRAM holds the settings only after a power off**: saved with the game running, the BIOS asks for its
  setup again; saved after the power button turned the console off (the BIOS writes A5A5 at 6C7A and 4E50 at
  6E95 on its way), the BIOS starts again at FF1800 (MAME's machine_reset with the NVRAM loaded) and goes
  straight to its logo. `tests/controls/setup.txt` writes it (`--save-nvram build/setup.nv`); the scenarios
  start from it.
- **The path to the game**: the NEOGEO POCKET logo, SEGA (frame 525 from the NVRAM), the game's intro and title
  (1125), PRESS "A" BUTTON (1350), the menu (START, GO TO ROOM), Neo South Island act 1 (1640):
  `tests/controls/neo_south_island.txt`, 3000 frames in about 5 seconds. Two runs give the same hashes of the
  state, the picture and the sound in every frame.
- **The game writes its flash at once**: 26084 writes of the cartridge's space while it starts (its own command
  sequences at 3F21xx: the save area set up).
- **The sound side and two things of MAME's**: `ngpsound.cpp` (a draft of the local worker, finished by hand)
  passes the 26 checks of its test (`test_ngpsound.cpp`, beside it). MAME's T6W28 takes its tones' frequencies
  from port 1 only (the Z80's 4001) and port 0 gives the right side's volumes, and MAME's io_w writes both of the
  TMP95C061's ports (0000A0, 0000A1) to port 0: the TMP95C061 alone can only change those volumes. And
  t6w28.cpp's device_start leaves port 1's registers as the memory had them, so a second run started where the
  first one's chip had been played on with its leftovers: the chips are now built in zeroed memory.
- **The scheduling differs from MAME's in one place**, said in ngpref.cpp's header: the Z80 is brought up to
  the present before every write of the TMP95C061 to the sound side, not only before a change of its lines.

## What the third round found (`--jumps`, `--rom-reads`, 27-11-2026)

- **MAME's core changed in one thing**: its RDOP sets `m_fetching` while it reads the instruction stream (the
  4-byte prefetch included), since the core reads its instructions through RDMEM, as its data; said in
  tlcs900.cpp's header. ngpref leaves those reads out, and its own (the disassembler's, the stack's).
- **`--jumps`**: the JP and CALL whose memory operand is a register's (prefixes B0-BF, F3-F5), when taken. In
  `neo_south_island.txt` (3000 frames), 134 pairs from 10 instructions: 23774B (`call T,XWA`, 100 targets),
  23E50A (7), 39DCC5, 39DCDA, 39DF41, 3F1D58 (`call T,XIX` through the BIOS's table at FFFE00: FF2D27,
  FF2D33), and in the BIOS FF1FB1, FF35F5, FF540C, FF5410. Every target was executed, and the log of frames
  1640-1800 has all of the 1278 such jumps run there in the list, with their targets.
- **An interrupt between a jump and its target**: the next instruction is then the handler's, and the target is
  the PC the interrupt pushed (6 bytes: the PC, then the SR, tmp95c061.cpp's tlcs900_check_irqs). It happens 9
  times in the scenario, all after 2000E7's `call NZ,XWA` not taken (VBLANK, FF22B7): the PC pushed is 2000E9,
  the instruction after the handler's RETI in the log, and nothing is listed.
- **`--rom-reads`**: 9729 ranges, 84256 bytes by instruction, read by 236 instructions (210 of the cartridge,
  24 of the BIOS, 2 in RAM: 006E35 and 006E5A, the game's flash routines, reading the save area 3F8000-3FABFF).
  None of those bytes was executed; two tables sit right after code: 39C705 (read by 39C6F7, after the RET at
  39C6FC) and 39DF43 (read by 39DF3C, after 39DF41's JP).
- **The check**: the state, picture and sound hashes and the trace are the same as before, with the options and
  without them, and the lists are the same run after run.

## What the fourth round found (the runtime's K2GE, 27-11-2026)

- **What a line is**: MAME's K2GE draws pens, not colours: 0-191 the colour palettes' entries, 192-215 the
  K1GE-compatible mode's (each through its register at 100-117), 216 the background, 217 the outside of the
  window; the pens of 192 on become colours through the registers (012, 100-117, 118) as they are when the
  picture is shown, at the end of the frame. The runtime's K2GE (console-decomp `ngp/runtime/src/k2ge.c`,
  `ngp/k2ge.h`) draws the same pens, a byte each, from the chip's 16 KB read in place; the window is taken at
  the start of line 0, and line N is drawn at the start of line N + 1.
- **The check, two ways**: `test_k2ge` writes 28 dumps of the chip's memory (`ngpref --dump`: the BIOS's setup,
  its logo, SEGA, the title, the menu and the zone) to MAME's K2GE and compares every line and every pixel's
  colour, each dump also with its planes swapped, in the K1GE-compatible mode, with a small window and with its
  sprites past column 255: 140 pictures, the same. And in `ngpref` the runtime's K2GE draws every line when
  MAME's does: in `neo_south_island.txt` (3000 frames) and `setup.txt` (2599) no line differs, and the state,
  picture and sound hashes are the same as before.
- **What MAME's arithmetic keeps**: a sprite's column is 8 bits (`spr_x` is a u8), so one past column 255 shows
  at the left edge; the first draft took it as an int, and only the moved sprites caught it.
- **The local worker**: it drafted k2ge.c from the header and k1ge.cpp's ranges against the check; two slips
  were fixed by hand (a missing `<stdbool.h>`, the K1GE mode's register index truncated to 8 bits), and the
  8-bit column above. Its fixes were sent to the remote server first (`remote.escalate`), which refused them
  (HTTP 400).

## What the fifth round found (the runtime's board, 27-11-2026)

- **The board** (console-decomp `ngp/machine.h`, `ngp/runtime/src/machine.c`): ngp.cpp's driver in C, as
  `md_board` is the Mega Drive's: the memory map, the I/O at 000080-0000BF (the clock, the pad, the power button
  and its NMI, the sound's ports, the Z80's lines), TO3 on port A, the NVRAM (MAME's ngpc.nv) and the flash. The
  chips are the host's, through hooks: the TMP95C061's own registers, the K2GE, the sound side. ngpref runs on
  it now; ngp.cpp's console is gone from ngpref.cpp (275 lines less).
- **The cartridge is read in place**, as an ESP32's flash would hold it: the board keeps in its RAM 32 KB from
  `GAME_SAVE_BASE` (game/data.h) and, for each chip, the 16 bytes MAME's flash_w overwrites with its IDs and puts
  back whenever the chip returns to reading. What MAME would change outside them is counted (`flash_lost`), and
  ngpref says it at the end: 0 in both scenarios.
- **The BIOS writes the cartridge too**: as it starts it programs a byte of AA in the block after the game's
  save area (3FC000-3FFFFF): 3FE000 in the BIOS's setup, 3FDF00 in the zone's scenario, the place depending on
  its NVRAM (its write sequence at FF74C6, the program at FF3018). With only the save area (16 KB) kept, the
  BIOS read FF back and took another path (56 writes to the cartridge instead of 26084): the board keeps both,
  3F8000-3FFFFF. The state's hash takes the first 16 KB, as it always did.
- **The check, two ways**: ngpref on the board gives the baseline's hashes of the state, the picture and the
  sound in every frame of `setup.txt` and `neo_south_island.txt`, the same trace and the same NVRAM; and
  `test_flash` runs the board's flash and MAME's flash_w (flash.hxx, as it is) side by side on random command
  sequences, over cartridges of 512 KB, 1, 2 and 4 MB (every block erase, program, ID read and block protect
  reached in each), and fails on five mutants of the board.
- **The local worker**: it drafted machine.c (two arrays declared const, fixed by hand) and test_flash.cpp,
  then rewrote machine.c against both checks (its power on copied the 32 KB it keeps to the stack, too much for
  an ESP32's; the ID places as one table), wrote its comments (the code the same token for token) and tidied the
  test. The test found two faults of the first draft the scenarios could not see (the program writes 5555 AA
  right after every erase, which leaves both states for reading): a block erase left the chip in PROG2, not
  AUTO_BLOCK_ERASE, and every erase cleared the ID bytes at 0-3. Both are mutants the test must fail on now,
  with three more. The rule it was given for `flash_lost` was mine and too strict (a program can only be
  weighed against the cartridge's own byte); fixed in the test.

## What the sixth round found (the runtime's T6W28, 27-11-2026)

- **The chip** (console-decomp `ngp/t6w28.h`, `ngp/runtime/src/t6w28.c`): MAME's t6w28.cpp in C, a struct the
  host keeps (about 200 bytes), integers only; the volume table is set_gain(0)'s, 16 integers MAME computes in
  doubles.
- **What MAME's arithmetic keeps**: the sound is port 1's three tones and port 0's noise; port 0's tone 2 runs
  only for the noise's "tone 2" rate, and port 0's tones 0 and 1 and port 1's noise are never run. Output 0 (the
  left side) takes port 1's volumes, output 1 (the right side) port 0's. A voice that is off has its counter
  moved on by the whole run of samples at once, so the samples depend on where the runs are cut: the runtime
  makes a run as one of MAME's stream updates (ngpsound cuts them before every write, at a DAC's write and at
  the end of a frame; set_enable does not update the stream in MAME, so it takes effect from the last cut). The
  sums of products overflow MAME's int and wrap; the C takes them as unsigned 32-bit, the same bits. A run is
  at most 16383 samples, past which a silent voice's 32-bit counter would overflow (a frame is 3203).
- **The check, two ways**: `test_t6w28` runs MAME's chip and the runtime's on random writes, enables and runs
  of samples (400 cases, 225959890 values, every noise mode and every volume on both ports, white and periodic
  noise, the longest run, a run before the first enable), the same; it fails on 11 wrong chips (the volume
  table, the silent voices' counters, the noise's mode, inversion, rate and reset, the outputs' volumes, the
  enable and the reset's, the clamp). A twelfth, port 0's tone 2 not run, gives the same samples: only its
  period is heard (the noise's "tone 2" rate), and it runs to keep the state MAME's. And in `ngpref` the
  runtime's chip runs beside MAME's in the sound side, every value compared: in `setup.txt` (2600 frames) and
  `neo_south_island.txt` (3000) none differs, and the state, picture and sound hashes, the trace and the NVRAM
  are the same as before. With one entry of the volume table off by one, the zone gives 620354 values unlike.
- **test_ngpsound** is built by CMake now (it was built by hand), and passes.
- **The local worker**: it drafted t6w28.c right at the first try (my first compile check refused it: its
  `| head` always succeeded), and rewrote it against an equivalence check (the draft and the rewrite on the
  same random operations, the same samples and state); the wording by hand. Its first test built MAME's chip
  on the stack, where the zeroed operator new never runs (port 1's registers and the noise modes are then the
  stack's leftovers), and wrote the wrong registers in its setup; sent back with the faults, it fixed them but
  took the latch bit for a register bit (`(data >> 4) & 0x0f`), so its noise coverage never held: that line, the
  run before the first enable (the reset's mutant lived without it) and the wording by hand.
- **Left for the sound**: the mix. MAME's DAC_8BIT_R2R (dac.cpp) is not in the repository; ngpsound takes a
  DAC's level as its byte / 255, an approximation, and mixes in floats. The DACs are the bytes the board passes.

## What the seventh round found (the runtime's K2GE registers and timing, 27-11-2026)

- **The registers and the lines** (console-decomp `ngp/k2ge.h`, `src/k2ge.c`): MAME's k2ge_device::write,
  k1ge_device::read, timer_callback and device_reset on the chip's 16 KB in place. A frame is 199 lines of 515
  dots; at the start of every line the chip sets (lines 152-198) or clears (line 0) the VBLANK status, bit 6 of
  010, calls VBLANK (INT4) with 1 on lines 152-198 and with 0 on line 0 when 000 bit 7 is set, calls HBLANK (TI0)
  with 1 on lines 0-150 and 198 when 000 bit 6 is set, and calls it with 0 at their dot 480 whether or not it
  raised it. A write to 000 calls VBLANK too (bit 7 ? the status : 0). MAME calls a line with its state even
  when it is at that state already; the runtime says each call, and the host passes it on as ngp.cpp does.
- **What MAME's writes keep**: 100-117 keep 3 bits, the palettes' high bytes 4, 7E2 bit 7 and only while 7F0
  is AA (else the write is lost, so the reset's write to 7E2 is); 030 is stored whole, since k1ge_device::write
  keeps its bit 7 and k2ge_device::write then stores the byte again as it came. RAS.H (008) reads dot / 4, RAS.V
  (009) the line.
- **The check in ngpref**: the runtime's registers keep their own 16 KB, which every write of the CPU reaches
  as it reaches MAME's; every read is compared, and at the end of every frame the memories and the calls of
  both lines; the runtime's lines are now drawn from its own memory. In `setup.txt` and `neo_south_island.txt`
  nothing differs, and the hashes, the trace and the NVRAM are the same as before. With HBLANK called on line 151
  too, every frame's calls differ; with RAS.H as dot / 2 nothing does: neither the BIOS nor the game reads 008
  in the scenarios, which the random test covers.
- **The random test**: `test_k2ge_registers` drives MAME's K2GE and the runtime's with the same writes, reads
  and times (200 cases, 800000 operations, 2960160 VBLANK and 27813005 HBLANK calls), comparing the memories,
  the reads and both lines' calls after every operation; every register kind, both 7E2 cases, RAS.V on every
  line and RAS.H at every value. It fails on 14 wrong parts (the masks of 030, 117, 118 and the palettes, 7E2's
  lock, the VBLANK call of a write, HBLANK on line 151, the status, RAS.H, the reset, the HBLANK off, VBLANK
  from line 151) and on one that keeps no mask and makes no call.
- **The local worker**: it wrote the registers' functions against a check of the facts above (k1ge.cpp's
  values, written down from its source), right at the third try. Its test compiled at the third; my check then
  refused it wrongly (it built its wrong part on k2ge.c with the new functions already in it). Reviewed, the
  test passed four of five wrong parts: it never wrote 117 or 118 nor any offset, read nothing above 0FF0, and
  its lists' lengths were never compared; sent back with them and a check on those parts, it fixed most at the
  first try, and the 100-118 offsets and the coverage of a line's own VBLANK calls by hand.

## What the eighth round found (the runtime's TMP95C061 devices, 27-11-2026)

- **The chip** (console-decomp `ngp/tmp95c061.h`, `ngp/runtime/src/tmp95c061.c`): MAME's tmp95c061.cpp
  without the core, a struct the host keeps: the registers at 000000-00007F, the ports, the 8-bit timers and
  their prescaler, the A/D, the input lines, the micro DMA (through the host's bus) and the choice of the
  interrupt taken. What the core does is the host's (the pushes, the IFF, the vector, HALT, the EI and RETI
  shadow); the choice is split in two (`pending`, then `acknowledge` after the pushes and the vector's read),
  so that MAME's order is kept.
- **What MAME's code keeps**: a timer's match raises its request but does not set m_check_irqs, so the
  interrupt waits for something else to (HBLANK's TIO every line, a write of an interrupt register, EI...);
  the prescaler keeps 24 bits after each run. At a priority the last source of MAME's table wins, priorities
  0 and 7 are never taken, and the NMI leaves the SR's IFF. A micro DMA channel whose start vector's request
  is set ends the scan even when its mode is none of MAME's 16 (it moves nothing, counts down and clears the
  request); modes 0C and 10 read 16 bits to write 8. MAME raises 14 of the 22 maskable requests: not the
  serial receptions, the 16-bit timers' (they are not run) nor INT6 and INT7 (no line), since a write keeps a
  request bit or clears it, never sets it. 012's write is port 7's latch (MAME's map); ports 2 and 6 have no
  read callback, port 9 no write one.
- **MAME's constructors leave m_timer_8 unset** (and m_timer_pre until the reset): ngpref's TMP95C061 is now
  static, built in zeroed memory, with the same hashes as before.
- **The check, two ways**: `test_tmp95c061` drives MAME's chip and the runtime's with the same random writes,
  reads, lines, runs (up to 300000 cycles), micro DMA and interrupt checks: 300 cases, 900000 operations
  (16507 interrupts taken, 6591 NMIs, 2201 DMA moves, 8178 A/D ends, 2591 timers' requests, TO1 and TO3
  changed 230 and 211 times), the same, the DMA's bus reads too; it fails on 30 wrong chips (the timers'
  clocks, 16-bit modes and flip-flops, the prescaler, TRUN and TFFCR, port A's mask, the edges of TIO, INT4,
  NMI, INT0's level, INT5's bit, the requests' writes, the choice's start, level and order, the
  acknowledge, the A/D's time and ADREG, DMA mode 0C). And in `ngpref` the runtime's chip runs beside MAME's
  (the same writes, lines and cycles; every read, interrupt, DMA check and step compared, the registers at
  the end of every frame): in `setup.txt` (15438 interrupts) and `neo_south_island.txt` (16024) nothing
  differs, no micro DMA moves, and the hashes, the trace and the NVRAM are the same as before; with an
  interrupt's level one less, 6991 interrupt checks differ in 600 frames.
- **The local worker**: it drafted the chip right at the first try against `facts.c` (what I read in
  tmp95c061.cpp), and the random test then found four faults the facts did not reach, a line each, fixed by
  hand: two writes out of their arrays (040-043's and 05C-05F's indices, which overwrote the pattern
  generator), modes 0C-0E counting the destination down instead of the source, and a channel with an unknown
  mode not ending the DMA's scan. Its test compiled at the third try; by hand, its runtime chip was built and
  reset once for all cases, an interrupt pushed the new SR in place of the PC, a start vector was written as
  an address, its coverage was counted out of its array, and every operation was as likely (a reset every
  ten). Two of its 30 mutants were equivalent (0xffffff for 0x00ffffff, a loop run backwards), replaced by
  hand; the test then let two through (T256: no long runs; mode 0C read as 8 bits: the bus's reads not
  compared), now caught. Its ngpref block ran at the second round, with five faults fixed by hand: MAME's
  line numbers taken as consecutive, two offsets, the DMA's replay erasing what it then compared, a text
  written for every difference (the third round ran out of time), and in that third round a fact made up
  (the reset's prescaler at 1). Claude Code stopped one of its batches when the computer ran short of memory
  (llama-server holds 25 GB).

## What the ninth round found (the runtime's mix, 27-11-2026)

- **MAME's DACs**: ngp.cpp's two DACs are DAC_8BIT_R2R (dac.cpp, now in console-decomp `ngp/reference/mame`,
  MAME 0.289's as it is). With nothing routed into them a byte gives -1 + byte / 128: 80 is the middle and 00
  the bottom, and both start at 00. ngpsound took a byte as byte / 255 (0 to 1), which put an offset on every
  value it wrote out. The speaker sums 0.50 of each T6W28 output (value / 32768) and 0.25 of its side's DAC;
  in MAME's floats that sum is exact. dac.cpp builds unchanged on arcade-decomp's sound stand-in with four
  members of MAME's sound_stream more (fill, get, input_count, and the device's requested inputs, none here).
- **The mix** (console-decomp `ngp/mix.h`, `src/mix.c`): a run of the T6W28's samples with the DACs' bytes,
  t6w28 / 2 + (byte - 128) * 64 a side with 1.0 as 32768, the half of an odd value dropped: -8192 to 24511, no
  clamp, integers only. A host cuts its runs at a DAC's write, as ngpsound already did. ngpsound now mixes with
  MAME's DACs (the WAV is MAME's sum), and the runtime's mix runs beside it, every value compared.
- **What the game does with them**: only the SEGA voice. FadeToTitle calls WAVE_OUT (at 23AFAB) with timer 2
  (T23MOD, TREG2 6), whose interrupt writes each byte to both DACs with one word write (mono), 8080 as its rest.
  So timer 2 is used too, not only 0 and 1. The disassembly calls A2 `DAC_Left`, but ngp.cpp writes 0x22 to its
  right DAC; for this game it is the same byte. Until the voice the DACs are at 00, and MAME's sum carries
  -0.25 (-8192) on both sides, then 0 from the voice on: a step of the output's level the port will hear as a
  click unless it takes the constant out (step 8 decides).
- **The check, two ways**: `test_mix` runs MAME's DACs with ngp.cpp's gains against the runtime's mix on every
  T6W28 value with every byte on both sides (256 runs of 32768 samples) and on 20000 random runs (half in place,
  a guard past each): 99266738 values, the same; it fails on 9 wrong mixes (byte / 255, no middle, the middle at
  7F, the odd half rounded up, the T6W28 at a gain of 1, the two top values held, the DACs or the sides
  crossed, the last sample left out). And in `ngpref` the runtime's mix of the runtime's T6W28 samples gives
  MAME's sum in every value of `setup.txt` and `neo_south_island.txt`, and the hashes, the trace and the NVRAM
  are the same as before (they never took the mix). With a mix one off only for the bytes other than 00 and
  80, the zone gives 591068 values unlike: 295534 samples, the voice's 1.54 seconds.
- **The local worker**: it drafted `test_mix` against a check that built it on the right mix and on the nine
  wrong ones. Its first try left out `<cstdarg>`, which the stand-in needs, and so did its first fix. The
  second fix built, but its in-place runs took MAME's sums from the buffer the mix had just written over. Sent
  back with that fault, it fixed it at the first try. By hand: the DACs built as ngpsound builds them (its
  draft zeroed their memory, which dac.cpp does not need and which would hide a member left unset), the
  constructor's arguments, and the cases counted in its last line.

## What the tenth round found (what the program takes from the BIOS, 27-11-2026)

- **The hand-over**: the BIOS starts the cartridge at its entry (the header's 20001C: 200040) in frame 455 of
  `neo_south_island.txt` and 1850 of `setup.txt`. Its last steps (FF1F66-FF1C84): the K2GE's scroll planes and
  colour palettes cleared, every RAM vector at 6FB8 set to FF23DF (a RETI) and the VBLANK's at 6FCC from its table
  at FF23C3, the watchdog cleared, then `pushw (6C02); pushw (6C00); ldf 0; ret`: the entry it keeps at 6C00, in
  bank 0. From there to SEGA (525) the screen is black: nothing of the logo is seen again.
- **`ngpref --handover FILE`** (console-decomp `ngp/reference/handover.hxx`): from power on to the hand-over, the
  BIOS's writes (which bytes, and each register's last value and count); from the hand-over to the end of the run,
  the bytes the program reads before writing them (with their values at power on and at the hand-over, and whether
  the BIOS set them or they are the NVRAM's), and the BIOS's code it enters, from where and why. The hashes, the
  trace and the NVRAM are the same with and without it.
- **What the program reads of what the BIOS left** (the zone's 3000 frames; `setup.txt` reads the same until the
  power button):
  - by the game's own code, 10 bytes: TRUN (020) 80, 025 FC and T23MOD (028) 00 as they read, `Z80Comm` (0BC) FC
    (the BIOS's last write there was 03: FC is its Z80 driver's), 6C58 03 and 6C59 00 (`WRITE_FLASH_RAM`), 6C28 00,
    and `NgpOSMode` (6F91) 10, which in the zone the BIOS does not write: it comes from the NVRAM, written at the
    first setup;
  - by the BIOS's routines the program goes on running: about 25 of its variables (6C16-6C26, 6C5F, 6D05, 6DA2,
    6E80, 6F80-6F8A), the I/O 0B2 and 0B3, its table at FFFE00 (entries 1, 2, 15h, 16h), the vectors at FFFF00
    (SWI 1, INT4, INT5, INTT2, INTAD) and the return address its SWI dispatcher pushes (FF279E-FF27A1);
  - the console's, not the BIOS's: the clock (091-097, by VECT_RTCGET in frame 1407), the pad (0B0), the power
    button (0B1), the A/D's result (060-061);
  - none of the K2GE's 16 KB and none of the Z80's RAM, where the BIOS changed 3406 and 3470 bytes (the logo, its
    sound driver), and none of the save area;
  - 6 bytes at 6E62-6E75 "fetched", none executed: the core's prefetch past the last instructions of the game's
    flash routines, which it copies to 6E00.
  - One of them depends on how long the BIOS ran: 6C18-6C19, the frames since its last A/D (01BF in the zone, 000A
    in the setup), which says when the next battery reading comes (frame 612 in the zone).
- **The BIOS's code after the hand-over**: 177 instructions in the zone. The handlers of FFFF00's vectors: INT4
  (VBLANK, FF2163: the pad, the power button, the A/D's count, the automatic power off, then the game's vector at
  6FCC), INT5 (FF2282, the Z80's, to 6FD0), INTT2 (FF22B7, to 6FDC: the SEGA voice's timer 2, 12984 times; 35
  times inside the VBLANK's handler, whose RETI returns there) and INTAD (FF2DCE). SWI 1 (FF2772) with VECT_CLOCKGEARSET
  (W3=01) and VECT_RTCGET (FF1440); in the setup also VECT_SHUTDOWN (W3=00), then the BIOS's power off, which reads
  4096 bytes of its own ROM (FF34B6). And the two calls of SYSTEM.LIB's `SYSTEM_CALL` through FFFE00 (FF2D27,
  FF2D33), 2541 times each.
- **The console as the BIOS sets it** (498 register writes before the hand-over): the memory controller (038-048),
  the ports and the serial (051-05F), the timers (020-028), the A/D, the watchdog (WDCR 06F written 461 times) and
  the interrupt levels (068-07B), the board's I/O (080, 0B2-0BC: AA at 0B8 and 0B9, the sound chip and the Z80
  enabled), and the K2GE (8000 = C0, the window, the scrolls, the colour mode 87E2 = 00 behind its lock at 87F0,
  the palettes cleared).
- **The state hash never had the SR**: it asked MAME's core for TLCS900_SR, which is not one of its state entries
  (tlcs900.cpp adds the SR as STATE_GENFLAGS), and got 0. Now it reads STATE_GENFLAGS: every frame's state hash
  changes, the pictures, the sound, the trace and the NVRAM are the same as before, and the hashes are the same
  run after run (`build/runs/handover/`).
- **Decided** (proposed by Claude, confirmed by Sebas on 27-11-2026): the BIOS's routines the program reaches are
  code the scenarios run, and like the game's they must keep its flags and its stack byte for byte. So they go
  through steps 5 to 7 with the game (the translator reads them from the player's BIOS dump as it reads the game from the cartridge, and their C
  is the decompiled C) instead of being written by hand in step 3. The BIOS in C of step 3 is its boot,
  `ngp_bios_boot`: the writes that leave the console as the BIOS leaves it for the program (the lists above, named),
  through the board's bus or a host's callback, with what depends on the moment (the A/D's count) and on the
  settings (the language, the clock) given by the host.
- **The local worker** drafted `handover.hxx` against a check that builds ngpref, runs 700 frames twice and tests
  the file against what was known (the hand-over in 455, SWI 1 with W3=01, FFFE04 read, about 245 VBLANKs, the
  registers the BIOS set). Its first draft compiled at the third try and missed the BIOS (its range ended at
  100000), folded the 24-bit addresses on 3FFFFF, never looked at what had been written, and read the SR as
  TLCS900_SR. Sent back with those, its first answer was right; two of its "failures" were the check's (a path
  without `.exe`, the BIOS read at F279E). By hand: the I/O C0-FF read past its 64-byte copy, the save area's
  values, the bitmaps' size, the addresses masked to 24 bits, and the BIOS's writes (set or kept, the registers).
  Its review of the diff went through every line calling it a defect and then clearing it, until it was cut; asked
  to think first and give only conclusions, it found one: with no hand-over the file compared the power-on copies
  with zeros (now it says `handover none` and stops there).

## What the eleventh round found (the BIOS's boot in C, 27-11-2026)

- **`ngp_bios_boot`** (console-decomp `ngp/bios.h`, `src/bios.c`): the writes that leave the console as the BIOS
  leaves it for the cartridge, through the host's write (the board's `ngp_write8` in a game), and the CPU's
  registers. The TMP95C061's registers (58 on the first boot, 38 at the restart), the I/O (B2-BC, and 090-09B on
  the first boot), the K2GE (450 or 456 writes: the window, the scrolls, the mono palettes at 8100-8118, the colour
  palettes at 8200-837F cleared but their colour 0, 8380-83FF's grey ramp eight times, the LED, the colour mode
  behind its lock at 87F0), 32 of the BIOS's variables in the work RAM, the cartridge's entry it keeps at 6C00 and
  the 18 RAM vectors at 6FB8, all FF23DF (a RETI). The host gives the frames since the last battery reading (6C18),
  the language (6F87) and, on the first boot, the date's bytes at 091-097.
- **Two paths, as MAME starts the BIOS**: from its reset vector when the NVRAM was not loaded, and at FF1800 when it
  was (ngp.cpp's machine_reset). The first sets 40 registers the restart does not: the ports (001-01F, 02C-02F), the
  clock (090-09B), the T6W28's A0 and A1, and the K2GE's 810D-810F and 8115-8117; at the restart they are as the
  reset or the NVRAM left them. Every register both paths write has the same last value in both.
- **What it leaves out**: the BIOS's writes to the sound side's ports (A0 and A1, FF on the first boot, and BA, the
  Z80's NMI), whose effect is the sound chips' state, not a byte the program reads; and the bytes the BIOS changed
  that the program never reads before writing them (1553 of the RAM and 3279 of the K2GE in the zone, 1832 and 4271
  in the setup: its logo, its stack, its own variables). **B8 and B9 at AA are the sound chip off and the Z80
  stopped** (ngp.cpp: 55 on, AA off; hardware.md said "on", now fixed); 0BC is FC, the byte the BIOS's Z80 driver
  answered after the BIOS's last write there (03).
- **`ngpref --boot FILE`** (boot.hxx): at the hand-over, the boot in C runs with what the host gives taken from the
  BIOS's run, and its writes are put in place of what the BIOS left: the work RAM and the I/O from their power-on
  copies, the K2GE's 16 KB from its reset (`ngp_k2ge_reset`; its status at 010, the chip's timing, kept; MAME's
  memory replaced with `nv_load`, no write's side effects). The CPU's registers and the TMP95C061's own registers
  (its chip keeps running) are compared instead, with the hand-over's and with the BIOS's last writes; the time, the
  Z80 and the sound chips are kept. The file has an `unlike` line for each difference, and at the end of the run one
  for each byte the program read before writing that the BIOS had set and the boot did not write.
  **`--bus-hashes FILE`**: a hash a frame of every byte the TMP95C061 fetches, reads or writes, with its address.
- **The check**: `unlike 0` in both scenarios, and the pictures, the sound, the program's bus and the trace the same
  as without `--boot` in every frame of both. The state hashes differ from the hand-over on (frames 455-3000 of the
  zone), and so does the setup's NVRAM, for the bytes left out. Without `--boot` the hashes of the state, the picture
  and the sound, the trace and the NVRAM are the same as round `handover`'s (`build/runs/r11/`). Four mutants fail:
  6F83 left out (`unlike read`, and the bus from the hand-over, the sound and the picture later), the battery's
  count one more (`unlike ram`, the bus), the background colour 81 (`unlike k2ge`; the picture is the same) and XIZ
  one more (`unlike cpu`; the bus is the same): the comparison catches what the run does not show.
- **What this check does not reach**: the sound chips' state at the hand-over (the T6W28's registers after the
  BIOS's writes and its Z80 driver's, the Z80 stopped with that driver in its RAM) is kept, so a port must leave it
  as the BIOS does, or show it does not matter: step 7 checks it, the sound the same from power on. The CPU's
  registers are compared, not put in place: being the same, it is the same run.
- **The local worker** drafted `bios.c` from the lists of `--handover`, a table of the RAM's variables (what the
  BIOS's code does with each, which it had mapped from the 890 instructions the BIOS runs after the hand-over, and
  Claude checked in that code) and the names' sources, against a check that builds ngpref and runs both scenarios
  with `--boot` (it fails on the boot that writes nothing). Right at its second try. Its names were invented or
  copied (TFFCFR, COMMState on B3-B5, "REF" on 87F4, "LED Frame" on 87F2, 87F0's lock the other way round, T4MOD
  and T5MOD as the 8-bit timers and the serial channel, BEXCS as the A/D) and the RAM had no comments: sent back with
  the list, with the same check: right at its third try, every write the same; the lock's wording and a few long
  lines were fixed by hand.
  Its review of `boot.hxx` found nothing. The server elsewhere refused both requests the spill sent it (HTTP 400,
  invalid_request); the local worker answered them.

## What the twelfth round found (the scenarios, first part, 27-11-2026)

- **The measure**: `tools/listing_coverage.py` counts the instructions of AS's listing of the disassembly
  (`build/asm/Main.lst`, whose labels are the original's addresses) that ngpref's traces ran: 49979 instructions
  (151621 bytes) in 200000-3FFFFF, the 46 the macro INS3 writes as bytes among them; every address the scenarios
  run in the cartridge is an instruction's start in the listing. `--never` writes the stretches no scenario ran,
  under their label; `--labels` each label's instructions run and in all.
- **The debug mode is the development hardware**: the header's byte at 20001F at FF (the start address's high
  byte) is tested in 21 places. Proposed by Claude and chosen by Sebas: patch that byte for the debug menu's
  scenario. It does not work on a console: with it the entry sets XSP and `User_Shutdown`, and the save routine
  (sub_2375FA) calls SWI 1 with F0h after VECT_FLASHWRITE, a call of the development BIOS; the console's table at
  FFFE00 has no entry there, the call jumps to 000000 and the BIOS turns the console off (frame 461, the boot's
  first save). So the cartridge stays as it is, and the SEGA screen's object is sent to the debug menu by its
  routine, which `poke 499C DB` turns from 23AFBB (waiting for A, B or Option) to 23AFDB, the debug test's branch
  (`LD XWA, LoadDebugMenu`), the option offered beside the patch. The FF side of the byte's 21 tests never runs.
- **The debug menu**: BEGINNING and CONTINUE, the level select of the 17 levels (the 12 acts, Last Utopia, Chaotic
  Space, the special stage, two test stages); GO TO ROOM, the rooms; DIRECTION, the endings, the continue screen
  and the opening; DEBUG OPTION, the debug display, the boxes, MUTEKI and ALL_CLEAR; SOUND TEST. **Test Stage 2
  stops the console**: an object of its start runs from 232AAE, in the data, to an undefined opcode at 232AB2 and
  SWI 2, the BIOS's power off (frame 859): it is left out of the scenarios. DIRECTION's TITLE_LOGO, and A on the
  title OPENING ends in, leave the screen black with no way out (the title logo's wait).
- **Reaching a point of an act**: the star post's variables (67D4-67DB: place, number, second parameter) poked as
  if it had been touched, and the player's Y under 64 for 4 frames: Y counts up from the level's bottom and
  `CheckDeathPit` kills under 64, so the player loses a life and starts again there with the camera and the
  objects as after a star post. Moving the player alone leaves the camera behind (he dies and starts again at the
  act's start); a poke of Y in one frame is lost when the frame lags (the main loop writes its own copy back).
  The places come from the object layouts (`level/*_Objects.bin`), where an object's ID is stored plus one: 0E
  the star posts (0D), 0F the signpost (0E), 10 the capsule (0F), 12 the boss (11).
- **The scenarios** (`tests/controls`, all from the console set up but `setup.txt`): `attract` (nothing pressed,
  the two demos: Neo South Island and Cosmic Casino act 1); `debug_menu` (DEBUG OPTION, SOUND TEST, act 1-1 with
  the debug display); `direction` (both endings with their credits, the continue screen, the opening); `zone1` to
  `zone6` (each zone's act 1 started, a star post before the signpost, the tally, act 2 started, a star post before
  the boss, the arena; in Aquatic Relics the boss takes every life: game over); `posts_1-1` to `posts_6-2` (every
  star post of the 11 acts that have them, 400 frames from each); `last_utopia`, `chaotic_space`,
  `special_stage`, `test_stage1`; and the two before. Two runs of three of them give the same hashes and trace,
  and in all 26 the runtime's K2GE, T6W28, TMP95C061 and mix differ from MAME's in nothing.
- **The share run**: 25210 of the 49979 instructions (50.44%; the two scenarios before, 11.39%); each zone
  15.9-19.9%, each act's star posts 15.0-18.7%, the attract 17.5%. 3458 stretches never run (24769
  instructions). The largest, by the named label they are under: the objects of the acts' middles the star posts
  skip (Secret Plant's bullets, Chopper, Spiny, Slicer, Nebula, Balkiry, Coconuts, Cosmic Casino's bumpers, Aquatic
  Relics' platforms, Gigantic Angel's switches); the bosses not started (Aerobase's, Boss4_Load, none; Cosmic
  Casino's, Boss2_Load, 154 of 444) and the later phases of the others (none is beaten); the rooms of GO TO ROOM:
  the puzzle (ShowPuzzleGame, GetPuzzleMask, GetPuzzleOpts, 0 of 2455), the time trial (TimeTr_ShowZone), the duel
  by link (InitDuelMode, ShowLnkDiscnScr), the options; Super Sonic (SonicTurnSuper), the zone's picture
  (ShowZoneImage), the invincibility's music, the save's error screens and the development hardware's paths.
- **The local worker** drafted `listing_coverage.py` from a spec with an example and a check that ran it on that
  example and on a second listing it did not see (INS3, continuation lines, more than ten of a list). The check
  failed every round: its listing had lost the space that ends a line of bytes, which the prompt's example and
  the real listing keep; fixed, the second and third drafts pass. By hand: tabs, one function for a trace's line
  and the union's, INS3's length without a search. It mapped the six menu screens (DEBUG OPTION, SOUND TEST,
  DIRECTION, the title and level select, the rooms, the options), each right at the first try; for the options the
  range given held none of its code, and it said so instead of making it up.

## What the thirteenth round found (the TLCS-900/H decoder and the scenarios, second part, 27-11-2026)

- **The decoder** (console-decomp `tlcs900/disassembler.py`, step 5): MAME's dasm900 ported to Python on its own
  tables (`tlcs900/tables.py`, written from dasm900.cpp and tmp95c061.cpp by a script, entry for entry: the 15
  opcode tables, the register names, the conditions, the TMP95C061's names). Its text and length are MAME's at
  every offset of the cartridge (2 MB at 200000), of the BIOS (64 KB at FF0000) and of an image of every opcode of
  every table after each form that leads to it (no prefix; 80-BF with and without a displacement; C0-F5 in each
  addressing mode, the mode 3 codes 00, 01, 02, 03, 07, 13 and two undefined; C8-EF and C7, D7, E7), every register
  code after each form that reads one and every value of each operand MAME names, with no names and with the
  TMP95C061's: `ngp/reference/compare_tlcs900_with_mame.py` runs MAME's own (`oracle_tlcs900`, built by
  reference.cmake) and finds 0 differences in 6.3 million offsets. MAME's text keeps its quirks (a 32-bit immediate
  as the first operand has no space; the PC-relative form's address is not masked to 24 bits; an 8- or 16-bit
  immediate below 80h prints as the TMP95C061's register of that address). On top of it each instruction carries
  its operands as the core computes them (900tbl.hxx op_80-op_F0: the displacement after 88-BF is signed, MAME
  prints it unsigned; (-xrr) and (xrr+) step by 1 << (code & 3)), its prefix, opcode and width, and its flow (JR,
  JRL, JP with a condition: T a jump, F never taken, the others a branch; RET cc likewise; SWI a call with no
  fixed target). Against AS's listing, all 49979 instructions of the cartridge have the decoder's length, and none
  decodes as db.
- **Where the core and dasm900 part**: the core's op_88 (900tbl.hxx, shared by the 900/H) takes its second byte's
  entry from s_mnemonic_80, not s_mnemonic_88 (dasm900 reads mnemonic_88; for A8 both read A0's): they differ in
  the 8 entries 10-17, LDI to CPDR; and F7, LDX, is 6 bytes in the core (op_LDX reads 5 more) and 1 in dasm900.
  The program has no 88-8F instruction on those entries and no F7 at an instruction's start; the translator (step
  7) takes the core's reading.
- **The objects of the acts** (`tools/object_scenarios.py`): the object layouts read from the cartridge (LvlObjList at
  39F796 in the listing: per level the number of X and Y screens, a table of 16-bit offsets, each screen's list of a
  flag slot, a count and 10-byte entries: the number held, a parameter, X, Y and four bytes; the game's
  LoadObjects), 1793 objects in the 13 levels; `write` makes `objects_1-1` to `objects_6-2`, one point per kind of
  object of each act in order of X, each reached by the star post's variables and the pit 80 pixels before it, then
  right, left, right and left around it with jumps (run right for 400 frames, the first try, crossed the signpost in
  Neo South Island act 1 at its eleventh point and played the rest in act 2). An object's ID there is its index in
  ObjectPtrList, as Valley Bell's Objects.txt; the disassembly's labels number from one (obj0E_LampPost is ID 0D).
  Beyond round 12 they run 2523 instructions in 111 regions (Obj28, Obj64, Obj36, Obj1E, Obj2E, Obj4A, Cosmic
  Casino's boss started, Aerobase's path moves...).
- **The rooms** (GO TO ROOM opens the game's ROOM SELECT: TRIAL, DUEL, PUZZLE, GAME OPTION, EXIT): `rooms_trial`
  (the name asked once, TIME TRIAL and ADVANCED, the act select and its times, the pit in a trial: TRY AGAIN? CHANGE
  ACT? QUIT, each taken; RANKING: 2161 instructions beyond round 12), `rooms_options` (900), `rooms_duel` (JUST A
  MOMENT, then LINK WAS DISCONNECTED. TURN OFF & RETRY LINK, which only the power leaves: 427), `rooms_puzzle` (947:
  PUZZLE INITIALIZE with the debug option ALL_CLEAR on fills the puzzle memory, 6AEA, with 99, 100, ...:
  InitPuzzleMem; BUILD and VIEW PUZZLE). Only act 1-1 is open to the trials until an act is cleared, and TRY AGAIN
  starts the act over whatever the star post's variables say. `trial_end` reaches the signpost: the player and the
  camera put 56 pixels before it in one go (671A/671E; the camera at 5056/5058, its copy at 5060/5062 and plane 2's
  at 506C/506E and 5076/5078: the player's X less 48, Y less 75), with MUTEKI; pushed by X alone he goes into the
  ground and dies, and with the ground speed (6720) poked he sticks in a valley. SONIC GOT THROUGH, RANK UP, the TOP 5
  with the new time (2803 beyond round 12). `rooms_ranking`: RANKING's TIME TRIAL and ADVANCED tables (BEST TIME,
  YOUR BEST), DATA INITIALIZE and DATA RESET (1900).
- **The special stage from an act** (`special_ring`): its ring (object 10) shows behind the signpost only with 50
  rings or more (CanShowSSRing compares the ring counter, 67A8, with 50); the rings poked, the star post's place
  before the signpost, a run right with jumps: the ring is taken, SetSpcStageWarp, the special stage, its tally and
  act 2 (83 instructions beyond round 12).
- **The bosses**: each counts the hits it takes at its object's +39h, set by SetBossHits from Opts_BossHitCnt (8 in
  normal, 6 in easy), decremented when Coll_AtkByPlr finds the player's attack box on it; Knuckles at +3Ah; Chaotic
  Space's boss in byte_6792, a rocket a hit. With MUTEKI (67C0) and the player jumping right and left, Neo South
  Island's boss is beaten by play, Cosmic Casino's and Knuckles take one hit; Secret Plant's and Gigantic Angel's
  stay above the jumps' reach, and their count poked to 1 changes nothing. So each boss's object, found in a RAM dump
  of its fight (the routine at +00 in its code and the count at +39h: Secret Plant's at 41E2, Cosmic Casino's 43F6,
  Knuckles 4442, Aerobase's 4312, Gigantic Angel's 427A, Last Utopia's 414A), has its routine poked, four bytes in one
  frame, to where it goes on when the count runs out (loc_3A1BF5, loc_3A24A8, loc_3A303E, loc_3A3984, loc_3A4735;
  Knuckles' count to 0 and his routine to his hit's, loc_3D2172): the state the last hit leaves, but for that hit's
  sound and flash. The capsules wait at loc_3DCF3D for the button (sub_39D09B); their routine poked to 3DCFD3 opens
  them. Every boss explodes, every act 2 ends (`boss_1-2` to `boss_6-2`, `boss_5-2_end`; `boss_5-2` and `boss_lu`
  the fights): the tally and the next zone, Knuckles' scene with Eggman before Sky Chase. Aquatic Relics' arena is
  reached from its star post 3: from 250 pixels before the boss the player falls to the pit every time, and the air
  is poked. `true_ending`: the six emeralds (6A64 3F) and the boss's seventh (byte_68E2 bit 1) poked once the boss
  has loaded, its defeat: SONIC GOT THROUGH FINAL, Super Sonic (SonicTurnSuper), Chaotic Space; byte_6792 poked to 1
  and the rings kept, a rocket broken ends it (sub_39E9BF's Chaotic Space branch) and the good ending's credits run.
- **The share run**: 36803 of the 49979 instructions (73.64%; round 12 50.44%), 111593 of 151621 bytes, in 54
  scenarios; 2078 stretches never run (13176 instructions). Each `objects_*` 15.9-21.1%, the rooms 5.6-17.0%, the
  bosses 15.5-19.8%, `true_ending` 22.3%. Eight of the new scenarios run twice give the same hashes and trace, and in
  all 54 the runtime's K2GE, T6W28, TMP95C061 and mix differ from MAME's in nothing.
- **What never runs** (`build/runs/r13/never2.txt`, 2078 stretches; `regions2.txt` by named label), the largest
  regions, described by the local worker from the disassembly and checked against the labels and strings they
  cite: the name entry's other paths (sub_3DB87D, 380 of 1514); the sound test's other songs and groups (sub_3E54D9,
  343 of 919); the trials' act select in its other unlock states (GetPuzzleOpts, 500 of 1027); the zone select
  (ShowZoneImage, 78 of 531); the link's screens (LINK READY and QUIT GAME under Obj3F_Load, 125 of 352; the TOP 5
  UPDATE by link, sub_3DE61F, 7 of 282; the duel's act menu, sub_3D6365, 59 of 213, and its act's end, sub_3E1597,
  6 of 196), which need a second console; Nebula's ring arcs (Obj65_Load, 73 of 404); the background planes' scroll
  copy (sub_23E9A1, 3 of 285); the title menu (CopyPalTileSet, 35 of 187); the puzzle's game (ShowPuzzleGame, 147 of
  269). The rest are stretches of a few instructions in code that runs: the other side of a test.
- **The local worker** drafted the decoder from a spec with the API, the rules of the structured fields and a check
  (28 cases of fields, then MAME's text at every offset of the opcode image and the BIOS): the first try wrote MAME's
  two operand switches twice and looped; told to write one operand function called twice, its third round passed
  every field but two, which were the check's own (a 16-bit immediate written with one byte), and the full
  comparison then found one slip, the (n) and (nn) forms' names at the operation's width, fixed by hand (2 lines):
  0 differences. It drafted `object_scenarios.py` (3 rounds failing: the default paths from the script's folder,
  the listing's label after several spaces; the regex fixed by hand, the comments' wrap rewritten), mapped the rooms
  (its first answer, sent to the server elsewhere by the spill, was all thinking and cut; again with no thinking,
  right) and InitPuzzleMem (right but for one fact: ALL_CLEAR writes 99, 100, ..., not 99h), reviewed the new tools
  (its one finding, data_buffer given the size less one, is the stub's mask: no defect) and described the 20 largest
  gaps (8 of them again after the server's context overflowed, HTTP 500, while a stopped batch's requests still held
  it; one gave zones of other games' names). The batch that looked for each boss's hit count was stopped once
  SetBossHits was read; Chaotic Space's boss (byte_6792, a rocket a hit, the explosion at loc_3D2DDE) it found right.
  In all, this session: 560643 tokens consumed, 396983 effective, 27 of 31 pieces right at the first try.

## What the fourteenth round found (every byte of the cartridge, the symbols and the binary files, 28-11-2026)

- **Every byte is a line of the disassembly** (`tools/listing_map.py`): the numbered lines of AS's listing that
  place bytes in 200000-3FFFFF, each as long as from its address to the next numbered line's (AS shows none of
  INS3's bytes, 46 lines, nor a binclude's, and two of those are empty: `1-1_ObjParams.bin`, `7_ObjParams.bin`),
  cover the cartridge with no gap and no overlap: 49979 instructions (151621 bytes), 23447 lines of data (137601)
  and 2942 binary files (1807930). Its check, apart from the tool: each row's crc32 is the assembled image's
  (`build/asm/built.npc`) bytes at its place, each binclude file is those bytes, and every label of AS's symbol
  table in the cartridge is in `symbols.txt` at its address. Against the player's dump (`--rom`), 5 rows differ
  outside the save area, the 5 `LD (mem),(mem)` of the first round (24 bytes, AS's other encoding), and 858 rows in
  it, 5950 bytes: the disassembly's default save (`word_3F8000`, `word_3FA000`), where the erased dump has FF.
- **`symbols.txt`**: 1067 functions (IDA's subroutine headers), 5272 code labels, 5130 data labels, and the
  disassembly's 406 definitions by the IDA segment each is in (the `; end of 'NAME'` that closes it): 38 registers
  (CPUREG, 00-FF: the TMP95C061's and the console's ports), 278 of the game's work RAM (WORK_RAM), 29 of the BIOS's
  (BIOS_RAM, 6C00-6FFF), 3 of the Z80's RAM, 32 of the K2GE's registers and palettes (VREGS), 3 of its memory
  (VRAM), and 23 values outside any segment (the macros' files: an object's field offsets, the scripts' operators
  `asOp*`, the special stage's tube kinds), which a class by value had taken for registers. The comments are Valley
  Bell's (the full-line comments at the first column above a label, and the label line's own): 90 symbols have
  one; IDA's (references, segment lines, the commented-out `org`) are left out. The types and sizes of the RAM's
  names are step 7's, where the code reads them.
- **`assets.txt` and `tools/extract_assets.py`**: the 2942 binary files (address, size, path, label), cut from the
  player's dump into `assets/` (ignored by git): 299 tile sets as PNG (19254 tiles: a count, then 16 bytes a tile,
  the K2GE's 2-bit pixels, 16 tiles a row), 542 tile maps as text (width, height, the offset the game ignores, the
  entries), the rest raw (1871 sprites, `.spr`, and 230 `.bin`: the levels' blocks, collision, objects and
  palettes, the sound driver and its songs, the SEGA voice, the fonts). `--check` builds every file back from the
  PNG, the text or the raw copy: 0 failures, each the dump's bytes and the disassembly's file (but the save area).
  Its check (`.cranker/r14/check_extract_assets.py`) decodes the PNGs and maps with its own code, and makes
  `--check` fail on one value changed in a picture, a map and a raw file.
- **What is left of step 6**: the editable forms of the sprites (`.spr`: a count of tiles, then their places in
  `sprites/Tiles.bin`), the levels' `.bin` (blocks, collision, object layouts: `tools/object_scenarios.py` reads
  them already), the palettes (`PalCollection`), the sound (the songs' sequences, the SEGA voice as WAV) and the
  data the listing holds as `db`/`dw` (the animation and special stage scripts, the tables), each with its
  `--check`; then the RAM's names with their types.
- **The local worker** drafted both tools from a spec and a check. `listing_map.py`: the first draft took the
  rows' lengths from the bytes shown, my spec's fault (it said nothing of the empty binclude files nor that the
  length is always the next line's address); sent again with those rules, its third round passed but for the
  definitions' names (read from the bytes field), a comment rule (indented XREF lines tested after stripping) and
  two IDA lines to leave out, fixed by hand (8 lines), and my check's own two slips (`binclude\t"`, a comment of
  two lines). The class of the definitions by IDA's segment was mine. `extract_assets.py`: its first two rounds
  failed on my check, which ran the draft outside `tools/` (no `core/` beside it); the third laid a row of tiles as
  a list of lists; sent again with the layout written out, right at its second round. Its review of
  `listing_map.py` found the stale header and dates; its other 13 points were not defects (the check covers them).
  In all: 230316 tokens consumed, 48808 effective, 2 of 5 pieces right by the second try.

## What the fifteenth round found (the sprites, palettes, levels and the SEGA voice in editable forms, 28-11-2026)

- **The sprites** (`.spr`, read by `CopySprites`): a u16 count of tiles (the game takes its low byte, and skips
  a sprite that would pass 64 tiles in the frame), then 4-byte entries, a tile id and its signed X and Y, or
  8-byte columns, `FFFF`, a u16 whose low byte is the column's height in tiles (its high byte is 0 in every
  file and unused), the first tile id and its X and Y, the next tiles going down 8 pixels each. The entries
  are read until the count runs out, and in all 1871 files they end exactly at the file's end (5522 tiles,
  3191 columns, 18 sprites with no tiles). A tile id is the index of a 16-byte tile in `sprites/Tiles.bin`
  (`SpriteTiles`, 10916 tiles; `CopySprToVDP` copies tile id * 16 from it to the K2GE's tile 1BF on), every id
  inside it. The text (`sprites/PATH.txt`) is `tiles N`, then `tile TTTT X Y` and `column TTTT X Y C`, a
  `bytes` line for whatever does not fit an entry (none in the cartridge). Beside it a picture of the sprite
  drawn from `Tiles.bin` (1853, not read back), the first entry on top, its origin written as a comment.
- **The palettes**: `PalCollection` (23C748-23DF48, up to `PalBlendLUT`) is 1024 palette lines of 3 colours
  (0BGR), one line a palette ID (`LoadPaletteLine`: ID * 6); a level's `PalsPlane1/2.bin` is the list of IDs
  `LoadLevelPal` gives each plane's palette lines, from line 10h (plane 1) or 20h (plane 2), up to an `FFFF`.
  Both are words in text, with each line's ID or number as a comment (`palettes/PalCollection.txt`, the only
  form taken from the listing's data, its range from `symbols.txt`).
- **The levels**: the header (`LvlHdr_*`, 34 bytes: SizeX and SizeY in blocks, the ring count, then 7
  pointers) gives each block layout's width; `BlkPlane1/2.bin` are SizeX * SizeY block words in every level.
  `BlkTileMap.bin` is 16 tile map words a 32x32 block; `Coll.bin` a collision value a level tile (the index
  of 2 lines of 10 bytes in `CollisionData`, `TileID2CollVal`), up to an `FFFF` that also counts the tiles
  `LoadLevelTiles` copies from `TileData.bin`. These, the plane palette lists and the hidden Sonic screen's
  map (20 a row) are lines of hex words (`words/PATH.txt`, 63 files). `Objects.bin` (`LoadObjects`): the size
  in screens, an offset a screen (row by row), then each screen's list (slot in `LvlObjFlags`, count, 10-byte
  entries: id + 1, param, x, y, 4 bytes); in all 13 levels the lists follow each other in the table's order of
  offsets with no gap and no screen sharing one, so the text (`objects/PATH.txt`: `cell X Y slot S` and its
  `obj` lines) lays them out again from its order. The tile data with no count (`TileData.bin`, `Tiles.bin`,
  `art/*_Tiles.bin`, 13 files) are PNGs as the tile sets are.
- **The SEGA voice**: `WAVE_OUT` runs timer 2 on T1 (the clock / 128, 48000 Hz) with TREG2 6, 8000 Hz; the
  13024 bytes of `SegaSound.bin` are a WAV of 8-bit unsigned mono at that rate (`sound/PATH.wav`).
- **`--check`**: 0 failures, every form built back to the dump's bytes: 312 tile sets, 542 maps, 1871 sprites,
  63 word files, 13 object layouts, 1 WAV, 1 listing range. A form that is missing is a failure: whether a file
  fits its form is decided from the dump's bytes, not from what is on disk. Its check
  (`.cranker/r15/check_extract_assets.py`) counts each form, decodes the palette lines, a block layout's width,
  the voice and a tile of `Tiles.bin` itself, and makes `--check` fail on one value changed in a sprite, a block
  tile map, an object layout, `PalCollection`, a palette list, a headerless tile set and the WAV, and on a
  sprite's and an object layout's text deleted.
- **Still raw: 140 files.** The sound (127: the Z80 driver, 36 songs `bgm20-43`, 90 effects `se80-D9`), whose
  sequences' format is the driver's, Z80 code to read first; and `ObjParams.bin` (13, 7 of them with bytes,
  1380 in all: the paths of the scripted objects, tubes and ramps), which no label reaches: the objects that
  read it take its address from code, to be found in step 7. Besides them, of step 6: the listing's other
  `db`/`dw` data (the animation and special stage scripts, `CollisionData`, the tables), and the RAM's types.
- **The local worker** drafted the four forms (`tools/forms/`: sprite, words, objects, wav) from a spec with
  exact examples and a check of mine (`.cranker/r15/check_forms.py`: the examples, the inputs to refuse, every
  real file built back). Words right at the first try, the WAV at the first and the sprite at its second; the
  objects failed three rounds reading `cell X Y slot S` as four tokens, and were right at the second try of
  the batch that said it is five. Two drafts passed a check that was too weak: the sprite's text refused a
  hand edit (it converted its result back and compared it with the lines given), the WAV refused a last odd
  chunk with no pad and was full of its own reasoning as comments; the check then tested both, and they were
  sent again with the rule. The integration in `extract_assets.py` and the check of it were mine; the worker's
  review of its diff found no defect. In all: 119041 tokens consumed, 66739 effective, 6 of 8 pieces right by
  the second try.
- **Sonic Pocket Redux** (github.com/pastamania/sonicpocketredux, on GLITCHKISS/Sonic-Pocket, seen 28-11-2026
  at Sebas's request): a static recompiler of the same cartridge to C++ (each instruction calls the
  interpreter's handler of MAME's core; the code is generated at build time from the player's dump), on a
  machine with an HLE BIOS after Mednafen's, checked against BizHawk's RAM (1077 of 1198 frames) and against its
  own interpreter in lockstep (1200 frames of the attract). Its own code has no license (its NOTICE covers
  only MAME's files), so nothing of it is taken; its notes (`docs/notes/`: sprites, level map, collision,
  camera, player, the task scheduler) are facts to read in step 7, with the RAM's types. One claim to settle
  against the hardware, not against MAME: it follows Mednafen's timers (T1 every 256 cycles, not 128; the Z80
  interrupted at every timer 3 match), and says MAME's rising edge plays the music at half tempo. If so, the
  reference's sound (step 3) and the voice's rate here (8000 Hz from MAME's T1) would be MAME's error, not the
  console's.
- **The timers, MAME's against Mednafen's (settled 28-11-2026, as far as the sources go): for this game they give
  the same rates, and nothing measured on a console was found to say if both are right.** The game puts only
  timers 2 and 3 on T1 (timer 0 is on TI0, the H-blank; T01MOD is only ever written 00). Timer 3 is the Z80's tick:
  `RefreshZ80Timer` sets T23MOD's timer 3 to T1, TFFCR's bits 7-4 to B (TFF3 cleared, inverted at every timer 3
  match), TREG3 = 2000 * 1000 / 20480 rounded = 98. Timer 2 is the voice's (TREG2 6).
  - MAME 0.289 (our reference and the runtime): T1 every 128 clocks of 6.144 MHz (`>> 7`), the Z80's IRQ at
    TO3's rising edge (`ngp.cpp`, `tlcs900_porta`), so every 2 matches: 2 * 98 * 128 = 25088 clocks, 244.9 Hz.
    The voice at 6144000 / 128 / 6 = 8000 Hz; `ngpref`'s WAV of the attract has it 1.6281 s long (9.2045-10.8326 s),
    13024 bytes at 8000 Hz.
  - Mednafen (`src/ngp/interrupt.cpp`, NeoPop's, read in libretro's mirror of mednafen-git and beetle-ngp): its
    ticks are MAME's clocks (515 a line, a NOP 2 in both), T1 every 256 (`TIMER_T1_RATE`, 8 * 32), `Z80_irq()` at
    every timer 3 match with no flip-flop: 98 * 256 = 25088, the same 244.9 Hz. Timer 2 alone counts at
    `TIMER_T1_RATE / 2` ("Kludge :("), 128, so the voice is 8000 Hz there too. Read as a hint, not a fact: NeoPop's
    T1 is half the console's, the kludge mends timer 2, and the every-match IRQ makes up for the TFF3 it leaves
    out on timer 3.
  - Sonic Pocket Redux's half tempo: its `docs/recomp-plan.md` sets "T1 = 256 cycles, not MAME's newer databook
    rates, because they match the reference captures" (BizHawk's, which is Mednafen's core), and says MAME's rising
    edge would play the music at half tempo. That is true only of its own T1 at 256 with MAME's edge, or against
    MAME's "databook rates": PR 16204 (commit e241f2d, 20-09-2026) moved the taps to phiT1 = fc/8 (`>> 3`), PR
    16255 (25-09-2026) put back `>> 7` because the timers ran 16 times fast and "garbled ngp/ngpc music";
    MAME's master has `PRESCALE_T1 = 7`. Redux cites no recording of a console.
  - The datasheet (TMP95C061, Toshiba, archive.org's copy, pages 71-73 and the PWM examples): phiT1 = 8/fc
    ("phiT1 = 0.32 us (at 25MHz)"), 1 state = 2/fc. At the NGPC's 6.144 MHz that is 768 kHz, 16 times MAME's
    T1 and 32 times Mednafen's: the voice at 128 kHz, the Z80's tick at 3.9 kHz. It does not fit the console (the
    NGPC's TLCS-900/H is SNK's own chip, not a TMP95C061, and its prescaler's clock is not in the datasheet), so the
    datasheet settles nothing here. NgpCraft's page (tixul.github.io, "fc = 384 KHz fixed", T1 = fc/8 = 20.83 us)
    says 48 kHz but gives no source, and its timer 3 example is this game's own `WA * 1000 / 20480`.
  - What points to T1 at 128 clocks (48 kHz), not 256: Mednafen's kludge; the voice, 8-bit at TREG2 6, natural at
    8000 Hz; and the game's own formula, a count of 20.48 us (128 clocks are 20.83 us, 256 are 41.67 us).
    What is left open: the same formula reads as "an IRQ every 2000 us", that is at every match (498 Hz), which
    on a console with T1 at 48 kHz would be twice the tempo of both emulators. Only a recording of a console
    settles it: the SEGA voice 1.63 s long (T1 at 128 on timer 2; 3.26 s at 256), and a song's loop in seconds
    against `ngpref`'s (the same, or half, for the Z80's tick).
  - If MAME is wrong: at T1 = 256 everywhere, `SEGA_VOICE_RATE` in `tools/extract_assets.py` becomes 4000 and the
    music in `ngpref` and the runtime halves with MAME's edge; at the Z80 interrupted at every match, the music
    doubles and the voice stays. Either is a change to the reference (MAME's `tmp95c061.cpp` or `ngp.cpp`) and to
    the runtime's `handle_timers` or its TO3 together, and the sound's step 3 checks run again; the hashes of the
    picture and the trace would change as well, since the game waits on the Z80 (`WaitForZ80Tick`, `Z80Int`).
    Nothing is changed until a recording says so.

## What the sixteenth round found (the scripts and tables of the listing, and the paths, in editable forms, 28-11-2026)

- **The animation scripts** (`DoAnimScript`, its jump table `AniScriptJmpTbl`): 15 commands, an opcode and its
  operands (`_aniInc.asm`'s macros are the format, every one checked against its handler): `asEnd`, the sprite
  commands (`asSpriteWait`, `asPosSprite`, `asSpriteFlag`: a sprite is the low word of its address, read by
  `CopySprites` at 200000h + that word, since `IZ` takes the low word of `SpriteCollectn`), `asJump`, `asCall` and
  `asCondJump` (24-bit addresses; the condition one of 10 operators, `GT` to `NE`, a jump table of 4-byte pairs),
  `asWait`, the writes of 1, 2 and 4 bytes to the object (`asWriteLong` to `objBdyBox`/`objAtkBox` gives the hit
  boxes), `asPlaySound`, `asPlrSprite`, `asPalette`, and `asFrameIndex`, followed by as many entries as its count:
  6-byte `asPosSprite` or, when the first is an `asSpriteFlag`, 4-byte ones (the handler takes the size from the
  first entry's opcode). An `asEnd` or `asJump` ends what the script can reach: the bytes after one, up to the
  next label, are not commands (one `AniScr_3DEDDA` ends in a hit box list with no label, the others in the
  `FF` of an alignment).
- **The hit box lists** (`CheckCollision`, `GetHitBoxCoords`): boxes of 4 bytes (X, Y signed, width and height),
  the first always a box, the rest up to `8080h`; a list may run on into the next label (`HbAtk_3D1828` into
  `HbBdy_3D182C`), and a label may hold two (`HbBdy_3E08A6`). `Spikes_AtkBox`/`Spikes_BdyBox` are tables of
  pointers to the 16 lists `Spikes_AB*`/`Spikes_BB*`, not lists.
- **The special stage scripts** (`DoSpcStgScript`, `SSCmdTable`): 13 commands of 2 or 4 bytes (`_spcStgInc.asm`)
  and `ssInit` (`FF`, read before the table); `ssEnd` and `ssReturn` have a second byte the handler never reads
  (00 in every one). The test stage's script holds jumps one after the other, a menu the debug code jumps into,
  so here no command ends the section.
- **Boss 6's scripts** (`DoBoss6Script`, `DoBoss6sScript`, `_aniInc_Boss6.asm`): a byte below 80h is a step (its
  delay and 2 bytes in the boss's script, 2 bytes in all in the spin's), the others commands: in the boss's
  `F4` a sound, `F5`, `F6` and its byte, `FC`, `FD`, any other the end; in the spin's `F5` a sound, `F6` the attack
  box, `FE` a jump (taken unless the object's bit 6 says not), `FF` the end.
- **The tables**: an object's definition (`Object`, read by `InitializeObj` through `ObjectPtrList`, 122 of them:
  its program, script, palette ID and flags, then the bytes its own code reads), `CollisionData` (56
  `CollisonDef` lines, 2 a collision value, `TileID2CollVal`), `LevelTable` (17 `LevelStruct`) and the 13 level
  headers (`LevelHeader`, plain data in the listing).
- **The form** (`tools/forms/script.py`, `scripts/LABEL.txt`): one text a run of consecutive labels of these
  kinds, a section a label (`script NAME`, `hitbox`, `spcstg`, `boss6`, `boss6spin`, `object`, `collision`,
  `level`, `lvlhdr`), then a command a line by the macro's name, its operands by name where they have one: the
  object's field (`objBdyBox`...), the operator, the tube's direction, a sprite by its `.spr` file of
  `assets.txt`, an address by its label of `symbols.txt` (a section's own name first), else in hex. The bytes
  no command reads are `bytes` lines. A text builds back from its own labels' places, so a command added or
  removed moves the labels after it and the jumps to them follow. Which label is which kind is decided from its
  name (Valley Bell's prefixes) and, for the objects, from `ObjectPtrList`'s pointers in the dump; the probe of the
  round (`.cranker/r16/probe_anim.py`, `probe_ss.py`) found the commands' places the same as the listing's macros
  in every label but the three above.
- **The paths** (`ObjParams.bin`, read by `GetPathData` through the object's layout entry: its last 4 bytes are
  the path's address and the direction it is entered in, bit 7 to read it backwards): points of two words (X, Y),
  each path between two `0, 0` points; the 7 files with bytes are words 2 a line now.
- **`--check`**: 0 failures: 312 tile sets, 542 maps, 1871 sprites, 76 word files (63 and the 13 `ObjParams`, 6
  of them empty), 13 object layouts, 1 WAV, `PalCollection`, 151 runs of script and table labels (932 labels:
  541 scripts, 209 hit box lists, 32 special stage, 11 and 2 of boss 6, 122 objects, `CollisionData`,
  `LevelTable`, 13 level headers), 127 raw. Its check (`.cranker/r16/check_extract_assets.py`) also reads the first runs with its own
  reading and makes `--check` fail on one value changed in a section of each kind, a jump's line dropped and a
  script's text deleted.
- **Still raw**: of the binary files, the sound's 127 (the Z80 driver, 36 songs, 90 effects; its sequences' format
  is the driver's, Z80 code not read yet). Of the listing's data (23447 rows, 137601 bytes, `cartridge_map.tsv`'s
  data rows), the forms hold 14527 rows, 30825 bytes; 8920 rows, 106776 bytes are left, the asm source their only
  form: 32768 of them the save area and the system's block (3F8000-3FFFFF, not the game's), then the pointer
  tables (`off_*`, 26040), words and bytes IDA left unnamed (`word_*` 22251 with the save area's, `byte_*`
  8383), the font's tiles (`Font_Tiles`, 6400), the sound's groups (`SndGrp_*`, 6908, and `SndDrv_InsData`), the
  texts (`Txt_*`, `asc_*`, the menus'), the 23 single hit boxes IDA typed `HitBoxDat2` (`stru_*`, reached from
  code and tables, not from a script), and tables like `Player_SprList`, `SineVals`, `PalBlendLUT`,
  `ObjectPtrList`, the puzzle's. Each needs its reader read; the pointer tables could be a form of labels.
- **The local worker** drafted the form (`tools/forms/script.py`) from a spec and a check of mine
  (`.cranker/r16/check_script.py`: the examples, the inputs to refuse, every real run of the cartridge against a
  parse of my own that follows the readers). The first try, with a table of the commands in prose, went round in
  a loop of `if op == N` and was stopped; sent again with the commands as a Python table to copy, its three
  rounds got closer (29, 29, 15 errors: the names never written or read, then the frame entries looked for 3
  bytes too far), and the last two slips were mine to fix (an entry line written with the section's kind as its
  keyword, the `asFrameIndex` line kept before its bytes), one line each. The tables, sent with that module, were
  right at its first round: my check's example had the collision line's longs in the wrong place, and the worker's
  three rounds all gave the right bytes against it. Its review of `extract_assets.py`'s diff found no defect. The
  integration and the check of the whole tool were mine. In all: 152527 tokens consumed, 4774 effective by the
  worker's count (the tables' 72000, right at the first round, are counted lost to my check's error), 1 of 3
  pieces right by the second try.

## What the seventeenth round found (the sound driver, the songs and effects, the texts, the font and the tables, 28-11-2026)

- **The Z80 decoder and the driver's listing** (`tools/sound_driver.py`): arcade-decomp's `tools/core/z80/disassembler.py`
  (ported from MAME's `z80dasm.cpp`) is the same as MAME's at every offset of the driver (as the Z80's 4 KB, 0
  differences in 4096 offsets) and of an image of every opcode after every prefix (16384), against `oracle_z80`
  (`tools/core/system32/reference/oracle_z80.cpp`, built by `CMakeLists.txt` now). Without options it walks the code
  from the reset, the interrupt (IM 1) and the NMI, and from `--entry`/`--table`, and writes the listing to
  `build/sound/SoundDriver.lst` (966 instructions, 1585 of 2549 bytes with the command handlers given; the rest is
  the stack and work RAM's zeros, the tables and code only reached through `JP (HL)`).
- **How the game loads a sound group** (`LoadSoundGroup`): a group is 3 words (Z80 RAM offsets: the first is
  where the instrument data goes, the second where the songs go; the 3 are copied to the driver's pointers), a count and that many instrument IDs
  (4 bytes each of `SndDrv_InsData`, 224, copied in order), then entries up to a pointer 0: a sequence's address
  and a list of bytes as long as the sequence's own. A sequence (`Seq_BGM_00xx`, `Seq_SE_00xx`) is a word, its ID,
  and a byte, its header's size; the file after it (`bgmXX.bin`, `seXX.bin`) is a size word (the length, the
  channel count - 1 in its top 2 bits), a word a channel (the chip's channel in its top 2 bits, the stream's offset
  from the end of the word), the sequence's own list (which the loader replaces with the group's: its first byte
  80h in every song's list, 00-1Fh in the effects'), then the streams. All 35 groups read to their end with no byte
  left, every entry a `Seq_*` label; in all 126 files the size word is the length and the header size 2 + 2 * the
  channels.
- **The streams** (the driver's own reading): MSB-first bit streams (`054D`, a shift byte and a count of bits
  left at 000B, the pointer at 000E). Each channel's tick (`02FC`) counts its note down and its wait, and when the
  wait runs out reads events (`0317`): a kind bit, a wait (`052A`: 1 the last one, 00 and 4 bits, 01 and 8 bits),
  then for kind 0 a note (`08BE`: 1 the last or 0 and 7 bits; 1 the last volume or 0 and 4 bits; a length coded as
  the wait), for kind 1 a command (`08A8`: 3 bits, then the operand's width from the table at `0381`, a width and a
  handler each): 0 instrument (5 bits, `0454`: the entry of the group's list, the instrument's 4 bytes), 1 pitch (7,
  `04BA`: added to the note's frequency), 2 level (4, `034A`) and 3 volume (4, `033C`: added to the note's volume),
  4 loop (5, `03E8`: a count, 0 forever, and the place, at the next byte), 5 end (0, `03FB`: a call's return, a
  counted loop's end, or the channel's end when no loop is open or the open one is forever), 6 tempo (8, `0504`:
  00C5, 120 at a song's start) and 7 call (11 bits, the low 8 first, `03C3`: the stream at the next byte plus the
  value). Read so, the 126 files are covered by their streams with no gap, no overlap and no padding bit set: 547
  streams (237 channels, 310 subroutines), 9163 notes, 4098 commands (`.cranker/r17/probe_seq.py`).
- **The texts** (`PrintText`, `off_23EFC7`'s controls): 00 ends a text, 01 starts a line on the screen, 02 and 03
  turn A1-DF into katakana and hiragana (`byte_5046`, the offset added to the code), 04 and 05 set one and two bytes
  a letter, 06 takes a byte into `byte_5048`, 07 a byte of the tiles' flags and palette; a letter is its code's entry of
  `FontTileTable`, DE and DF after a letter its voiced forms. The texts of the listing use only 01-04 (the two-byte
  mode never), and A1-DF in JIS X 0201's order. `Text_Pause`, `Text_Retire`, `Text_TryAgain` are lists of the pause
  menu's letters, not texts; `Txt_Continue1` is tile data; `Credits_TxtPtrs` pointers.
- **The font block** (23F5CA-2417CA, 544 tiles): `Font_Tiles` (400 tiles) is read by `CopyFontTile`, 16 bytes a
  letter code (codes below 220h), the pause menu's letters (`SmallFnt_*`) by the copies of `CopyPauseChars` and the
  pause loader to the K2GE's tiles; `SmallFnt_0to9` and `Txt_Continue1` are reached by no label of the listing, in
  the same layout.
- **The forms** (`tools/forms/text.py`, `data.py`, `seq.py`, through `tools/extract_assets.py` 0.4.0):
  - the texts (`texts/LABEL.txt`, UTF-8), a run of text labels a file, a section a label: `line "S"` (S and 01),
    `text "S"` (S and 00), `part "S"` (a text that goes on in the next label), `fill`; in S the ASCII letters as
    they are, A1-DF as half-width katakana (U+FF61-FF9F), `{kata}`, `{hira}`, `{byte}`, any other byte `{XX}`;
    the kind from the names (IDA's `a*`/`asc_*`, Valley Bell's `str*` and the menus' texts): 42 runs, 377 labels;
  - the pointer tables (`data/LABEL.txt`), each entry by the name of what it points at: `ptr NAME` (or `NAME+0xK`,
    `0`, `long` for a value that is no address), `rel NAME` (words from the table's own address), `low NAME` (words
    of the cartridge, `Player_SprList`), `tri NAME` (3-byte pointers, the puzzle's parts), a long run of one byte as
    `fill` (`off_3F2298`: `INT_LV_SET`'s 48 bytes, the interrupt level registers and their BIOS RAM bytes, then
    23864 bytes of FF to the save area);
    IDA's `off_*` and every data label whose bytes are all addresses of symbols or 0 (`ObjectPtrList`,
    `SoundGroupList`, `BossObjPtrList`, the sound test's names...): 147 labels;
  - the sound groups (`offsets`, `instruments`, a `sequence` line an entry with its list, `end`), the sequences'
    headers (`seq ID SIZE`) and `SndDrv_InsData` (`ins`, 4 bytes an instrument): 35, 126 and 1 labels; with the
    pointer tables, 218 runs, 309 labels;
  - the songs and effects (`sequences/PATH.txt`, the 126 files of assets.txt): `channel C NAME` a channel, `list`
    and its bytes, then each stream (`stream S0`...) an event a line: `note W N V L`, `instrument`, `pitch`,
    `level`, `volume`, `loop`, `tempo` (`NAME W X`), `end W`, `call W TARGET`; a wait or length `=` (the last
    one), 0-15 (4 bits), 16-255 or `NL` (8 bits); the streams' places, the channel words, the size word and the
    calls' values are worked out from the layout, so an edited stream may grow and its calls follow;
  - the single hit boxes (the 23 `stru_*` IDA typed `HitBoxDat2`: a box and `8080h`, `CheckCollision`'s lists) in
    the scripts' `hitbox` kind; the font block as one PNG (`tiles/listing/Font_Tiles.png`, the code of a letter its
    tile's index, 16 a row). A run of the listing's data never holds a binary file's bytes (it ends where one
    starts: the sequences' headers are followed by their file).
- **`--check`**: 0 failures: 312 tile sets, 542 maps, 1871 sprites, 76 word files, 13 object layouts, 1 WAV, 126
  songs and effects, `PalCollection`, 147 script and table runs (955 labels), 42 text runs (377), 218 data runs
  (309), the font block (19 labels), 0 runs with no form; 1 raw, the driver (Z80 code: its form is
  `tools/sound_driver.py`'s listing). Its check (`.cranker/r17/check_extract_assets.py`) reads the level select's
  lines, the first sound group, the sound group list, a letter of the font, a single hit box and the shortest effect
  with its own reading, and makes `--check` fail on one value changed in a text, a pointer, a group's offsets, an
  instrument ID, a sequence's byte, a sequence header, an instrument's byte, a fill's count, a hit box, a pixel of
  the font, a note, a call's target and a wait made long, and on a text, a data file and a song deleted. The forms'
  own checks (`.cranker/r17/check_text.py`, `check_data.py`, `check_seq.py`) test the specs' examples, the inputs
  to refuse, and every real instance (the songs against the check's own reading of the driver's format).
- **What is left with no form**: of the listing's data (137601 bytes), the forms hold 83756 (30825 before this round);
  53845 are left (`.cranker/r17/count_left.py`): 32768 the save area and the system's block (3F8000-3FFFFF, not the
  game's data), and 21077 of the game's in 706 labels, the asm source their only form, each needing its reader read:
  IDA's unnamed `byte_*` (8383) and `word_*` (5867) and `dword_*` (665), the other structures IDA typed (`stru_*`,
  1918: the bosses' definitions `BossObjPtrList` points at, 7 of 22 bytes, which are not `InitializeObj`'s `Object`;
  55 `TribytePtr`, the `struc_20`/`struc_28` of the special stage and the menus), the math tables (`SineVals`,
  `SqrVals`, `PalBlendLUT`, `SomeLUT_2914B6`), the palette lists `SetPaletteList` reads (a slot and an ID a word, up
  to FFFF: `*PalLst*`, `PalList_*`), the font lists `LoadFontTiles` reads (`Font_ChrIDs`, `Font_NumIDs`), the demo
  inputs, the region error messages (`DispLangErrMsg`'s: a word, a byte, then a text), the room and sprite offset
  tables that mix pointers and words (`RoomJumpTbl`, `TailsTailsSpr`, `Plr_ShadowPtrs`, `SpringPtrTbl`). Most of them
  are read by code step 7 translates; their forms are best given then, from the code's own reads.
- **The RAM's names with their types** (`symbols.txt`'s 278 `var` entries) are not done: the widths come from the
  instructions that read and write them, which step 7's translator lists; it goes to step 7, with Sonic Pocket
  Redux's notes as facts to check.
- **The local worker** drafted the three forms from a spec with exact examples and a check of mine each, and
  reviewed the diff of `extract_assets.py` (no defect) and `sound_driver.py` (one: a `--table` past the driver's end
  raised, now refused). The data form failed its three rounds on one defect (a pointer mode that fails halfway kept
  its lines) and was right at the first try of a narrow task that named it. The texts' first draft indexed the data
  by the sections' addresses; sent again with that said, its last round had one slip (`>` for `>=`), fixed by hand.
  The sequences' form failed twice in all its rounds (the long waits' L, a stream's end needed before reading it,
  the calls' value one byte off, docstrings outside the quotes); with the reader given (the check's own reading) and
  the encoder's algorithm in six steps, its draft still dropped the event lines and the calls' 11 bits from the
  layout, fixed by hand (12 lines). The local server was full with other sessions' requests for over an hour, and
  the remote refused the requests (HTTP 400). In this session's count: 151939 tokens consumed, 30142 effective, 3
  of 6 pieces right by the second try.

## What the eighteenth round found (Sonic Pocket Redux's names against the listing, 28-11-2026)

- **What Redux has to give** (its notes, `docs/notes/*.md` and `docs/recomp-plan.md`, and its
  `config/recomp/functions.txt`; never its code): `functions.txt` is Valley Bell's names, written from the same
  listing by its `recomp_seeds.py`, 2765 of 2765 the same as `symbols.txt`'s (it leaves out only `ReadSndQueue`,
  `CopyZ80Data` and `SetZ80DestAddr`, the driver's). The new names are the notes': a working name in snake_case for a
  routine or a RAM address, a size, a meaning. Every address the notes give is a label of Valley Bell's at the same
  address: no conflict of address.
- **`tools/ram_refs.py`** (new): the instructions that read, write or take the address of given RAM addresses (by
  name or number), or of an offset from a register (`--field 1E --reg XIZ --in FUNC...`), each with its direction
  and width. The width of a memory operand is the instruction's own, from its first byte (80-8F and C0-C5 a byte,
  90-9F and D0-D5 a word, A0-AF and E0-E5 a long; B0-BF and F0-F5 by the operation: AS's w, or the register);
  SET, RES, CHG, TSET and STCF write whatever their operand's place. Checked against 17 accesses and 4 symbols read by hand
  (`.cranker/r18/check_ram_refs.py`: 0 failures, and it fails on a wrong width rule and on a wrong direction).
- **`names_redux.txt`** (new, beside `symbols.txt`): 134 rows, each an address, Valley Bell's name, Redux's and the
  type, with what the code shows. 125 are checked in the listing: 48 routines and labels (the state each sets, the
  values and variables it uses), 64 RAM addresses (their widths from `ram_refs.py`, their writers and readers) and 13
  fields of two records (the object record's 0x4C bytes and the sprite list's entry of 12), the player's fields also
  from `XIZ` in the 38 `Plr_` labels. 74 rows carry a name of Redux's; 63 have only an IDA name or none in
  `symbols.txt` (`sub_`, `loc_`, `byte_`, `word_`, `unk_`), the ones a name helps most. 9 are marked UNCHECKED: the
  level manager at `loc_39D085` (its registration at 6754 is checked, what it manages is not), the two ground probes
  `sub_39B508` and `sub_39B83E`, `Plr_Floating` as Redux's `player_state_airborne` (no address in the note),
  VBlankInt's `sub_3C9370` and `sub_23E9A1`, Chaotic Space's `byte_6751`, the BIOS's `byte_6F83` and the HUD's
  record. `.cranker/r18/check_names.py` checks every row's Valley Bell name against `symbols.txt` and its type against
  the widths `ram_refs.py` finds (0 failures; it fails on a wrong name and on a wrong width). `symbols.txt` is
  unchanged: the names are proposed, not applied.
- **The object (task) record** (`sub_237706`, `AddObjToGblList`, `AddToGlobalList`, `AddToGlobalLst2`,
  `RemoveObject`), as Redux says: 0x4C bytes, the state at +0 (a long the main loop calls), the previous and next
  records' low words at +4 and +6, the creator at +8, flags at +0B (bit 0 static); 401A the first, 30 more from 4066
  in the free list at `word_4014`. Not in Redux: +0A is the depth (the creator's plus 1), not an identity; a full list
  gives carry clear and XIY = `unk_494E`; +0C is cleared and +27 and +28 set to FF on every add; +1E is the
  animation script's pointer (a long; FFFF in its low word means none).
- **The conflicts**, and what the code says:
  - `Obj_AddSpeedY` (291613) and `Obj_AddSpeedX` (291621) have each other's names in Valley Bell's listing: 291613
    adds +1A to +11 and +12, which are X by Valley Bell's own `PlayerPosXfct8`/`PlayerPosX` (and `lampPostPosX` goes
    to +12 in `sub_39E2CC`), and 291621 adds +1C to +15 and +16 (Y). `Obj_AddSpeedXY` (291606) does Y and falls
    into 291613 (X). Redux's x_velocity (+1A) and x_position (+11) agree with the code.
  - The position: Redux's x_position and y_position are one 3-byte 16.8 value each; the code never reads 3 bytes or
    a long there: a byte ADD at +11 (+15), then a word ADC at +12 (+16), as Valley Bell names them (a u8 fraction and
    an s16).
  - The sprite list: Redux has +2 the flags (FF00 seen) and +10 the priority; the code keeps the list in the order of
    +2 (`CP DE,(XIY+2)` in `AddSpriteObject`), and +0A gets WA with W AND 0Fh. Its "entry count" at 4CEF is the
    entries left (30 at `ClearSprObjects`, less one at each add), as Valley Bell's `RemSpriteObjs` says. The head at
    49FA is an entry of its own, and the 30 entries are 4A06-4B6D (`NextSprObj` from 4A06), as Redux says.
  - The player's +3C: the spindash's charge, a word (Redux), and also a byte, the tick count to 1Eh while looking up
    or down (`sub_399A85`): one place, two states' uses.
  - VBlankInt: the callback at 4006 runs once (read, cleared, then called); Redux has it called while it is not 0.
    Its steps 4 to 10 run only while `FrameInc` is 0 and `CurPauseMode` is FFh, and it counts `FrameCounter` (400E)
    too. `RefreshScroll` (2911B9) writes both planes' scroll registers, not plane 2's alone.
  - `Plr_IsOnGround` (Redux's resolve_airborne_collision) moves on both axes (`Obj_AddSpeedXY`), not on Y alone; both
    names fit it, Valley Bell's the result (carry), Redux's the work. `DoSineLookup` (68 callers) is Redux's
    velocity_from_angle_and_speed, a name for one of its uses: Valley Bell's is the routine's.
  - Confirmed past what Redux could say: the reduced jump (490h) is `IsPlayerInWater`'s; the player's flags at +0B
    have bit 4 for pushing (`Plr_CheckPush`); Redux's crouch is Valley Bell's `Plr_LookDown`.
- **What is left of the names**: how `names_redux.txt` goes into `symbols.txt` (an override of names and types that
  `listing_map.py` reads, the proposed names in Valley Bell's style), and the RAM's 278 `var` entries' types for the
  rest, from the translator's accesses (step 7); the 9 unchecked rows by `ngpref` (a RAM watch while the game plays
  them).
- **The local worker**: the notes' extraction (15 tasks) and the draft of `ram_refs.py` were sent; the remote refused
  the requests (HTTP 400) and the local server was full with other sessions' work, and both were stopped at Sebas's
  request ("hacelo sin cranker"): none of their output was used. The notes were read, and the tools and the file
  written, by Claude.

## What the nineteenth round found (the names in symbols.txt, and the translator's first step, 28-11-2026)

- **`names.txt`** (new, beside `symbols.txt`): the names and types `symbols.txt` takes over the listing's, which
  `tools/listing_map.py` (0.2.0, `--names`, `names.txt` by default; `--names -` writes the listing's alone) reads:
  each row renames the symbol at its address, in Valley Bell's style (CamelCase, his abbreviations, at most 15
  characters), or adds one where the listing has none, and gives it its type (u8 s8 u16 s16 u32, a STRUCT after a
  pointer, a record, TYPE[N]); its `struct` and `field` lines (arcade-decomp's `load_names` format) go to the end of
  `symbols.txt`: `Object` (0x4C bytes: State, Prev, Next, Creator, Depth, Flags, AniScript), `Joypad` (6) and
  `SprEntry` (12). A renamed symbol's comment starts with "Valley Bell's NAME", the listing's name, which
  `tools/ram_refs.py` (and any tool that reads the listing beside `symbols.txt`) maps back. 88 rows: 38 renamed
  (`InitObjList`, `RunObjList`, the player's states `Plr_IdleState`... `Death_WaitState`, `Plr_GroundColl`,
  `Plr_ProbeGround`, `CamFollowPlrX`/`Y`, `CamLimitMinX`... , `PlayerAngle`, `PlayerSpeedX`/`Y`, `PowerUpObject`,
  `VBlankCallback`...), 4 added (`JoypadRepHold`, `JoypadRepCntr`, `JoypadRepDelay`, `SprObjList`, and
  `PlayerLookTimer`, the byte at `PlayerSpdshChrg`'s place), the rest typed only. Every row is a row of
  `names_redux.txt` checked in the eighteenth round or in this one; the 4 still unchecked give no name.
  `symbols.txt` against the round before: 118 lines in, 85 out (the header's 5 and 2), each change one of
  `names.txt`'s rows (`.cranker/r19/check_override.py`: 0 failures; it fails on a wrong name, on a type left out
  and on a row whose `names_redux.txt` row is not checked). `extract_assets.py --check` 0 failures (`read_all_symbols`
  skips the records' lines).
- **Valley Bell's `Obj_AddSpeedY` and `Obj_AddSpeedX` swapped back** (the eighteenth round's conflict): 291613 is
  `Obj_AddSpeedX`, 291621 `Obj_AddSpeedY`, by what they add to (his own `PlayerPosX` and `PlayerPosY`).
- **`ngpref --watch FIRST LAST FILE [--watch-reads]`** (console-decomp): every write (and read) of the TMP95C061
  to those bytes, with the frame and the instruction's PC. With it and the listing, five of the nine unchecked rows:
  - `loc_39D085`, 6754's first state, is no "level manager" (Redux): it waits for bit 6 of `PlayerFlags`
    (invincibility: `PlayInvincMusic` at `loc_39CE89`) or bit 5 (the shield: sound 8C at `loc_39CFA2`, set at
    39D020) and draws them: `PowerUp_Init`, its record `PowerUpObject`.
  - `byte_6751` is no "Chaotic Space's stage" (Redux): it is the player's record's +49 (`PlayerAction`). The watch in
    `boss_lu` and `last_utopia`: 0 by `Plr_DefaultAni` (399E58), 5 by `Plr_Hurt` (39AA5D), 1 by the animation
    scripts' `as5_Copy1` (23E722); `chaotic_space` only clears it (39ECEC) and compares it with 5 (39ED07).
  - `sub_39B83E` (`Plr_ProbeGround`): carry when there is no ground, and both its state callers then go to
    `Plr_LeaveGround`; `sub_39B508` (`Plr_GroundColl`): the collision of the two grounded states only (walk, roll);
    `sub_3C9370` (`CopyReqTileMaps`): bit 0 of `word_68F5` asks for two tile map copies, bit 2 for a third.
  - The camera's bounds (`word_507A`-`word_5080`): which is the least and which the most, from the compares.
  - Left unchecked: `Plr_Floating` (Valley Bell's name kept: nothing to apply), `sub_23E9A1` (a queue of two
    pointers at `unk_502E`, what they draw not seen), `byte_6F83` (the watch in `rooms_duel`: the BIOS writes 40h
    before the hand-over and nothing after; `ReadJoypad` reads it every frame: not a pad, but what it is, not seen)
    and `0040B2` (a record's place is the allocator's: no name).
- **What the core gives for other CPUs**: arcade-decomp's `main` has the V60's translator (`recompile.py`, through
  `v60/lift.py` and the IR) and the Z80's decompiler (`z80/`); the 68000's translator (`m68000/translate.py`,
  `lift.py`, `emit_c.py`, Spinball's and TMNT's) is on its `simpsons` branch, which Spinball's `tools/core` holds:
  the instruction's C from its IR, the calls and returns through the runtime, the board's frame at the main loop's
  idle point. As decided (26-11-2026), nothing of the NGP goes to arcade-decomp: the TLCS-900/H's translator is
  console-decomp's (`tlcs900/`), and only the decompiler later comes from the core.
- **The translator, its first step: an instruction at a time, MAME's core's semantics exactly** (console-decomp):
  - `tlcs900/port_ops.py` writes `ngp/runtime/src/tlcs900.c` (and `include/ngp/tlcs900_ops.h`) from MAME's
    `900tbl.hxx`: every function before its decode (the flags' arithmetic, the register accessors, `condition_true`
    and the 365 operation handlers) in C, statement for statement, on `tlcs900_t` (`ngp/tlcs900.h`: MAME's members
    without the `m_`), the bus the host's byte read and write (a word or long a byte at a time, the lowest address
    first, as MAME's 8-bit space), the TLCS-900/H's cycle counts as constants. `--check`: the files are the ones it
    writes. It compiles with no warning at MSVC's /W3.
  - `tlcs900/stage.py`: MAME's decode (`prepare_operands`, the prefix handlers `op_80` to `op_F0`, `oC8`, `oD8`,
    `op_E8`, with `tlcs900h_device`'s tables parsed from `900htbl.hxx`) staged: run at translate time on the
    instruction's bytes, it works out what they give (the tables' entries, the immediates, the displacements, the
    registers' codes, `m_op`, `m_pc` at each point, the cycles) and writes the C of what only the run knows (a
    register's value through MAME's accessor, whose bank is the run's; `(-xrr)` and `(xrr+)`'s change of the
    register), then the operation's call with `pc` and `op` as MAME's are when it runs and MAME's cycles; `op_LDX`,
    the one operation that reads its own bytes, is written whole; every instruction's C starts by clearing
    `prefetch_clear`, as its first RDOP does; `m_pc` is `c->pc.d` plus what the decode read (below: its high byte).
  - `tlcs900/translate.py`: each instruction a case of a switch on its address, 2500 a file, and
    `ngp_translated_step(c)`, the one at `c->pc.d`. spa-decomp's `tools/recompile.py` gives it the listing's 49979
    instructions (`cartridge_map.tsv`'s code rows) from the user's cartridge into `build/generated/`: all 49979
    translated, each the listing's length. CMake builds them (at /Od: MSVC's optimizer takes minutes a file of
    2500 cases) into `ngpref_translated` when `build/generated/translated.c` is there.
  - **The check**: `ngpref_translated --check-translated FILE` (console-decomp's `ngp/reference/translated.hxx`):
    at every instruction of the cartridge MAME starts, its state is copied into a `tlcs900_t` and the bytes its
    instruction reads and writes are kept; when it has run (at `tlcs900_handle_ad`, before the A/D, the timers and
    the micro DMA, whose effects are the board's), the translation runs on the copy with MAME's bytes for its reads,
    and every register of every bank, SR, F', the DMA registers, the cycles, `check_irqs`, `irq_inhibit`,
    `prefetch_clear`, `halted`, the register bank, and every byte read and written with its address, in order, are
    compared. A write of the TMP95C061's own registers (000000-00007F) sets `check_irqs` in the device (MAME's
    `inte_w` and the others; the runtime's `tmp95c061.c` the same): the host's, taken from MAME there.
  - **This round's criterion, met**: the boot to the SEGA screen (`neo_south_island`, frames 1-600: 2468745
    instructions, 1342 addresses) and the whole of `neo_south_island` (3000 frames: the boot, the title, the menu,
    Neo South Island act 1 played: 45549121 instructions, 5692 addresses), every instruction the same as MAME's, 0
    differences, 0 with no translation. It fails on one case's cycles changed (141 differences, `PUSH XBC` at 2000A4)
    and on `add8`'s carry wrong in `tlcs900.c` (486, `ADD A,(5086h)` at 2911DB). On the first run two differences
    were the check's, not the translation's: `check_irqs` set by an interrupt register's write (3F226F), and by the
    A/D's end, which MAME runs before `tlcs900_handle_timers` (every 600 frames at 2000A4): the compare moved to
    `tlcs900_handle_ad`. The first run of the 54 scenarios found three more, the bosses': a write of the board's
    I/O (`LD (0A2h),WA`, `LD (0BAh),P1`, the Z80's side) sets `check_irqs` through the input line it raises (the
    host's too: the rule is now 000000-0000FF); `LD WA,(XIX+)` at 23E46F with XIX's high byte set reads through the
    space's 24 bits (the check keeps MAME's addresses masked, as the translation's bus does); and 56 addresses of
    boss 4's and 5's code at 3E2A87-3E2B23 had "no translation", because the game reaches them through
    `TribytePtr loc_3E2A87`, a 3-byte pointer it reads as a long: the PC keeps the fourth byte. MAME fetches through
    24 bits but keeps the 32 (a CALL pushes them, a JR adds to them), so the translation does the same: every
    instruction adds its length to `c->pc.d` and works out its relative targets on it, never a constant, and the
    switch takes `c->pc.d`'s 24 bits. boss_4-2 then: 156001452 instructions, 9135 addresses, 0 differences.
  - **The 54 scenarios, run again after those fixes**: 8324836020 instructions of the cartridge beside MAME's
    (from 10246198 in `setup` to 568165524 in `objects_6-2`; up to 11160 addresses in one, `true_ending`), 0
    differences, 0 with no translation, in every one.
- **What is left of step 7** (the translator): the functions (the static analysis of the program from its entries,
  the vectors and `ngpref --jumps`' computed jumps, as `m68000/analysis.py` does for the 68000), their flow as C
  (gotos inside a function, calls, the returns and the jumps through a register through the runtime), and the board
  around them: the runtime's board (`ngp/machine.h`), the TMP95C061's devices, the K2GE and the sound side running
  the translated program by frames, the interrupts taken where MAME takes them (after the instruction, with the
  cycles the translation counts: the same as MAME's, which is what makes the timers and the frames the same), the
  Z80's program (the driver, translated with the core's `z80/`) or MAME's Z80 at first; then the step's criterion:
  the same hashes as `ngpref` in every frame of every scenario. Then the decompiler (arcade-decomp's core with a
  TLCS-900/H lift into its IR), the RAM's types for the 278 `var` entries from the widths the translated code reads
  and writes them with, the noise report.
- **The local worker** (this session: its numbers in the summary): the map of `listing_map.py` (used), the draft of
  the override's check (cut at 4096 tokens the first time; the second missed two rules of the spec, the comment of
  the new line and an address with two names, and a nested counter; fixed here after the worker's server filled
  up: 0 failures, and it fails on the three negative cases), the map of `recompile.py`, the staged decode's draft
  (stopped unstarted: the local server was full with other sessions' requests and the remote refused them, HTTP 400)
  and a review of `stage.py` against MAME's C++ (no difference found, cut at 4000 tokens). The decode, the port,
  the translator and the check were written by Claude.

## What the twentieth round found (the translated program alone, from the hand-over, 28-11-2026)

- **`ngpref --run-translated`** (console-decomp `ngp/reference/translated.hxx`, `ngpref.cpp`; in
  `ngpref_translated`): MAME's core runs the BIOS to the hand-over; the first time a slice of the CPU starts after
  the cartridge's first instruction has begun, MAME's core state is copied into the translation's `tlcs900_t` (an
  instruction boundary, where MAME's `execute_run` starts its loop), and from then on each slice is `tr_execute_run`:
  MAME's `tlcs900_device::execute_run` with the core replaced by the translation (`ngp_translated_step`) and the
  device by the runtime's `tmp95c061.c` (`ngp/tmp95c061.h`'s four steps: the interrupt check with
  `ngp_tmp95c061_pending`, the PC and SR pushed on XSSP, the IFF, the vector, `ngp_tmp95c061_acknowledge`, 18 cycles,
  HALT left; the instruction or 8 cycles of HALT; `ngp_tmp95c061_run`; the micro DMA with the core's DMA registers
  copied to the chip and back). The runtime's chip ran beside MAME's device from power on (the fifth and eighth
  rounds), so it is in MAME's state at the switch. MAME's single `m_check_irqs` is the core's flag or the chip's:
  both are cleared together; the EI and RETI shadow is the core's `irq_inhibit`.
- **From the switch on**, the internal registers (000000-00007F) are the runtime chip's alone, the board's lines
  (VBLANK, HBLANK, INT5, the power button's NMI) reach only the runtime chip (a line that leaves HALT clears the
  translation's `halted`), port A's writes go to the board (TO3 to the Z80's IRQ), the micro DMA reaches the real
  bus. Everything else is `ngpref`'s as with MAME's core: the time (`now()` reads MAME's `m_icount`, which the loop
  decrements after every instruction as MAME's does), MAME's K2GE, the sound side (MAME's Z80, T6W28, DACs), the
  board, the scripts and the hashes; the state hash reads the translation's registers (`tr_state_value`: the same 23
  entries, the SR as `STATE_GENFLAGS`). An instruction with no translation stops the run with its PC.
- **`--bus-data-only`**: `--bus-hashes` without the fetches (the translated program fetches nothing).
- **What is translated** (`tools/recompile.py` 0.2.0, console-decomp's `tlcs900/translate.py` 0.2.0): the cartridge's
  49979 instructions; the BIOS's code the program goes on using, translated from the user's BIOS (CRC32 6EEB6F40) at
  every address the 54 scenarios' traces say the TMP95C061 ran there, with the code those reach by their jumps,
  branches and calls: 4725 instructions from 3984 addresses that ran; and the two routines the game copies to 6E00
  and calls there (`WRITE_FLASH_RAM`'s LDIR copies `sub_3F1F79`, 73h bytes; `CLR_FLASH_RAM`'s copies `loc_3F2195`,
  62h bytes): `translate.py`'s overlays, each a switch of its own at 6E00 whose every instruction first checks the
  RAM holds the bytes it was translated from (`ngp_translated_peek`, the host's read with no side effect), tried
  overlay by overlay before the program's files: 34 and 25 instructions.
- **A fix in `tools/recompile.py`**: the listing was split with `splitlines()`, which splits at the form feeds and
  the 85h bytes the listing holds as well, so from the first of them the cases' comments were the line before's (the
  translation itself was right: the comments only); now it splits at the line feeds only, as the map numbers the
  lines.
- **This round's criterion, met**: in every frame of the 54 scenarios, the state, picture, sound and bus (without
  fetches) hashes of `ngpref_translated --run-translated` are `ngpref`'s own: 54 of 54 scenarios, every frame. Neo
  South Island first: the translation takes the CPU at frame 455, runs 45872230 instructions and takes 15572
  interrupts to frame 3000, and the run has the same 53737580 instructions as `ngpref`'s. It fails on an interrupt
  taken in 19 cycles instead of 18 (the state hash from frame 456, the first after the switch, in 1564 frames; the
  sound in 2079; the picture, frame-locked, in none). The rebuilt `ngpref` gives the same hashes as before in every
  frame of the 54.
- **The computed jumps of the 54 scenarios** (`ngpref --jumps`): 1519 pairs from 38 instructions (30 of the
  cartridge, 8 of the BIOS), for the functions' analysis next.
- **What is left of step 7**: the functions and their flow as C (`tlcs900/analysis.py` from the entries: the
  hand-over, the vectors, the computed jumps' targets; gotos inside a function, the calls, the returns and the jumps
  through a register through the runtime), which must give the same hashes in `--run-translated`; the interrupts are
  then taken inside the program's C (after each instruction, with the cycles the translation counts), which in the
  reference needs the program to own the loop (a fiber for `ngpref`) and in the port the frame's end called from the
  program; then the runtime's K2GE and the Z80's program translated in place of MAME's; then the decompiler.
- **The local worker this round**: the maps of `m68000/analysis.py`, `z80/analysis.py`, core `recompile.py` and
  `handover.hxx` (used), the map of `ngpref.cpp` (cut at 4096 tokens, not needed after), the draft of
  `translate.py`'s overlays (taken, with one fix: it counted the overlays' failed instructions as translated), a
  review of the translated loop against MAME's `execute_run` (its one real point, the DMA registers copied back only
  when a move took cycles, taken: they are copied back always), and the first draft of this section.

## What the twenty-first round found (frame timing, the program as functions, the lift, 29-11-2026)

- **Frame timing** (decided by Claude, 28-11-2026, for Sebas to review; `console-decomp` `md/frames.h`): the
  translated and the decompiled program run with frame timing, as the kit's other consoles do; this keeps the
  decompiled C free of the CPU's time and provides the step the resource bar (an ESP32) needs. The reference compares
  in the same mode (`ngpref --timing frames`), while the cycle-exact run of round 20 (`--run-translated`) remains the
  proof that the translation is MAME's. In this mode the game is the same game a few frames apart at most from the
  cycle-exact one (Neo South Island: the same pictures, up to 4 frames ahead, since it never lags).
- **`ngp/frames.h`, `src/frames.c`** (console-decomp): from the hand-over on, instructions take no time; the program
  waits where it takes the branch back of one of the game's frame waits or is in HALT. A wait is a step of the time,
  `NGP_FRAMES_STEP` (8) master clocks or less where the console has an event sooner, in which the TMP95C061's A/D,
  timers and micro DMA run and the board's events fire; then the program goes on (an interrupt the step raised is
  taken before its next instruction). The game's waits are `spa-decomp`'s `runtime/src/frame_waits.c`: 12 loops that
  write nothing and test what an interrupt, the Z80 or the I/O changes (`WaitSomeFrames`' two on FrameInc,
  `WriteZ80CmdWait`, `WriteZ80SndCmd` and `WaitForZ80Tick` on the Z80, the BIOS's delay loop, its two on the K2GE's
  VBLANK status and four others), found by a scan of the backward branches whose loops write no memory and call
  nothing (the others such loops are the game's own work: searches of a table, a division by subtraction, a sum).
- **`ngpref --timing frames`** (MAME's core): MAME's core is stopped before the cartridge's first instruction (the
  debugger hook throws, `run_cpu_until` catches it at the time the slice reached); from there it runs an instruction
  at a time with the A/D and the timers held, and a wait is a step (`pass_time`: MAME's `tlcs900_handle_ad`,
  `handle_timers` and `check_hdma` for the step, the runtime's chip beside them). With `--run-translated` the
  translation takes the CPU at that same instruction.
- **The program as C functions** (`console-decomp` `tlcs900/analysis.py`, `tlcs900/functions.py`, `ngp/program.h`,
  `src/program.c`; `tools/recompile.py` writes `build/generated/functions_NN.c` and `entries.c`): the analysis splits
  the program from its entries (the hand-over, the BIOS's vector table and system calls at FFFF00 and FFFE00, the
  1067 named routines of `symbols.txt`, every call's target, every target `ngpref --jumps` saw) into 3184 functions
  covering the 54704 instructions, 289 of them orphan starts, no missing successor; the two copies in RAM are
  programs of their own. Each function a C function: each instruction `ngp_begin` (MAME's check before an
  instruction) and the stage's C; the flow as C (gotos, tail calls through a trampoline, `ngp_program_tail`, so that
  the 15 cycles of functions jumping into each other never grow the C stack; calls checked with `ngp_returned`;
  computed jumps and calls through `ngp_call` by the table of entries; the copies in RAM chosen by their bytes).
  Three things the program does that a C call does not: the BIOS's SWI 1 pushes the system call's address and its own
  way back (FF102A) and returns into them, so a call that comes back elsewhere goes on there, function by function,
  until it comes back where it was to; the block instructions (LDIR and the like) leave the PC on themselves until BC
  runs out, so they loop on themselves; and an object ends with `LD XSP,(4016)` and a jump back into `RunObjList`'s
  loop, leaving the calls it was in, so every call keeps the stack pointer it started with and a `jmp_buf`, and a
  tail call made with the stack pointer above a call's unwinds to it (`longjmp`), which then comes back as if it
  returned (test_stage1: 13763 such calls).
- **`ngpref --run-functions`** (`ngpref_translated`, `functions.hxx`): MAME's core to the hand-over, then the
  program's functions own the run as a port's do: their waits call the host's step, which moves the console as
  `run_until` and `run_frames_until` do (the TMP95C061's devices for the step, the events at their times, the frame's
  end at VBLANK), and a `longjmp` ends the run.
- **The check**: in every frame of the 54 scenarios the state, picture, sound and bus hashes of `ngpref_translated
  --timing frames --run-functions` are `ngpref --timing frames`'s own: 54 of 54 scenarios, every frame.
- **The lift** (`console-decomp` `tlcs900/lift.py`, `emit_c.py`, `ngp/tlcs900_lifted.h`): every instruction to
  arcade-decomp's IR, MAME's semantics statement for statement (the flags by the core's formulas: H from bit 4 at 8
  and 16 bits and none at 32, V a parity for the logic operations at 8 and 16 bits, SBC's carry when the borrow and
  an all-ones operand meet; the addresses and a postincrement's step worked out before the operation, as MAME's
  decode does), the shifts, rotates, divisions and DAA as helpers that run MAME's own function on a scratch CPU, the
  control registers by `stage.py`'s table. Things found on the way: MUL and DIV with an immediate name their register
  at the source's width but work on the one that holds it (DIV A,n divides WA); the block instructions' pointers are
  the prefix's register and the one before it; 01 is NORMAL on the TLCS-900/L and undefined on the /H (nothing
  happens).
- **The lift's check** (`tlcs900/lift_check.py`, `spa-decomp` `tools/lift_check.py`, the `lift_check` target): up to
  4 instructions of each of the program's 329 forms (1081 instructions), lifted and as MAME's operation, on 200
  random states each (every register of every bank, the flags, memory a hash of the address until written): 216200
  states, 0 differences, 0 instructions not lifted.
- **The functions as IR** (`tlcs900/function.py`, the decompiler's `Function` and `Block`): all 3184 build.
- **Left**: the program's banks (`ngpref --banks`, written) for the lifted function form and the decompiler; the
  decompiler's passes on the TLCS-900/H (its cpu profile, the memory map, the emitter, the stack and the interrupts);
  the runtime's K2GE and the Z80's program in place of MAME's; the assets in place of the ROM.

- **The runtime's board** (console-decomp `ngp/console.h`, `src/console.c`; `ngpref --runtime-board` with
  `--run-functions`): from the hand-over on the K2GE, its lines, the clock's seconds and the frames are the
  runtime's: `ngp_console_step` moves the time a step towards the next event and fires the events in ngpref's order
  (the sound side brought up to it; the K2GE's line start, MAME's `timer_callback` with the runtime's
  `ngp_k2ge_line_start`, VBLANK and HBLANK called, the line before drawn; the end of an HBLANK at dot 480 of lines
  0-150 and 198; a second; at VBLANK the frame's end), the K2GE's reads and writes are the runtime's (the beam's line
  and dot from the console's time), and the picture is the runtime's pens through the palette at the frame's end.
  MAME's TLCS-900/H, its TMP95C061 and its K2GE are left behind at the hand-over; only its Z80 (and the T6W28 and
  DACs whose samples the sound hash takes, the runtime's beside them, the same) goes on.
- **The lifted function form** (`tools/recompile.py --lifted --banks`): the data instructions of the functions as the
  lift's C, each in the register bank `ngpref --banks` saw it run in from the hand-over (the 54 scenarios: 2
  instructions of the BIOS ran in two banks and keep MAME's operation; an instruction no scenario ran takes the bank
  of the one before it in its function); 16456 operations are left, the control instructions'.
- **This round's criterion, met**: in every frame of the 54 scenarios, the state, picture, sound and bus hashes of
  `ngpref_translated --timing frames --run-functions --runtime-board`, the lifted function form on the runtime's
  board, are `ngpref --timing frames`'s own: 54 of 54 scenarios, every frame.
- **The decompiler's first passes** (round 22's start): the program's 3184 functions as IR graphs
  (`tlcs900/function.py`; a call through a register no scenario took, VBlankInt's VBlankCallback which only 0 is
  stored in, is `Effect("unknown_call")`), the TLCS-900/H's profile (`tlcs900/profile.py`), and the stack analysis: 0
  problems, 28 functions whose stack stays in memory (the object loop's `LD XSP,(4016)`, CheckGameReset's `LD
  XSP,(4002)`, Start's, the handlers a dispatcher pushed XWA for).

## What the twenty-second round found (the decompiled C, run from the hand-over, 29-11-2026)

- **The decompiled C** (`tools/decompile_program.py`, arcade-decomp's decompiler with console-decomp's
  `tlcs900/function.py`, `profile.py`, `emit.py`): 3099 functions, 0 gotos, into `build/decompiled/` (`program.h`,
  `program_NN.c`, `table.c`); `ngpref_decompiled --run-decompiled --runtime-board` runs it from the hand-over on
  (`decompiled.hxx`), the runtime's `game.c` taking its interrupts; its hashes are compared with `ngpref --timing
  frames --state-skip 6B4C 6BFF` (the work RAM but the stack, and with that option no CPU's registers: the C keeps
  them in its variables).
- **What the C shares** (`signatures.CONTEXT`): XIZ, the object running; the SR but its flags (`sr_rest`: the IFF,
  the RFP) and F''s bits; and `memory_sp`, the SP of the functions whose stack stays in memory, one for the whole
  program as the CPU's (the hand-over's XSP). The C has no stack for the PC and the SR an interrupt pushes: the
  handler is called as a C function and the runtime puts the SR back when it returns.
- **The interrupts** (`game.c`): taken where MAME's core checks first after the time passed or the SR changed: after
  a wait's step, in HALT, after a POP SR; after EI and a system call's RETI one instruction later, as MAME's shadow
  lets one more instruction run (the Builder puts `ngp_check()` after it, before it when it is a call). EI and LDF
  are writes of `sr_rest` in the IR: the runtime's effects never write it behind the data flow (a system call's SR
  put back was taken for a write of the same value and dropped while `ngp_ei` wrote the IFF: InitializeRNG left the
  interrupts masked).
- **The system calls** (SWI 1 after `LD RW3,n`, up to 12 instructions back): the BIOS's handler's own instructions
  (DI, LDF 3, W times 4 in its 8 bits, the routine's address at 6C49), the routine called, and its RETI's SR and
  flags put back. 0F0h, the debug BIOS's call, is entry C0h, which holds 0: it stays a SWI.
- **The BIOS's handlers go to the game's vectors by pushing one and returning into it** (`PUSHW (A+2); PUSHW (A);
  RET`, 10 places): the RET is a jump through the long at A to the targets `ngpref --jumps` saw (it now records the
  BIOS's RETs), and the pushes are not written. As plain returns, the game's VBlank handler never ran and `memory_sp`
  went 4 lower at every VBLANK.
- **An object's end** (`LD XSP,(4016); JRL MainLoop_Cont`, the object loop's call's return address):
  `memory_sp = dword_4016; ngp_object_end();`, a `longjmp` back to the object loop's `call_code`.
- **The code copied into RAM** runs its source (REDIRECTS) in the banks its copy ran with at 6E00 (the flash's
  programming routines run in bank 3: in bank 0 they wrote the save's bytes nowhere).
- **A function that goes on into another with its SP not where it started keeps its stack in memory** (Timer0Int
  pushes XWA and jumps to the timer's callback, which pops it before its RETI): as a C variable the push left the
  callback popping 4 bytes no one wrote, and `memory_sp` went 4 higher at every timer interrupt.
- **The recorder** (`ngpref --jumps`): a JP or CALL through a register with the condition T that goes to the
  instruction after it is a jump there too (DoAnimScript's command 0, ShowHUD_2's first mode); it was taken for one
  not taken.
- **A build for the checks**: `--checks` (a switch's default stops the program at an address no scenario gave) and
  `--trace-functions` (each function starts with `ngp_trace_function`; `NGP_TRACE_FUNCTIONS=FILE` writes them with
  the frame, the shared registers at each frame's end and where `memory_sp` first went above the hand-over's), which
  the function entries of `ngpref --log` are compared against.
- **A jump or a call through a register takes the address's 24 bits** (the PC's): a long read for one can hold more
  (943E2B0A goes to 3E2B0A).
- **The registers the objects' routines leave to each other** (the object loop touches none of them: 3E6BEA hands
  SetCameraMove the IY the routine before it left as the camera's Y speed, 3E6E3D the IX as the X speed, a slip of
  the original the C repeats): XWA, XBC, XDE, XHL of bank 0, XIX and XIY are the scratch context (arcade-decomp's
  `SCRATCH_CONTEXT`, as OutRunners' R12 and R14): global variables in the functions that hand them on (the routines,
  the functions that call through the slot or wait, their callers: decompile.py's `global_users`), registers like
  the rest in the others. An interrupt's handler pushes the registers it uses and pops them before its RETI: the
  runtime keeps those six around it (`ngp_game_scratch[]`, table.c), as the C cannot see the pops of a stack in
  memory put them back.
- **This round's criterion, met**: in every frame of the 54 scenarios, the state, picture and sound hashes of
  `ngpref_decompiled --run-decompiled --runtime-board` (the decompiled C, the checks' build) are `ngpref --timing
  frames --state-skip 6B4C 6BFF`'s: 54 of 54. The noise meter (`tools/noise_report.py`) counts, on that C: 0 gotos,
  2632 functions named after their address, 204 variables, 10480 parameters and locals named after a register,
  24028 lines with a flag, 2920 temporaries, 18226 accesses through the bus, 76 reads of the ROM by address, 4988
  results copied back, 8230 partial writes, 3099 functions without a comment; 12 functions in a thousand clean.
- **Left for step 7**: the cleaning rounds the meter measures (names, types, the flags as conditions, the bus's
  accesses as the structures they reach, comments), the ROM's reads as tables with names, the Z80's program in C
  in place of MAME's core (the sound side), and then the SDL build.

## What the twenty-third round found (the Z80's sound program in C, 29-11-2026)

- **The driver decompiled** (`tools/decompile_sound_program.py`, through arcade-decomp's `decompile_sound.py` with this
  board's profile and memory map: the driver runs from the RAM it shares with the TLCS-900/H, 0000-0FFF, which holds
  its code, tables and variables; `sound_symbols.txt`): 68 functions, 0 gotos, into `build/decompiled_sound/` with the
  timing model's table (`timing.txt`, and the driver's first 64 bytes, by which the sound side recognises it). The
  runtime that runs it is console-decomp's `ngp/sound_cpu.h` and `src/sound_cpu.c`, with `sound/support.h`.
- **What the core had not met**: `SCF` and `RETN` (added to the core's lift); a conditional branch back to the main
  loop's top inside the loop's own code (the core's Builder made it a jump: it returns to the board now); the IRQ's
  tick counter in A', which the main loop reads (A' a register the program shares); the NMI's handler, which nothing
  calls and which takes nothing (both handlers are interrupts for the data flow, not code nothing calls); the
  core's sound decompiler never linked the functions that drop their caller's return address
  (`stack.link_caller_exits`).
- **The driver's own tricks**: the stream commands' handlers share the `JP (HL)` of the table at 05BA, by a table of
  3-byte entries at 0381 (its eight addresses read from the driver); StreamCmd5's end of stream (0436) pops its
  return address and the HL the event reader pushed (one level, not two: what its caller's caller does next writes
  A and the flags); `PUSH IY; POP HL` is a copy (the Z80 has no `LD HL,IY`); the NMI's command FFh starts the driver
  again from 0000 (`sound_restart()`, a `longjmp` to the runtime); and it writes into its own code: the operands of
  `LD HL,nn` at 06A8 and of four `LD (HL),n` from 06CC, read from the RAM when they run, and the `CALL` at 02D2,
  which goes to the callback its five callers put at 02D3 (the channels' loop at 02BA).
- **The main loop's turns**: the board calls it a turn at a time, and a turn takes BC, DE, IX and IY from the one
  before (the data flow's reads at its top): it leaves them at F000-F007, where nothing is on the Z80's bus, as it
  goes back, and takes them again as it starts.
- **What the comparison found** (MAME's Z80 under the model against the C): an NMI asked for while the Z80 was
  stopped is forgotten by its reset (the C kept it); the console's time rounded up to the Z80's cycle where its clock
  starts; and `left_caller` counted down by the caller that returns for it (arcade-decomp's
  `stack.COUNT_LEFT_CALLER`: left at 1, the event reader's leave came back up to the main loop, which took it as its
  own). A trace of the functions each side starts, with their times (`--trace-functions`, `NGP_TRACE_SOUND`,
  `NGP_TRACE_SOUND_ENTRIES`), found the last two.
- **neo_south_island, identical in every frame** (state, picture, sound) between `ngpref --sound-timing` and
  `ngpref_decompiled --run-decompiled --decompiled-sound`: the game's two programs both decompiled, and only the
  BIOS's code before the hand-over on MAME's cores. The 54 scenarios: below.
- **The 54 with the sound decompiled, first pass**: the picture the same in all 54, the state and the sound in 44.
  The ten others (attract, boss_4-2, objects_1-2, rooms_trial, setup, special_ring, special_stage, trial_end,
  true_ending, zone4) went apart where the stream commands' `JP (HL)` at 05E5 goes somewhere neither the table at
  05BA nor the one at 0381 says: 05F5's commands of C0h and up take the address out of the table at 09FB, in the
  sound data the game loads, not in the driver. A probe of rooms_trial at frame 1504 (the functions each side
  starts, with their times, and the two memories) showed MAME's Z80 at 06EF where the C's switch had no case.
- **The targets, recorded**: `ngpref` with `NGP_SOUND_JUMPS=FILE` writes, under the timing model, each place a
  `JP (HL)` goes, once (`build/runs/*.sound_jumps`); the 54 gave 14 for 05E5 (the 8 commands, and 0297, 02DE, 02E8,
  050B, 06D8, 06EF). `tools/decompile_sound_program.py` adds them before the core decodes the driver (its
  `decode_all`), so their code is decoded and walked: 050B was in no block, and the model's table has three more
  (0507, 050B, 0511). A `JP (HL)` to where the model has no block now stops the run with what it found (it gave its
  time to the block before, silently), but while the targets are recorded.
- **The program's data from the 54**: the same runs with `--rom-reads` (`build/runs/*.reads`), and
  `tools/data_assets.py` with them: 5398 pieces, 1923189 bytes (21421 still from the dump: the listing's data with
  no form, 21077, and code read as data, 344; 10082 of the BIOS), `--check` 0 failures. rooms_trial, with the
  decompiled sound and the C's data from the pieces: identical in every frame, 0 reads over the bus where the
  pieces have none.
- **Merged into this checkout**: the ROM independence session's (the data the C reads by name and by address
  from the pieces, `docs/notes-rom.md`), the SDL session's (`game/`, `spa` on SDL 3 from the assets, the speaker's
  DC blocker: `docs/notes-sdl.md`) and the names session's first part (280 code labels of Valley Bell's at the C's
  function entries made func rows, the BIOS's 13 system calls named: `names.txt`, `tools/listing_map.py` 0.3.0).
  With them, and symbols.txt's `bios` lines taken as the BIOS's RAM by name (`typed_symbols`): 303 sub_ fewer,
  19 unk_ fewer, 0 reads of the ROM by address. Ten functions fewer (3089): all ten are tails of 1 to 6 statements
  that 2 to 4 functions share and that end in the call to KillObjectTree, a func row now, and the C copies them
  into those functions.
- **The names session's second part, merged after that C**: 2243 more names, 165 of the RAM without types, and a
  comment for each of the 3099 functions (`docs/notes-names.md`: the rules, what was checked and what was not). Most
  names and comments were not checked one by one against the listing, and the BIOS's are the least reviewed. 24 at
  random (14 of the BIOS, 10 of the game, each of at most 34 lines of C) were compared with the C and none was
  wrong; the 589 longer functions were not in that sample. The `comment` lines broke `extract_assets.py` and
  `ram_refs.py`: fixed (0.4.1, 0.1.1).
- **What the noise meter says of the C before that second part**, against `tools/noise_baseline.txt` (the C of round
  22, not saved again): the ROM merge gives `rom_names` -18, `rom_reads` -76, `data_reads` +70 (a new count) and
  `bus_access` +6. The first names and the BIOS's RAM by name, which were made together, give `bus_access` +27,
  `wide_access` +12 (all of them 6DA0: with no type it takes its widest access, the 32 bits that clear it and the
  bytes after it, and each write of a byte there became an `AS8` or an `AT8`: 14 new ones, and the two `AS32` of
  before gone; a u8 type for 6DA0 and names for the bytes after it are still to be tried),
  `flag_names` +15, `page_links` +10, `partial_writes` +8, `context_registers` +28 and `casts` +14. Not explained
  further yet.

### Where it was closed (29-11-2026)

The round was closed with its last run unfinished. **Nothing below is verified for the C the repository's names give
now: that C was never written to the end, built or run** (its generation was stopped).

- **Run**, with the C before the second part of the names, the decompiled sound and the data from the pieces,
  against the model with the recorded jumps: 31 scenarios finished, identical in state, picture and sound, and none
  that finished differed. Run alone before them, rooms_trial was identical too. Of the ten that differed, that is
  attract, boss_4-2, objects_1-2 and rooms_trial; setup, special_ring, special_stage, trial_end, true_ending and
  zone4 were not run again.
- **Cut while running** (no result): objects_6-2, posts_4-1, posts_4-2 and posts_5-2. **Not started**: posts_6-1,
  posts_6-2, rooms_duel, rooms_options, rooms_puzzle, rooms_ranking, setup, special_ring, special_stage,
  test_stage1, trial_end, true_ending and zone1 to zone6.
- `data_assets.py --check` gave 0 failures with the symbols before the second part; neither it nor
  `extract_assets.py --check` was run with the merged `symbols.txt`.

### What is next, a piece at a time

(The twenty-fourth round did 1 to 4, 6 and 9. Its own list is in its section.) Each is one session with its
own check:

1. Write the C with all the names and build it. Check: 0 functions not written, 0 gotos, it builds; the list of the
   named RAM whose declared width changed; whether the ten tails are functions again.
2. The assets with the merged symbols. Check: `extract_assets.py --check` and `data_assets.py --check`, 0 failures
   (the BIOS's func rows may move the last cut of the cartridge's data).
3. The 54 with 1 and 2. Check: 54 of 54 the same in state, picture and sound, with the decompiled sound.
4. The noise meter. Check: each count above the baseline brought down or explained, then `--save`.
5. `spa` (SDL) built from a clean checkout. Check: its hashes are the reference's, and it is played.
6. The data still taken from the dump (21421 bytes) and the BIOS's bytes. Check: counted, each with a form or a reason.
7. The cleaning, one kind of noise a session (flags, the registers' names, the bus, partial writes, wide accesses).
   Check: that count down, no other up, the 54 the same.
8. README's "Reading the C", when the counts are final.
9. tools/core moved on to arcade-decomp's `main`. The C here comes from the commit the submodule has, not from that
   `main`. Check: both programs written with it, and the 54 the same.

## What the twenty-fourth round found (the whole game's code, with no trace, 29 and 30-11-2026)

**What is verified**: the C that the repository generates (3117 functions, 0 not written, 0 gotos; the structure test has
0 problems and finds its 7946 planted faults). `tools/run_scenarios.py` compares it with `ngpref` in state, picture and
sound: **the 54 scenarios are the same** (486813 frames, checked apart too, byte for byte), and so are 13 new ones. The
runs had `--timing frames`, `--sound-timing`, `--copied-code` and `--power-off`, with every count of the chips at 0. 11 of
the new ones are in `tests/controls`, and `tools/run_scenarios.py` was run for all 65, with the C that the committed
tools generate (it is the same, byte for byte): 65 of 65 (it ran the 11 from there, and kept the 54's runs, as everything
they come from is the same). The 65 run 39108 of the listing's 49979 instructions (78.25%;
73.72% with the 54). Of the 11 new scripts, 7 say what they must reach, and reach it (94 places). `pause_story`,
`pause_trial`, `box_5-2` and `free_movement` do not say it yet.

**What it found, that no scenario had shown**:
- **The C stopped in normal play.** Its targets came from the recorded jumps, so it had none of what no scenario ran:
  342 of the 1655 objects' routines (looking up, drowning, an air bubble, the corkscrew, the box...), the pause's menus, 9
  of timer 0's callbacks and 64 cases of 19 jumps. Now `tools/static_targets.py` takes every target, and
  `tools/decompile_program.py` every register bank, from the code and its data. The runs only check them. What can't be
  followed stops the generation. `tools/check_code_targets.py` looks for missing targets in the C's text, with none of
  that code, and what is left has to be in `tools/code_targets_accepted.txt`, each thing with its reason. The 97
  functions that nothing known gets to are in `tools/unreached.txt`. What is not proved is in `docs/notes-rom.md`, "Open
  remainders".
- **A tail call lost its result** (the shared core; since 28-10-2026), a table was read past its end (InitializeObj's),
  and 7 switches went on with an unknown target. All are fixed, each with a check that the generation stops on.
- **The sound model's frame 2405** (`setup`) was the reference's fault, not the C's: what the TLCS-900/H wrote to the T6W28
  had the clock of the model's Z80, which can be ahead of the console's time (`docs/notes-sdl.md`). With it fixed, the
  two Z80s start the same functions and turns at the same times in `setup` (148639 pairs) and `neo_south_island` (940629).
  That was with the rule before the sound's fix (below), and has not been made again.
- **`run_scenarios.py` keeps a result only with everything that it comes from.** The script before it did not look at the
  scripts, the save, the options or the assets, so it could have taken an old result as a new one.

**Open, the most important one first**:
1. **The sound's timing model: the decision is right now, the times inside a turn are not** ("The sound's timing
   model", below). Left: everything in a block still happens at its start, and the Z80 runs a whole turn ahead. The writes to
   the T6W28 are not where MAME's own timing puts them. With no model, `neo_south_island`'s first 25885 are the same ones in order,
   up to the effect of the A button (about frame 1401). After it the order is not checked. There is a weak tail of about
   25 ms near 19.22 s that MAME does not have (the phase of a tone is likely, not proved). The driver's start is run
   whole and ahead too: its ticks are about 4480 clocks earlier than with no model, and 3 loads are done one frame
   earlier (of the 13 scenarios compared with no model; the pictures are the same). The two Z80s' functions have not
   been compared again with the new rule (about 4 hours; it is in the closing).
2. **The values that the C lost: fixed on 1-12-2026.** They were 16-bit writes in called functions that became writes
   of the whole register (3A556A's `LD IY,0`; 7 functions), and the address in the register at a call through it
   (asJ9_CallCode, CopyFontTile, sub_39F265). No use of them that the game is known to reach was found (that is not a
   proof), and no scenario showed them. The core's settings are `dataflow.THROUGH_CALLS` and
   `expressions.CALLS_MUST_WRITE`. The first one needed one more change: what it adds was lost after the solve
   (`outputs()`), which left 9 faults in 5 functions. Now it is kept, and it goes round again until nothing changes.
   **Each generation now checks it**: what each function and call needs against what the C gives it, and the code before
   and after the cleaning (`handed_in.py`, `needs.py`, `sameblocks.py`), and that each saved register is put back
   (`preserved.VERIFY`). It is strong testing (15 sets of values for each block), not a proof. Checked:
   - 0 faults in the 3117 functions: 9978 calls, 38894 values that calls need and 18878 that functions need. 5 needs are
     settled by hand (`SETTLED`, with their reasons). With one more that is out of date, the generation stops on it. The
     structure has 0 problems, and its 7946 planted faults are found.
   - The XWA mask's six conditions, on the new analysis, C and runtime: all hold, with 25 of 25 planted faults found.
   - The C's changes: 155 functions. `table.c` and the entries are the same. No change keeps less of a register than
     before, and no name's widest variable is narrower. 25 declarations that nothing used are gone, and the build has
     no warnings. 6 of the functions were read in the listing (DoHUD_Main, CopyFontTile, BlendColour, SndTst_DrawSpr,
     SetFGCellGone and Obj_HbFloorChk): the new C is right, and the old one was not. Not every change was read there.
   - 65 of 65 scenarios against `ref_26` (`setup` up to 2404). The assets' pieces are the same.

   There are 280 more partial writes (6308 before, 6588 now): flags-16 took 752 of them away (5836, in 3b below). Not
   followed: `exit_live` is not at its last value, with or without these changes.
3. **The runtime's chips beside MAME's: closed on 1-12-2026 (console-decomp's `ngpref.cpp`).** An input that comes in
   the middle of a part (a step of the time, a register's write or a micro DMA that MAME's chip has done and the
   runtime's has not) is now compared twice: what it changes (the lines, `nmi_state`, `check_irqs`, INT0's, INT4's and
   INT5's requests, timer 0's changes) as it comes, and everything when both chips are done. Before, only the second:
   an input that a second one hid in the same part was not seen (`setup --chips-wrong level 1` gave 0). With the sound's
   model of 1-12-2026, every input in a part is alone in a step, but for setup's write to TFFCR (the driver's start:
   INT5 cleared, then raised). The log says how many inputs were compared as they came, how many another followed in
   the same part, and where the first of those is. Checked with ref_26's options, 15 runs (`setup`, `rooms_duel` and
   `special_ring`; 12 with a planted fault), each as it was predicted before the run, with the hashes the same:
   - with no fault, every count 0, and 1403, 6089 and 18344 inputs compared as they came (setup: 1 followed, place 1,
     in the write at frame 1848);
   - **`setup --chips-wrong level 1`, the fault that was missed: 1 state**, at that write ("level: MAME 00000000,
     runtime 00000001");
   - `level 2` (38631 states and 1 interrupt check), `request 1`, `2` and `3` (1 each), `request 1404` (none: there are
     1403 places), `rooms_duel` `request 1` (1) and `level 1` (10692), and the four faults of before (`step`, `input 1`
     and `2`, `port`: 1 each).

   Not checked by a fault: `nmi_state`, `check_irqs`, INT0's and INT4's requests and timer 0's changes (every input in a
   part is INT5's), and the micro DMA (no run has one). The other scenarios get the new line when the whole reference is
   made again (the closing): there, the inputs compared as they came must be all those in parts, and none followed but
   in setup.
4. Scenarios: `drown_4-1` never gets to the bubble, and the corkscrew's first entrance needs its speed poked (its comment
   has to say so). Their scripts, the trials' and the Japanese ones are not in `tests/controls` yet. The comments of
   `rooms_puzzle`, `rooms_trial`, `rooms_ranking` and `trial_end` say things that the scripts do not do: no puzzle is
   finished or viewed, ADVANCED and the RANKING are not opened, and no letter of a name is typed. The link (2971
   instructions) has no scenario: no program here has a second console.
5. **A read with no data: closed on 1-12-2026 (pieces 58 and 63).** The board knows the cartridge's size with or without
   its dump: past its end a read is 0, as MAME's, and is not missing. A byte that the cartridge or the BIOS has and no
   piece does **ends the run** (status 2, with the bus's address), over the bus too, where it was a 0 that went on. At
   the end of a run, `ngpref`, `ngpref_decompiled` and `spa` list every read over the bus that found nothing from the
   hand-over on, by kind (nothing there, past the cartridge, no piece) and by 64 KB. `tools/run_scenarios.py` takes the
   counts it knows (`PAST_CARTRIDGE`, and `NOTHING_THERE` from piece 63). In s7: CTest 18 of 18 (`ngp_no_data` new), 65
   of 65 against ref_26; 64 scenarios with 0 of all three; test_stage1 (level 0F, whose objects read past their tables)
   222691 where nothing is, 19445 past the cartridge (in three blocks: 860309, 8E196E and 9A0109) and 0 with no piece.
   Where each of test_stage1's comes from was not followed (its hashes are the reference's). What MAME gives past the
   cartridge and where its map has nothing (0) is MAME's core, not read here. A stop over the bus in a real scenario is
   only checked by CTest, at the board.

6. **`spa` (`game/`) was changed and not played since** (played by Sebas on 2-12-2026, with s11's C: "anda perfecto") (the save's file, the messages, the speed of its sound). It was built
   after the sound's change (30-11-2026) and, with no window, its picture and its samples are the reference's in every
   frame from the hand-over on, in 7 scenarios (attract, boss_1-2, chaotic_space, debug_menu, neo_south_island,
   rooms_options and true_ending). The other 58 were not run with it.
7. **The Z80's code out of the assets (pieces 59, s8, and 62, s11).** `ngpref_decompiled --run-decompiled
   --decompiled-sound` stops when the Z80 starts after the hand-over with a driver that is not the game's
   (`--sound-driver PIECE ADDRESS`, or timing.txt's first bytes), so MAME's Z80 never runs in the C's place; and
   `--z80-code 3F1C1E FILE` hashes the driver's code as 0 on the reference's side. Checked on neo_south_island, with
   pieces made with no `--from-dump` (1895 bytes of the Z80's code in 124 places, all hashed as 0 in the last frame): the
   reference with no new option is ref_26 byte for byte; with `--z80-code`, only its picture is ref_26's; **the C with
   those pieces gives that reference's three files byte for byte**; the C stops (status 2) with the wrong piece and with
   none, and refuses a name that is no piece. CTest 19 of 19 (`ngp_z80_code` new). Since s11 (piece 62) the scenarios
   run on pieces made with no `--from-dump` (`stage.py --pieces=--exact`), `run_scenarios.py` stops before any run when
   `z80_code.txt` has no places, and a reference's run counts only when its log has all 1895 bytes. The whole reference
   was made again with these options (`ref_62`): the 65 of s11's C against it, 65 of 65. Against `ref_60`, as predicted
   in all 65: the picture the same in every frame, the state and the sound the same up to the frame the hand-over is in
   (455; 1850 in setup, whose boot hands over later), where the game copies the driver, and different from it on. Not seen: a second load of the
   driver that is missing or late in the C, if nothing else changes, and a 0 written over one of its code's bytes on one
   side only.
8. **The battery's wait (piece 60, s9).** `frame_waits.c` waits a frame in `Bios_ReadBatt`'s loop on `BattFlags` (6F89)
   bit 7 (FF1E9A), as the reference's BIOS does. Only `setup` presses the power button, and only its trace has
   `Bios_PowerInt` and the give-up (FF1EA7). The whole reference was made again (`ref_60`): the 65 of s9's C against it,
   65 of 65, and `runtime-60-battery.py` against ref_26 "65 scenarios: as predicted" (only setup changes, and it reads
   9FFFF8 and 9FFFF7 once each, past the cartridge: `PAST_CARTRIDGE["setup"] = 2`). Must fail: s8's C on setup against
   ref_60 differs (the console goes off in frame 2437 of the reference and 2405 of the C).
9. **The BIOS's palette from the assets (pieces 50 and 61, s11).** The 16 bytes of the BIOS's first set of monochrome
   palettes are no longer in console-decomp's `bios.c`: `ngp_boot.mono_palette` gives them (`NGP_BIOS_MONO_PALETTE`).
   `ngpref --boot` takes them from the dump, and `spa` from the extracted assets (`tools/forms/records.txt`'s `FF50B5 16
   ids16` line, `table_FF50B5` in `assets/tables/bios.txt`), or it does not start. **Anyone with older extracted assets
   has to extract them again.** CTest 20 of 20 (`ngp_bios` new: each of the 16 bytes changed alone changes only its 8
   writes; with `mono_palette[0]` in place of `mono_palette[index]` it fails). `ngpref --boot` on neo_south_island:
   "unlike 0", its picture and sound ref_26's. `spa` built with it (2-12-2026, s11's C, the local SDL), on
   neo_south_island without `--handover-state`: its state, picture and sound hashes the same as the `spa` before 61
   (30-11) in all 2546 frames, its picture and its sound samples ref_26's. Planted: the first byte of `table_FF50B5`
   changed in a copy of the assets and the pieces made again: the state's hash differs from frame 455 in all 2546
   frames, the picture and the sound do not (the K2GE's monochrome palette is not shown in this mode); the piece taken
   out: `spa` does not start, with the message above.

**The decisions of 30-11-2026**: the power off is the host's (`setup` is compared up to the frame before it); the wait for
the battery's reading will take time, in a stage of its own (done on 1-12-2026, 8 above); the 16 bytes of the BIOS's
palette table in console-decomp's `bios.c` will come from the extracted assets (done on 1-12-2026, 9 above; the old
commits have them); 20001F
is read through `off_20001C`, `u8[4]`; and the faults of the shared core are looked at in the other games after this
one is closed, with nothing changed in them before that. SDL is built from a copy that is already on the computer
(`SPA_SDL_SOURCE`): nothing is downloaded.

**How far the C is from the port's bar** (99% of the lines faithful by the core's rule, as the other games count them):
**71.2%** for the C before the missing targets (41996 of 58986 lines), **85.5%** for s11's (2-12-2026: 46044 of 53884
lines of code, 1154 of 3119 functions), **85.7%** for s13's (46172 lines, 1283 functions: the meter counts only the
results copied back before an early return, and the variables have names). By a stricter rule, in which a name taken
from a register, a temporary, a stack slot or an address counts too, 16.8% at most before, 27.3% for s11's (14689 lines)
and 37.3% for s13's (20084 lines). The ceilings, each one on
top of those before: the objects' type with the fields that have names 82.7%, each kind of object's own fields named
91.3%, the hardware 92.4%, XIX's and XIY's types 95.4%, the BIOS's objects 95.8%. With no access by address left it would
be 98.13%, and 99.22% with the results copied back gone too. The parameters, results and local variables have names
since s13 (2-12-2026): 3366 of the 5067 that can have one (3571 lines of `names.txt`), given where the code shows the
value's role and left as the register's name where it does not. `tools/noise_baseline.txt` is s13's (2-12-2026).

### The sound's timing model (30-11 and 1-12-2026)

**What was wrong.** When the game loads a song, it sends the Z80 the command C1 and tries 100 times for its answer. With
MAME's own timing the game sees the answer, and with frame timing and no model too (but for two loads, below). With the
model it never did, so each load that got there restarted the sound driver (ReloadSndDrv). **The reference and the C
shared the model, so the scenarios were the same and could not show it.** Two causes, both from taking the console's
interrupts only when the next turn of the driver starts:
- **The NMI**: C1's last look comes at most 1307 clocks after a turn's start, and the turn takes 1310. The short wait of
  frame timing (792 clocks, MAME's is about 3190) made it fail every time.
- **The IRQ** is one flag: of two ticks asked for in one turn, one was lost. `neo_south_island`'s song lasts 20.780 s with
  MAME's own timing and with frame timing and no model, and lasted **21.573 s** with the model (3.82% more). The song takes
  the same ticks; the model lost 190 of them. Of the IRQs asked for with the Z80 running, it lost 2.85% in
  `neo_south_island`, 10.53% in `chaotic_space` and 4.84% in `boss_1-2`. With no model, 0 in the three.

**The fix (the user's choice, out of three)**: at the main loop's top, the Z80 first takes what was asked for, then stops
if its time is past the console's, and else runs a turn. So an NMI and an IRQ are taken when they are asked for, between
two turns. An IRQ asked for before the time of the start's write to its port is lost, as with MAME's own timing: the
start runs with the interrupts off, and that write takes the line down. It is the same rule in the runtime
(`sound_cpu.c`) and around MAME's Z80 (`ngpsound.cpp`). The C that the decompiler writes, the blocks' times and the waits did not
change. `neo_south_island`'s song lasts 20.781 s, with 5089 IRQs asked for and 0 lost. The user listened to it beside
the original's.

**How it was checked.** All the references are new (`ref_26`), and the kept runs from before are not to be compared with
the new C:
- The C against the new reference: 65 of 65 scenarios in state, picture and sound (`setup` up to 2404). They share the
  model, so this says nothing of the rule itself. The next ones do.
- The instructions that run, in the 54 scenarios of the rounds 20 (MAME's own timing) and 21 (frame timing, no model):
  the sound's functions are round 20's in 54 of 54, and all of the instructions are round 21's in 54 of 54. With the old
  model, 1 and 1.
- The pictures with no model (round 21's) are the new reference's in every frame of 53 of the 54 (487009 frames). The other
  one is frame 2138 of `rooms_options`: the room's load sends 4 commands, and their answers come at once, as the Z80 is ahead.
  The game's wait then takes no time, the screen comes on while the frame is being drawn, and lines 4 to 8 are another
  picture's. From 2139 on they are the same. MAME's own timing gives neither of the two pictures.
- `test_sound` fails with each of 11 planted faults (`docs/notes-sdl.md`). With the old file, or with any of four parts
  of the rule taken out of the C only, `neo_south_island` differs from the reference.
- **Against MAME's own timing, each of the 65 scenarios run twice** (`against_mame.py`): 0 IRQs lost out of the start,
  0 NMIs not taken, and the same restarts in the loads that match. They are matched by the order of their groups, and
  **that is less than it seems**: in 5 scenarios the two lists go apart, and in 8 more some of the loads that match are
  17 to 799 frames apart, so they may not be the same ones. With MAME's timing the game can go another way.
- With no loads to match: **a stop of a running Z80 within 8000 clocks of a command is what a wrong restart looks
  like**. With MAME's own timing there are 0 in 134 stops, and with the fix 0 in 133 (the 65 scenarios in both).
- Those 13 scenarios with frame timing and no model, against the fix: the same pictures in every frame, the same loads
  by their groups, and the same restarts but two. **Those two are faults of the run with no model**: in `objects_6-2` and
  `true_ending`, a load restarts the driver 787 clocks after a command. In `objects_6-2`, the Z80 had answered at 358, but
  that run brings the Z80 up to date only at the console's events (at 307, and the next one at 822), and the wait is the
  short one (MAME's, about 3190, is enough). With the Z80 brought up to date at each look (an experiment, in a copy),
  the two restarts are gone, and the loads, their frames and the pictures of both scenarios are the fix's. With no such
  change, the copy's run of `objects_6-2` is the kept one, byte for byte (`true_ending`'s was not made).
- In those 13, the loads are in the same frames too, but for **one in each of `boss_3-2`, `objects_5-2` and
  `objects_1-2`, done one frame earlier with the fix** (with the same pictures). A load waits for the driver's counter. With
  the fix, its write in these three is 4245 to 4537 clocks earlier, and the driver's ticks about 4480 (0.04 of a frame). The
  ticks are apart from the driver's start at the title (frame 604), which the model runs whole, ahead of the
  console's time. How that moves them was not followed in the code. The fix did not bring it: in `neo_south_island`,
  the old model asks for the first IRQs of that start at the same times. It is a limit of the model (open item 1).

### Where it was closed (30-11-2026)

What is committed is the state that was verified. The pieces that wait are not in the repository. They are in the working
copy's `build/r25/`, which git ignores: `STATUS.md` (everything that was done and decided, in order; the last entries
replace the ones before), `patches/` and `shared_notes/` (each piece frozen, with its notes and tests, and the state
each session left), `rehearse.py` (applies all that waits, in its order, to a copy of the files), `apply_patches.py`
and `stage.py` (a whole stage: the C, its checks, the build and the scenarios; it stops at the first failure). **The order in
which they go in**, one stage at a time. From 1-12-2026 a stage takes two pieces with one generation, build and run
of the scenarios, and a piece that cannot change what the game does (names, comments, documents) is compared, not built:

1. The sound's timing model: done ("The sound's timing model", above; `shared_notes/runtime-56-sound-top.md`). Every stage
   from here on is compared with `ref_26`.
2. The lost values: done on 1-12-2026 (2 above; flags-14, 15, 17, 18 and 20, with types-6's change to the core's
   `renumbered()`; the stage is `s4b`).
3. Names and the registry: done on 1-12-2026 (types-10, 11 and 13, with 13b; the stage is `s5`). 207 routines of the
   objects' and the tables' targets have names (203 from types-10, where 20 are neutral, and 4 from types-11). They come
   from their code: most have never run in a scenario, and none was checked in the game. `listing_map.py` gives the old
   `symbols.txt`, map and `assets.txt` exactly with the old names. With the new ones, only the new rows and comments change.
   - The C against the one before: 3099 functions are the same but for names and comments. The other 18 also have
     20001F's 23 reads as `off_20001C[3]` (its type is `u8[4]`, the user's choice: it is how the C reads it, not four
     separate things). The 7 tables that no function uses are gone from the registry (36 left of 43). The comparison
     finds 9 of 9 planted changes. 34 table reads are proved, and 12 are by address.
   - An index after a + is in parentheses when it needs them (`ADDED_IN_PARENTHESES`, off by default: the other games
     have the fault while it is off). No function of this game changes by it.
   - The map queue's nine functions are "Unused" in their comments: only AddToMapQueue adds to the queue, and
     nothing calls it. `code_targets_accepted.txt` has the same 194 things, 10 of them with their functions' new names.
   - **Anyone with older extracted assets has to extract them again** (`tools/extract_assets.py`): two pointer tables
     name functions that have other names now, and `data_assets.py` stops on them. The new extraction is the same but for
     those two lines, and its `--check` against the dump has 0 failures. In the pieces only those two names change.
   - 65 of 65 scenarios against `ref_26` (`setup` up to 2404).

3b. The partial writes and the flags that statements read: done on 1-12-2026 (flags-16 and flags-12 together; the stage is
   `s6`). flags-16 (`dataflow.PASSES_BY_PART`, with `narrow_passes` in `write_c` after the signatures): what a call reads
   is worked out for each part of a register it hands back, not for the whole register, so a write of one part whose
   other parts nothing reads after the call needs none of them; 14295 of 14762 parts read less. flags-12
   (`conditions.FLAG_READS`, and the console's lift no longer shifts by 0 for bit 0): an SCC's condition or an ADC's
   carry is the comparison or the value that set it, as a branch's flags are. It changes the analysis.
   - handed_back and handed_in: 0 faults. The structure test: 0 problems, and its 7946 planted faults are found.
     `code_targets` 194 of 194. The lift's check, written again: 1391 instructions, 278200 states, 0 failed.
   - The XWA mask's six conditions, on the new analysis and C: all hold (the same 1662 boundaries), with 25 of 25
     planted faults found.
   - The C against `s5`: 432 functions. In 284 places a write of a part is now a write of the whole register, and 105
     declarations are gone. Read: `ABPropPlfrm_H` (only XWA's top half went through `ConvertToScrPos`, and nothing reads
     it after) and `ActSel_Trial` (a load of XWA before a tail call is gone: the global XWA's top half at the end is
     another one, which is right only by the XWA mask). Not every change was read.
   - The noise: partial writes 6588 to 5836, flags' names 1257 to 873, lines 61580 to 60882, casts 8228 to 8079.
     Stack names went up, 152 to 162, as flags-16's notes foretold (a pushed value is now an expression): not read one
     by one.
   - 65 of 65 scenarios against `ref_26`. CTest 17 of 17. The planted settled need was not tried again: handed_in's
     own code did not change.
3c. Four sessions at once, this one alone generating, building and running (1-12-2026; the stages `s7` to `s11`). Each
   stage that can change the game was built and run against the reference of its day; each that cannot was compared.
   - **s7**: the types' first pair (`struct Object`, `BObj`, `Joypad` in `program.h`; an object's fields by name:
     `OBJECT(xiz)->State`), with 58. 1662 starts are the program's object routines (as foretold), 3675 pointers come
     from callers. `handed_in` keeps a field (`->SprKey`) apart from a variable of the same name, and
     `check_code_targets.py` reads a routine stored as `OBJECT(..)->State`. 65 of 65 against `ref_26`, CTest 18 of 18.
   - **s8**: the second pair (types-9: 7 poked routines, 1655 starts; types-1d: the BIOS's entries take no Object from
     their callers), the results copied back joined at one end (flags-21, `JOIN_EXITS`: 120 functions; copies back 1509
     to 1100), 57 and 59, and the assets' first pieces (35, 36: the extraction lists what it wrote and never writes over
     an edit; each form builds its exact length). 65 of 65 against `ref_26`, CTest 19 of 19.
   - **s9**: the third pair, 60 (with the whole reference made again, `ref_60`), 63 and the assets' edits (37: the pieces
     need `--exact`). 65 of 65 against `ref_60`. The XWA mask's six conditions hold again on its analysis and C (the
     same 1662 boundaries; 15 of 15 planted faults found), with the object loop in the types' form.
   - **s10** (C only): the data marks (step B's first part, `DATA_MARKS`: 1471 operands of 1471 instructions name a data
     label, 0 are not their label's address), the facts (`facts.txt`: 2162 bytes the C reads as data), `handed_in.WAY_OUT`
     (a live scratch register at a way out is reached only by the global; 0 faults), and the types' notes (no C change).
     The C is s9's byte for byte. **The facts' proof**: two generations with 1910601 of the data's bytes changed (all
     but the 2162) give the same C and facts; a raw read planted is found.
   - **s10n2** (C only): the data's names (`DATA_NAMES`: 2069 constants by name in 809 functions). `tools/check_marks.py`:
     with the names put back as numbers it is s10's C; 16 numbers left in the data's range, all 12 addresses explained;
     6 of 6 planted faults found. `code_targets` 187 of 187.
   - **s11**: 50 and 61 (the palette), 62 (the scenarios on pieces without the driver's code, the whole reference again,
     `ref_62`), and the types' last pieces: the hint at InitializeRNG (its buffer for `Bios_RTCGet` is no Object),
     each kind of object's own fields where two kinds share an offset (Boss5 2A/2C, Obj4E 2E-32, Boss6 2E), and local
     names in lower case. 65 of 65 against `ref_62`, CTest 20 of 20, 62's check as predicted.
   - What was read and closed with no change (spa-flags): `split_webs` (answered, not decided), Bios_ComTxInt's
     register 2, `exit_live` short after the context passes (nothing reaches the C), the scratch registers (what stays
     global really crosses: not made local), the 5872 partial writes (5722 in place, 150 mixed: per-part registers
     would be step B's size for 1%). The three left open were closed on 2-12-2026 (spa-flags2, `shared_notes/flags2/`):
     the lost bits in 10 functions are kept by `THROUGH_CALLS`, `CALLS_MUST_WRITE` and flags-20 (handed_in, 0 faults on
     every generation that has 20, with these as its planted faults); the by-part model stays a remainder (5872 partial
     writes, 5722 in place, 150 mixed: step B's size for no gain on the faithful measure); of the 74 functions with copies
     back, 61 (128 lines) were a false count (copies at the function's one end) and the meter no longer counts them
     (flags2-3a), and 13 (60 lines) are real: 8 would need a control variable, 5 a `break` the writer does not make
     (`split_small_exits` stays off). The generation prints them ("ways out left", flags2-3b).
   - **s12** (C only, 2-12-2026): the C in files by theme (`tools/program_files.py`: 56 files, each function in one,
     0 in `misc.c`); each function's text is s11's. **s13**: the variables' names (spa-names-a and -b); its C is s12's
     but for 16991 renamed tokens (`build/r25/scripts/renames_only.py`, a planted one found), so it was built (CTest 20
     of 20, `spa` too) and not run. `check_code_targets.py` now knows a function's own variables by name.
4. The types: done but for what the scenarios can't show. A wrong field's name is only found by reading: spa-types read
   s7 and s9 (one false name and two shared offsets, fixed in s8 and s11).
5. The runtime: done (57 to 63; 1 to 9 of the round's list above), and `spa` built with 58 to 63 (2-12-2026, 9 of the round's list). The
   data's addresses by name: done (s10, s10n2). The variables' names: done (s13).
6. The closing: the whole reference and the scenarios again with the last programs, the two Z80s' functions in all of the
   scenarios (about 4 hours), `spa` built from a clean checkout and played, the noise explained and saved, the C in files by
   theme, and the README's "Reading the C" with each remainder and its number. Done on 2-12-2026: `spa` built and played
   (with s11's C), the noise explained and saved (s13's), the files by theme (s12) and "Reading the C" (s13's numbers).
   Left: the whole reference and the 65 again with the last programs, the two Z80s' functions in all of them, and `spa`
   from a clean checkout.
   - **The clean checkout** (4-12-2026): a clone of GitHub (b7fd01f, the core at 444da67, the console at 5b5d0b1), with
     only the dumps and Valley Bell's release brought in, and the README's steps, each against the working copy's.
     The listing the same but for its dates; `symbols.txt` and `assets.txt` as committed; `setup.nv`, the assets and
     the pieces (5235 files) the same; the program's C from scratch (no cache, no traces) s13's but for the dates (and
     `facts.txt`'s hashes of the files, each side's own); 0 warnings, CTest 20 of 20, `spa` built. **The whole reference
     made again by the clean `ngpref` is `ref_62` in every file of hashes, and the clean C is the same as it in 65 of 65
     scenarios.** The clean `spa` gives the hashes of the `spa` that was checked and played on 2-12-2026.
   - It found two faults, both fixed: the README had no step for the disassembly (`build/asm/`, which the decompiler,
     the assets' tools and the checks read), and the sound's C took the targets of the `JP (HL)` at 05E5 from the
     runs' records (`build/runs/*.sound_jumps`), which a clean checkout does not have: without 050B (from the table at
     09FB, in the sound data the game loads) the C had 68 functions and `timing.txt` three blocks less, and `attract`
     and `objects_1-2` would stop. `tools/decompile_sound_program.py` keeps the 14 now (`RECORDED`); its C is the same
     with and without the runs, and the same as before.
   - **The two Z80s' functions in all 65** (4-12-2026, on the clean checkout): MAME's under the timing model and the C's
     write the functions they start (note 23's pair test, every scenario whole). The traces change no hash. Note 23's
     rule fails in every scenario, at the first interrupt taken at the loop's top: today's runtime takes it there
     before it starts the turn (`sound_cpu.c`, `ngp_sound_run`), as MAME goes on from the top after the handler; note 23
     was written for the loop before fix A, which started the turn first. With one rule more (such a turn is the
     model's 026B after the return, after what the handler started, and the C starts it at exactly that time) and one
     gap read in the listing (06FA falls into 0705 by a `JR Z`: 10 clocks, a path no old trace had), **all 65 are the
     same: 199854254 pairs, the same functions and turns in the same order, each at an allowed time; 1914159 turns
     after an interrupt, all at the model's exact time.** The rule was written after seeing `setup`'s difference, so it
     was tried on `setup`'s real trace with 21 planted faults (a moved turn 10 later, 2 earlier, in the old order or
     left out; a turn 2 later or twice; a function left out or another): all found. Limits: 04BA, 0507, 069A and 06FA
     still let any of the four gaps pass (no old trace had them); the times between two starts are not seen.
   - So the closing is done: the C, the sound and `spa` are what the reference is, from a clean checkout.

## Before the port: 99% faithful (the plan, 9-12-2026)

The closing proved that the C is the game. It did not make it the C that the descompilado-prolijo standard asks for
before a port (its rule 10): the faithful measure at 99% of the lines or more, each remainder counted and explained,
the assets by name, nothing of the ROM's layout. Sebas, 9-12-2026: "lleguemos como en todos al 99, y que quede ese 1%
que es el mas largo de todos". What is left after 99% (the shared scratch registers, which the strict measure counts,
and the C free of the CPU) goes on beside the port, as with OutRunners.

**Where it starts** (`tools/noise_report.py --kinds`, s13's C):
- Faithful: 46172 of 53884 lines (85.7%), 1283 of 3119 functions (41.1%). 99% leaves at most 539 lines that are not;
  today 7712 are not.
- What keeps a line from being faithful when it is the only kind there: unk_fields 5504, bus_access 1620, data_reads
  120, mixed_partial_writes 79, invalid_jump 71, copy_backs 60, unk_names 28, control_variables 12. 218 lines have two
  kinds or more.

**What the meter did not count** (noise_report 0.1.5, 9-12-2026, in the baseline from then on). Each was planted in a
copy of the C and the count went up by exactly one, and not at all for a call inside an if, a `sub_` name, a number that
is no routine's address and an address in a comment (7 of 7):
- `chained_functions`, 829: a function whose last statement, at its own level, calls the function at the next address.
  In the listing, 809 of them are one piece of code that goes on into the next (765 straight on, 43 after a call, 1 by a
  jump to it). The other 20 reach it another way (10 end with a RET, 10 jump elsewhere): a tail the writer copied. Each
  entry is a state that an object keeps (`BadnikDestroy`, `BadnikExplode`, `BadnikFlicky`, `BadnikRemove`,
  `BadnikWaitFar`), and C can only say it as a call at the end: it has no function with two entries.
- `address_names`, 687 distinct: names made of an address, but the `sub_` functions (their own count, 98). 469 labels
  with an address in their name (`HbBdy_3D0FD0`), 77 `byte_`, 76 `off_`, 41 `word_`, 9 `dword_`, 7 `nullsub_`, 6
  `asc_`, 2 `stru_`.
- `code_numbers`, 3578: a routine's address written as a number, which the listing writes by its name (`LD XWA,
  loc_3D3121`; the C has `OBJECT(xiz)->State = 0x3D3121u`): 1722 in a `->State =`, 1199 in a register, 21 as a call's
  argument, 11 in a compare, 625 elsewhere.

**The rounds, in order.** Each one: measure, change the tool or `names.txt`, generate, verify, measure, `--save`. Two
steps for each build (as in the closing); a round of names alone is compared, not built.

1. **The objects' fields** (unk_fields: up to 5504 lines, to about 95.9%). 4448 of the uses are offsets of every object
   read as `OBJECT(xiz)->unk_NN`: 21 offsets, 18h and 38h to 4Bh (most in 3Dh, 38h, 3Eh, 3Fh, 42h), the bytes each kind
   of object uses its own way. 1249 are a family's own (`Obj20.unk_3E`) with no name yet. By file: bosses.c,
   special_stage_objects.c, boss_last_utopia.c, badniks.c, zone_gigantic_angel.c, objects_common.c, time_trial.c.
   1. The tool: each object routine's family, taken from what its object is (the states its loader and its states
      store), not from its name alone, so that an every-object offset in a family's routine is read as the family's
      field. A routine several kinds share (`DoBadnikFrame`, a badnik's end) gets the field of the record they share.
      It changes the C's types: built and run.
   2. The names: each family's fields in `names.txt`, by file. Names only: compared.
   **Done 10-12-2026 (s14b, built and run):** faithful 51433 of 53877 lines (**95.5%**, from 85.7%) and 2182 of 3119
   functions (70.0%, from 41.1%); strict 24101 lines (44.7%, from 37.3%); the unnamed fields from 277 offsets on 5693
   lines to 20 on 253.
   - The tool (`tools/decompile_program.py` 0.10.0): a routine's family is its name's, a `family FUNCTION FAMILY` line's
     where its object is another kind's (87 lines), or the family of the objects that store it as their state. A
     family's view in `program.h` has the fields its code reaches, named by `names.txt`'s `scoped` lines (889 in 218
     families, written by Sonnet agents file by file against the listing, `build/r26/fields`, and a second pass for
     the fields that were left).
   - XIZ through calls (`tools/core`'s `pointers.py`, behind two settings off by default): the running object is kept
     through calls that go round (`KEEPS_CYCLES`: the greatest fixed point over all functions at once, where a cycle
     stopped it before) and past calls that never come back (`ENDING_EFFECTS`: `KillObjectTree` ends in
     `KilledObjState`). The unnamed fields went from 566 lines to 361 and to 290 with them.
   - `tools/variable_names.py` 0.1.1: a local that holds a field's value is named after the field already
     (`pos_x`); the `local` line that names it so too is accepted. `ContSel_Run`'s `level` was two variables after
     that: the chosen level, and the same with its act bit cleared (`act1_level`).
   - `tools/listing_map.py` 0.5.1: no field has the name of a variable or data of `symbols.txt`, which `program.h`
     writes as macros. s14's build stopped there (RoomMgr's `GameMode`, now `NewMode`); s14b is s14 with that name.
   - What went up (in the baseline from s14b, and neither in the faithful rule): `part_reads` 128 to 130 (Obj10's
     `ClrTmrOrHop` and Obj57's `FlickerTmr` are words whose high byte the game reads alone, and `sub_3CA002` reads the
     whole part of the special stage's 16.16 `TubeDepth`), `casts` 8923 to 8965 (signed fields written into a
     register's low word: `(uint16_t)OBJECT(xiz)->Obj5D.HalfLen`, where `unk_42` was unsigned). `split_stores` went
     down, 25 to 18, and `wide_access` 220 to 158: stores and reads of a field's own width.
   - What is left of them: 253 lines through a pointer with no family. 62 at XIZ in the routines every kind of object
     goes through (`LoadObjects`, `LoadLvlObjects`, `InitializeObj`, `ShowPtsSprite`, `StepRankMarkAni`...), the rest
     at a parent or a child (`boss`, XIX, XIY), and 5 after `KillChildObjs`, which really changes XIZ: round 2's types
     of pointers.
   - Checked: the structure test (3117 functions, 0 problems; the faults planted all found), CTest 20 of 20, the 65
     against ref_62: 65 of 65 the same in state, picture and sound.
   - Now, by the kind that keeps a line from being faithful when it is the only one: bus_access 1748, unk_fields 236,
     data_reads 125, mixed_partial_writes 118, invalid_jump 71, copy_backs 60, unk_names 28, control_variables 12;
     2444 lines are not faithful, 99% leaves 538.
2. **The bus at a worked-out address** (bus_access: up to 1620 lines, to about 98.9%): a type for what each pointer
   points to. By the pointer: the stack in memory (`memory_sp`, 154: the program reading its own stack, to be decided,
   counted and explained or the values by name), XIX 147, XIY 130, XHL 93, XIZ 92 (an object's other records),
   `dest` and `src` 97 (MEMORY_ROUTINES if copying is all the routine does), `camera` 52, `chip_base` 38, `map_record`
   29, `lvl_data` 28, and 58 at a number or an expression. By file: best_times.c 135, palettes.c 80, tilemaps.c 78,
   camera.c 67, level.c 67, animation_scripts.c 66, player_collision.c 65, special_stage.c 65.
3. **The small ones** (about 370 lines): data_reads 120 (by name where the address is fixed), mixed_partial_writes 79,
   invalid_jump 71 (the tables' real length), copy_backs 60, unk_names 28, control_variables 12. What stays is counted
   and explained in the README. 99% needs nearly all of 1 to 3: the margin is 539 lines.
4. **Names** (compared, not built): the 98 `sub_` and 7 `nullsub_`, the 687 address names, and the 207 routines named on
   1-12-2026 from their code, each read against the listing, and seen in the game where a scenario reaches it.
5. **States and chains**: the 3578 routines' addresses written by the routine's name (as the data's `_ADDRESS`), the C
   the same but for those tokens; the 829 chains counted and explained in "Reading the C" as a faithful remainder (809
   the original's, 20 a copied tail).
6. **The assets** (the standard's "Assets: never raw binary" and its rule 6): the sprites in sheets by object and
   animation, with a map of which frame is which (today 1871 sprites in 3724 files named by number and offset,
   `sprites/0000_0296.spr.png`); the tile sets by theme; the maps by level, not by address
   (`maps/art/data_050B36.map.txt`); the songs and effects as exact MIDI, with what MIDI cannot hold as text beside it
   (today the driver's events as text); all built back by `--check`, and the game loading them by name.
7. **The closing again**: the 65 against the reference, the structure test, the two Z80s, `spa` from a clean checkout
   and played, the meter at its explained minimum, the README's "Reading the C" with each remainder and its number.
   Then step 8.

**Steps 2 to 6, done 10-12-2026 (s18f, built and run).** Faithful 53268 of 53656 lines (**99.3%**, from 95.5%) and
2589 of 3119 functions (83.0%, from 70.0%); strict 25703 lines (47.9%, from 44.7%). 388 lines are not faithful (99%
leaves 536). By the kind that keeps a line from being faithful when it is the only one: bus_access 223, invalid_jump
67, copy_backs 36, mixed_partial_writes 33, control_variables 14, data_reads 9; 6 lines have two (bus_access is on 229
lines in all, invalid_jump on 69, mixed_partial_writes on 37). Each is in the README's "What is left in the C", with
what it is.
- Step 2, the bus (sessions spa-ptr-objects, spa-ptr-records, spa-ptr-system, each in two or three batches of
  frozen patches): typed pointers for the objects' records, the level's and the sound's records and the ROM's tables
  (`pointer` lines, 600 of them, and the core's `RECORDS_BY_ADDRESS` for an indexed record of the ROM printed by its
  address); the stack that is only a routine's own as its local variables (`memory_sp` from 310 lines to 82); three
  kinds the meter counts as the original's own (noise_report 0.1.6): block copies (36 lines), the flash chip's port
  (47) and a stack another routine takes (31). bus_access from 1748 lines to 223 (229 with another kind on the
  line): 78 are the video memory, 66 tables and records through a pointer with no type, the rest the original's own
  (the README's row).
- Step 3, the small ones (spa-small-kinds): data_reads 125 to 9, mixed_partial_writes 118 to 33 (the printer says a
  part of a register written by an operation as the same operation on the whole: `count - 0x100u`), copy_backs 60 to
  36, unk_fields 236 to 0, unk_names 28 to 0, invalid_jump 71 to 67 (63 of the 69 are the default of a switch on a
  jump's target with no bound, as the original checks nothing: a meter rule for them is Sebas's call).
  control_variables 12 to 14: `DoDuelLink` and `SomeLvlDraw` no longer return early with copies of their results, and
  go on to their one end with a variable that says the way (more copy_backs went than control variables came).
- Step 4, the names (spa-names): 784 names, of them the 98 `sub_` routines, the 7 `nullsub_` and 676 of data and
  RAM; 332 labels of the asset files more. address_names from 687 to 1 (`call_39E214`, the generator's own). The 207
  routines of 1-12-2026 read again against their C: none wrong. `IsInBlockRange` was the opposite of its name (true
  when the object is out of the square): now `IsOutOfBlkRange`.
- Step 5, the states (spa-ptr-objects): 1784 routines whose address the C writes by name (`Obj71_Main_ADDRESS`,
  `tools/routine_names.py --against` checks that the C is the same with the numbers back); code_numbers 3578 to 1
  (`xhl0 = 0x3E0809u;` in `title.c`, a tile map's place under the register's high byte, no address). The chains:
  848, every one followed in the listing: 825 run on into the next routine, 11 jump to it, 10 call it and return,
  2 reach it through a script's command table. The plan's "20 a copied tail" was wrong: all are the original's.
- Step 6, the assets (spa-assets): the levels under their zone and act, the screens' tile maps a theme a file,
  the tile sets by theme, the sprites in a sheet an object with its animations, the songs and effects as MIDI with a
  text beside each, the scripts, texts and tables a section a label by theme (`asset_names.txt`,
  `tools/asset_names.py`): no file or section by its address. `--check` of both tools 0 failures, the pieces the same
  memory as before, byte by byte.
- One fix in the last generation (s18f): the printer's numbers made by joining a part's operation into the whole
  (`+ 0x40` on a high byte is `+ 0x4000u`) are no address (`ir.number`); s18e named two of them `GlobalTimer_ADDRESS`.
- What went up, explained: chained_functions 829 to 848 (19 of the `sub_` routines got a `func` line, and the meter
  counts only those: 18 run on, 1 jumps), whole_bits 26 to 32 (6 byte operations on variables that have their
  16-bit width since step 1), page_links 578 to 580 (two `IN_PAGE` in `NameEnt_KeyCur` that are a byte loaded into a
  register the routine holds a pointer in elsewhere: the printer's, the same value).
- Checked: the structure test (3117 functions, 0 problems), the missing targets, the pieces' `--check`, CTest, the 65
  against ref_62: 65 of 65 the same in state, picture and sound (s18e and s18f). The meter's baseline is s18f's
  (`--save`). Left for step 7: the two Z80s in the 65 and `spa`, from a clean checkout, and `spa` played. The sound's
  C and its data did not change in this round (the pieces are the same memory), so the two Z80s are expected the same.

**The port without the BIOS's dump, done 10-12-2026 (s18g, built and run).** Sebas: the port must not ask the player
for the console's BIOS, not even to extract the assets ("otherwise it looks like an encapsulated emulation"). Playing
`spa` already read no dump; the extraction read 318 bytes of the BIOS's (`tools/forms/records.txt`'s `file bios`).
- The four tables the program reads after the hand-over are written by the generator in `table.c` as arrays of names,
  read from the BIOS's dump when the C is generated: `BiosCallTable` (the system calls' routines), `BiosVectors` (the
  interrupts' handlers), `BiosIntLvRegs` (each level's register and the BIOS's RAM copy of it) and `SysCallRetAddr`
  (the routine a system call returns to). A value with no name stops the generation; so does any other read of the
  BIOS's space through the assets. The runtime serves reads inside them from those arrays (`ngp_code_tables`, ngp/game.h),
  before the assets. 34 `code` rows in `names.txt` name the routines they hold that had no name (the SDK's names where it
  has one, `VECT_ALARMSET`..., and the TMP95C061's vectors); the C has no function at any of them.
- The boot's palette (FF50B5, 16 bytes, put 8 times in 008380-0083FF) is constants of the boot in C
  (`ngp_bios_mono_palette`, ngp/bios.h): the host gives nothing. `ngpref --boot` compares them with its BIOS dump each
  time and stops on a difference; `test_bios` checks the boot writes them.
- `tools/extract_assets.py` 0.15.0 and `tools/data_assets.py` 0.12.0 need only the cartridge's dump: `records.txt` has
  no `file bios`, the assets no `tables/bios.txt`, the pieces nothing at FF0000 or above. With both dumps in `rom/`, an
  audit hook sees each tool open `sonic.ngc` alone. The BIOS stays for the developer's tools: `ngpref` and the runs on
  it, generating the C, `recompile.py`, `lift_check.py`, `rom_census.py`.
- Checked: the C changed in `table.c` and `program.h` only (0 functions differ); the structure test 3117 functions, 0
  problems; the assets extracted again with no BIOS, `--check` 0 failures, the same files but `tables/bios.txt`; the
  pieces `--exact` and `--check` (5282 pieces, 0 failures); CTest 20 of 20 (build/msvc) and build/sdl's; `ngpref --boot`
  with the constants (neo_south_island: picture and sound ref_26's, 0 unlike); the 65 against ref_62: 65 of 65 the same
  in state, picture and sound; `spa` on neo_south_island: its state, picture and sound hashes the closing's spa's, the
  picture and the samples the reference's from the hand-over on. The meter did not move (99.3% faithful).

**The closing on a clean checkout, again, done 10-12-2026 (fd2c470).** `build/r25/clean.py`: GitHub cloned into
`build/r25/clean`, the README's steps, each against the working copy. The listing, `setup.nv`, the C (the same as s18g
in all 65 files, `facts.txt`'s hashes each side's own), the sound's C, `assets/` (1234 files) and the pieces, CTest 20 of
20, `spa` built with 0 warnings, the 65 with the clean `ngpref` 65 of 65 the same, the clean reference `ref_62` in all 65.
The extraction (`extract_assets` and its `--check`, `data_assets --exact`) opened `sonic.ngc` alone, under
`build/r28/opened.py`. One difference that is no fault: `assets/extracted.txt` keeps the SHA-256 of `asset_names.txt`'s
raw bytes, and a checkout with `core.autocrlf` has that file CRLF where the working copy's is LF; the file is the same
but for its line ends. Playing the clean `spa`, Sebas found the next one: A, B and Option together stopped it.

**The program's restart, done 10-12-2026 (s18h, built and run).** A, B and Option held restart the game
(`CheckGameReset`, called by the global object's routine every frame): `LD XSP,(StartStackPtr)` and a jump to
`EntryPoint`. The C called `EntryPoint` inside the object's routine, with the stack it was in, and the object loop's
next call stopped the run ("the object loop's call inside an object's routine"). No scenario held the three.
- `tests/controls/hard_reset.txt` (the 66th): act 1-1, the three held for ten frames (the game restarts in each), SEGA,
  the title, act 1-1 again and a jump. Its reference made with `ref_62`'s `ngpref`, into `ref_62`.
- console-decomp: the lift makes that load `Effect("restart")` and keeps the jump after it as the tail call it is, so
  the data flow is the one it was (`tlcs900/function.py`'s `restarts`); the writer writes `ngp_restart();` and no call
  of the entry (`tlcs900/emit.py`'s `RESTART_ENTRIES`). The runtime's `ngp_restart` (ngp/game.h) goes back out of the
  object loop's call and of every function to the mark the entry sets with `setjmp`, which runs `EntryPoint` again.
- arcade-decomp: `handed_back.UNWRITTEN_TAIL_CALLS` (empty by default): such a tail call has no line and copies nothing
  back, and `handed_in` checks that what the entry needs there is in the global variables (the scratch context,
  `sr_rest`, `memory_sp`). `EntryPoint`'s XHL3 is settled already (`SETTLED`'s 200040) and its XBC3 only written: the
  restart hands it nothing, and the entry takes `hand_over`'s again.
- `tools/decompile_program.py`: `RESTARTS = (0x200219,)`, and the check that the entry is reached only by a restart's
  tail call; `table.c`'s entry has the mark.
- Checked: the C changed in `CheckGameReset` (system.c) and the entry (table.c) only; the structure test 3117 functions,
  0 problems; CTest 20 of 20 and build/sdl's; the 66 against `ref_62`: 66 of 66 the same in state, picture and sound;
  `spa` on `hard_reset` and on neo_south_island: the picture and the sound's samples the reference's from the hand-over
  on (neo_south_island's state the closing's spa's). The meter did not move (99.3% faithful, nothing went up). The
  tries before it (`build/r29/*_try2` to `_try5`): a restart that handed XBC3 and XHL3 asked an object's routine for
  them; one that ended in a return gave three functions of link.c a result too many (`copy_backs` and
  `partial_writes` 2 up); the two checks of the core above.


How it is run: as in the closing, one coordinator alone generates, builds and runs the scenarios, one heavy load at a
time; the other sessions have their own files and send frozen patches. Every session but the coordinator runs on
Sonnet (Sebas, 9-12-2026).

## The steps, each with its check

1. **Repositories**: `spa-decomp` (tools/core = arcade-decomp, tools/console = console-decomp on `ngp`) and
   `spa-port`, as TMNT. Check: the submodules at their commits, `rom/` ignored. Done 26-11-2026 for spa-decomp.
2. **`ngpref`** (console-decomp `ngp/reference/`): MAME's TMP95C061 core, MAME's Z80 and T6W28, and MAME's K2GE
   adapted to run without MAME's device framework, against the runtime's console; the real BIOS. Check: from a
   controls script it boots the BIOS, the SEGA screen, the title and a zone; BMP frames and hashes per frame (state,
   picture, sound); `--trace`, `--jumps`, `--rom-reads`. Done 26-11-2026, `--jumps` and `--rom-reads` 27-11-2026;
   the console is ngp.cpp's in `ngpref.cpp` until the runtime's (step 3).
3. **The runtime's console** (`ngp/runtime/`, the resource bar above): memory, TMP95C061 timers and interrupts,
   K2GE a line at a time, T6W28 and DACs, flash, pad; and **the BIOS's boot in C** (the state it leaves for the
   program, which `ngpref --handover` lists; its routines the program reaches go with the game, steps 5-7, as
   decided in the tenth round). Check: `ngpref` with the runtime's K2GE gives MAME's K2GE picture; with the
   boot in C put in place of the BIOS's at the hand-over (the RAM from power on, the K2GE's memory from its reset,
   the CPU's registers; the time, the Z80 and the chips' counters kept), the same pictures, sound and program's bus
   in every frame of both scenarios, and the registers it writes the BIOS's. The K2GE done 27-11-2026; the board
   (memory, I/O, clock, pad, flash, NVRAM) 27-11-2026; the T6W28 27-11-2026; the K2GE's registers and lines' timing
   27-11-2026 (beside MAME's: the chip's memory is still MAME's for the CPU); the TMP95C061's devices (timers,
   interrupts, micro DMA, A/D) 27-11-2026 (beside MAME's: the core is MAME's); the DACs and the mix 27-11-2026;
   what the program takes from the BIOS (`--handover`) 27-11-2026; the BIOS's boot in C (`--boot`) 27-11-2026.
4. **Scenarios**: attract, every zone and act, the special stages, the bosses, options, the debug menu, a save.
   Check: the share of instructions run, and what never runs, written down (`tools/listing_coverage.py`). Done
   27-11-2026: 54 scenarios, 73.64% (the twelfth and thirteenth rounds), what never runs in the thirteenth round's
   list: every zone and act, one object of each kind in each act, every boss beaten and its act ended, the special
   stage from an act's ring, the rooms (trial to its signpost and its ranking, duel, puzzle, options), the true
   ending by play to its credits, the debug menu. What never runs is mostly the link's screens (a second console)
   and the other sides of the menus.
5. **The TLCS-900H decoder** (console-decomp `tlcs900/`). Check: the same as MAME's `dasm900` at every offset of the
   program and of an image of every opcode. Done 27-11-2026: `tlcs900/disassembler.py` on `tlcs900/tables.py`, 0
   differences at every offset of the cartridge, the BIOS and the image of every opcode
   (`ngp/reference/compare_tlcs900_with_mame.py`), every instruction of the listing the same length.
6. **Coverage and named data**: `symbols.txt` from the disassembly's labels and comments; the asset cut from its
   `binclude` files. Check: 0 bytes unexplained; each extractor `--check` byte for byte. Begun 28-11-2026 (the
   fourteenth round): every byte a line of the disassembly (`tools/listing_map.py`), `symbols.txt`, `assets.txt`,
   the binary files cut with the tile sets as PNG and the maps as text (`tools/extract_assets.py --check`, 0
   failures); the fifteenth round the sprites, palettes, levels and the SEGA voice (`tools/forms/`: 1871
   sprites, 63 word files, 13 object layouts, `PalCollection`, 13 tile data with no count as PNG, the voice as
   WAV; `--check` 0 failures); the sixteenth round the scripts and tables of the listing and the paths
   (`tools/forms/script.py`: 151 runs of 932 labels, the animation, hit box, special stage and boss 6 scripts,
   the objects' definitions, `CollisionData`, `LevelTable`, the level headers; `ObjParams.bin` as words;
   `--check` 0 failures); the seventeenth round the sound (`tools/sound_driver.py`: the driver's listing, its Z80
   decoder the same as MAME's at every offset; the 126 songs and effects as the driver's events, the sound groups,
   the sequences' headers, the instruments) and the listing's texts, font block, pointer tables and single hit
   boxes (`tools/forms/text.py`, `data.py`, `seq.py`; `--check` 0 failures, the driver the only raw file). Done
   28-11-2026: what is left with no form is listed in the seventeenth round, 21077 bytes of the game's data whose
   readers step 7 translates (IDA's unnamed bytes and words, the bosses' definitions, the math tables, the palette
   and font lists), and the save area and the system's block; the RAM's types go to step 7.
7. **The 1:1 translator and the decompiler** (on arcade-decomp's core). Check: the same hashes as `ngpref` in every
   frame of every scenario; then the noise report, 0 reads of the ROM; the RAM's names with their types
   (`symbols.txt`'s `var` entries, from the widths the translated code reads and writes them with), and the forms of
   the listing's data step 6 left (from the code that reads it). To read first, for the names and the RAM's types: Sonic Pocket Redux's `docs/notes/` (sprites, level map, collision, camera, player, the task scheduler),
   facts to check against the listing and `ngpref` before a name is given, never its code (no license). Begun
   28-11-2026 (the eighteenth round): Redux's names and types checked against the listing (`names_redux.txt`, 125 of
   134 rows checked, the conflicts in that round; `tools/ram_refs.py` for the accesses and their widths); the
   nineteenth round put them in `symbols.txt` (`names.txt`, 88 rows: names in Valley Bell's style, types, the
   records' fields; 5 of the 9 unchecked rows checked, 4 of Redux's meanings wrong) and took the translator's first
   step: every instruction translated (console-decomp's `tlcs900/translate.py`, `stage.py`, `ngp/runtime/src/tlcs900.c`;
   `tools/recompile.py`) and run beside MAME's core an instruction at a time (`ngpref_translated
   --check-translated`): the same registers, flags, cycles and bus accesses in every instruction of the 54
   scenarios. The twentieth round ran the translation alone as the CPU from the hand-over on, on the runtime's
   TMP95C061 devices (`ngpref_translated --run-translated`), with the BIOS's routines the program uses and the
   code it copies to RAM translated too: every hash `ngpref`'s in every frame of the 54 scenarios. Left (the
   twentieth round's list): the functions and their flow as C, the same hashes in `--run-translated`; the
   runtime's K2GE and the Z80's program in place of MAME's, to the step's check; then the decompiler, the RAM's
   types, the noise report.
8. **The port** (SDL 3, the minimum of ports-dispositivos, 64-bit only). Check: that minimum, and the resource bar
   measured (RAM, time per frame with SDL's software renderer forced). It starts when "Before the port: 99% faithful"
   is done (the descompilado-prolijo standard's rule 10).
