# Name:        CMakeLists.txt
# Description: build of Sonic the Hedgehog Pocket Adventure's development tools
# Version:     0.1.0
# Created:     26-11-2026
# Modified:    28-11-2026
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
set(NGP_ARCADE_CORE ${CMAKE_SOURCE_DIR}/tools/core)
set(NGP_CONSOLE ${CMAKE_SOURCE_DIR}/tools/console/ngp)
include(${NGP_CONSOLE}/runtime/runtime.cmake)

# The reader of the player's cartridge and the console's BIOS: for the tools that run the original code, never
# for the game
add_library(spa_rom_set STATIC runtime/src/rom_set.c)
target_include_directories(spa_rom_set PUBLIC runtime/include)
target_link_libraries(spa_rom_set PUBLIC ngp_cartridge)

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
		file(GLOB SPA_TRANSLATED_SOURCES CONFIGURE_DEPENDS ${CMAKE_SOURCE_DIR}/build/generated/translated*.c)
		add_library(spa_translated STATIC ${SPA_TRANSLATED_SOURCES})
		target_link_libraries(spa_translated PUBLIC ngp_runtime)
		if(MSVC)
			# (switches of 2500 cases: MSVC's optimizer takes minutes a file over them)
			target_compile_options(spa_translated PRIVATE /Od)
		endif()
		set(NGP_TRANSLATED spa_translated)
	endif()
	include(${NGP_CONSOLE}/reference/reference.cmake)
	# MAME's Z80 disassembler over an image, one line an offset: the check of tools/core/z80/disassembler.py on
	# the sound driver (tools/sound_driver.py --compare-mame)
	set(SPA_Z80_REFERENCE ${NGP_ARCADE_CORE}/system32/reference)
	add_executable(oracle_z80 ${SPA_Z80_REFERENCE}/oracle_z80.cpp ${SPA_Z80_REFERENCE}/mame/z80/z80dasm.cpp)
	target_include_directories(oracle_z80 PRIVATE ${SPA_Z80_REFERENCE}/stub ${SPA_Z80_REFERENCE}/mame/z80)
endif()
