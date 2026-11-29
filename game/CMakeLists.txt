# Name:        game/CMakeLists.txt
# Description: builds spa, Sonic the Hedgehog Pocket Adventure's decompiled C in a window (SDL 3), from the
#              decompiled C (tools/decompile_program.py's build/decompiled, tools/decompile_sound_program.py's
#              build/decompiled_sound) and console-decomp's runtime, with no MAME and no reference code
# Version:     0.1.0
# Created:     29-11-2026
# Modified:    29-11-2026
# Author:      Sebastian Toyos
#
# The top CMakeLists.txt adds it with -DSPA_GAME=ON, after runtime.cmake. The game opens no dump: its data is the
# assets (assets/pieces, tools/data_assets.py), which ngp_game's loader reads when it starts. SDL 3 is built from its release's
# source into the executable: SPA_SDL_SOURCE names a copy of the archive already on this machine (its hash is
# checked the same).

set(SPA_DECOMPILED_DIR ${CMAKE_SOURCE_DIR}/build/decompiled CACHE PATH
	"The decompiled C (tools/decompile_program.py writes it from your cartridge)")
set(SPA_DECOMPILED_SOUND_DIR ${CMAKE_SOURCE_DIR}/build/decompiled_sound CACHE PATH
	"The Z80's decompiled sound program (tools/decompile_sound_program.py writes it from your cartridge)")
set(SPA_FRAME_WAITS_SOURCE ${CMAKE_SOURCE_DIR}/runtime/src/frame_waits.c CACHE FILEPATH
	"The game's frame waits (ngp/frames.h)")

if(NOT EXISTS ${SPA_DECOMPILED_DIR}/table.c)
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

# The game's frame waits, which the runtime's frame timing reads (the top CMakeLists.txt may have it already)
if(NOT TARGET spa_frame_waits)
	add_library(spa_frame_waits STATIC ${SPA_FRAME_WAITS_SOURCE})
	target_link_libraries(spa_frame_waits PUBLIC ngp_runtime)
endif()

# The decompiled C (the reference tools' spa_decompiled when they build it from the same files)
file(GLOB SPA_PROGRAM_SOURCES CONFIGURE_DEPENDS ${SPA_DECOMPILED_DIR}/*.c)
add_library(spa_program STATIC ${SPA_PROGRAM_SOURCES})
target_link_libraries(spa_program PUBLIC ngp_game spa_frame_waits)
if(MSVC)
	target_compile_options(spa_program PRIVATE /wd4244 /wd4146 /wd4018)
endif()

# The Z80's sound program, or the game runs silent
add_library(spa_console STATIC src/machine.c src/sound.c)
target_link_libraries(spa_console PUBLIC spa_program ngp_game ngp_runtime)
if(EXISTS ${SPA_DECOMPILED_SOUND_DIR}/registers.c)
	file(GLOB SPA_SOUND_SOURCES CONFIGURE_DEPENDS ${SPA_DECOMPILED_SOUND_DIR}/*.c)
	add_library(spa_sound_program STATIC ${SPA_SOUND_SOURCES})
	target_include_directories(spa_sound_program PUBLIC ${SPA_DECOMPILED_SOUND_DIR})
	target_link_libraries(spa_sound_program PUBLIC ngp_game)
	target_link_libraries(spa_console PUBLIC spa_sound_program)
	target_compile_definitions(spa_console PRIVATE SPA_SOUND_PROGRAM=1)
	message(STATUS "spa: the Z80's sound program from ${SPA_DECOMPILED_SOUND_DIR}")
else()
	target_sources(spa_console PRIVATE src/silent.c)
	message(STATUS "spa: no Z80 sound program in ${SPA_DECOMPILED_SOUND_DIR}: the game runs silent")
endif()

add_executable(spa src/main.c)
target_link_libraries(spa PRIVATE spa_console SDL3::SDL3-static)
