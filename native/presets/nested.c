/* Nested Cubes: wire-frame cubes grow out of the centre one inside the other, each a new colour. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 4;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    int phase = (int)(f % 64);                    /* 0..63 */
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                int ax = x < 4 ? 3 - x : x - 4, ay = y < 4 ? 3 - y : y - 4, az = z < 4 ? 3 - z : z - 4;   /* 0..3 */
                int m = ax > ay ? ax : ay; m = m > az ? m : az;                 /* which shell */
                int edges = (ax == m) + (ay == m) + (az == m);                  /* 2+ = on an edge */
                uint32_t c = 0;
                int ring = (phase / 16 + 4 - m) % 4;     /* the shell lit now */
                int pulse = phase % 16;
                if (edges >= 2) {
                    uint8_t v = ring == 0 ? (uint8_t)(220 - pulse * 8) : ring == 1 ? (uint8_t)(90 - pulse * 4) : 12;
                    c = hsv((uint8_t)(m * 50 + f / 2), 220, v);
                }
                cube.set(x, y, z, c);
            }
}
