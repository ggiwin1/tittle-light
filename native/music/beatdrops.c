/* Beat Drops (after "Beat drops keep falling on my head" in organisciak/cube-light, MIT): drops of light fall from
 * the top with glowing trails; every beat lets a shower of them go, and loud music makes them fall faster. */
#include "../fx.h"
#include "../audio.h"
const uint32_t preset_timer = 2;
#define D 24
static int16_t dx[D], dy[D], dz[D];
static uint8_t dv[D], dh[D], on[D];
static uint8_t hue0, timer;
static void drop(void)
{
    for (int i = 0; i < D; i++)
        if (!on[i]) {
            on[i] = 1; dx[i] = (int16_t)(rnd() % 8 * 16); dz[i] = (int16_t)(rnd() % 8 * 16); dy[i] = 120;
            dv[i] = (uint8_t)(2 + rnd() % 3); dh[i] = (uint8_t)(hue0 + rnd() % 40); return;
        }
}
void preset_init(void) { for (int i = 0; i < D; i++) on[i] = 0; fb_clear(); }
void preset_tick(uint32_t f)
{
    audio_update();
    (void)f;
    hue0++;
    if (au_onset) for (int k = 0; k < 4 + au_level / 64; k++) drop();
    if (++timer > 30) { timer = 0; drop(); }                    /* a drop a second even when it's quiet */
    fb_fade(150);
    for (int i = 0; i < D; i++) {
        if (!on[i]) continue;
        dy[i] = (int16_t)(dy[i] - dv[i] - au_level / 80);
        if (dy[i] < -8) { on[i] = 0; continue; }
        fb_dot(dx[i], dy[i], dz[i], hsv(dh[i], 200, 255));
    }
    fb_show();
}
