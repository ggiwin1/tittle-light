/* Orbits: a yellow sun in the middle with three coloured planets circling it on tilted orbits, leaving faint trails. */
#include "../fx.h"
const uint32_t preset_timer = 3;
void preset_init(void) { fb_clear(); }
void preset_tick(uint32_t f)
{
    fb_fade(150);
    fb_ball(56, 56, 56, 24, RGB(255, 190, 40));
    static const uint8_t speed[3] = { 5, 3, 2 }, rad[3] = { 26, 40, 52 }, tilt[3] = { 0, 40, 200 };
    static const uint8_t cr[3] = { 255, 32, 192 }, cg[3] = { 96, 255, 48 }, cb[3] = { 0, 64, 255 };
    for (int i = 0; i < 3; i++) {
        uint8_t a = (uint8_t)(f * speed[i] + i * 85);
        int x = isin(a) * rad[i] / 127, z = icos(a) * rad[i] / 127;
        int y = x * isin(tilt[i]) / 127;
        fb_ball(56 + x * icos(tilt[i]) / 127, 56 + y, 56 + z, 18, RGB(cr[i], cg[i], cb[i]));
    }
    fb_show();
}
