# Name:        CMakeLists.txt
# Description: build of Sonic the Hedgehog Pocket Adventure's development tools
# Version:     0.1.0
# Created:     26-11-2026
# Modified:    29-11-2026
# Author:      Sebastian Toyos
cmake_minimum_required(VERSION 3.20)
project(spa C CXX)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Every executable lands in build/bin (SPA_BIN_DIR), whatever the generator or configuration
set(SPA_BIN_DIR ${CMAKE_SOURCE_DIR}/build/bin CACHE PATH "Where the executables go")
foreach(config IN ITEMS "" _DEBUG _RELEASE _RELWITHDEBINFO _MINSIZEREL)
	set(CMAKE_RUNTIME_OUTPUT_DIRECTORY${config} ${SPA_BIN_DIR})
endforeach()

if(MSVC)
	add_compile_options(/W3 /utf-8)
	add_compile_definitions(_CRT_SECURE_NO_WARNINGS)
endif()

# The shared kits: arcade-decomp (tools/core: the decompiler, the CPUs' frontends, MAME's cores) and
# console-decomp (tools/console: the consoles; this game's is ngp/, its CPU's tlcs900/)
set(SPA_ARCADE_CORE ${CMAKE_SOURCE_DIR}/tools/core CACHE PATH "arcade-decomp (the tools/core submodule)")
set(SPA_CONSOLE_KIT ${CMAKE_SOURCE_DIR}/tools/console CACHE PATH "console-decomp (the tools/console submodule)")
set(NGP_ARCADE_CORE ${SPA_ARCADE_CORE})
set(NGP_CONSOLE ${SPA_CONSOLE_KIT}/ngp)
include(${NGP_CONSOLE}/runtime/runtime.cmake)

# The reader of the player's cartridge and the console's BIOS: for the tools that run the original code, never
# for the game
add_library(spa_rom_set STATIC runtime/src/rom_set.c)
target_include_directories(spa_rom_set PUBLIC runtime/include)
target_link_libraries(spa_rom_set PUBLIC ngp_cartridge spa_frame_waits)

# The game's frame waits (ngp/frames.h): the game's, which the reference tools take through spa_rom_set
add_library(spa_frame_waits STATIC runtime/src/frame_waits.c)
target_link_libraries(spa_frame_waits PUBLIC ngp_runtime)

find_package(Python3 COMPONENTS Interpreter)

# The reference tools: the original program on MAME's cores (tools/console/ngp/reference)
option(SPA_REFERENCE_TOOLS "Build the MAME-based reference tools" ON)
if(SPA_REFERENCE_TOOLS)
	if(NOT Python3_FOUND)
		message(FATAL_ERROR "The reference tools need Python 3 (MAME's Z80 core is written by a Python script)")
	endif()
	set(NGP_GAME_DATA spa_rom_set)
	# The program translated an instruction at a time (tools/recompile.py writes it from your cartridge into
	# build/generated): ngpref_translated runs it beside MAME's core (--check-translated)
	if(EXISTS ${CMAKE_SOURCE_DIR}/build/generated/translated.c)
		file(GLOB SPA_TRANSLATED_SOURCES CONFIGURE_DEPENDS ${CMAKE_SOURCE_DIR}/build/generated/translated*.c
			${CMAKE_SOURCE_DIR}/build/generated/functions_*.c ${CMAKE_SOURCE_DIR}/build/generated/entries.c)
		add_library(spa_translated STATIC ${SPA_TRANSLATED_SOURCES})
		target_link_libraries(spa_translated PUBLIC ngp_runtime)
		if(MSVC)
			# (switches of 2500 cases: MSVC's optimizer takes minutes a file over them)
			target_compile_options(spa_translated PRIVATE /Od)
		endif()
		set(NGP_TRANSLATED spa_translated)
	endif()
	# The decompiled C (tools/decompile_program.py writes it from your cartridge into build/decompiled):
	# ngpref_decompiled runs it from the hand-over on (--run-decompiled)
	if(EXISTS ${CMAKE_SOURCE_DIR}/build/decompiled/table.c)
		file(GLOB SPA_DECOMPILED_SOURCES CONFIGURE_DEPENDS ${CMAKE_SOURCE_DIR}/build/decompiled/*.c)
		add_library(spa_decompiled STATIC ${SPA_DECOMPILED_SOURCES})
		target_link_libraries(spa_decompiled PUBLIC ngp_game)
		set(NGP_DECOMPILED spa_decompiled)
		# and the Z80's sound program (tools/decompile_sound_program.py writes it into build/decompiled_sound)
		if(EXISTS ${CMAKE_SOURCE_DIR}/build/decompiled_sound/registers.c)
			file(GLOB SPA_DECOMPILED_SOUND_SOURCES CONFIGURE_DEPENDS ${CMAKE_SOURCE_DIR}/build/decompiled_sound/*.c)
			add_library(spa_decompiled_sound STATIC ${SPA_DECOMPILED_SOUND_SOURCES})
			target_include_directories(spa_decompiled_sound PUBLIC ${CMAKE_SOURCE_DIR}/build/decompiled_sound)
			target_link_libraries(spa_decompiled_sound PUBLIC ngp_game)
			target_link_libraries(spa_decompiled PUBLIC spa_decompiled_sound)
		endif()
	endif()
	# The lift's check (tools/lift_check.py writes it from your cartridge into build/lift): the lifted C against
	# MAME's operation, on random states
	if(EXISTS ${CMAKE_SOURCE_DIR}/build/lift/lift_check.c)
		add_executable(lift_check ${CMAKE_SOURCE_DIR}/build/lift/lift_check.c)
		target_link_libraries(lift_check PRIVATE ngp_runtime)
	endif()
	include(${NGP_CONSOLE}/reference/reference.cmake)
	# MAME's Z80 disassembler over an image, one line an offset: the check of tools/core/z80/disassembler.py on
	# the sound driver (tools/sound_driver.py --compare-mame)
	set(SPA_Z80_REFERENCE ${NGP_ARCADE_CORE}/system32/reference)
	add_executable(oracle_z80 ${SPA_Z80_REFERENCE}/oracle_z80.cpp ${SPA_Z80_REFERENCE}/mame/z80/z80dasm.cpp)
	target_include_directories(oracle_z80 PRIVATE ${SPA_Z80_REFERENCE}/stub ${SPA_Z80_REFERENCE}/mame/z80)
endif()

# spa: the game in a window (SDL 3), from the decompiled C and the runtime alone (game/CMakeLists.txt)
option(SPA_GAME "Build spa, the decompiled game in a window" OFF)
if(SPA_GAME)
	add_subdirectory(game)
endif()
