/* Neon Rain: streaks of every colour of the rainbow pour down the cube with glowing trails. */
#include "../fx.h"
const uint32_t preset_timer = 3;
#define N 12
static int16_t ry[N], rsp[N];
static uint8_t rx[N], rz[N], rh[N];
static void spawn(int i) { rx[i] = (uint8_t)(rnd() % 8); rz[i] = (uint8_t)(rnd() % 8); ry[i] = (int16_t)(112 + rnd() % 80); rsp[i] = (int16_t)(4 + rnd() % 5); rh[i] = (uint8_t)rnd(); }
void preset_init(void) { for (int i = 0; i < N; i++) { spawn(i); ry[i] = (int16_t)(rnd() % 190); } fb_clear(); }
void preset_tick(uint32_t f)
{
    fb_fade(185);
    for (int i = 0; i < N; i++) {
        ry[i] = (int16_t)(ry[i] - rsp[i]);
        if (ry[i] < -10) spawn(i);
        fb_dot(rx[i] * 16, ry[i], rz[i] * 16, hsv((uint8_t)(rh[i] + f), 240, 210));
    }
    fb_show();
}
