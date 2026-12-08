/* Meteor Shower: streaks of light slant across the cube from the top corner, each with a short glowing tail. */
#include "../fx.h"
const uint32_t preset_timer = 3;
#define N 5
static int16_t mx[N], my[N], mz[N];
static uint8_t mh[N];
static void spawn(int i) { mx[i] = (int16_t)(-20 - rnd() % 60); my[i] = (int16_t)(112 + rnd() % 60); mz[i] = (int16_t)(rnd() % 112); mh[i] = (uint8_t)(20 + rnd() % 30); }
void preset_init(void) { for (int i = 0; i < N; i++) { spawn(i); mx[i] = (int16_t)(mx[i] + rnd() % 120); } fb_clear(); }
void preset_tick(uint32_t f)
{
    (void)f;
    fb_fade(165);
    for (int i = 0; i < N; i++) {
        mx[i] = (int16_t)(mx[i] + 6); my[i] = (int16_t)(my[i] - 5);
        if (mx[i] > 140 || my[i] < -20) spawn(i);
        fb_dot(mx[i], my[i], mz[i], hsv(mh[i], 90, 255));
    }
    fb_show();
}
