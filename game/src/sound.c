/**
 *    Name:        sound.c
 *    Description: Sonic the Hedgehog Pocket Adventure's sound side on the console's time: sound.h
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    license:BSD-3-Clause
 *    ngpsound.cpp's decompiled path without MAME: run_to, the T6W28's catch_up (its samples up to the present in
 *    one run, the DACs' bytes kept for each sample, the mix of the run), ns_end_frame's hash. The Z80's program
 *    reaches the chips through ngp_sound_host, at the time its block starts.
 */
#include "sound.h"
#include "machine.h"

#include "ngp/game.h"
#include "ngp/machine.h"
#include "ngp/mix.h"
#include "ngp/sound_cpu.h"
#include "ngp/t6w28.h"

#include <string.h>

#define BUFFERED 0x10000u         /* samples a frame may hold (a frame is about 3172) */

static struct
{
	uint64_t time;                /* what the Z80 has been run up to */
	uint64_t made;                /* the T6W28's samples made so far, numbered from the console's time 0 */
	ngp_t6w28 chip;
	uint8_t dac_left, dac_right;
	/* the frame in hand: the T6W28's values (two a sample), the DACs' bytes at each sample, the mix */
	unsigned count;
	int16_t t6w28[2 * BUFFERED];
	uint8_t left[BUFFERED], right[BUFFERED];
	int16_t mix[2 * BUFFERED];
	/* the frame just closed */
	unsigned frame_count;
	int16_t frame_mix[2 * BUFFERED];
	uint64_t frame_hash;
} sound;

/* The T6W28's samples that start before 'time', as one run (ngpsound.cpp's catch_up) */
static void catch_up(uint64_t time)
{
	const uint64_t due = (time + NGP_T6W28_PERIOD - 1) / NGP_T6W28_PERIOD;

	while (due > sound.made && sound.count < BUFFERED)
	{
		unsigned run = (unsigned)(due - sound.made);
		unsigned index;

		/* (a run longer than the chip takes, or than the frame holds, is cut: MAME's would differ there too) */
		if (run > NGP_T6W28_MAX_RUN)
			run = NGP_T6W28_MAX_RUN;
		if (run > BUFFERED - sound.count)
			run = BUFFERED - sound.count;
		ngp_t6w28_generate(&sound.chip, run, &sound.t6w28[2 * sound.count]);
		ngp_mix(&sound.t6w28[2 * sound.count], run, sound.dac_left, sound.dac_right, &sound.mix[2 * sound.count]);
		for (index = 0; index < run; index++)
		{
			sound.left[sound.count + index] = sound.dac_left;
			sound.right[sound.count + index] = sound.dac_right;
		}
		sound.count += run;
		sound.made += run;
	}
	if (due > sound.made)
		sound.made = due;
}

/* ---- the Z80's program's side (ngp/sound_cpu.h) ---- */

static void program_psg_write(uint64_t time, unsigned offset, uint8_t data)
{
	catch_up(time);
	ngp_t6w28_write(&sound.chip, offset, data);
}

static uint8_t program_comm_read(void)
{
	return ngp_comm_read();
}

static void program_comm_write(uint8_t data)
{
	ngp_comm_write(data);
}

static void program_int5(int state)
{
	spa_machine_int5(state);
}

/* (the Z80's program only runs inside spa_run: its fault is the other program's, which jumps back there) */
static void program_fault(const char *what, uint32_t address)
{
	ngp_game.fault(what, address);
}

static const ngp_sound_host program_host = { program_psg_write, program_comm_read, program_comm_write, program_int5,
	NULL, program_fault };

/* ---- the console's side ---- */

static void run_to(uint64_t time)
{
	if (time > sound.time)
	{
		if (spa_sound_program_linked())
			ngp_sound_run(time);
		sound.time = time;
	}
}

void spa_sound_attach(uint64_t time)
{
	memset(&sound, 0, sizeof(sound));
	ngp_t6w28_reset(&sound.chip);
	ngp_t6w28_set_enable(&sound.chip, 0);
	sound.time = time;
	sound.made = (time + NGP_T6W28_PERIOD - 1) / NGP_T6W28_PERIOD;
	sound.frame_hash = 0xcbf29ce484222325ull;
	ngp_sound_attach(time, &program_host);
}

void spa_sound_handover(const ngp_t6w28 *chip, uint64_t made)
{
	sound.chip = *chip;
	sound.made = made;
}

const ngp_t6w28 *spa_sound_t6w28(uint64_t *made)
{
	*made = sound.made;
	return &sound.chip;
}

void spa_sound_run(uint64_t time)
{
	run_to(time);
}

void spa_sound_z80_run(uint64_t time, int run)
{
	if (spa_sound_program_linked())
	{
		if (run)
			ngp_sound_start(time);
		else
			ngp_sound_stop(time);
	}
	if (time > sound.time)
		sound.time = time;
}

void spa_sound_z80_nmi(uint64_t time)
{
	if (spa_sound_program_linked())
		ngp_sound_nmi(time);
	if (time > sound.time)
		sound.time = time;
}

void spa_sound_z80_irq(uint64_t time)
{
	if (spa_sound_program_linked())
		ngp_sound_irq(time);
	if (time > sound.time)
		sound.time = time;
}

void spa_sound_psg_write(uint64_t time, uint8_t data)
{
	run_to(time);
	catch_up(sound.time > time ? sound.time : time);
	ngp_t6w28_write(&sound.chip, 0, data);
}

/* (MAME's set_enable does not bring the stream up to the present: it counts from the next run) */
void spa_sound_psg_enable(uint64_t time, int enable)
{
	run_to(time);
	ngp_t6w28_set_enable(&sound.chip, enable);
}

void spa_sound_dac_write(uint64_t time, int left, uint8_t data)
{
	run_to(time);
	catch_up(time);
	if (left)
		sound.dac_left = data;
	else
		sound.dac_right = data;
}

static uint64_t hash_bytes(uint64_t hash, const void *data, size_t size)
{
	const uint8_t *bytes = (const uint8_t *)data;
	size_t index;

	for (index = 0; index < size; index++)
		hash = (hash ^ bytes[index]) * 0x100000001b3ull;
	return hash;
}

void spa_sound_end_frame(uint64_t time)
{
	const uint64_t due = (time + NGP_T6W28_PERIOD - 1) / NGP_T6W28_PERIOD;
	const uint64_t first = sound.made - sound.count;       /* the number of the first sample in hand */
	uint64_t hash = 0xcbf29ce484222325ull;
	unsigned index, count, left;

	run_to(time);
	catch_up(time);
	/* the samples that start before the frame's end (ngpsound.cpp's take): the Z80's program runs ahead of the
	   console, and its writes may have made some of the next frame's already, which wait for it */
	count = due > first ? (unsigned)(due - first < sound.count ? due - first : sound.count) : 0;
	for (index = 0; index < 2 * count; index++)
	{
		const float value = (float)sound.t6w28[index] * (1.0f / 32768.0f);
		hash = hash_bytes(hash, &value, sizeof(value));
	}
	for (index = 0; index < count; index++)
	{
		hash = hash_bytes(hash, &sound.left[index], 1);
		hash = hash_bytes(hash, &sound.right[index], 1);
	}
	sound.frame_hash = hash;
	memcpy(sound.frame_mix, sound.mix, sizeof(int16_t) * 2 * count);
	sound.frame_count = count;
	left = sound.count - count;
	memmove(sound.t6w28, sound.t6w28 + 2 * count, sizeof(int16_t) * 2 * left);
	memmove(sound.mix, sound.mix + 2 * count, sizeof(int16_t) * 2 * left);
	memmove(sound.left, sound.left + count, left);
	memmove(sound.right, sound.right + count, left);
	sound.count = left;
}

const int16_t *spa_sound_frame_mix(size_t *count)
{
	*count = sound.frame_count;
	return sound.frame_mix;
}

uint64_t spa_sound_samples_hash(void)
{
	return sound.frame_hash;
}

uint64_t spa_sound_state_hash(unsigned first, unsigned last)
{
	uint64_t hash = 0xcbf29ce484222325ull;

	if (first > last || last >= sizeof(ngp_board.sound_ram))
		return hash_bytes(hash, ngp_board.sound_ram, sizeof(ngp_board.sound_ram));
	hash = hash_bytes(hash, ngp_board.sound_ram, first);
	return hash_bytes(hash, ngp_board.sound_ram + last + 1, sizeof(ngp_board.sound_ram) - (last + 1));
}

uint64_t spa_sound_cycles(void)
{
	return ngp_sound_cycles();
}

int spa_sound_program_linked(void)
{
#ifdef SPA_SOUND_PROGRAM
	return 1;
#else
	return 0;
#endif
}
