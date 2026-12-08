/* Hourglass: golden sand trickles from the top half into the bottom, then the glass turns over and it starts again. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 4;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    int t = (int)(f % 300);                     /* one run */
    int flip = (int)((f / 300) & 1);
    int fallen = t * 112 / 280; if (fallen > 112) fallen = 112;   /* 0..112 voxels moved */
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                int yy = flip ? 7 - y : y;
                int ax = x < 4 ? 3 - x : x - 4, az = z < 4 ? 3 - z : z - 4;
                int w = yy < 4 ? 3 - yy : yy - 4;            /* glass shape: wide at both ends */
                int inside = ax <= w && az <= w;
                uint32_t c = 0;
                if (inside) {
                    int slot = (3 - ax) + (3 - az) * 4;       /* order in which voxels fill / empty */
                    int lvl = yy >= 4 ? (yy - 4) * 16 + slot : (3 - yy) * 16 + slot;
                    if (yy >= 4) c = lvl >= fallen ? RGB(200, 140, 30) : 0;          /* top empties */
                    else c = lvl < fallen ? RGB(200, 140, 30) : 0;                   /* bottom fills */
                    if (!c && (ax == w || az == w)) c = RGB(10, 14, 22);             /* faint glass */
                }
                if (ax == 0 && az == 0 && (yy == 3 || yy == 4) && t < 280 && ((f >> 1) & 1)) c = RGB(220, 160, 40);
                cube.set(x, y, z, dim(c, 180));
            }
}
