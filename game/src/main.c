/**
 *    Name:        main.c
 *    Description: spa: Sonic the Hedgehog Pocket Adventure's decompiled C in a window (SDL 3: the picture
 *                 scaled, the sound, the keyboard and gamepads), or with no window for a controls script's hashes
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    license:BSD-3-Clause
 *    The first test of the decompilation running on its own: the game from the hand-over on (machine.h), its
 *    picture and sound in a window at the console's 59.95 frames a second, or, with any of the hash files asked
 *    for, as fast as it goes with no window, writing ngpref's hashes so that a run can be compared with the
 *    reference's (ngpref_decompiled --timing frames --runtime-board --run-decompiled) frame by frame.
 *
 *    usage: spa [--assets DIR] [--save FILE] [--nvram FILE] [--script FILE] [--frames N] [--scale N]
 *               [--handover-state FILE] [--sound-wav FILE] [--wav-out FILE]
 *               [--full-screen] [--no-vsync] [--mute]
 *               [--hashes FILE] [--video-hashes FILE] [--sound-hashes FILE] [--state-skip FIRST LAST]
 *               [--sound-state-skip FIRST LAST] [--video-dump FRAME ... --video-dir DIR] [--dump FRAME ... --dump-dir DIR]
 */
#define SDL_MAIN_HANDLED
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>

#include "machine.h"
#include "sound.h"

#include "ngp/machine.h"
#include "ngp/script.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define FRAME_NS   ((Uint64)NGP_FRAME_CLOCKS * 1000000000ull / NGP_MASTER_CLOCK)   /* 16.68 ms */
#define MAX_FRAMES 64
#define MAX_PADS   8

typedef struct frame_list
{
	uint64_t frames[MAX_FRAMES];
	unsigned count;
} frame_list;

static struct
{
	/* options */
	const char *assets, *save_file, *nvram, *script_path, *handover_path;
	const char *hashes_path, *video_hashes_path, *sound_hashes_path, *video_dir, *dump_dir;
	uint64_t frames;
	uint32_t skip_first, skip_last, sound_skip_first, sound_skip_last;
	int scale, full_screen, vsync, mute, headless;
	frame_list video_dumps, dumps;

	/* the run */
	ngp_script *script;
	uint64_t script_frame;        /* the frames the script has been applied for */
	uint8_t script_controls;
	FILE *hashes, *video_hashes, *sound_hashes, *sound_wav, *wav_out;
	const char *sound_wav_path, *wav_out_path;
	uint32_t sound_wav_bytes, wav_out_bytes;
	int dc_started;               /* the speaker's DC blocker (speaker_output) */
	double dc_x[2], dc_y[2];
	uint64_t last_frame;

	/* the window */
	SDL_Window *window;
	SDL_Renderer *renderer;
	SDL_Texture *texture;
	SDL_AudioStream *audio;
	SDL_Gamepad *pads[MAX_PADS];
	Uint64 deadline;
	int paused, quit;
	uint32_t picture[SPA_WIDTH * SPA_HEIGHT];
} spa;

/* ---- the controls ---- */

static void script_poke(void *context, uint32_t address, uint8_t value)
{
	(void)context;
	spa_poke(address, value);
}

/* The script up to 'frame', in order (the frames before the hand-over too, which the console never ends here) */
static void apply_script(uint64_t frame)
{
	while (spa.script && spa.script_frame < frame)
	{
		spa.script_frame++;
		ngp_script_apply(spa.script, spa.script_frame, &spa.script_controls, script_poke, NULL);
	}
}

/* The keyboard and every gamepad: the pad (arrows, WASD, the D-pad and the left stick), A (Z, J, the bottom
   button), B (X, K, the right button), Option (Enter, Start) */
static uint8_t player_controls(void)
{
	const bool *keys = SDL_GetKeyboardState(NULL);
	uint8_t controls = 0;
	unsigned index;

	if (keys[SDL_SCANCODE_UP] || keys[SDL_SCANCODE_W])
		controls |= NGP_UP;
	if (keys[SDL_SCANCODE_DOWN] || keys[SDL_SCANCODE_S])
		controls |= NGP_DOWN;
	if (keys[SDL_SCANCODE_LEFT] || keys[SDL_SCANCODE_A])
		controls |= NGP_LEFT;
	if (keys[SDL_SCANCODE_RIGHT] || keys[SDL_SCANCODE_D])
		controls |= NGP_RIGHT;
	if (keys[SDL_SCANCODE_Z] || keys[SDL_SCANCODE_J])
		controls |= NGP_A;
	if (keys[SDL_SCANCODE_X] || keys[SDL_SCANCODE_K])
		controls |= NGP_B;
	if (keys[SDL_SCANCODE_RETURN] || keys[SDL_SCANCODE_KP_ENTER])
		controls |= NGP_OPTION;
	for (index = 0; index < MAX_PADS; index++)
	{
		SDL_Gamepad *pad = spa.pads[index];
		Sint16 x, y;

		if (!pad)
			continue;
		x = SDL_GetGamepadAxis(pad, SDL_GAMEPAD_AXIS_LEFTX);
		y = SDL_GetGamepadAxis(pad, SDL_GAMEPAD_AXIS_LEFTY);
		if (SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_DPAD_UP) || y < -16000)
			controls |= NGP_UP;
		if (SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_DPAD_DOWN) || y > 16000)
			controls |= NGP_DOWN;
		if (SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_DPAD_LEFT) || x < -16000)
			controls |= NGP_LEFT;
		if (SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_DPAD_RIGHT) || x > 16000)
			controls |= NGP_RIGHT;
		if (SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_SOUTH))
			controls |= NGP_A;
		if (SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_EAST))
			controls |= NGP_B;
		if (SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_START))
			controls |= NGP_OPTION;
	}
	return controls;
}

static uint8_t frame_controls(uint64_t frame, void *context)
{
	(void)context;
	if (spa.script || spa.headless)
	{
		apply_script(frame);
		return spa.script_controls;
	}
	return player_controls();
}

/* ---- the outputs with no window ---- */

static int listed(const frame_list *list, uint64_t frame)
{
	unsigned index;

	for (index = 0; index < list->count; index++)
		if (list->frames[index] == frame)
			return 1;
	return 0;
}

static void write_bmp(const char *path)
{
	const unsigned row = (SPA_WIDTH * 3 + 3) & ~3u, size = 54 + row * SPA_HEIGHT;
	uint8_t *file = (uint8_t *)calloc(size, 1);
	unsigned x, y, byte;
	FILE *out;

	if (!file)
		return;
	file[0] = 'B';
	file[1] = 'M';
	for (byte = 0; byte < 4; byte++)
	{
		file[2 + byte] = (uint8_t)(size >> (8 * byte));
		file[10 + byte] = (uint8_t)(54u >> (8 * byte));
		file[14 + byte] = (uint8_t)(40u >> (8 * byte));
		file[18 + byte] = (uint8_t)((unsigned)SPA_WIDTH >> (8 * byte));
		file[22 + byte] = (uint8_t)((unsigned)SPA_HEIGHT >> (8 * byte));
	}
	file[26] = 1;
	file[28] = 24;
	for (y = 0; y < SPA_HEIGHT; y++)
		for (x = 0; x < SPA_WIDTH; x++)
		{
			const uint32_t colour = spa.picture[y * SPA_WIDTH + x];
			uint8_t *pixel = &file[54 + (SPA_HEIGHT - 1 - y) * row + x * 3];
			pixel[0] = (uint8_t)colour;
			pixel[1] = (uint8_t)(colour >> 8);
			pixel[2] = (uint8_t)(colour >> 16);
		}
	out = fopen(path, "wb");
	if (out)
	{
		fwrite(file, 1, size, out);
		fclose(out);
	}
	free(file);
}

/* ngpref's dump_frame: the memories at the end of a frame, a file each (DIR/FRAME_main_ram.bin...) */
static void dump_memories(uint64_t frame)
{
	const struct { const char *name; const void *data; size_t size; } memories[] = {
		{ "main_ram", ngp_board.main_ram, sizeof(ngp_board.main_ram) },
		{ "sound_ram", ngp_board.sound_ram, sizeof(ngp_board.sound_ram) },
		{ "io", ngp_board.io, sizeof(ngp_board.io) },
		{ "k2ge", spa_k2ge(), 0x4000 },
	};
	char path[1024];
	unsigned index;

	for (index = 0; index < sizeof(memories) / sizeof(memories[0]); index++)
	{
		FILE *out;
		snprintf(path, sizeof(path), "%s/%" PRIu64 "_%s.bin", spa.dump_dir, frame, memories[index].name);
		out = fopen(path, "wb");
		if (out)
		{
			fwrite(memories[index].data, 1, memories[index].size, out);
			fclose(out);
		}
	}
}

/* --sound-wav: the speaker's samples, as ngpref writes them (stereo, 16-bit, 192000 Hz); the header's sizes are
   written when the run ends */
static void wav_header(FILE *out, uint32_t bytes)
{
	uint8_t header[44];
	unsigned index;
	const uint32_t values[] = { 36 + bytes, 16, SPA_SOUND_RATE, SPA_SOUND_RATE * 4, bytes };
	const unsigned at[] = { 4, 16, 24, 28, 40 };

	memset(header, 0, sizeof(header));
	memcpy(header, "RIFF", 4);
	memcpy(header + 8, "WAVEfmt ", 8);
	memcpy(header + 36, "data", 4);
	header[20] = 1;       /* PCM */
	header[22] = 2;       /* stereo */
	header[32] = 4;       /* bytes a frame */
	header[34] = 16;      /* bits a sample */
	for (index = 0; index < 5; index++)
	{
		header[at[index] + 0] = (uint8_t)values[index];
		header[at[index] + 1] = (uint8_t)(values[index] >> 8);
		header[at[index] + 2] = (uint8_t)(values[index] >> 16);
		header[at[index] + 3] = (uint8_t)(values[index] >> 24);
	}
	fseek(out, 0, SEEK_SET);
	fwrite(header, 1, sizeof(header), out);
}

static void write_outputs(uint64_t frame)
{
	if (spa.sound_wav)
	{
		size_t count = 0;
		const int16_t *mix = spa_sound_frame_mix(&count);
		fwrite(mix, 4, count, spa.sound_wav);
		spa.sound_wav_bytes += (uint32_t)(count * 4);
	}
	if (spa.sound_hashes)
		fprintf(spa.sound_hashes, "%" PRIu64 " %016" PRIx64 " %016" PRIx64 "\n", frame, spa_sound_samples_hash(),
			spa_sound_state_hash(spa.sound_skip_first, spa.sound_skip_last));
	if (spa.hashes)
		fprintf(spa.hashes, "%" PRIu64 " %016" PRIx64 "\n", frame,
			spa_state_hash(spa.skip_first, spa.skip_last, spa.sound_skip_first, spa.sound_skip_last));
	if (spa.dump_dir && listed(&spa.dumps, frame))
		dump_memories(frame);
	if (spa.video_hashes)
		fprintf(spa.video_hashes, "%" PRIu64 " %016" PRIx64 "\n", frame, spa_picture_hash());
	if (spa.video_dir && listed(&spa.video_dumps, frame))
	{
		char path[1024];
		spa_picture(spa.picture);
		snprintf(path, sizeof(path), "%s/frame_%" PRIu64 ".bmp", spa.video_dir, frame);
		write_bmp(path);
	}
}

/* ---- the window ---- */

static void toggle_full_screen(void)
{
	const bool full = (SDL_GetWindowFlags(spa.window) & SDL_WINDOW_FULLSCREEN) != 0;
	SDL_SetWindowFullscreen(spa.window, !full);
}

static void handle_event(const SDL_Event *event)
{
	unsigned index;

	switch (event->type)
	{
	case SDL_EVENT_QUIT:
		spa.quit = 1;
		break;
	case SDL_EVENT_KEY_DOWN:
		if (event->key.repeat)
			break;
		if (event->key.key == SDLK_ESCAPE)
			spa.quit = 1;
		else if (event->key.key == SDLK_P || event->key.key == SDLK_PAUSE)
			spa.paused = !spa.paused;
		else if (event->key.key == SDLK_F11 || (event->key.key == SDLK_RETURN && (event->key.mod & SDL_KMOD_ALT)))
			toggle_full_screen();
		break;
	case SDL_EVENT_GAMEPAD_ADDED:
		for (index = 0; index < MAX_PADS; index++)
			if (!spa.pads[index])
			{
				spa.pads[index] = SDL_OpenGamepad(event->gdevice.which);
				if (spa.pads[index])
					printf("Gamepad %u: %s\n", index + 1, SDL_GetGamepadName(spa.pads[index]));
				break;
			}
		break;
	case SDL_EVENT_GAMEPAD_REMOVED:
		for (index = 0; index < MAX_PADS; index++)
			if (spa.pads[index] && SDL_GetGamepadID(spa.pads[index]) == event->gdevice.which)
			{
				SDL_CloseGamepad(spa.pads[index]);
				spa.pads[index] = NULL;
			}
		break;
	case SDL_EVENT_GAMEPAD_BUTTON_DOWN:
		if (event->gbutton.button == SDL_GAMEPAD_BUTTON_BACK)
			spa.paused = !spa.paused;
		break;
	default:
		break;
	}
}

/* Waits for the console's next frame at its own pace (59.95 a second), whatever the screen's rate: 1 when the
   frame is in time to be shown, 0 when the run is a frame or more behind (it is then not shown, so that neither
   the game nor its sound waits for the screen) */
static int wait_for_frame(void)
{
	const Uint64 now = SDL_GetTicksNS();

	spa.deadline += FRAME_NS;
	if (now < spa.deadline)
	{
		SDL_DelayPrecise(spa.deadline - now);
		return 1;
	}
	if (now > spa.deadline + 8 * FRAME_NS)
		spa.deadline = now;          /* (far behind, as after the window was moved: start the pace again) */
	return now < spa.deadline + FRAME_NS;
}

static void present(void)
{
	SDL_UpdateTexture(spa.texture, NULL, spa.picture, SPA_WIDTH * 4);
	SDL_SetRenderDrawColor(spa.renderer, 0, 0, 0, 255);
	SDL_RenderClear(spa.renderer);
	SDL_RenderTexture(spa.renderer, spa.texture, NULL, NULL);
	SDL_RenderPresent(spa.renderer);
}

/* What the speaker gets: the frame's mix through a DC blocker a channel. The console's output is AC-coupled, but the
   mix (MAME's sums, which the hashes are made of) is not: the DACs start at 00, which DAC_8BIT_R2R makes -1.0, so the
   mix sits at -8192 until the game moves them to 80 (about 9 s into a zone), and that step is a thump through the
   speakers. A first-order high-pass, y[n] = x[n] - x[n-1] + R * y[n-1], about 20 Hz at the mix's rate, its state
   taken from the first sample (x[-1] = it, y[-1] = 0) so that the start makes no step either; clamped to 16 bits */
#define DC_BLOCKER_R (1.0 - 2.0 * 3.14159265358979323846 * 20.0 / SPA_SOUND_RATE)

static const int16_t *speaker_output(size_t *count)
{
	static int16_t out[2 * 0x10000];
	const int16_t *mix = spa_sound_frame_mix(count);
	size_t index;
	int channel;

	if (*count > 0x10000)
		*count = 0x10000;
	if (*count && !spa.dc_started)
	{
		spa.dc_started = 1;
		spa.dc_x[0] = mix[0];
		spa.dc_x[1] = mix[1];
		spa.dc_y[0] = spa.dc_y[1] = 0.0;
	}
	for (index = 0; index < *count; index++)
		for (channel = 0; channel < 2; channel++)
		{
			const double x = mix[index * 2 + channel];
			const double y = x - spa.dc_x[channel] + DC_BLOCKER_R * spa.dc_y[channel];
			const double rounded = y < 0 ? y - 0.5 : y + 0.5;
			spa.dc_x[channel] = x;
			spa.dc_y[channel] = y;
			out[index * 2 + channel] = (int16_t)(rounded > 32767.0 ? 32767 : rounded < -32768.0 ? -32768 : (int)rounded);
		}
	return out;
}

static void window_frame(uint64_t frame, const int16_t *speaker, size_t count)
{
	SDL_Event event;

	(void)frame;
	spa_picture(spa.picture);
	if (spa.audio)
	{
		/* (more than a fifth of a second waiting: the pace was lost, the old sound is dropped) */
		if (SDL_GetAudioStreamQueued(spa.audio) > (int)(SPA_SOUND_RATE * 4 / 5))
			SDL_ClearAudioStream(spa.audio);
		SDL_PutAudioStreamData(spa.audio, speaker, (int)(count * 4));
	}
	while (SDL_PollEvent(&event))
		handle_event(&event);
	if (wait_for_frame())
		present();
	/* the pause: the picture kept, the console's time stopped where the frame ended */
	if (spa.paused && spa.audio)
		SDL_PauseAudioStreamDevice(spa.audio);
	while (spa.paused && !spa.quit)
	{
		while (SDL_PollEvent(&event))
			handle_event(&event);
		if (wait_for_frame())
			present();
	}
	if (spa.audio)
		SDL_ResumeAudioStreamDevice(spa.audio);
	if (spa.quit)
		spa_stop();
}

static void frame_end(uint64_t frame, void *context)
{
	const int16_t *speaker = NULL;
	size_t count = 0;

	(void)context;
	spa.last_frame = frame;
	if (spa.audio || spa.wav_out)
		speaker = speaker_output(&count);
	if (spa.wav_out)
	{
		fwrite(speaker, 4, count, spa.wav_out);
		spa.wav_out_bytes += (uint32_t)(count * 4);
	}
	if (spa.headless)
		write_outputs(frame);
	else
		window_frame(frame, speaker, count);
	if (spa.frames && frame >= spa.frames)
		spa_stop();
}

static int open_window(void)
{
	SDL_AudioSpec spec;

	if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMEPAD | (spa.mute ? 0 : SDL_INIT_AUDIO)))
	{
		fprintf(stderr, "SDL could not start: %s\n", SDL_GetError());
		return 0;
	}
	spa.window = SDL_CreateWindow("Sonic the Hedgehog Pocket Adventure (decompiled)", SPA_WIDTH * spa.scale,
		SPA_HEIGHT * spa.scale, SDL_WINDOW_RESIZABLE | (spa.full_screen ? SDL_WINDOW_FULLSCREEN : 0));
	if (!spa.window)
	{
		fprintf(stderr, "The window could not be made: %s\n", SDL_GetError());
		return 0;
	}
	spa.renderer = SDL_CreateRenderer(spa.window, NULL);
	if (!spa.renderer)
	{
		fprintf(stderr, "The window's renderer could not be made: %s\n", SDL_GetError());
		return 0;
	}
	SDL_SetRenderVSync(spa.renderer, spa.vsync ? 1 : 0);
	SDL_SetRenderLogicalPresentation(spa.renderer, SPA_WIDTH, SPA_HEIGHT, SDL_LOGICAL_PRESENTATION_LETTERBOX);
	spa.texture = SDL_CreateTexture(spa.renderer, SDL_PIXELFORMAT_XRGB8888, SDL_TEXTUREACCESS_STREAMING, SPA_WIDTH,
		SPA_HEIGHT);
	if (!spa.texture)
	{
		fprintf(stderr, "The picture's texture could not be made: %s\n", SDL_GetError());
		return 0;
	}
	SDL_SetTextureScaleMode(spa.texture, SDL_SCALEMODE_NEAREST);
	SDL_SetTextureBlendMode(spa.texture, SDL_BLENDMODE_NONE);
	printf("SDL %d.%d.%d, renderer %s\n", SDL_VERSIONNUM_MAJOR(SDL_GetVersion()), SDL_VERSIONNUM_MINOR(SDL_GetVersion()),
		SDL_VERSIONNUM_MICRO(SDL_GetVersion()), SDL_GetRendererName(spa.renderer));
	fflush(stdout);
	if (!spa.mute)
	{
		spec.format = SDL_AUDIO_S16;
		spec.channels = 2;
		spec.freq = (int)SPA_SOUND_RATE;
		spa.audio = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, NULL, NULL);
		if (spa.audio)
		{
			SDL_ResumeAudioStreamDevice(spa.audio);
			printf("Sound: %u Hz stereo into %s\n", SPA_SOUND_RATE,
				SDL_GetAudioDeviceName(SDL_GetAudioStreamDevice(spa.audio)));
			fflush(stdout);
		}
		else
			fprintf(stderr, "No sound: %s\n", SDL_GetError());
	}
	spa.deadline = SDL_GetTicksNS();
	return 1;
}

/* ---- the player's files ---- */

static uint8_t *read_file(const char *path, size_t size)
{
	FILE *in = fopen(path, "rb");
	uint8_t *data;

	if (!in)
		return NULL;
	data = (uint8_t *)malloc(size);
	if (data && fread(data, 1, size, in) != size)
	{
		free(data);
		data = NULL;
	}
	fclose(in);
	return data;
}

/* Where the window keeps the cartridge's save area between runs, when --save names no file */
static char *save_path(void)
{
	char *folder = SDL_GetPrefPath("cheviman", "spa");
	char *path;
	size_t length;

	if (!folder)
		return NULL;
	length = strlen(folder) + 16;
	path = (char *)malloc(length);
	if (path)
		snprintf(path, length, "%sspa.flash", folder);
	SDL_free(folder);
	return path;
}

/* The assets beside the executable, or the repository's assets/ when it is build/bin's */
static const char *default_assets(void)
{
	static char path[1024];
	const char *base = SDL_GetBasePath();
	static const char *const tries[] = { "assets", "../assets", "../../assets" };
	unsigned index;

	for (index = 0; base && index < sizeof(tries) / sizeof(tries[0]); index++)
	{
		FILE *list;
		snprintf(path, sizeof(path), "%s%s/pieces/pieces.txt", base, tries[index]);
		list = fopen(path, "rb");
		if (list)
		{
			fclose(list);
			snprintf(path, sizeof(path), "%s%s", base, tries[index]);
			return path;
		}
	}
	return "assets";
}

/* ---- the command line ---- */

static void frame_list_take(frame_list *list, int argc, char **argv, int *index)
{
	while (*index + 1 < argc && argv[*index + 1][0] != '-' && list->count < MAX_FRAMES)
		list->frames[list->count++] = strtoull(argv[++*index], NULL, 10);
}

static int usage(void)
{
	fprintf(stderr, "usage: spa [--assets DIR] [--save FILE] [--nvram FILE] [--script FILE] [--frames N] [--scale N]\n"
		"           [--handover-state FILE] [--sound-wav FILE] [--wav-out FILE]\n"
		"           [--full-screen] [--no-vsync] [--mute]\n"
		"           [--hashes FILE] [--video-hashes FILE] [--sound-hashes FILE] [--state-skip FIRST LAST]\n"
		"           [--sound-state-skip FIRST LAST] [--video-dump FRAME ... --video-dir DIR] [--dump FRAME ... --dump-dir DIR]\n");
	return 1;
}

int main(int argc, char **argv)
{
	const spa_host host = { frame_controls, frame_end, NULL };
	uint8_t *nvram = NULL, *flash = NULL, *handover = NULL;
	char *flash_path = NULL;
	const char *problem, *end;
	int index;

	SDL_SetMainReady();
	spa.scale = 4;
	spa.vsync = 1;
	spa.skip_first = spa.sound_skip_first = 1;
	for (index = 1; index < argc; index++)
	{
		const char *option = argv[index];
		const int has_value = index + 1 < argc;

		if (!strcmp(option, "--assets") && has_value)
			spa.assets = argv[++index];
		else if (!strcmp(option, "--save") && has_value)
			spa.save_file = argv[++index];
		else if (!strcmp(option, "--nvram") && has_value)
			spa.nvram = argv[++index];
		else if (!strcmp(option, "--handover-state") && has_value)
			spa.handover_path = argv[++index];
		else if (!strcmp(option, "--script") && has_value)
			spa.script_path = argv[++index];
		else if (!strcmp(option, "--frames") && has_value)
			spa.frames = strtoull(argv[++index], NULL, 10);
		else if (!strcmp(option, "--scale") && has_value)
			spa.scale = atoi(argv[++index]);
		else if (!strcmp(option, "--full-screen"))
			spa.full_screen = 1;
		else if (!strcmp(option, "--no-vsync"))
			spa.vsync = 0;
		else if (!strcmp(option, "--mute"))
			spa.mute = 1;
		else if (!strcmp(option, "--hashes") && has_value)
			spa.hashes_path = argv[++index];
		else if (!strcmp(option, "--video-hashes") && has_value)
			spa.video_hashes_path = argv[++index];
		else if (!strcmp(option, "--sound-hashes") && has_value)
			spa.sound_hashes_path = argv[++index];
		else if (!strcmp(option, "--sound-wav") && has_value)
			spa.sound_wav_path = argv[++index];
		else if (!strcmp(option, "--wav-out") && has_value)
			spa.wav_out_path = argv[++index];
		else if ((!strcmp(option, "--state-skip") || !strcmp(option, "--sound-state-skip")) && index + 2 < argc)
		{
			const int sound = !strcmp(option, "--sound-state-skip");
			const uint32_t first = (uint32_t)strtoul(argv[index + 1], NULL, 16);
			const uint32_t last = (uint32_t)strtoul(argv[index + 2], NULL, 16);
			index += 2;
			if (first > last || (sound ? last > 0xFFF : first < 0x4000 || last > 0x6FFF))
			{
				fprintf(stderr, "%s takes two addresses of the %s, the first not above the last\n", option,
					sound ? "Z80's RAM (0000-0FFF)" : "work RAM (4000-6FFF)");
				return 1;
			}
			*(sound ? &spa.sound_skip_first : &spa.skip_first) = first;
			*(sound ? &spa.sound_skip_last : &spa.skip_last) = last;
		}
		else if (!strcmp(option, "--video-dump"))
			frame_list_take(&spa.video_dumps, argc, argv, &index);
		else if (!strcmp(option, "--video-dir") && has_value)
			spa.video_dir = argv[++index];
		else if (!strcmp(option, "--dump"))
			frame_list_take(&spa.dumps, argc, argv, &index);
		else if (!strcmp(option, "--dump-dir") && has_value)
			spa.dump_dir = argv[++index];
		else
			return usage();
	}
	if (spa.scale < 1)
		spa.scale = 1;
	spa.headless = spa.hashes_path || spa.video_hashes_path || spa.sound_hashes_path || spa.sound_wav_path
		|| spa.dumps.count || spa.video_dumps.count;
	if (spa.video_dumps.count && !spa.video_dir)
		spa.video_dir = ".";
	if (spa.dumps.count && !spa.dump_dir)
		spa.dump_dir = ".";

	if (!spa.assets)
		spa.assets = default_assets();
	problem = spa_load(spa.assets);
	if (problem)
	{
		fprintf(stderr, "The game's assets in %s: %s\n", spa.assets, problem);
		return 1;
	}
	if (spa.nvram)
	{
		nvram = read_file(spa.nvram, NGP_NVRAM_SIZE);
		if (!nvram)
		{
			fprintf(stderr, "The NVRAM %s cannot be read (%u bytes)\n", spa.nvram, (unsigned)NGP_NVRAM_SIZE);
			return 1;
		}
	}
	if (spa.handover_path)
	{
		handover = read_file(spa.handover_path, SPA_HANDOVER_STATE_SIZE);
		if (!handover)
		{
			fprintf(stderr, "The hand-over's state %s cannot be read (%u bytes)\n", spa.handover_path,
				(unsigned)SPA_HANDOVER_STATE_SIZE);
			return 1;
		}
		spa_handover_state(handover);
	}
	if (spa.script_path)
	{
		char error[256];
		spa.script = ngp_script_load(spa.script_path, error, sizeof(error));
		if (!spa.script)
		{
			fprintf(stderr, "%s\n", error);
			return 1;
		}
		if (!spa.frames)
			spa.frames = ngp_script_frames(spa.script);
		ngp_script_apply(spa.script, 0, &spa.script_controls, script_poke, NULL);
	}
	if (spa.headless && !spa.frames)
	{
		fprintf(stderr, "A run with no window needs --frames or a script that ends\n");
		return 1;
	}
	if (spa.frames && spa.frames < SPA_HANDOVER_FRAME)
	{
		fprintf(stderr, "The game starts at the BIOS's hand-over, in frame %u: --frames is before it\n",
			SPA_HANDOVER_FRAME);
		return 1;
	}
	if (spa.hashes_path && !(spa.hashes = fopen(spa.hashes_path, "w")))
		return fprintf(stderr, "%s cannot be written\n", spa.hashes_path), 1;
	if (spa.video_hashes_path && !(spa.video_hashes = fopen(spa.video_hashes_path, "w")))
		return fprintf(stderr, "%s cannot be written\n", spa.video_hashes_path), 1;
	if (spa.sound_hashes_path && !(spa.sound_hashes = fopen(spa.sound_hashes_path, "w")))
		return fprintf(stderr, "%s cannot be written\n", spa.sound_hashes_path), 1;
	if (spa.sound_wav_path)
	{
		if (!(spa.sound_wav = fopen(spa.sound_wav_path, "wb")))
			return fprintf(stderr, "%s cannot be written\n", spa.sound_wav_path), 1;
		wav_header(spa.sound_wav, 0);
	}
	if (spa.wav_out_path)
	{
		if (!(spa.wav_out = fopen(spa.wav_out_path, "wb")))
			return fprintf(stderr, "%s cannot be written\n", spa.wav_out_path), 1;
		wav_header(spa.wav_out, 0);
	}
	if (!spa_sound_program_linked())
		printf("The Z80's sound program is not linked (build/decompiled_sound was not there): the game runs silent\n");

	/* the save area: --save's file, or in the window the one kept in SDL's pref path; with none (or none yet) an
	   erased flash. Only the window writes it back */
	if (!spa.headless && !open_window())
		return 1;
	if (spa.save_file)
	{
		size_t length = strlen(spa.save_file) + 1;
		flash_path = (char *)malloc(length);
		if (flash_path)
			memcpy(flash_path, spa.save_file, length);
	}
	else if (!spa.headless)
		flash_path = save_path();
	if (flash_path)
		flash = read_file(flash_path, NGP_SAVE_SIZE);
	end = spa_run(&host, nvram, flash, spa.script ? spa.script_controls : 0);
	if (!spa.headless && flash_path)
	{
		FILE *out = fopen(flash_path, "wb");
		if (out)
		{
			fwrite(ngp_board.save, 1, NGP_SAVE_SIZE, out);
			fclose(out);
		}
	}
	{
		uint64_t interrupts, steps, objects;
		spa_counts(&interrupts, &steps, &objects);
		printf("frames %u-%" PRIu64 ": %" PRIu64 " interrupts taken, %" PRIu64 " waits' steps, %" PRIu64
			" objects ended, flash writes %" PRIu64 ", Z80 cycles %" PRIu64 "\n", SPA_HANDOVER_FRAME, spa.last_frame,
			interrupts, steps, objects, ngp_board.flash_writes, spa_sound_cycles());
		printf("the program's data from the assets in %s: %" PRIu64 " reads over the bus where they have none",
			spa.assets, ngp_board.data_missing);
		if (ngp_board.data_missing)
			printf(" (the first at %06X)", (unsigned)ngp_board.first_missing);
		printf("\n");
	}
	if (spa.hashes)
		fclose(spa.hashes);
	if (spa.video_hashes)
		fclose(spa.video_hashes);
	if (spa.sound_hashes)
		fclose(spa.sound_hashes);
	if (spa.sound_wav)
	{
		wav_header(spa.sound_wav, spa.sound_wav_bytes);
		fclose(spa.sound_wav);
	}
	if (spa.wav_out)
	{
		wav_header(spa.wav_out, spa.wav_out_bytes);
		fclose(spa.wav_out);
	}
	if (spa.script)
		ngp_script_free(spa.script);
	if (end)
	{
		fprintf(stderr, "The program left its path in frame %" PRIu64 ": %s\n", spa.last_frame + 1, end);
		if (!spa.headless)
			SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "spa", end, spa.window);
	}
	if (!spa.headless)
		SDL_Quit();
	free(nvram);
	free(handover);
	free(flash);
	free(flash_path);
	return end ? 2 : 0;
}
