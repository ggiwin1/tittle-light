/* Spectrum Discs (after "Mayo Egg" in organisciak/cube-light, MIT): eight stacked discs, bass on the floor and
 * treble at the top. Each disc grows with its band of the music and shrinks back, glowing softly at the rim. */
#include "../fx.h"
#include "../audio.h"
const uint32_t preset_timer = 2;
static uint8_t dist[64];                 /* distance from the vertical axis, 1/16 voxel */
static uint8_t lvl[8];
static uint8_t hue0;
void preset_init(void)
{
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            int dx = x * 16 - 56, dz = z * 16 - 56;
            dist[x * 8 + z] = (uint8_t)isqrt((uint32_t)(dx * dx + dz * dz));
        }
    for (int i = 0; i < 8; i++) lvl[i] = 0;
}
void preset_tick(uint32_t f)
{
    audio_update();
    if ((f & 15) == 0) hue0++;
    for (int y = 0; y < 8; y++) {
        int target = au_band[y] + au_beat / 5;
        if (target > 255) target = 255;
        int cur = lvl[y];
        cur = target > cur ? (cur + 3 * target) / 4 : cur - (cur - target + 3) / 4;
        lvl[y] = (uint8_t)cur;
        int shaped = cur * cur / 255;
        int radius = 3 + 84 * shaped / 255;                    /* 0.2 .. 5.4 voxels */
        int bright = 14 + shaped * 241 / 255;
        uint8_t hue = (uint8_t)(hue0 + y * 28);
        for (int x = 0; x < 8; x++)
            for (int z = 0; z < 8; z++) {
                int cover = (radius - dist[x * 8 + z]) * 16 / 11 + 8;      /* soft rim 0.7 voxels wide */
                uint32_t c = 0;
                if (cover > 0) {
                    if (cover > 16) cover = 16;
                    c = hsv(hue, 220, (uint8_t)(cover * bright / 16));
                }
                cube.set(x, y, z, c);
            }
    }
}
