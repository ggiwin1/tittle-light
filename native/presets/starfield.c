/* Starfield: stars rush out of the back of the cube toward you, as if flying through space. */
#include "../fx.h"
const uint32_t preset_timer = 3;
#define N 18
static int16_t sx[N], sy[N], sz[N], spd[N];
static uint8_t col[N];
static void spawn(int i) { sx[i] = (int16_t)(rnd() % 112); sy[i] = (int16_t)(rnd() % 112); sz[i] = (int16_t)(112 + rnd() % 60); spd[i] = (int16_t)(3 + rnd() % 6); col[i] = (uint8_t)(rnd() % 3); }
void preset_init(void) { for (int i = 0; i < N; i++) { spawn(i); sz[i] = (int16_t)(rnd() % 170); } fb_clear(); }
void preset_tick(uint32_t f)
{
    (void)f;
    fb_fade(110);
    for (int i = 0; i < N; i++) {
        sz[i] = (int16_t)(sz[i] - spd[i]);
        if (sz[i] < -8) spawn(i);
        /* spread out from the middle as they come closer */
        int k = 128 + (112 - sz[i]) / 2;
        int x = 56 + (sx[i] - 56) * k / 128, y = 56 + (sy[i] - 56) * k / 128;
        uint8_t v = (uint8_t)(60 + (112 - (sz[i] > 112 ? 112 : sz[i])) * 170 / 112);
        uint32_t c = col[i] == 0 ? RGB(v, v, v) : col[i] == 1 ? RGB(v * 3 / 4, v * 3 / 4, v) : RGB(v, v * 4 / 5, v * 3 / 5);
        fb_dot(x, y, sz[i], c);
    }
    fb_show();
}
