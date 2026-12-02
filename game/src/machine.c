/**
 *    Name:        machine.c
 *    Description: Sonic the Hedgehog Pocket Adventure's console from the hand-over on: machine.h
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    license:BSD-3-Clause
 *    ngpref's main and decompiled_run with --runtime-board, but MAME: the board's hooks reach the runtime's
 *    TMP95C061 and K2GE and the sound side (sound.c) at the console's present; the console's host (ngp/console.h)
 *    runs the chip's devices for a wait's step (decompiled.hxx's decompiled_pass_time), passes the K2GE's lines to
 *    it and brings the sound side up to every event; at VBLANK the host's controls, the frame's sound, the host's
 *    frame.
 *
 *    The BIOS's run is not there: its boot in C (ngp_bios_boot) writes what the BIOS leaves through the board, as
 *    ngpref --boot checked it, and ngp_bios_leave puts in the chips what depends on how long the BIOS ran, which
 *    its writes do not say: the values ngpref measured at the hand-over of the BIOS's restart (frame 455 of every
 *    scenario but setup.txt), which are here (bios_run), as they are this cartridge's.
 *
 *    No dump is plugged in (ngpref_decompiled takes its dumps out at the hand-over; here there are none from power
 *    on): the board serves the cartridge's and the BIOS's spaces from the assets (its data_at hook), and keeps the
 *    save area and the flash's IDs (ngp_insert with no dump).
 */
#include "machine.h"
#include "sound.h"

#include "ngp/bios.h"
#include "ngp/data_assets.h"
#include "ngp/handover_values.h"
#include "ngp/console.h"
#include "ngp/game.h"
#include "ngp/k2ge.h"
#include "ngp/machine.h"
#include "ngp/no_data.h"
#include "ngp/tmp95c061.h"
#include "ngp/t6w28.h"

#include <setjmp.h>
#include <stdio.h>
#include <string.h>

/* How the BIOS's restart leaves the console (ngp/bios.h's ngp_boot_run), as ngpref measures it on MAME's BIOS at
   the hand-over, with the setup's NVRAM */
static const ngp_boot_run bios_run = {
	46506378ull,                     /* time: frame 455, line 156 (VBLANK), dot 333 */
	49152000ull,                     /* next_second: the clock's eighth */
	{ 2000, 1, 1, 0, 0, 7 },         /* clock: MAME's date, 7 seconds on */
	12948391u,                       /* timer_pre (TRUN is 80: the 8-bit timers are stopped) */
	1, 1,                            /* to1, to3 */
	1,                               /* timer3_request */
	{                                /* t6w28: the logo's chime: port 1's tones, the chip off */
		{ 0, 15, 0, 7, 0, 15, 0, 15, 91, 15, 122, 7, 129, 9, 0, 15 },                 /* reg */
		{ 5, 5 },                                                                     /* last_register */
		{ 0, 2179, 0, 0, 0, 2179, 1374, 0 },                                          /* volume */
		{ 16384, 16384 },                                                             /* rng */
		{ 0, 0 },                                                                     /* noise_mode */
		32768, 6, 0,                              /* feedback_mask, whitenoise_taps, whitenoise_invert */
		{ 65536, 65536, 65536, 65536, 5963776, 7995392, 8454144, 65536 },             /* period */
		{ 355401728, 355401728, 65536, 65536, 65536, 4653056, 3276800, 355401728 },   /* count */
		{ 0, 0, 0, 0, 0, 1, 0, 0 },                                                   /* output */
		0                                                                             /* enabled */
	},
	1453250ull                       /* t6w28_samples: 75 before the hand-over */
};

#define RESTART_AD_FRAMES    0x01BFu       /* 6C18 after the BIOS's logo */
#define FIRST_AD_FRAMES      0x000Au       /* and after a first boot's setup */

static const uint8_t *handover_state;
static const char *handover_run;

#define CARTRIDGE_SIZE       0x200000u     /* 2 MB: one flash chip, a Toshiba 16 Mbit */
#define SAVE_BASE            0x1F8000u     /* the save area (3F8000-3FBFFF) and the block after it, in the cartridge's
                                              space: the 32 KB of flash the board keeps */

static int loaded;                                       /* the assets (spa_load) */
static ngp_tmp95c061 chip;
static uint8_t k2ge[NGP_K2GE_SIZE];
static uint8_t pens[SPA_WIDTH * SPA_HEIGHT];
static int console_on;
static const spa_host *host;
static jmp_buf run_jump;
static const char *run_end;
static char fault_text[160];

/* The console's present: its time once it runs, the hand-over's while the boot writes */
static uint64_t present(void)
{
	return console_on ? ngp_console_now() : bios_run.time;
}

/* ---- the TMP95C061's devices (ngp/tmp95c061.h): ngp.cpp binds port A's output (TO3 to the Z80's IRQ) and AN0
   (the main battery, full) ---- */

static void chip_port_write(unsigned port, uint8_t data)
{
	if (port == NGP_TMP95C061_PORT_A)
		ngp_port_a(data);
}

static uint16_t chip_an_read(unsigned channel)
{
	return channel == 0 ? 0x3ff : 0;
}

static uint16_t chip_read16(uint32_t address)
{
	return (uint16_t)ngp_read16(address);
}

static uint32_t chip_read32(uint32_t address)
{
	return ngp_read32(address);
}

static void chip_write16(uint32_t address, uint16_t data)
{
	ngp_write16(address, data);
}

static void chip_write32(uint32_t address, uint32_t data)
{
	ngp_write32(address, data);
}

static const ngp_tmp95c061_host chip_host = { chip_port_write, NULL, chip_an_read, ngp_read8, chip_read16, chip_read32,
	ngp_write8, chip_write16, chip_write32 };

static void cpu_line(unsigned line, int state)
{
	ngp_tmp95c061_set_input(&chip, line, state);
}

void spa_machine_int5(int state)
{
	cpu_line(NGP_TMP95C061_INT5, state);
}

/* ---- what the board asks of the chips (ngp/machine.h's hooks) ---- */

static uint8_t internal_read(uint32_t address)
{
	return ngp_tmp95c061_read(&chip, address);
}

static void internal_write(uint32_t address, uint8_t data)
{
	ngp_tmp95c061_write(&chip, address, data);
}

static uint8_t k2ge_read(uint32_t offset)
{
	return ngp_k2ge_read(k2ge, offset & 0x3fff, ngp_console_line(), ngp_console_dot());
}

/* (a write to 000 calls VBLANK, the TMP95C061's INT4) */
static void k2ge_write(uint32_t offset, uint8_t data)
{
	const int call = ngp_k2ge_write(k2ge, offset & 0x3fff, data);

	if (call != NGP_K2GE_NO_CALL)
		cpu_line(NGP_TMP95C061_INT4, call);
}

static void psg_write(uint8_t data)
{
	spa_sound_psg_write(present(), data);
}

static void psg_enable(int on)
{
	spa_sound_psg_enable(present(), on);
}

static void dac_write(unsigned which, uint8_t data)
{
	spa_sound_dac_write(present(), which == 1, data);
}

static void z80_run(int run)
{
	spa_sound_z80_run(present(), run);
}

static void z80_nmi(void)
{
	spa_sound_z80_nmi(present());
}

static void z80_irq(void)
{
	spa_sound_z80_irq(present());
}

static void power_nmi(int asserted)
{
	cpu_line(NGP_TMP95C061_NMI, asserted);
}

/* ---- the console's host (ngp/console.h) ---- */

/* A wait's step: the A/D and the timers, then the micro DMA with the C's IFF */
static void pass(int cycles)
{
	ngp_tmp95c061_run(&chip, cycles);
	ngp_tmp95c061_dma(&chip, (sr_rest >> 12) & 7);
}

static void frame_end(uint64_t frame, uint64_t time)
{
	ngp_set_controls(host->controls(frame, host->context));
	spa_sound_end_frame(time);
	host->frame_end(frame, host->context);
	ngp_game_frame_ended();
}

static const ngp_console_host console_host = { k2ge, pens, pass, cpu_line, spa_sound_run, frame_end };

/* ---- the run ---- */

/* (a frame ends at its line 152: the first one at 152 lines, then one a frame) */
uint64_t spa_handover_frame(void)
{
	const uint64_t first_vblank = NGP_VBLANK_LINE * NGP_LINE_CLOCKS;

	return bios_run.time < first_vblank ? 1 : (bios_run.time - first_vblank) / NGP_FRAME_CLOCKS + 2;
}

static void program_fault(const char *what, uint32_t address)
{
	snprintf(fault_text, sizeof(fault_text), "%s, at %06X", what, (unsigned)address);
	run_end = fault_text;
	longjmp(run_jump, 2);
}

void spa_stop(void)
{
	run_end = NULL;
	longjmp(run_jump, 1);
}

/* The palette that the BIOS's boot writes, from the assets */
static uint8_t mono_palette[NGP_BIOS_MONO_PALETTE_SIZE];

const char *spa_load(const char *assets)
{
	const char *problem = ngp_game_load_data(assets);
	uint32_t index;

	loaded = 0;
	if (problem)
		return problem;
	if (ngp_assets_run(NGP_BIOS_MONO_PALETTE, sizeof(mono_palette)) != sizeof(mono_palette))
		return "the assets do not have all of the BIOS's 16 bytes at FF50B5, the palette that its boot writes";
	for (index = 0; index < sizeof(mono_palette); index++)
		mono_palette[index] = *ngp_assets_data_at(NGP_BIOS_MONO_PALETTE + index);
	loaded = 1;
	return NULL;
}

/* The console from power on to the hand-over, with no BIOS: 'hand_over' gets the registers it hands over, by the
   numbers of the lift (ngp_game_entry's) */
static void start_console(const uint8_t *nvram, const uint8_t *flash, uint8_t controls, uint32_t *hand_over)
{
	static const uint8_t first_date[7] = { 0x99, 0x01, 0x01, 0x00, 0x00, 0x00, 0x35 };
	ngp_boot boot;
	ngp_boot_cpu cpu;
	ngp_k2ge_window window;
	unsigned index;

	/* MAME's machine_start and machine_reset: the cartridge in the board, the NVRAM, the chips */
	memset(&ngp_board.hooks, 0, sizeof(ngp_board.hooks));
	ngp_game_board_data();
	ngp_board.bios = NULL;
	ngp_insert(NULL, CARTRIDGE_SIZE, SAVE_BASE);
	if (flash)
		ngp_insert_save(flash);
	ngp_power_on();
	if (nvram)
		ngp_nvram_read(nvram);
	ngp_board.controls = controls;              /* held at power on: no NMI for them */
	ngp_tmp95c061_init(&chip, &chip_host);
	ngp_board.hooks.internal_read = internal_read;
	ngp_board.hooks.internal_write = internal_write;
	ngp_board.hooks.k2ge_read = k2ge_read;
	ngp_board.hooks.k2ge_write = k2ge_write;
	ngp_board.hooks.psg_write = psg_write;
	ngp_board.hooks.psg_enable = psg_enable;
	ngp_board.hooks.dac_write = dac_write;
	ngp_board.hooks.z80_run = z80_run;
	ngp_board.hooks.z80_nmi = z80_nmi;
	ngp_board.hooks.z80_irq = z80_irq;
	ngp_board.hooks.nmi = power_nmi;
	spa_sound_attach(bios_run.time);
	ngp_k2ge_reset(k2ge);
	ngp_tmp95c061_reset(&chip);
	memset(pens, 0, sizeof(pens));

	/* The BIOS's boot in C, its writes through the board, and what its run leaves beside them */
	memset(&boot, 0, sizeof(boot));
	boot.restart = nvram != NULL;
	boot.ad_frames = nvram ? RESTART_AD_FRAMES : FIRST_AD_FRAMES;
	boot.language = nvram ? ngp_board.main_ram[0x6F87 - 0x4000] : 0x01;
	memcpy(boot.date, first_date, sizeof(boot.date));
	boot.mono_palette = mono_palette;
	boot.run = bios_run;
	ngp_bios_boot(&boot, DATA32(0x20001Cu) & 0xFFFFFFu, ngp_write8, &cpu);
	ngp_bios_leave(&boot, &cpu, &chip, k2ge);
	spa_sound_handover(&boot.run.t6w28, boot.run.t6w28_samples);
	if (handover_state)
	{
		const uint8_t *state = handover_state;
		memcpy(ngp_board.main_ram, state, sizeof(ngp_board.main_ram));
		state += sizeof(ngp_board.main_ram);
		memcpy(ngp_board.sound_ram, state, sizeof(ngp_board.sound_ram));
		state += sizeof(ngp_board.sound_ram);
		memcpy(ngp_board.io, state, sizeof(ngp_board.io));
		state += sizeof(ngp_board.io);
		memcpy(k2ge, state, sizeof(k2ge));
		state += sizeof(k2ge);
		ngp_board.flash_writes = 0;
		for (index = 0; index < 8; index++)
			ngp_board.flash_writes |= (uint64_t)state[index] << (8 * index);
	}

	/* The registers it hands over: those the entry takes, and those the whole program shares */
	for (index = 0; index < 4; index++)
	{
		hand_over[index * 4 + 0] = cpu.xwa[index];
		hand_over[index * 4 + 1] = cpu.xbc[index];
		hand_over[index * 4 + 2] = cpu.xde[index];
		hand_over[index * 4 + 3] = cpu.xhl[index];
	}
	hand_over[16] = cpu.xix;
	hand_over[17] = cpu.xiy;
	hand_over[18] = cpu.xiz;
	hand_over[19] = cpu.xssp;
	xiz = cpu.xiz;
	xiy = cpu.xiy;
	sr_rest = cpu.sr & ~0xD7u;
	f_alt_rest = 0;
	memory_sp = cpu.xssp;

	/* The console's time from the hand-over, in its frame's VBLANK: the window the K2GE took at line 0 is the
	   registers the boot leaves (the BIOS's had been the same since before the frame began) */
	ngp_k2ge_take_window(k2ge, &window);
	ngp_console_start(boot.run.time, spa_handover_frame(), boot.run.next_second, &window, &console_host);
	console_on = 1;
	if (handover_run)
	{
		uint64_t samples;
		const ngp_t6w28 *t6w28 = spa_sound_t6w28(&samples);

		if (!ngp_write_handover_values(handover_run, boot.run.time, boot.run.next_second, &chip, t6w28, samples))
		{
			run_end = "the hand-over's time and chips could not be written";
			longjmp(run_jump, 2);
		}
	}
}

const char *spa_run(const spa_host *run_host, const uint8_t *nvram, const uint8_t *flash, uint8_t controls)
{
	static uint32_t hand_over[20];
	const char *problem;

	if (!loaded)
		return "the game's data was not loaded (spa_load)";
	if ((problem = ngp_ram_guard()) != NULL)
		return problem;
	host = run_host;
	console_on = 0;
	run_end = NULL;
	ngp_game.chip = &chip;
	ngp_game.step = ngp_console_step;
	ngp_game.fault = program_fault;             /* (the boot reads the assets too) */
	ngp_game.power_off = spa_stop;
	ngp_game.trace = NULL;
	ngp_game_power_off_frame = 0;
	ngp_game_interrupts = ngp_game_steps = ngp_game_objects_ended = 0;
	ngp_copies_start(&ngp_code_copies);
	if (!setjmp(run_jump))
	{
		start_console(nvram, flash, controls, hand_over);
		ngp_no_data_start();
		ngp_game_entry(hand_over);
		run_end = "the program's first function came back";
	}
	console_on = 0;
	return run_end;
}

void spa_picture(uint32_t *rgb)
{
	unsigned index;

	for (index = 0; index < SPA_WIDTH * SPA_HEIGHT; index++)
		rgb[index] = ngp_k2ge_rgb(ngp_k2ge_pen_colour(k2ge, pens[index]));
}

static uint64_t fnv(uint64_t hash, const void *data, size_t size)
{
	const uint8_t *bytes = (const uint8_t *)data;
	size_t index;

	for (index = 0; index < size; index++)
		hash = (hash ^ bytes[index]) * 0x100000001b3ull;
	return hash;
}

uint64_t spa_state_hash(uint32_t first, uint32_t last, uint32_t sound_first, uint32_t sound_last)
{
	uint64_t hash = 0xcbf29ce484222325ull;

	if (first <= last)
	{
		const size_t before = first - 0x4000u, after = last + 1 - 0x4000u;
		hash = fnv(hash, ngp_board.main_ram, before);
		hash = fnv(hash, ngp_board.main_ram + after, sizeof(ngp_board.main_ram) - after);
	}
	else
		hash = fnv(hash, ngp_board.main_ram, sizeof(ngp_board.main_ram));
	if (sound_first <= sound_last)
	{
		hash = fnv(hash, ngp_board.sound_ram, sound_first);
		hash = fnv(hash, ngp_board.sound_ram + sound_last + 1, sizeof(ngp_board.sound_ram) - (sound_last + 1));
	}
	else
		hash = fnv(hash, ngp_board.sound_ram, sizeof(ngp_board.sound_ram));
	hash = fnv(hash, ngp_board.io, sizeof(ngp_board.io));
	hash = fnv(hash, k2ge, sizeof(k2ge));
	hash = fnv(hash, ngp_board.save, 0x4000);
	hash = fnv(hash, &ngp_board.flash_writes, sizeof(ngp_board.flash_writes));
	return ngp_copies_hash(&ngp_code_copies, hash);
}

uint64_t spa_picture_hash(void)
{
	static uint32_t rgb[SPA_WIDTH * SPA_HEIGHT];
	uint8_t line[SPA_WIDTH * 3];
	uint64_t hash = 0xcbf29ce484222325ull;
	unsigned y, x;

	spa_picture(rgb);
	for (y = 0; y < SPA_HEIGHT; y++)
	{
		for (x = 0; x < SPA_WIDTH; x++)
		{
			const uint32_t colour = rgb[y * SPA_WIDTH + x];
			line[x * 3 + 0] = (uint8_t)(colour >> 16);
			line[x * 3 + 1] = (uint8_t)(colour >> 8);
			line[x * 3 + 2] = (uint8_t)colour;
		}
		hash = fnv(hash, line, sizeof(line));
	}
	return hash;
}

void spa_handover_state(const uint8_t *state)
{
	handover_state = state;
}

void spa_handover_run(const char *path)
{
	handover_run = path;
}

const uint8_t *spa_k2ge(void)
{
	return k2ge;
}

void spa_poke(uint32_t address, uint8_t value)
{
	if (address >= 0x4000 && address < 0x7000)
		ngp_board.main_ram[address - 0x4000] = value;
	else if (address >= 0x7000 && address < 0x8000)
		ngp_board.sound_ram[address - 0x7000] = value;
}

void spa_counts(uint64_t *interrupts, uint64_t *steps, uint64_t *objects)
{
	*interrupts = ngp_game_interrupts;
	*steps = ngp_game_steps;
	*objects = ngp_game_objects_ended;
}
