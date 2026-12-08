/* Gyroscope: three coloured rings spin about different axes around a white centre, crossing and weaving. */
#include "../fx.h"
const uint32_t preset_timer = 3;
void preset_init(void) { fb_clear(); }
void preset_tick(uint32_t f)
{
    fb_fade(60);
    for (int k = 0; k < 24; k++) {
        uint8_t a = (uint8_t)(k * 256 / 24);
        int s = isin(a) * 50 / 127, c = icos(a) * 50 / 127;
        uint8_t r1 = (uint8_t)(f * 3), r2 = (uint8_t)(f * 2), r3 = (uint8_t)(f * 4);
        /* ring 1 turns about the vertical axis, ring 2 about x, ring 3 about z */
        fb_dot(56 + s * icos(r1) / 127, 56 + c, 56 + s * isin(r1) / 127, RGB(255, 40, 40));
        fb_dot(56 + c, 56 + s * icos(r2) / 127, 56 + s * isin(r2) / 127, RGB(40, 255, 60));
        fb_dot(56 + s * icos(r3) / 127, 56 + s * isin(r3) / 127, 56 + c, RGB(50, 80, 255));
    }
    fb_ball(56, 56, 56, 10, RGB(120, 120, 120));
    fb_show();
}
