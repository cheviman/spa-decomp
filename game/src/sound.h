/**
 *    Name:        sound.h
 *    Description: Sonic the Hedgehog Pocket Adventure's sound side: the decompiled Z80 program, the T6W28, the two
 *                 DACs and the speaker's mix, on the console's time
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    license:BSD-3-Clause
 *    What ngpref's sound side (console-decomp's ngp/reference/sound/ngpsound.cpp) does with the decompiled program
 *    (--decompiled-sound), on the runtime's chips: the Z80's program is the runtime's sound_cpu.c running the game's
 *    decompiled C, the T6W28 is ngp/t6w28.h and the mix ngp/mix.h. Time is the console's master clock. Every call
 *    that takes a time first runs the Z80 up to it; the T6W28 is brought up to the present (a run of its samples)
 *    before each of its writes, before a DAC's write and at the end of a frame, as MAME's streams are, so that the
 *    runs are MAME's and the samples are its samples.
 */
#ifndef SPA_SOUND_H
#define SPA_SOUND_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SPA_SOUND_RATE 192000u    /* the speaker's samples a second: the T6W28's */

/* The sound side from 'time' on: the Z80 stopped, the T6W28 as MAME starts it and off, the DACs at 00 */
void spa_sound_attach(uint64_t time);

/* The T6W28 as the BIOS leaves it at the hand-over, its stream brought up to date at sample 'made' (numbered
   from the console's time 0) */
struct ngp_t6w28;
void spa_sound_handover(const struct ngp_t6w28 *chip, uint64_t made);

/* The T6W28 as it is, and the samples it has made (from the console's time 0) */
const struct ngp_t6w28 *spa_sound_t6w28(uint64_t *made);

/* The Z80 up to 'time' */
void spa_sound_run(uint64_t time);

/* The TLCS-900/H's writes to the sound side, at 'time' (ngp/machine.h's hooks) */
void spa_sound_z80_run(uint64_t time, int run);           /* 0000B9: 55 starts the Z80, AA stops it */
void spa_sound_z80_nmi(uint64_t time);                    /* 0000BA */
void spa_sound_z80_irq(uint64_t time);                    /* timer 3's output rose */
void spa_sound_psg_write(uint64_t time, uint8_t data);    /* 0000A0 or 0000A1: the T6W28's port 0 */
void spa_sound_psg_enable(uint64_t time, int enable);     /* 0000B8 */
void spa_sound_dac_write(uint64_t time, int left, uint8_t data);    /* 0000A3 (left) or 0000A2 */

/* The frame whose VBLANK starts at 'time' closes: its samples are the ones below until the next */
void spa_sound_end_frame(uint64_t time);

/* The frame's speaker samples, stereo (left, right), at SPA_SOUND_RATE: 'count' pairs */
const int16_t *spa_sound_frame_mix(size_t *count);

/* ngpref's sound hashes of the frame (ns_frame_samples_hash): the T6W28's samples as MAME's stream holds them
   (floats, value / 32768) and the DACs' bytes at each of them; and the shared RAM's but its bytes FIRST-LAST
   (ns_state_hash with ns_state_skip: the decompiled program has no Z80 registers) */
uint64_t spa_sound_samples_hash(void);
uint64_t spa_sound_state_hash(unsigned first, unsigned last);

/* The Z80's cycles so far */
uint64_t spa_sound_cycles(void);

/* Whether the Z80's program is linked (else the console runs silent) */
int spa_sound_program_linked(void);

#ifdef __cplusplus
}
#endif

#endif
