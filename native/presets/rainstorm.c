/* Rainstorm: blue raindrops fall and splash into rings on the floor; now and then lightning lights the cube. */
#include "../fx.h"
const uint32_t preset_timer = 3;
#define N 14
static int16_t dx[N], dy[N], dz[N], sp[N];
static uint8_t ring_r[4], ring_x[4], ring_z[4];
static uint8_t flash;
void preset_init(void)
{
    for (int i = 0; i < N; i++) { dx[i] = (int16_t)(rnd() % 8); dz[i] = (int16_t)(rnd() % 8); dy[i] = (int16_t)(rnd() % 128); sp[i] = (int16_t)(5 + rnd() % 4); }
    fb_clear();
}
void preset_tick(uint32_t f)
{
    (void)f;
    fb_fade(150);
    for (int i = 0; i < N; i++) {
        dy[i] = (int16_t)(dy[i] - sp[i]);
        if (dy[i] < 0) {
            for (int k = 0; k < 4; k++) if (ring_r[k] == 0) { ring_r[k] = 1; ring_x[k] = (uint8_t)dx[i]; ring_z[k] = (uint8_t)dz[i]; break; }
            dx[i] = (int16_t)(rnd() % 8); dz[i] = (int16_t)(rnd() % 8); dy[i] = (int16_t)(112 + rnd() % 60); sp[i] = (int16_t)(5 + rnd() % 4);
        }
        fb_dot(dx[i] * 16, dy[i], dz[i] * 16, RGB(30, 80, 200));
    }
    for (int k = 0; k < 4; k++) {
        if (!ring_r[k]) continue;
        int r = ring_r[k];
        for (int x = 0; x < 8; x++) for (int z = 0; z < 8; z++) {
            int d = (int)isqrt((uint32_t)(((x - ring_x[k]) * (x - ring_x[k]) + (z - ring_z[k]) * (z - ring_z[k])) * 16));
            if (iabs(d - r * 4 / 3) <= 2) fb_add(x, 0, z, dim(RGB(40, 110, 220), (uint8_t)(200 - r * 30)));
        }
        if (++ring_r[k] > 6) ring_r[k] = 0;
    }
    if (flash) flash--;
    else if (rnd() % 260 == 0) flash = 6;
    if (flash == 6 || flash == 4) {
        for (int x = 0; x < 8; x++) for (int y = 4; y < 8; y++) for (int z = 0; z < 8; z++) fb_add(x, y, z, RGB(120, 120, 160));
    }
    fb_show();
}
