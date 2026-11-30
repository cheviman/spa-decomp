/**
 *    Name:        machine.h
 *    Description: Sonic the Hedgehog Pocket Adventure's console: the decompiled C on the runtime's board, from the
 *                 BIOS's hand-over on, with no window (the host gives the controls and takes the frames)
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    license:BSD-3-Clause
 *    What ngpref --timing frames --runtime-board --run-decompiled does from the hand-over on (console-decomp's
 *    ngp/reference/decompiled.hxx), without MAME: the BIOS's boot in C (ngp/bios.h) in place of MAME running the
 *    BIOS, the hand-over's registers to ngp_game_entry, the console's time (ngp/console.h) with the runtime's
 *    TMP95C061, K2GE and sound side (sound.h). The program owns the run: the host is called at the end of every
 *    frame (VBLANK), from inside the program's wait, and ends the run with spa_stop.
 *
 *    No dump of the cartridge or of the BIOS is read: the program's data is the game's assets, loaded as it starts
 *    (spa_load: ngp_game_load_data, assets/pieces), and the board serves both spaces from them. The save area and
 *    the flash's IDs are the board's: the save area from a save the host keeps, or an erased flash.
 */
#ifndef SPA_MACHINE_H
#define SPA_MACHINE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SPA_WIDTH  160
#define SPA_HEIGHT 152

/* The frame of the hand-over, where the BIOS starts the cartridge, as ngpref measures it on MAME's BIOS: the
   restart's (at FF1800, on a console set up: 'nvram' is given to spa_run). The frames are numbered as the reference's
   from there on. The first boot's, with no NVRAM, is not measured: its time and chips are the restart's */
uint64_t spa_handover_frame(void);

typedef struct spa_host
{
	/* The controls held from the end of frame 'frame' on (ngp/script.h's NGP_UP...): the host's script or input */
	uint8_t (*controls)(uint64_t frame, void *context);
	/* VBLANK of 'frame' began: the picture and the frame's sound are ready (spa_picture, spa_sound_frame_mix) */
	void (*frame_end)(uint64_t frame, void *context);
	void *context;
} spa_host;

/* The game's assets in 'folder' (its pieces/, which tools/data_assets.py writes): NULL when they are loaded, else
   what is wrong */
const char *spa_load(const char *folder);

/* Runs the game from the hand-over until the host calls spa_stop or the console goes off (NULL, and
   ngp_game_power_off_frame has that frame), or the program leaves its path (what happened). 'nvram' is a set-up console's NGP_NVRAM_SIZE bytes (MAME's ngpc.nv) or NULL for one never set up;
   'flash' the save area's NGP_SAVE_SIZE bytes as a run left them, or NULL for an erased flash (FF, as a cartridge
   that never saved: the dump's own save area is not read); 'controls'
   those held at power on */
const char *spa_run(const spa_host *host, const uint8_t *nvram, const uint8_t *flash, uint8_t controls);

/* (a check) The memories as MAME's BIOS left them at the hand-over, put in place of the boot's for the next spa_run:
   the work RAM, the Z80's RAM, the I/O (000080-0000BF), the K2GE's 16 KB, then the flash's writes so far (8 bytes,
   the lowest first), SPA_HANDOVER_STATE_SIZE bytes; NULL for the boot's alone. The BIOS leaves bytes there that the
   program never writes (its variables and stack, its sound driver, its logo's characters) and that the state's hash
   counts: with them a run's hashes are the reference's in every frame */
#define SPA_HANDOVER_STATE_SIZE (0x3000 + 0x1000 + 0x40 + 0x4000 + 8)
void spa_handover_state(const uint8_t *state);

/* (a check) The next spa_run writes its time and chips at the hand-over in 'path' (ngp/handover_values.h), as ngpref
   --handover-run does from the BIOS's; NULL writes nothing */
void spa_handover_run(const char *path);

/* From the host's frame_end: the run ends there */
void spa_stop(void);

/* The picture of the frame just ended: 0x00RRGGBB a pixel, each pen through the palettes as they are now (MAME's
   pen_color at the frame's end) */
void spa_picture(uint32_t *rgb);

/* ngpref's hashes of the state (state_hash with --copied-code when ngp_code_copies has any, --state-skip FIRST LAST, the work RAM's stack, and
   --sound-state-skip SOUND_FIRST SOUND_LAST, or none when FIRST > LAST) and of the picture (its 160 x 152 RGB
   bytes) */
uint64_t spa_state_hash(uint32_t first, uint32_t last, uint32_t sound_first, uint32_t sound_last);
uint64_t spa_picture_hash(void);

/* The K2GE's 16 KB, for a dump of the memories */
const uint8_t *spa_k2ge(void);

/* A byte of the RAM (004000-007FFF), for a controls script's poke */
void spa_poke(uint32_t address, uint8_t value);

/* The counts of the run: interrupts taken, waits' steps, objects ended */
void spa_counts(uint64_t *interrupts, uint64_t *steps, uint64_t *objects);

/* (sound.c's) the Z80's INT5 to the TMP95C061 */
void spa_machine_int5(int state);

#ifdef __cplusplus
}
#endif

#endif
