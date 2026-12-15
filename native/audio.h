/* Sound input for music presets (on-cube programs played in music mode, opcode 0x41).
 * The firmware writes eight sound levels (bass first, about 0-400) into its state struct at +8 before every call.
 * audio_update() turns them into 0..255 values with automatic gain, smoothing and a beat detector.
 * The beat detector follows organisciak/cube-light (MIT licence, Copyright (c) 2026 Peter Organisciak):
 * a rolling ~3 s bass history is the noise floor; a beat is bass above 1.3x the floor that has just risen,
 * at least 180 ms after the last one; the beat envelope jumps to full and fades over ~0.25 s. */
#ifndef TITTLE_AUDIO_H
#define TITTLE_AUDIO_H
#include "tittle_sdk.h"
#define AU_TICK_MS 30                 /* music presets use timer 2: about 30 ms a tick */
extern uint8_t au_band[8];            /* this tick, 0..255 */
extern uint8_t au_smooth[8];          /* fast attack, slow release */
extern uint8_t au_level;              /* overall loudness 0..255 (smoothed) */
extern uint8_t au_beat;               /* beat envelope 255 -> 0 */
extern uint8_t au_onset;              /* 1 on the tick a beat is detected */
void audio_update(void);
#endif
