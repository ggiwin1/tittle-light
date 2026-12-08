/* Spiral Galaxy: a slowly turning spiral of stars with a bright golden core, seen edge-on and tilted. */
#include "../fx.h"
const uint32_t preset_timer = 3;
void preset_init(void) { fb_clear(); }
void preset_tick(uint32_t f)
{
    fb_fade(100);
    for (int arm = 0; arm < 2; arm++)
        for (int k = 0; k < 14; k++) {
            uint8_t a = (uint8_t)(f * 2 + arm * 128 + k * 14);
            int r = 6 + k * 4;
            int x = 56 + isin(a) * r / 127, z = 56 + icos(a) * r / 127;
            int y = 56 + (x - 56) / 4 + isin((uint8_t)(k * 40 + f)) / 64;
            fb_dot(x, y, z, hsv((uint8_t)(160 + k * 5 + arm * 20), 160, (uint8_t)(200 - k * 8)));
        }
    fb_ball(56, 56, 56, 22, RGB(200, 150, 60));
    fb_show();
}
