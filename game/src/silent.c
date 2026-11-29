/**
 *    Name:        silent.c
 *    Description: the Z80's sound program's ways in when its decompiled C is not there: the game runs silent
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    license:BSD-3-Clause
 *    (game/CMakeLists.txt builds it in place of build/decompiled_sound; sound.c never starts the Z80 then)
 */
#include "ngp/sound_cpu.h"

void SoundReset(void)
{
}

void SoundIRQ(void)
{
}

void SoundNMI(void)
{
}

void SoundMainLoop(void)
{
}

void sound_registers_push(void)
{
}

void sound_registers_pop(void)
{
}
