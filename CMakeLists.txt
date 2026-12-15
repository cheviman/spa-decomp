# Name:        CMakeLists.txt
# Description: build of Sonic the Hedgehog Pocket Adventure: the reference tools, the checks of the runtime, and
#              spa, the decompiled game in a window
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

# What is built: the reference tools (the original program on MAME's cores: tools/console/ngp/reference), the
# checks that need only the runtime (CTest's), and spa (game/)
option(SPA_REFERENCE_TOOLS "Build the MAME-based reference tools" ON)
option(SPA_TESTS "Build the checks of the runtime" ON)
option(SPA_GAME "Build spa, the decompiled game in a window" OFF)
# (a build of its own, with its own SPA_BIN_DIR: the same executables, for the checks)
option(SPA_RAM_GUARD "An access of the decompiled C outside the work RAM stops the program" OFF)
set(NGP_RAM_GUARD ${SPA_RAM_GUARD})
option(SPA_HARDWARE_CHECK "A call of the hardware's interface outside its region stops the program" OFF)
set(NGP_HARDWARE_CHECK ${SPA_HARDWARE_CHECK})

# The shared kits, submodules: arcade-decomp (tools/core: the decompiler, the CPUs' frontends, MAME's cores) and
# console-decomp (tools/console: the consoles; this game's is ngp/, its CPU's tlcs900/). spa needs the second only
set(NGP_ARCADE_CORE ${CMAKE_SOURCE_DIR}/tools/core)
set(NGP_CONSOLE ${CMAKE_SOURCE_DIR}/tools/console/ngp)
if(NOT EXISTS ${NGP_CONSOLE}/runtime/runtime.cmake)
	message(FATAL_ERROR "The tools/console submodule is empty (git submodule update --init)")
endif()
include(${NGP_CONSOLE}/runtime/runtime.cmake)

# The game's frame waits (ngp/frames.h), which the runtime's frame timing reads
add_library(spa_frame_waits STATIC runtime/src/frame_waits.c)
target_link_libraries(spa_frame_waits PUBLIC ngp_runtime)

# The decompiled C, for ngpref_decompiled and for spa: the program (tools/decompile_program.py writes it from your
# cartridge) and the Z80's sound program (tools/decompile_sound_program.py), each when its folder has it
set(SPA_DECOMPILED_DIR ${CMAKE_SOURCE_DIR}/build/decompiled CACHE PATH
	"The decompiled C (tools/decompile_program.py's --out)")
set(SPA_DECOMPILED_SOUND_DIR ${CMAKE_SOURCE_DIR}/build/decompiled_sound CACHE PATH
	"The Z80's decompiled sound program (tools/decompile_sound_program.py writes it)")
if(EXISTS ${SPA_DECOMPILED_DIR}/table.c AND (SPA_REFERENCE_TOOLS OR SPA_GAME))
	# (the cartridge's data as C arrays, tools/rom_arrays.py: in rom_data/ where it has been written)
	file(GLOB SPA_DECOMPILED_SOURCES CONFIGURE_DEPENDS ${SPA_DECOMPILED_DIR}/*.c ${SPA_DECOMPILED_DIR}/rom_data/*.c)
	add_library(spa_decompiled STATIC ${SPA_DECOMPILED_SOURCES})
	target_link_libraries(spa_decompiled PUBLIC ngp_game)
	# (rom_data/'s C includes the program's headers)
	target_include_directories(spa_decompiled PRIVATE ${SPA_DECOMPILED_DIR})
	# The check of the cartridge's data as C arrays (tools/rom_arrays.py, tools/rom_data_check.c): the PC's build
	# against the cartridge, and the same bytes as a port's build (NGP_REF_PORT) has them, which
	# tools/check_rom_data.py reads
	if(SPA_REFERENCE_TOOLS AND EXISTS ${SPA_DECOMPILED_DIR}/rom_data/rom_map.c)
		file(GLOB SPA_ROM_DATA_SOURCES CONFIGURE_DEPENDS ${SPA_DECOMPILED_DIR}/rom_data/*.c)
		add_executable(rom_data_check tools/rom_data_check.c ${SPA_ROM_DATA_SOURCES})
		target_include_directories(rom_data_check PRIVATE ${SPA_DECOMPILED_DIR})
		target_include_directories(rom_data_check PRIVATE $<TARGET_PROPERTY:ngp_game,INTERFACE_INCLUDE_DIRECTORIES>)
		add_executable(rom_data_dump_port tools/rom_data_check.c ${SPA_ROM_DATA_SOURCES})
		target_compile_definitions(rom_data_dump_port PRIVATE NGP_REF_PORT=1)
		target_include_directories(rom_data_dump_port PRIVATE ${SPA_DECOMPILED_DIR}/rom_data/port_test ${SPA_DECOMPILED_DIR})
		target_include_directories(rom_data_dump_port PRIVATE $<TARGET_PROPERTY:ngp_game,INTERFACE_INCLUDE_DIRECTORIES>)
	endif()
	if(MSVC)
		# (the program's own cuts and signs: a wide value kept in a byte, an unsigned one negated, the two compared)
		target_compile_options(spa_decompiled PRIVATE /wd4244 /wd4146 /wd4018)
	endif()
	if(EXISTS ${SPA_DECOMPILED_SOUND_DIR}/registers.c)
		file(GLOB SPA_DECOMPILED_SOUND_SOURCES CONFIGURE_DEPENDS ${SPA_DECOMPILED_SOUND_DIR}/*.c)
		add_library(spa_decompiled_sound STATIC ${SPA_DECOMPILED_SOUND_SOURCES})
		target_include_directories(spa_decompiled_sound PUBLIC ${SPA_DECOMPILED_SOUND_DIR})
		target_link_libraries(spa_decompiled_sound PUBLIC ngp_game)
		target_link_libraries(spa_decompiled PUBLIC spa_decompiled_sound)
	endif()
endif()

if(SPA_TESTS)
	enable_testing()
	include(${NGP_CONSOLE}/runtime/test/test.cmake)
endif()

if(SPA_REFERENCE_TOOLS)
	if(NOT EXISTS ${NGP_ARCADE_CORE}/system32/reference)
		message(FATAL_ERROR "The tools/core submodule is empty (git submodule update --init)")
	endif()
	# The reader of the player's cartridge and the console's BIOS: for the tools that run the original code, never
	# for the game
	add_library(spa_rom_set STATIC runtime/src/rom_set.c)
	target_include_directories(spa_rom_set PUBLIC runtime/include)
	target_link_libraries(spa_rom_set PUBLIC ngp_cartridge spa_frame_waits)
	find_package(Python3 COMPONENTS Interpreter)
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
	# ngpref_decompiled runs the decompiled C from the hand-over on (--run-decompiled)
	if(TARGET spa_decompiled)
		set(NGP_DECOMPILED spa_decompiled)
		# (the C's own variables of the work RAM, written back to it for the state's hash: tools/ram_variables.py)
		if(EXISTS ${SPA_DECOMPILED_DIR}/ram_image.c)
			set(NGP_RAM_IMAGE ON)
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
if(SPA_GAME)
	add_subdirectory(game)
endif()
