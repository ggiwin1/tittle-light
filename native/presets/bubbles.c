/* Bubbles: see-through bubbles in soft colours wobble up through the water and pop at the top. */
#include "../fx.h"
const uint32_t preset_timer = 3;
#define N 6
static int16_t bx[N], by[N], bz[N], br[N];
static uint8_t bh[N], wob[N];
static void spawn(int i) { bx[i] = (int16_t)(16 + rnd() % 80); bz[i] = (int16_t)(16 + rnd() % 80); by[i] = (int16_t)(-20 - rnd() % 60); br[i] = (int16_t)(14 + rnd() % 14); bh[i] = (uint8_t)(110 + rnd() % 90); wob[i] = (uint8_t)rnd(); }
void preset_init(void) { for (int i = 0; i < N; i++) { spawn(i); by[i] = (int16_t)(rnd() % 120); } }
void preset_tick(uint32_t f)
{
    (void)f;
    fb_clear();
    for (int x = 0; x < 8; x++) for (int z = 0; z < 8; z++) fb_put(x, 0, z, RGB(0, 8, 24));
    for (int i = 0; i < N; i++) {
        by[i] = (int16_t)(by[i] + 2); wob[i] = (uint8_t)(wob[i] + 7);
        if (by[i] > 128) spawn(i);
        int x = bx[i] + isin(wob[i]) / 20, z = bz[i] + icos(wob[i]) / 24;
        /* a shell: bright rim, dim inside */
        for (int vx = 0; vx < 8; vx++) for (int vy = 0; vy < 8; vy++) for (int vz = 0; vz < 8; vz++) {
            int dx = vx * 16 - x, dy = vy * 16 - by[i], dz = vz * 16 - z;
            int d = (int)isqrt((uint32_t)(dx * dx + dy * dy + dz * dz));
            int e = iabs(d - br[i]);
            if (e < 10) fb_add(vx, vy, vz, hsv(bh[i], 150, (uint8_t)(150 - e * 14)));
            else if (d < br[i]) fb_add(vx, vy, vz, hsv(bh[i], 200, 14));
        }
    }
    fb_show();
}
