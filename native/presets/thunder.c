/* Thunderclouds: dark rolling clouds fill the top of the cube and flicker with lightning that forks to the floor. */
#include "../fx.h"
const uint32_t preset_timer = 3;
static uint8_t bolt, bx, bz;
void preset_init(void) { bolt = 0; }
void preset_tick(uint32_t f)
{
    fb_clear();
    for (int x = 0; x < 8; x++) for (int z = 0; z < 8; z++) for (int y = 5; y < 8; y++) {
        uint8_t n = sin8((uint8_t)(x * 40 + f * 2 + y * 20)) / 2 + sin8((uint8_t)(z * 35 - f + x * 10)) / 2;
        if (n < 90 && y == 5) continue;            /* ragged cloud base */
        uint8_t v = (uint8_t)(1 + scale8(n, 14) + (y - 5) * 2);
        fb_put(x, y, z, RGB(v, v, (uint8_t)(v * 2 + 3)));
    }
    if (bolt == 0 && rnd() % 45 == 0) { bolt = 8; bx = (uint8_t)(1 + rnd() % 6); bz = (uint8_t)(1 + rnd() % 6); }
    if (bolt) {
        int x = bx, z = bz;
        uint8_t v = (bolt & 1) ? 255 : 120;
        for (int y = 5; y >= 0; y--) {
            fb_put(x, y, z, RGB(v, v, 255));
            int r = (int)(rnd() % 5);
            if (r == 0 && x < 7) x++; else if (r == 1 && x > 0) x--; else if (r == 2 && z < 7) z++; else if (r == 3 && z > 0) z--;
        }
        for (int i = 0; i < 64; i++) fb_add(i % 8, 7 - (i / 32), (i / 8) % 8, RGB(v / 5, v / 5, v / 4));
        bolt--;
    }
    fb_show();
}
