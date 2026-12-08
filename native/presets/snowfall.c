/* Snowfall: soft white flakes drift and sway down and settle on the floor, where a blanket of snow builds and slowly melts. */
#include "../fx.h"
const uint32_t preset_timer = 4;
#define N 16
static int16_t px[N], py[N], pz[N];
static uint8_t ph[N], pile[8][8];
void preset_init(void)
{
    for (int i = 0; i < N; i++) { px[i] = (int16_t)(rnd() % 112); pz[i] = (int16_t)(rnd() % 112); py[i] = (int16_t)(rnd() % 120); ph[i] = (uint8_t)rnd(); }
    for (int x = 0; x < 8; x++) for (int z = 0; z < 8; z++) pile[x][z] = 0;
}
void preset_tick(uint32_t f)
{
    fb_clear();
    for (int x = 0; x < 8; x++) for (int z = 0; z < 8; z++) {
        if (pile[x][z] && (f % 23) == 0) pile[x][z]--;
        if (pile[x][z]) fb_put(x, 0, z, RGB(pile[x][z], pile[x][z], (uint8_t)qadd8(pile[x][z], 20)));
    }
    for (int i = 0; i < N; i++) {
        py[i] = (int16_t)(py[i] - 2);
        ph[i] = (uint8_t)(ph[i] + 5);
        int sx = px[i] + isin(ph[i]) / 16, sz = pz[i] + icos((uint8_t)(ph[i] * 2)) / 20;
        if (py[i] <= 4) {
            int x = (sx + 8) / 16, z = (sz + 8) / 16;
            if (x >= 0 && x < 8 && z >= 0 && z < 8) pile[x][z] = qadd8(pile[x][z], 35) > 120 ? 120 : qadd8(pile[x][z], 35);
            px[i] = (int16_t)(rnd() % 112); pz[i] = (int16_t)(rnd() % 112); py[i] = (int16_t)(120 + rnd() % 40);
        }
        fb_dot(sx, py[i], sz, RGB(170, 170, 190));
    }
    fb_show();
}
