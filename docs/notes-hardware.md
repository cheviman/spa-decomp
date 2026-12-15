# The console's hardware in the C, and batch 15's interface (14-12-2026)

Batch 15 of [notes-typed-c.md](notes-typed-c.md) ("Past the registers", layer 4) puts the hardware behind an
interface: the Pocket's side in `runtime/`, the Game Gear's in spa-gg. This is the inventory and a proposal. No code
was changed.

Measured on `build/decompiled` on 14-12-2026, while other sessions were working on the generator. The region of each
computed address was settled by reading the C, not by running it; step 1 below has the check build confirm it.

## In short

- Layer 4 is smaller than its count. Of the 663 `ngp_read*`/`ngp_write*`, **216 are no hardware**: they are the
  program's own RAM (121) and ROM (95) reached by a computed address. They belong to batches 10, 11 and 13.
- Of the 447 that are hardware, **215 are in `bios.c` and `bios_calls.c`**, the BIOS's code. A port does not need
  them: it replaces the BIOS where the game calls it.
- That leaves **232 accesses in 83 functions of the game**. 161 of them are in 51 functions that are only hardware
  and can move to the Pocket's side whole, as they are. 71 are in 32 functions that also do the game's work and need
  calls.
- The check compares more than picture and sound: its state hash has the K2GE's 16 KB, the I/O bytes, the Z80's RAM,
  the save area and the count of flash writes. A Pocket side that writes the same bytes passes it unchanged.
- **About 5 days** in spa-decomp (4 to 7), and 1 or 2 in spa-gg.

## Done (batch 15, 14-12-2026)

The interface is `tools/console/ngp/runtime/include/ngp/hardware.h`, the Pocket's side `src/hardware.c`, and
`tools/hardware.py` writes it into the game's C, on the final text of each function. What follows below is the
inventory and the proposal it was made from; where it differs from the code, the code says.

- **Jobs**: 56 functions go whole to `pocket_video.c`, `pocket_sound.c` and `pocket_link.c`: the screen's 36 and the
  line effects' 12, `RefreshZ80Timer`, `CopyZ80Data`, `WaitForZ80Tick`, and five the proposal had as calls or did not
  list, whose hardware and state are all the port's: the sample's stream (`DoDACStream`, `StopDACStream`) and the
  serial port (`SerialCommInit`, `SerialComm_Int`, `Serial_RecvData`).
- **Calls**: the rest of the game reaches the hardware and the BIOS's work area by the calls of `ngp/hardware.h`.
  `TREG0` and `T01MOD` are `video_raster_lines` and `video_raster_clock`; the tile maps and patterns are still the
  Pocket's addresses.
- **Checked**: a register accessed with no call, or a rule that matches nothing, stops the generation; a build with
  `-DSPA_HARDWARE_CHECK=ON` stops where a video or save call's address is outside its region.
- **Left by address in the game's C**: the work RAM and the cartridge's data at worked out addresses (batches 10, 11
  and 13), and the stack's. The BIOS's two files stay as they are, the Pocket's side.

## Done (rest of batch 15, 15-12-2026)

What the first pass left in the game's C: interrupt levels, system calls, the BIOS's vector table, the link driver's and
the save's BIOS calls, and the question of what the ~90 `ngp_read/write` that remain are.

- **Interrupts**: `sr_rest` in the game's files 58 -> 6, `SYSTEM_CALL` 13 -> 0. The game's C no longer writes the SR's
  level bits: `irq_off()` / `irq_on()` (level 7 / 0), `irq_save()` / `irq_restore(state)` (the SR kept and given back),
  `system_call_begin()` / `system_call_end()` (a BIOS call's `EI 7` and `RETI`), `irq_vectors_install(table)` (the
  copy of the game's 36 vectors into the BIOS's table: `EntryPoint`'s loop) and `frame_wait()`. The six `sr_rest` left
  are the boss's F flags (`boss_gigantic_angel.c`, bits 3 and 5 of the SR saved and given back as data, not the level).
- **BIOS calls**: the link cable's driver (`Comm_*`, 9 functions) and the timer 0's callbacks (`SetTmr0Callback`,
  `ClearTmr0Callbk`, `Timer0Int`) go whole to `pocket_link.c` and `pocket_video.c`; `WriteSRAMBlock` (the save's
  flash write) to the new `pocket_save.c`. Left by name, as the BIOS's entry points the port provides: `Bios_ClockGear`,
  `Bios_Shutdown`, `Bios_RTCGet`, `SYS_PATCH` and `WAVE_OUT`.
- **`WriteZ80CmdWait`** reads the sound's done count through `sound_done_count()` (a rule in `REWRITES`, which fixes
  the text of two functions before the rules run).
- **What stays on the bus** (88 accesses in the game's files, 21 files; each one proved by a run of the 66 scenarios
  with `tools/bus_census.py`, which notes the region of each address reached): the work RAM at a computed address
  (an object's field at `obj_addr(self) + offset`, a buffer, a table's row: batches 10-12 turn them into names when
  the base is known), the cartridge's data (ROM reads that `rom_refs` leaves where the table is not typed), and the
  stack: `memory_sp` pushes and pops in `text.c`, `special_stage.c` and `system.c` (18 sites; the stack is the port's
  until the game's C holds its values as locals). None reaches the K2GE, the sound, the input, a port or the BIOS's
  work area (6C00-6FFF).
- **The 123 names in the BIOS's work area**: the game's C uses none; only `bios.c`, `bios_calls.c`, `table.c` and the
  `pocket_*.c` do. The 7 it used were turned into calls by the first pass, `BIOSIntVectors` by `irq_vectors_install`.
- **The meter**: the bus's counts (`bus_access` and the others) count the game's files only; `bios*.c` and
  `pocket_*.c` are the Pocket's side and keep their registers by address. Without that, moving a function whole to the
  Pocket's side would have raised the count (490 -> 497) for work that left the game's C.

## 1. Inventory

### The calls

"BIOS" is `bios.c` and `bios_calls.c`; "game" is every other file.

| Call | All | Game | BIOS | What it is |
|---|---|---|---|---|
| `ngp_write8`, `16`, `32` | 383 | | | a write over the bus (below) |
| `ngp_read8`, `16`, `32` | 280 | | | a read over the bus (below) |
| `ngp_ei` | 42 | 26 | 16 | interrupts enabled or masked (`sr_rest` holds the level) |
| `ngp_check` | 42 | 26 | 16 | where a pending interrupt is taken |
| `ngp_sr_written` | 12 | 1 | 11 | the SR put back: check now |
| `ngp_reti` | 5 | 3 | 2 | a system call's RETI |
| `ngp_frame_wait` | 6 | 5 | 1 | the program waits and the time passes |
| `ngp_control_write16` | 4 | 0 | 4 | the micro DMA's counts (`SYS_PATCH`) |
| `ngp_code_copied` | 3 | 1 | 2 | code copied to RAM (serial interrupt, flash routines) |
| `ngp_power_off` | 2 | 0 | 2 | the console goes off |
| `ngp_swi` | 2 | 2 | 0 | a development console's call, never reached |
| `ngp_invalid_jump` | 68 | | | the generator's guard on a `switch`: not hardware |
| `ngp_object_end`, `ngp_restart`, `ngp_restart_marked`, `ngp_game_entry`, `ngp_unknown_call` | 1 each | | | the runtime's control flow: not hardware |

### The accesses by what they reach

| Group | W8 | W16 | W32 | R8 | R16 | R32 | All | Game | BIOS |
|---|---|---|---|---|---|---|---|---|---|
| Tile maps (9000-9FFF) | 0 | 24 | 20 | 0 | 13 | 0 | 57 | 57 | 0 |
| Tile patterns (A000-BFFF) | 2 | 24 | 0 | 1 | 2 | 0 | 29 | 29 | 0 |
| Sprite table, palette codes, offset | 3 | 2 | 1 | 1 | 0 | 0 | 7 | 7 | 0 |
| Scroll and plane priority | 17 | 6 | 0 | 0 | 0 | 0 | 23 | 23 | 0 |
| Palettes and backdrop | 8 | 9 | 0 | 0 | 4 | 0 | 21 | 21 | 0 |
| Window | 1 | 1 | 0 | 0 | 0 | 0 | 2 | 2 | 0 |
| Power LED (8400) | 8 | 0 | 0 | 0 | 0 | 0 | 8 | 0 | 8 |
| Z80: communication, its RAM, enables | 10 | 5 | 0 | 8 | 0 | 0 | 23 | 19 | 4 |
| DAC | 0 | 2 | 0 | 0 | 0 | 0 | 2 | 1 | 1 |
| Timers | 46 | 0 | 0 | 31 | 0 | 0 | 77 | 50 | 27 |
| Interrupt levels and DMA | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 0 | 12 |
| Input ports | 0 | 0 | 0 | 4 | 0 | 0 | 4 | 0 | 4 |
| Link (serial port) | 36 | 0 | 0 | 21 | 0 | 0 | 57 | 8 | 49 |
| Flash and save | 36 | 0 | 0 | 22 | 0 | 0 | 58 | 6 | 52 |
| Watchdog, clock, battery, memory control | 43 | 1 | 0 | 12 | 11 | 0 | 67 | 9 | 58 |
| **Hardware** | 222 | 74 | 21 | 100 | 30 | 0 | **447** | **232** | **215** |
| Not hardware: RAM | 36 | 14 | 16 | 38 | 8 | 9 | 121 | 106 | 15 |
| Not hardware: ROM | 0 | 0 | 0 | 30 | 37 | 28 | 95 | 89 | 6 |
| All | 258 | 88 | 37 | 168 | 75 | 37 | 663 | 427 | 236 |

The game's 50 timer accesses are two different things: 32 are the screen's line effects (timer 0 counts HBLANKs) and
18 are the sound's (timer 3 clocks the Z80, and the DAC's stream).

### The registers by name

Address in hex, then how many accesses name it. Computed addresses are in the table above, not here.

| Group | Registers |
|---|---|
| Scroll and priority | `VDPScrollPrio` 8030 (6), `VDPPlane1_PosX` 8032 (4), `VDPPlane1_PosY` 8033 (1), `VDPPlane2_PosX` 8034 (7), `VDPPlane2_PosY` 8035 (3) |
| Sprites | `VDPSprScrollX` 8020 (2), `VDPSprScrollY` 8021 (2) |
| Window | `VDPWindowColor` 8012 (1); its position and size, 8002-8005, by address (`ApplyWindow`) |
| Palettes | `VDPBGColor` 8118 (2), `VDPBGPal` 83E0 (2), `VDPWindowPal` 83F0 (2) |
| Tiles | `VDPBlankTile` BFF0 (1) |
| LED | `VDPLEDCtrl` 8400 (4), `VDPLEDFreg` 8402 (4) |
| Sound | `PSGEnable` B8 (8; a word write reaches B9, the Z80's run line), `Z80TriggerNMI` BA (3), `Z80Comm` BC (7), `Z80CmdCount` 7007 (1), `Z80LastTmrVal` 70C3 (1), `DAC_Left` A2 (2; the word write reaches the right one) |
| Timers | `TRUN` 20 (31), `TREG0` 22 (11), `T01MOD` 24 (1), `TFFCFR` 25 (8), `TREG3` 27 (2), `T23MOD` 28 (8), `TRDC` 29 (3) |
| Input | `ControllerState` B0 (1), `PowerBtnState` B1 (3) |
| Link | `Port8` 18, `P8CR` 1A, `P8FC` 1B (1 each), `SC0BUF` 50 (3), `SC0CR` 51 (3), `SC0MOD` 52 (3), `BR0CR` 53 (1), `INTES0` 77 (11), `COMMState` B2 (28) |
| Interrupts, DMA | `RTCIntLvl` 70 (3), `Int7IntLvl` 72 (2), `IIMC` 7B (1), `MicroDMA0_St`-`3_St` 7C-7F (1 each) |
| System | `WatchdogCtrl` 6E (7), `WatchdogTimer` 6F (16), `ClockGearReg` 80 (1), `RTC_Year`-`RTC_Second` 91-96 (13), `PowerNMICtrl` B3 (12), `BattTestCtrl` B4 (2), `ADREG0` 60 (1), `ADMOD` 6D (2), `MSAR0`-`3`, `MAMR0`-`3` 3C-3F, 5C-5F (8), `B0CS`-`BEXCS` 68-6C (5) |

### Hardware that the C reaches as RAM

These have no `ngp_*`, and the interface has to carry them too:

- **Input.** The game reads no port. `ReadJoypad` reads `BIOS_Joypad` (6F82), which `Bios_ReadJoypad` fills each
  VBlank.
- **Interrupt handlers.** `IntVec_VBlank`, `IntVec_Z80`, `IntVec_Timer0`, `IntVec_Timer2`, `IntVec_SerialRx` and
  `IntVec_SerialTx` (6FCC-6FE8) are RAM that the BIOS's handlers dispatch through.
- **What the BIOS tells the game.** `NgpColorMode`/`NgpOSMode`, `BattVoltage`, `User_Shutdown`, `User_Answer`.
- **Sound.** The BIOS keeps a second command queue at 6D80 (`Bios_SendSndCmd`), beside the game's `SndQueue`.

## 2. The functions that are only hardware

A function is here when what it does is write the hardware: what it leaves besides are the registers it returns by
`p_` parameters. Such a function can be the Pocket's side as it is, with no change of behaviour.

**The port's, already** (`SPA_VIDEO` in spa-gg's `tools/build.py`; ten, with `DrawLvlBlock`):
`ApplyWindow`, `CopySprToVDP`, `RefreshScrReg`, `ApplyPalettes`, `CopyReqTiles`, `CopyScr1Buf`, `CopyScr2Buf`,
`DrawMapColumn`, `DrawMapRow`, `DrawLvlBlock`. 35 accesses.

**More of the same, the screen** (26, 69 accesses):

- tile maps: `ClearScrollMap`, `FillTileMap`, `FlipTMapMonoPal`, `DoSomethingVDP`, `DrawMapScreen` (it also sets
  `MapDrawX` and `MapDrawY`), `CopyTileMap`, `SSTube_PutTMap`, `WriteFontTile`, `CopyTilesByID`, `DoPauseCursor`,
  `Obj4E_PalDown`, `Obj4E_SetRowPal`
- tile patterns: `ClearBackground` (it also zeroes the scrolls), `CopyTileBlk`, `LoadLevelTiles`, `DoRingAnimation`,
  `CopyPauseChars`, `CopyNumTiles` and `CopyNumTilesInv` (they also note the tile in the font's RAM table),
  `Obj4E_TurnReel` (it also sets the reel's phase)
- sprites: `ClearSprites`
- palettes: `LoadMonoPalette`, `SwapPalRedBlue`, `DbgPalRot`, `SndTst_PalStep`, `SndTest_PalRot`

**The line effects** (12, 41 accesses): `Tmr0_Plane2Spl1`-`3`, `ScrlBands_Int`, `ScrollPlane1`, `ScrollPlane2`,
`ScrollPlane2b`, `ShowP_Duel_Tmr0`, `ShowP_Stry_Tmr0`, `ShowP_M5_Tmr0`, `RestartTimer0`, `Tmr0Callbk_Stop`. They
hand over to each other through `Timer0Callback`.

**The sound** (3, 16 accesses): `RefreshZ80Timer`, `CopyZ80Data`, `WaitForZ80Tick`. spa-gg has no Z80 to talk to, and
its replacement would be the whole of `sound.c`'s lower half: with these, `WriteZ80SndCmd`, `WriteZ80CmdWait`,
`ProcessSndQueue`, `LoadSoundGroup`, `InitSoundDriver` and the DAC's stream, which also keep sound state in RAM.

**Mixed**, so they need calls (32 functions, 71 accesses): `BreakFGCell`, `RemoveFGCell`, `LoadPause_Duel`,
`LoadPause_Box`, `UnpauseGame`, `SSTube_CopyTile`, `ClearAllPals`, `Gbl_ResetToSega`, `SetEmptyWindow2`,
`CopySprites`, `SetTmr0Callback`, `CheckGameReset`, `WriteZ80SndCmd`, `WriteZ80CmdWait`, `ProcessSndQueue`,
`LoadSoundGroup`, `InitSoundDriver`, `DoDACStream`, `StopDACStream`, `ResetSndQueue`, `SegaScr_PlaySnd`,
`SerialComm_Int`, `Serial_RecvData`, `CalcSRAMChkSum`, `ReadConfigData`, `SRWorkRefresh`, `WriteSRAMBlock`,
`VBlankInt`, `Comm_Init`, `Comm_RecvWait`, `LinkDisconError`, `MergeTop5Act`.

**The video memory is read back.** The interface cannot be write-only:

- `ClearScrollMap`, `ClearBackground` and the pause menus fill by reading what they have just written
- the special stage builds its planes off screen (9500, 9D00) and `CopyScr1Buf` and `CopyScr2Buf` copy them over
- the slot machine, `FlipTMapMonoPal` and `DoSomethingVDP` change a cell's palette bits
- `BreakFGCell` looks at the cell, and `CopySprites` reads the sprites' X offset

A port keeps a copy of the maps in RAM (spa-gg does, in the cartridge's bank 1).

`SndTest_PalRot` and `DbgPalRot` have no caller, and as the C stands their pointer starts at 0.

## 3. The interface

Two levels, both in a header such as `runtime/include/game/video.h`:

1. **The jobs**: the 51 functions above, under their own names. The Pocket's side is their generated body, written by
   the generator into its own files (`pocket_video.c`, `pocket_sound.c`); a port writes its own, as spa-gg does today.
2. **The calls**: what the mixed functions use, and what the jobs are made of. The Pocket's side of each is one or a
   few `ngp_write8` in `runtime/src/`.

`runtime/` has no such layer today (`frame_waits.c`, `rom_set.c`). What the Pocket's side stands on is in
`tools/console/ngp/runtime`: `machine.c` (the bus), `k2ge.c` (the picture), `sound_cpu.c`, `t6w28.c` and `mix.c`
(the sound), `game.c` (waits and interrupts).

### Video

| Call | In the game's terms | Accesses it takes | The Pocket's side |
|---|---|---|---|
| `video_map_put(cell, entry)`, `video_map_get(cell)` | a cell is a plane, a column and a row; an entry is a tile, a palette and the flips | tile maps (57) | a word at 9000 (plane 1) or 9800 (plane 2) |
| `video_tiles_load(tile, source, words)` | from which tile, from where | tile patterns (29) | words to A000 + 16 per tile |
| `video_sprites_show(sprites, palettes)`, `video_sprites_clear()` | the program's sprite list and palette codes | the sprite table (3 of 7, the rest below) | to 8800 and 8C00 |
| `video_sprite_offset(x, y)`, `video_sprite_offset_x()` | the screen's shake and scroll | the offset (4 of 7) | 8020, 8021 |
| `video_scroll_x(plane, x)`, `video_scroll_y(plane, y)`, `video_plane_front(plane)` | | scroll and priority (23) | 8030, 8032-8035 |
| `video_colour_set(palette, index, rgb)`, `video_colour_get`, `video_backdrop(colour)`, `video_mono_shades(palette, shades)` | a palette, a colour of it, 12 bits | palettes (21) | 8100-83FF |
| `video_window(x, y, width, height)`, `video_window_colour(colour)` | | window (2) | 8002-8005, 8012 |
| `video_raster_set(line, handler)`, `video_raster_next(lines)`, `video_raster_stop()`, `video_raster_restart()` | at which line a handler changes a scroll | the line effects' timer 0 (32) | `TRUN`, `T01MOD`, `TREG0`; the handler goes to `Timer0Callback` |

In batch 15 a `cell` stays the Pocket's address (16 bits) with two helpers, next column and next row, because RAM
variables hold those addresses (`Pause_CsrTile`, the map records) and the check hashes that RAM. It becomes plane,
column and row only if batch 10's image writes it back.

### Sound, input, interrupts, save, link

| Call | Accesses it takes | The Pocket's side |
|---|---|---|
| `sound_driver_stop()`, `sound_driver_start()` | the word writes to `PSGEnable` | B8 and B9 |
| `sound_chip_enable(on)` | the byte writes to `PSGEnable` (the DAC's stream) | B8 |
| `sound_driver_copy(offset, byte)` | the driver and songs to the Z80's RAM | 7000 + offset |
| `sound_command(byte)`, `sound_reply()`, `sound_done_count()`, `sound_tick_count()` | `Z80Comm`, `Z80TriggerNMI`, 7007, 70C3 | the same |
| `sound_tick_period(period)` | timer 3, the Z80's clock | `RefreshZ80Timer`'s 13 accesses |
| `sound_sample(value)`, `sound_sample_start(timer, data)`, `sound_sample_stop()` | the DAC, `WAVE_OUT`, the stream's timer | A2, A3, `TRDC` |
| `input_buttons()` | none in the game | `BIOS_Joypad`, filled by the BIOS's VBlank |
| `irq_off()`, `irq_on()`, `irq_point()`, `frame_wait()` | `ngp_ei`, `ngp_check`, `ngp_frame_wait` | the same calls, in the same places |
| `watchdog_clear()` | the game's 9 system writes | 4E to 6F |
| `save_read(address)`, `save_write(block, buffer, size)`, `save_erase(block)` | the game's 6 reads of the save blocks (`CalcSRAMChkSum`'s also sum a buffer in RAM, so the call takes an address); `WRITE_FLASH_RAM`, `CLR_FLASH_RAM` | a byte over the bus; the BIOS's flash routines |
| `link_init()`, `link_send(buffer, size)`, `link_received()` | the game's 8 serial accesses; the COM functions of `SYSTEM_CALL` | the BIOS's serial routines |
| `clock_read(time)`, `clock_speed(gear)`, `power_off()` | `Bios_RTCGet`, `Bios_ClockGear`, `Bios_Shutdown` | the same |

The BIOS's two files stay as they are and count as the Pocket's side. A port need not compile them: it gives the game
`save_*`, `link_*`, `clock_*`, the joypad byte and a VBlank that calls `VBlankInt`. spa-gg compiles them today and
takes only their VBlank.

### How the check stays identical

The check (`tools/run_scenarios.py` against `build/r25/model/ref_62`) hashes per frame the picture drawn from the
K2GE's memory, the sound's samples and state, and a state made of the work RAM (less the stack), the Z80's RAM, the
I/O bytes 80-BF, the K2GE's 16 KB, the save area and the count of flash writes (`state_hash`, `ngpref.cpp`). The
reference does not change if the check's build keeps these rules:

1. **The same bytes at the same addresses.** A word goes low byte first, as `ngp_write16` does.
2. **No call spans a wait or a check.** Instructions take no time in the run, and interrupts come only at
   `ngp_frame_wait` and `ngp_check`, so the order of the writes between two of them does not show. The order does
   matter for the registers that act (the Z80's NMI and run line, the DAC): keep it.
3. **The same reads.** A source is still read over the bus, the same number of bytes: the runner counts the reads past
   the cartridge's end. Passing a C pointer instead of an address is batch 13's, not this one.
4. **A job is moved, not rewritten.** Same generated body, another file.
5. **Each call asserts its region** in the check's build (`video_map_put` in 9000-9FFF, and so on). This is what
   settles the regions read by eye here: a wrong one stops a scenario.

## 4. The generator, and the estimate

Where the accesses are written:

| Where | What |
|---|---|
| `tools/console/tlcs900/emit.py`, `Names.memory` | a read over the bus (`ngp_readN`) |
| `emit.py`, `Writer.statement` | a store over the bus (`ngp_writeN`) |
| `emit.py`, `Writer.bus_address` | a register's name for an address below 100h |
| `emit.py`, the effects (`ngp_frame_wait` to `ngp_control_write`) | the other calls |
| `tools/decompile_program.py`, `cprint.READ_ONCE = ("ngp_read",)` | has to name the new reads, or the cleaning may repeat or drop one |
| `decompile_program.py`, `BIOS_READ` | the guard on reads of the BIOS's space looks for `ngp_read` |
| `tools/program_files.py` | which file each function goes to |

What it has to be told:

- **The jobs**: the list of the 51, as a theme in `program_files.py`.
- **Registers**: a table from register (and sometimes the value) to a call. The address is a constant, so it is enough.
- **Computed addresses**: it does not know that a pointer is in the video memory or in the save (`BOARD_STRUCTS` covers
  only structs). It needs a hand-written table of function, variable and region, like the other hints: some 40 lines for
  the mixed functions.
- **Pairs** that make one call (read, change and write of `TRUN`; `Z80Comm` then the NMI): leave them as two calls, or
  as one primitive each, not as patterns for the generator to find.

| Step | Days |
|---|---|
| 1. Proof: the port's 10 jobs into `pocket_video.c`, the 66 scenarios | 0.5 |
| 2. The other 41 jobs, the file themes, the meters and structure checks | 1 |
| 3. The header and the Pocket's calls, with the region asserts | 1 |
| 4. The generator: the two tables and the 71 accesses, `READ_ONCE` | 2 |
| 5. The BIOS's side: the list of what a port has to give the game | 0.5 |
| **spa-decomp** | **5** (4 to 7) |
| spa-gg: the new names, its own jobs in place of `SPA_VIDEO` | 1 to 2 |

Batch 15 needs only batch 0, and steps 1 and 2 can go any time after it. The signatures still carry registers
(`p_xbc0`, `p_xde0`): steps 3 and 4 are better after batch 8, so that the interface is written once, in the game's terms.

## Appendix: by function

Generated from the C. "What it does" is the first sentence of the function's own comment. `W8 TRUN ×2` is two byte
writes to `TRUN`; a region's name stands for a computed address.

### The game's hardware (83 functions)

| File | Function | Accesses | What it does |
|---|---|---|---|
| camera.c | `RefreshScrReg` | W8 scroll ×2 | Writes a plane's camera X and Y to its scroll registers, the Y shifted by the camera shake. |
| debug.c | `DbgPalRot` | R16 palettes, W16 palettes | Unused: rotates the red and green bits of a palette's three colours through the carry. |
| debug.c | `SwapPalRedBlue` | R16 palettes, W16 palettes | Swaps the red and blue of a palette's three colours. |
| hud.c | `DoRingAnimation` | W16 tile patterns | Every four frames, copies the next frame of the turning ring's tiles into the video memory. |
| level.c | `BreakFGCell` | R16 tile map, W32 tile map ×2 | When the foreground's 16-pixel cell at a position is still there and shows a tile numbered one to four, clears it on screen and marks it removed. |
| level.c | `DrawLvlBlock` | W32 tile map ×16 | Copies one level block's four by four tiles into a plane's tile map, on plane 1 leaving out the cells removed from the foreground. |
| level.c | `LoadLevelTiles` | W16 tile patterns | Copies the level's tiles to the video chip's tile memory, as many as the level's tile collision list holds. |
| level.c | `RemoveFGCell` | W32 tile map ×2 | Clears the foreground's 16-pixel cell at a position from plane 1's tile map and marks it removed in the level's bitmap. |
| line_effects.c | `RestartTimer0` | W8 TRUN ×2, R8 TRUN ×2 | Each vertical blank, restarts timer 0 when its interrupt is on. |
| line_effects.c | `ScrlBands_Int` | W8 VDPPlane1_PosX, W8 TRUN, R8 TRUN, W8 TREG0 (+1 RAM or ROM) | The scroll bands' timer 0 callback: sets the first plane's X scroll for the band the screen has reached and times the next, starting over after the last. |
| line_effects.c | `SetTmr0Callback` | W8 TRUN, R8 TRUN, W8 T01MOD, W8 TREG0 | Sets the timer 0 interrupt's callback and count, starts the timer and enables its interrupt level through the system. |
| line_effects.c | `Tmr0Callbk_Stop` | W8 TRUN, R8 TRUN | The default timer 0 callback: stops the timer and returns from the interrupt. |
| line_effects.c | `Tmr0_Plane2Spl1` | W8 VDPPlane2_PosX, W8 VDPPlane2_PosY, W8 TREG0 | A timer 0 callback splitting the second scroll plane: scrolls it sideways by a moving offset and sets the next split; no code starts this chain. |
| line_effects.c | `Tmr0_Plane2Spl2` | W8 VDPPlane2_PosX, W8 TREG0 | The second callback of the second plane's split: puts its sideways scroll back to zero and sets the third split. |
| line_effects.c | `Tmr0_Plane2Spl3` | W8 TRUN, R8 TRUN, W8 VDPPlane2_PosY, W8 TREG0 | The last callback of the second plane's split: stops the timer, puts its vertical scroll back to zero and sets the first split for the next frame. |
| link.c | `Comm_Init` | W8 WatchdogTimer (+2 RAM or ROM) | Sends a block of link data over the link cable, waiting for it to be free and showing the disconnection error after a second. |
| link.c | `Comm_RecvWait` | W8 WatchdogTimer | Waits for a byte from the link cable, showing the disconnection error after a second without one. |
| link.c | `LinkDisconError` | W8 WatchdogTimer | Shows the link cable disconnection screen and stays on it for good. |
| link.c | `MergeTop5Act` | W8 WatchdogTimer (+2 RAM or ROM) | Merges one act's five best times of both systems in a buffer and copies the five fastest into the save work data. |
| link.c | `SerialComm_Int` | R8 COMMState ×3, W8 COMMState ×2 | The serial interrupt, copied to the system's RAM: receives a byte with COMMState's bit 0 set, which then goes back to what it was, or stays set if the receive buffer is flagged as full. |
| link.c | `Serial_RecvData` | R8 SC0CR, W8 serial buffer, R8 SC0BUF | Stores the received byte in the 64-byte receive ring buffer, keeps any receive error, and flags the buffer as full past 55 bytes. |
| palettes.c | `ApplyPalettes` | W8 VDPBGColor, W16 VDPBGPal, W16 VDPWindowPal, W16 palettes | On a Color system, copies the palette lines and the border colours into the video memory when they have changed. |
| palettes.c | `ClearAllPals` | W16 VDPBGPal, W16 VDPWindowPal | Clears the global fade and every sprite and plane palette slot, with the default background and window colours. |
| pause.c | `CopyPauseChars` | W16 tile patterns | Copies the pause font's space and the letters of PAUSE into the given tiles. |
| pause.c | `CopyTilesByID` | W16 tile map | Writes a text as a run of the font's tiles into a tile map, until its end mark. |
| pause.c | `DoPauseCursor` | W16 tile map | Draws the cursor or a blank before one line of the pause menu, then moves to the next line. |
| pause.c | `LoadPause_Box` | W16 tile map ×2, R16 tile map | Draws the pause box of three tile rows with the PAUSE text and notes the plane's scroll that shows it. |
| pause.c | `LoadPause_Duel` | W16 tile patterns, W16 tile map ×2, R16 tile map | Loads the duel's pause menu: its font tiles, its box on the second plane, the cursor's place and the TRY AGAIN and RETIRE texts. |
| pause.c | `ScrollPlane1` | W16 VDPPlane1_PosX, W8 TRUN, R8 TRUN, W8 TREG0 | Timer interrupt after the special stage's pause box: gives the first plane back its own scroll. |
| pause.c | `ScrollPlane2` | W8 VDPScrollPrio, W16 VDPPlane2_PosX, W8 TRUN, R8 TRUN, W8 TREG0 | Timer interrupt after the duel's pause box: puts the second plane back behind with its own scroll. |
| pause.c | `ScrollPlane2b` | W8 VDPScrollPrio, W16 VDPPlane2_PosX, W8 TRUN, R8 TRUN, W8 TREG0 | Timer interrupt after the story's pause box: puts the second plane back behind with its own scroll and the camera's shake. |
| pause.c | `ShowP_Duel_Tmr0` | W8 VDPScrollPrio, W16 VDPPlane2_PosX, W8 TREG0 | Timer interrupt at the duel's pause box: brings the second plane in front, scrolled to the box, until the box's end. |
| pause.c | `ShowP_M5_Tmr0` | W16 VDPPlane1_PosX, W8 TREG0 | Timer interrupt at the special stage's pause box: scrolls the first plane to the box until the box's end. |
| pause.c | `ShowP_Stry_Tmr0` | W8 VDPScrollPrio, W16 VDPPlane2_PosX, W8 TREG0 | Timer interrupt at the story's pause box: brings the second plane in front, scrolled to the box, until the box's end. |
| pause.c | `UnpauseGame` | W8 VDPScrollPrio | Ends the pause, reloading Chaotic Space's tile map; while paused, Option ends it and otherwise the game mode's pause menu runs. |
| save_data.c | `CalcSRAMChkSum` | W8 WatchdogTimer, R8 flash ×4 | Sums the bytes of the save data (configuration, collectibles and high scores) into its checksum. |
| save_data.c | `ReadConfigData` | R8 flash (+1 RAM or ROM) | Copies the configuration data from the first valid save block into ConfigRAM, failing when there is none. |
| save_data.c | `SRWorkRefresh` | R8 flash (+1 RAM or ROM) | Copies the high scores from the given save block into the save work data, then the configuration data from ConfigRAM. |
| save_data.c | `WriteSRAMBlock` | W8 WatchdogTimer | Erases one save block of the flash memory, writes the save data into it and checks both checksums, setting SRamErrCode on an erase, write or sum error. |
| sound.c | `CopyZ80Data` | W8 Z80 | Copies a block of bytes to the Z80's RAM at the current destination, moving it on. |
| sound.c | `DoDACStream` | W16 DAC_Left, W8 timer, R8 timer, W8 PSGEnable | The timer interrupt of a sample: sends its next byte to both DAC channels, and at its end stops the timer and turns the sound chip back on. |
| sound.c | `InitSoundDriver` | W16 PSGEnable ×2 | Loads the Z80's sound driver with the Z80 and sound chip off, then turns them on, sets the Z80's timer and waits for its first tick. |
| sound.c | `LoadSoundGroup` | W16 PSGEnable ×2 | Loads a sound group into the Z80: stops the effects, and the music unless the song stays, reloads the driver on a failure, then copies its tables and sequences. |
| sound.c | `ProcessSndQueue` | R8 Z80Comm, W8 Z80Comm, W8 Z80TriggerNMI | Each frame, once the Z80 has answered the last command, sends it the next command of the sound queue with an interrupt. |
| sound.c | `RefreshZ80Timer` | W8 TRUN ×2, R8 TRUN ×2, W8 T23MOD ×2, R8 T23MOD ×2, W8 TFFCFR ×2, R8 TFFCFR ×2, W8 TREG3 | Sets timer 3, which ticks the Z80's sound driver, to the given rate and starts it. |
| sound.c | `ResetSndQueue` | R8 Z80Comm | Empties the sound queue and the sound flags, and takes the Z80's current answer as the one expected next. |
| sound.c | `StopDACStream` | R8 TRUN, W8 timer, R8 timer, W8 PSGEnable (+2 RAM or ROM) | Stops a sample still playing: its timer off, its interrupt level cleared and its vector set to a bare return, and the sound chip back on. |
| sound.c | `WaitForZ80Tick` | R8 Z80LastTmrVal, R8 Z80 | Waits until the Z80's sound driver has ticked once, its timer value changing. |
| sound.c | `WriteZ80CmdWait` | R8 Z80CmdCount, R8 Z80 | Sends a command to the Z80 and waits until the driver's command counter shows it was carried out. |
| sound.c | `WriteZ80SndCmd` | W8 Z80Comm, W8 Z80TriggerNMI, R8 Z80Comm | Sends a command to the Z80 with an interrupt and waits up to 100 tries for its answer, with carry when none comes. |
| sound_test.c | `SndTest_PalRot` | R16 palettes, W16 palettes | Unused: rotates the red and green bits of a palette's three colours through the carry, like the debug menu's copy. |
| sound_test.c | `SndTst_PalStep` | R16 palettes, W16 palettes | Remakes a palette's three colours from their red: the blue takes the red, the red is halved and the green goes. |
| special_stage.c | `CopyReqTiles` | W16 tile patterns ×2 (+2 RAM or ROM) | Copies the tiles requested for both scroll planes into the video memory. |
| special_stage.c | `CopyScr1Buf` | W16 tile map, R16 tile map | Copies the first scroll plane's tile map, built further down its map, into its visible part. |
| special_stage.c | `CopyScr2Buf` | W16 tile map, R16 tile map | Copies the second scroll plane's tile map, built further down its map, into its visible part. |
| special_stage.c | `SSTube_CopyTile` | W16 tile patterns ×2 (+5 RAM or ROM) | Copies a tube background's tiles into its plane's tile area, forward from its start or back from its end, leaving what does not fit for the vertical blank. |
| special_stage.c | `SSTube_PutTMap` | W16 tile map ×2 | Builds a tube background tile map into a scroll plane's buffer with the given base tile, mirrored sideways when the script asks. |
| sprites.c | `ClearSprites` | W32 sprite table, W8 VDPSprScrollX, W8 VDPSprScrollY | Clears all the sprites in the video memory and their scroll. |
| sprites.c | `CopySprToVDP` | W16 tile patterns, W8 VDPSprScrollY, W16 sprite table ×2 (+2 RAM or ROM) | Copies the frame's sprite tiles, sprites and, on a Color system, their palettes into the video memory, with the camera's shake. |
| sprites.c | `CopySprites` | R8 VDPSprScrollX | Builds the frame's sprites from the sprite objects' tile lists, mirrored and placed on the screen, skipping those off it, and clears the rest. |
| system.c | `CheckGameReset` | W8 TRUN, R8 TRUN | Restarts the game from EntryPoint when A, B and Option are held together. |
| system.c | `Gbl_ResetToSega` | W8 VDPBGColor | The global object's state once its signal comes: turns the debug options off, resets the game mode and character, and loads the Sega screen, or shows the error screen on a mono console. |
| system.c | `LoadMonoPalette` | W8 palettes ×6 | Writes the three grey shades of a mono palette into both of its halves. |
| system.c | `SegaScr_PlaySnd` | W16 PSGEnable | When the Sega screen has faded in, plays the SEGA voice through the sound chip's wave output and waits three seconds. |
| system.c | `VBlankInt` | W8 WatchdogTimer ×3 | The VBlank interrupt: updates the sound queue and, when the game has finished its frame and is not paused, the window, sprites, scroll, palettes and tile maps. |
| text.c | `CopyNumTiles` | W16 tile patterns (+1 RAM or ROM) | Copies a run of the font's letters into the tiles as they are, noting their tiles in the font's tile table. |
| text.c | `CopyNumTilesInv` | W16 tile patterns ×8 | Copies a run of the font's letters into the tiles with their light and dark colours swapped, noting their tiles in the table. |
| text.c | `WriteFontTile` | W16 tile map | Writes a font letter's tile, with the given flags and palette, into a tile map and moves to the next tile of the line. |
| tilemaps.c | `ApplyWindow` | W16 window (+1 RAM or ROM) | Copies the window's place and size into the video registers. |
| tilemaps.c | `ClearBackground` | W8 VDPBlankTile, W8 tile patterns, R8 tile patterns, W8 VDPPlane1_PosX, W8 VDPPlane1_PosY, W8 VDPPlane2_PosX, W8 VDPPlane2_PosY, W8 VDPScrollPrio | Clears the blank tile, both scroll planes and their scroll at the start of the game. |
| tilemaps.c | `ClearScrollMap` | W16 tile map ×2, R16 tile map | Fills the first or second scroll plane's tile map with the blank tile. |
| tilemaps.c | `CopyTileBlk` | W16 tile patterns | Copies a block of tiles, its count in its header, into the video memory's tiles. |
| tilemaps.c | `CopyTileMap` | W16 tile map (+1 RAM or ROM) | Copies a block of a tile map into a plane's tile map line by line, mirrored sideways when asked. |
| tilemaps.c | `DoSomethingVDP` | R16 tile map, W16 tile map | Sets the palette of a block of tiles in a tile map, keeping their mirroring and tile number. |
| tilemaps.c | `DrawMapColumn` | W16 tile map (+1 RAM or ROM) | Unused: draws a column of twenty-one tiles of a tile map into its plane, from the view's top down, skipping those outside the map (nothing calls AddToMapQueue, so no map is ever queued). |
| tilemaps.c | `DrawMapRow` | W16 tile map (+1 RAM or ROM) | Unused: draws a row of twenty-one tiles of a tile map into its plane, skipping those outside the map (nothing calls AddToMapQueue, so no map is ever queued). |
| tilemaps.c | `DrawMapScreen` | W16 tile map (+1 RAM or ROM) | Unused: draws the whole view of a tile map into its plane at the plane's scroll position. |
| tilemaps.c | `FillTileMap` | W16 tile map | Fills a block of tiles in a tile map with one tile. |
| tilemaps.c | `FlipTMapMonoPal` | W16 tile map, R16 tile map | Unused: on a mono system, switches the palette of a block of tiles in a tile map. |
| tilemaps.c | `SetEmptyWindow2` | W8 VDPWindowColor | Sets the window to an empty one in the screen's corner and its colour to the first, at the start of the game. |
| zone_cosmic_casino.c | `Obj4E_PalDown` | R16 tile map ×2, W16 tile map | Copies a reel tile's palette to the tile one row below it in the tile map. |
| zone_cosmic_casino.c | `Obj4E_SetRowPal` | W16 tile map ×3, R16 tile map ×3 (+1 RAM or ROM) | Colours a reel's top row of three tiles with the palette of the symbol now passing it. |
| zone_cosmic_casino.c | `Obj4E_TurnReel` | W16 tile patterns ×5, R16 tile patterns ×2 (+6 RAM or ROM) | Turns one slot reel a step while its count lasts: shifts its palettes down a row, colours the top row and copies the passing symbols' tiles into the reel's graphics. |

### The BIOS's (38 functions)

| File | Function | Accesses | What it does |
|---|---|---|---|
| bios.c | `Bios_BattADCInt` | W8 RTCIntLvl, R16 ADREG0, R8 PowerNMICtrl ×2, W8 VDPLEDCtrl ×2, W8 VDPLEDFreg ×2 | The battery reading's interrupt: keeps the voltage, sets the power LED's pattern by it, and flags it in User_Shutdown when it is too low. |
| bios.c | `Bios_BattRdHigh` | W8 RTCIntLvl, W8 ADMOD | Starts a battery reading with its interrupt at a high level, for a wait on it. |
| bios.c | `Bios_BattRdLow` | W8 RTCIntLvl, W8 ADMOD | Starts a battery reading with its interrupt at a low level, from the vertical blank. |
| bios.c | `Bios_ClockGear` | W8 Int7IntLvl ×2, W8 ClockGearReg | The BIOS's clock gear call: sets the CPU clock's gear, at most four, keeping it in the system's RAM, with an extra mode when both of its values are set. |
| bios.c | `Bios_ClrWDog` | W8 WatchdogTimer | Clears the watchdog timer, unless a second flash chip was found in the cartridge. |
| bios.c | `Bios_ComGetDat` | W8 COMMState ×4, R8 COMMState ×4, W8 INTES0 ×3, R8 serial buffer | Takes a byte from the serial receive buffer with INTES0 changed meanwhile, says when there was none, and leaves the link's RTS on. |
| bios.c | `Bios_ComInit` | W8 P8FC, W8 P8CR, W8 Port8, W8 SC0MOD, W8 SC0CR, W8 BR0CR, W8 TRUN, R8 TRUN, W8 INTES0 | Sets up the serial port for the link cable: its mode and rate, the BIOS's send and receive interrupts, and empty buffers. |
| bios.c | `Bios_ComMakeDat` | W8 INTES0 ×3, W8 serial buffer | Adds a byte to the serial send buffer, failing when it is full. |
| bios.c | `Bios_ComOffRTS` | W8 COMMState, R8 COMMState | Turns the serial link's RTS off. |
| bios.c | `Bios_ComOnRTS` | W8 COMMState, R8 COMMState | Turns the serial link's RTS on, unless the receive side flags otherwise. |
| bios.c | `Bios_ComRxByte` | R8 SC0CR, W8 serial buffer, R8 SC0BUF | Stores the received byte in the serial receive buffer, keeps any receive error, and flags the buffer as full past 55 bytes. |
| bios.c | `Bios_ComRxInt` | W8 COMMState ×2, R8 COMMState ×2 | The BIOS's own serial receive interrupt: stores the byte and counts it, with the link's RTS off until it is done, and left off if the receive buffer is flagged as full. |
| bios.c | `Bios_ComRxStart` | W8 SC0MOD, R8 SC0MOD, W8 COMMState, R8 COMMState | Lets the serial port receive and turns the link's RTS on. |
| bios.c | `Bios_ComRxStat` | W8 INTES0 ×2 | Returns how many bytes the serial receive buffer holds, with its error flags, which it clears. |
| bios.c | `Bios_ComTxNext` | W8 SC0BUF, R8 serial buffer | Sends the next byte of the serial send buffer, or marks the sending done when the buffer is empty. |
| bios.c | `Bios_ComTxStat` | W8 INTES0 ×2 | Returns how many bytes wait in the serial send buffer, and whether it is full. |
| bios.c | `Bios_FlashIDCmd` | W8 flash ×3 | Sends a flash chip the command to read its maker and device codes. |
| bios.c | `Bios_FlashReset` | W8 flash ×3 | Sends a flash chip the command to go back to reading its data. |
| bios.c | `Bios_GetFlashID` | R8 flash ×6 | Reads a flash chip's maker and device codes and returns its size code (four, sixteen or thirty-two megabits, zero for none) with another of its ID bytes. |
| bios.c | `Bios_IdFlash2B` | W8 flash ×2, R8 flash ×2 | Identifies the cartridge's second flash chip and keeps its size, writing and reading back a byte at its end when it is there. |
| bios.c | `Bios_IntLvSet` | W8 interrupt level | Sets an interrupt source's priority level, at most five, in its half of the CPU's interrupt priority registers. |
| bios.c | `Bios_PowerHold` | R8 PowerBtnState | After the power button's interrupt with the console on, counts the frames while the button's bit of port B1 stays clear and, at the 31st, sets the shutdown request. |
| bios.c | `Bios_PowerInt` | W8 PowerNMICtrl ×5, R8 PowerNMICtrl ×5, R8 WatchdogCtrl, R16 BattTestCtrl, W16 BattTestCtrl, W8 MSAR0, W8 MSAR1, W8 MAMR0, W8 MAMR1, W8 MSAR2, W8 MAMR2, W8 MSAR3, W8 MAMR3, W8 B0CS, W8 B1CS, W8 B2CS, W8 B3CS, W8 BEXCS, W8 IIMC, R8 flash ×2 (+4 RAM or ROM) | The power button's interrupt, with the console on: reads the battery, sets the memory areas, asks for the second flash chip and starts the button's count. |
| bios.c | `Bios_RTCGet` | R8 RTC_Second, R8 RTC_Year ×3, R16 RTC_Month ×3, R16 RTC_Hour ×3, R16 RTC_Second ×3 | Reads the clock's date, time and weekday into the caller's buffer, reading each field again when two readings differ. |
| bios.c | `Bios_ReadJoypad` | R8 ControllerState | Reads the joypad and gives BIOS_Joypad the reading before it, so the buttons arrive a vertical blank late. |
| bios.c | `Bios_SendSndCmd` | R8 Z80Comm, W8 Z80Comm, W8 Z80TriggerNMI (+1 RAM or ROM) | From the vertical blank, sends the next queued sound command to the Z80 once it has answered the last one, and raises the Z80's interrupt. |
| bios.c | `Bios_SetTimer3` | W8 TRUN ×2, R8 TRUN ×2, W8 T23MOD ×2, R8 T23MOD ×2, W8 TFFCFR ×2, R8 TFFCFR ×2, W8 TREG3 | Sets timer three's period from its argument and starts it. |
| bios.c | `Bios_SubBattChk` | R8 PowerBtnState, W8 VDPLEDCtrl, W8 VDPLEDFreg | Counts the frames a second bit of the power port stays clear and, after about two seconds, flags it and changes the power LED's pattern. |
| bios.c | `Bios_SubBattOk` | R8 PowerBtnState, W8 VDPLEDCtrl, W8 VDPLEDFreg | When that power port flag is set and its bit is back, clears the flag and puts the power LED back. |
| bios.c | `Bios_VBlankInt` | R8 COMMState ×2, W8 COMMState ×3 | The BIOS's vertical blank: shutdown requests, the joypad, the sound queue, the idle and power button counts, the battery, then the program's own handler. |
| bios_calls.c | `CLR_FLASH_RAM` | W8 WatchdogCtrl ×3, W8 WatchdogTimer ×3 | Erases a block of the cartridge's flash, on the first or second chip, by running the erase routine from the work RAM with the watchdog held off. |
| bios_calls.c | `FlashEraseBlk` | W8 flash ×18, R8 flash ×3 | Run from the work RAM: erases one block of the cartridge's flash with its erase commands and polls until it reads erased, marking a failure on a timeout. |
| bios_calls.c | `FlashWriteByte` | W8 flash ×4, R8 flash ×3 | Writes one byte to the cartridge's flash with its program command and polls until it reads back, marking a failure on a timeout or the error bit. |
| bios_calls.c | `FlashWriteData` | W8 flash ×6 (+1 RAM or ROM) | Run from the work RAM: writes the given blocks of bytes one by one to the cartridge's flash, stopping on a failure, with the flash reset before and after. |
| bios_calls.c | `INT_LV_SET` | W8 interrupt level | Sets an interrupt's level, at most five, in its level register and in the system's copy of it, with interrupts off. |
| bios_calls.c | `SYS_PATCH` | W8 TRDC, W8 MicroDMA0_St, W8 MicroDMA1_St, W8 MicroDMA2_St, W8 MicroDMA3_St | Patches the system at start-up: in one system mode clears two of its flags, then clears the timers' double buffering and every micro DMA channel, with no sample playing. |
| bios_calls.c | `WAVE_OUT` | W8 timer ×5, R8 timer ×4, W8 TRDC, R8 TRDC, W8 PSGEnable, W16 DAC_Left (+3 RAM or ROM) | Plays a sample through the DAC on one of the four timers at eight kilohertz: stops one still playing, turns the sound chip off and starts the timer's streaming interrupt. |
| bios_calls.c | `WRITE_FLASH_RAM` | W8 WatchdogCtrl ×3, W8 WatchdogTimer ×3 | Writes data to the cartridge's flash, on the first or second chip, by running the write routine from the work RAM with the watchdog held off. |

### Accesses to RAM and ROM only (103 functions, batches 10 to 13)

`as9_CondJump`, `asJ5_Copy1`, `asJ6_Copy2`, `asJ7_Copy4`, `asJ8_SprFrame`, `SetShotPal2`, `BestMarkB_Main`, `BestMarkN_Main`, `BestMarkR_Main`, `Top5_KeepRanks`, `r0C_Best_Init`, `r0C_Best_ShwGl`, `r0C_Best_ShwTm`, `Bios_ComMakeBuf`, `Bios_IdFlash`, `Bios_IdFlash2`, `Bios_SysCallInt`, `FlashGetBlkAddr`, `b7_ShowRktBurst`, `Boss6_EggBob`, `Boss6_LoadTiles`, `Boss6_PickAtk`, `Boss6_SupBob`, `Boss1_Pltfm2Mn`, `Boss1_PltfmMain`, `DrawAtkBox`, `DrawBodyBox`, `Credits_Blink`, `Credits_Roll`, `ShowPlr2Shadow`, `DemoKeys_Finish`, `DemoKeys_Init`, `DemoKeys_Proc`, `ClearLevelRAM`, `GetCollValue`, `GetLevelTileXY`, `SetScrlBands`, `Timer0Int`, `PickTop5Times`, `r10_LinkRecv`, `NameEnt_DrawCur`, `NameEnt_RunABC`, `NameEnt_RunDel`, `NameEnt_RunEnd`, `NameEnt_RunPg0`, `NameEnt_RunPg1`, `CheckCollision`, `ChkHitBoxList`, `GetHitBoxCoords`, `InitializeObj`, `LoadObjects`, `SomeObjDestruct`, `Obj0C_BumpUp`, `FadePalLine`, `Plr_CScrewAni`, `Plr_CScrewSetX`, `DoPlrPal_SpDsh`, `GetPlrPalette`, `ShowTailsTails`, `PuzPartByLang`, `PuzzView_GetPic`, `PuzzView_Load`, `Puzzle_SwapPart`, `r12_Trial_ActMenu`, `r18_Duel_ActMenu`, `GetRankGoalTime`, `SRWrite_CfgData`, `SaveConfigData`, `SaveTop5Time`, `PlaySound`, `ReadSndQueue`, `SndTest_Press`, `SoundTest_Main`, `SSTube_LdTiles1`, `SSTube_LdTiles2`, `stc03_ChangePal`, `SSShadow_Main`, `ssobj_ChkSonic`, `ssobj_Draw`, `AddObjectSprA`, `AddPlayerSprObj`, `AddPlrSprObjXIZ`, `EntryPoint`, `ShowSRAMErrMsg`, `CmpStrings`, `DrawDigitSpr`, `LoadFontTiles`, `PrintNum_Digit`, `PrintNum_Next`, `CopyTileMapDir`, `r07_Dtl_RankSpr`, `TitleMenu_Curs`, `AB_CycleTimer`, `Obj3F_Crumble`, `Obj3F_PiecesRun`, `Obj49_Crumble`, `Obj49_DrawPcs`, `Obj4E_GetSyms`, `Obj55_Main`, `Obj1C_SetPiece`, `Obj2C_Main`, `Obj2D_Pull`, `Obj2D_Shoot`.
