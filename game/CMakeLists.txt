# Name:        game/CMakeLists.txt
# Description: builds spa, Sonic the Hedgehog Pocket Adventure's decompiled C in a window (SDL 3), from the
#              decompiled C (tools/decompile_program.py's build/decompiled, tools/decompile_sound_program.py's
#              build/decompiled_sound) and console-decomp's runtime, with no MAME and no reference code
# Version:     0.1.0
# Created:     29-11-2026
# Modified:    29-11-2026
# Author:      Sebastian Toyos
#
# The top CMakeLists.txt adds it with -DSPA_GAME=ON; its targets are there by then: the runtime's (ngp_game,
# ngp_runtime), spa_frame_waits, spa_decompiled and, when the Z80's C is there, spa_decompiled_sound. The game opens
# no dump: its data is the assets (assets/pieces, tools/data_assets.py), which ngp_game's loader reads when it
# starts. SDL 3 is built from its release's source into the executable: SPA_SDL_SOURCE names a copy of the archive
# already on this machine (its hash is checked the same).

if(NOT TARGET spa_decompiled)
	message(FATAL_ERROR "spa is built from the decompiled C, and ${SPA_DECOMPILED_DIR} has none: "
		"tools/decompile_program.py writes it from your cartridge (or set SPA_DECOMPILED_DIR)")
endif()

# SDL 3, one version on every platform (the ports' rule), from its release's source archive by its hash
set(SPA_SDL_VERSION 3.4.20)
set(SPA_SDL_SHA256 f3bb06f55bed9557227a700af2ea62e49497ebdf58037732a731a5fb3ef8581f)
set(SPA_SDL_SOURCE
	https://github.com/libsdl-org/SDL/releases/download/release-${SPA_SDL_VERSION}/SDL3-${SPA_SDL_VERSION}.tar.gz
	CACHE STRING "SDL 3's source archive: its release's address, or a copy of it on this machine")
include(FetchContent)
FetchContent_Declare(SDL3 URL ${SPA_SDL_SOURCE} URL_HASH SHA256=${SPA_SDL_SHA256} DOWNLOAD_EXTRACT_TIMESTAMP TRUE)
set(SDL_SHARED OFF CACHE BOOL "" FORCE)
set(SDL_STATIC ON CACHE BOOL "" FORCE)
set(SDL_TEST_LIBRARY OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(SDL3)

# The console: the decompiled C (spa_decompiled brings the Z80's with it) on the runtime; with no Z80 program the
# game runs silent
add_library(spa_console STATIC src/machine.c src/sound.c)
target_link_libraries(spa_console PUBLIC spa_decompiled spa_frame_waits ngp_game ngp_runtime)
message(STATUS "spa: the program from ${SPA_DECOMPILED_DIR}")
if(TARGET spa_decompiled_sound)
	target_compile_definitions(spa_console PRIVATE SPA_SOUND_PROGRAM=1)
	message(STATUS "spa: the Z80's sound program from ${SPA_DECOMPILED_SOUND_DIR}")
else()
	target_sources(spa_console PRIVATE src/silent.c)
	message(STATUS "spa: no Z80 sound program in ${SPA_DECOMPILED_SOUND_DIR}: the game runs silent")
endif()

# (the manifest makes the paths UTF-8 on Windows, as SDL's are: the command line's and the assets' files)
add_executable(spa src/main.c)
if(MSVC)
	target_sources(spa PRIVATE src/spa.manifest)
endif()
target_link_libraries(spa PRIVATE spa_console SDL3::SDL3-static)
