/* Tornado: a whirling funnel of grey and blue debris, narrow at the floor and wide at the top, wandering about. */
#include "../fx.h"
const uint32_t preset_timer = 3;
#define N 40
static uint8_t ang[N], hgt[N], spd[N];
void preset_init(void) { for (int i = 0; i < N; i++) { ang[i] = (uint8_t)rnd(); hgt[i] = (uint8_t)(rnd() % 120); spd[i] = (uint8_t)(6 + rnd() % 8); } fb_clear(); }
void preset_tick(uint32_t f)
{
    fb_fade(120);
    int cx = 56 + isin((uint8_t)(f / 2)) * 18 / 127, cz = 56 + icos((uint8_t)(f / 3)) * 18 / 127;
    for (int i = 0; i < N; i++) {
        ang[i] = (uint8_t)(ang[i] + spd[i]);
        hgt[i] = (uint8_t)(hgt[i] + 1);
        if (hgt[i] > 118) hgt[i] = 0;
        int r = 6 + hgt[i] * 46 / 118;
        int bend = isin((uint8_t)(hgt[i] + f)) * 6 / 127;
        uint8_t v = (uint8_t)(70 + (i % 3) * 40);
        fb_dot(cx + bend + isin(ang[i]) * r / 127, hgt[i], cz + icos(ang[i]) * r / 127, RGB(v * 2 / 3, v * 3 / 4, v));
    }
    fb_show();
}
