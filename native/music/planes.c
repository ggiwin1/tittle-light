/* Plane Sweep (after "Double Plane" in organisciak/cube-light, MIT): two thin planes of colour turn and sweep
 * through the cube. They spin faster and grow thicker when the music gets loud, and lurch forward on every beat. */
#include "../fx.h"
#include "../audio.h"
const uint32_t preset_timer = 2;
static uint32_t rot, sweep;
static uint8_t hue0;
void preset_init(void) { rot = 0; sweep = 0; }
void preset_tick(uint32_t f)
{
    audio_update();
    rot += 40 + au_level / 3 + au_beat / 2;                     /* 1/4096 turn steps */
    sweep += 30 + au_level / 4 + au_beat / 3;
    if ((f & 7) == 0) hue0++;
    int thick = 9 + au_level * 12 / 255;                        /* 1/16 voxel */
    fb_clear();
    for (int p = 0; p < 2; p++) {
        uint8_t ph = (uint8_t)((rot >> 4) + p * 128);
        int nx = icos(ph), ny = isin(ph), nz = isin((uint8_t)(ph * 3 / 5 + p * 10));
        int len = (int)isqrt((uint32_t)(nx * nx + ny * ny + nz * nz));
        if (len == 0) len = 1;
        int off = isin((uint8_t)((sweep >> 4) + p * 128)) * 56 / 127;
        uint32_t col = hsv((uint8_t)(hue0 + p * 100), 230, 220);
        for (int x = 0; x < 8; x++)
            for (int y = 0; y < 8; y++)
                for (int z = 0; z < 8; z++) {
                    int dot = nx * (x * 2 - 7) + ny * (y * 2 - 7) + nz * (z * 2 - 7);   /* x127, half voxels */
                    int d = dot * 8 / len - off;
                    if (d < 0) d = -d;
                    if (d >= thick) continue;
                    fb_add(x, y, z, dim(col, (uint8_t)((thick - d) * 255 / thick)));
                }
    }
    fb_show();
}
