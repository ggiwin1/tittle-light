/* Double Helix: two strands of a DNA spiral twist round each other, joined by coloured rungs. */
#include "../fx.h"
const uint32_t preset_timer = 3;
void preset_init(void) { fb_clear(); }
void preset_tick(uint32_t f)
{
    fb_fade(90);
    for (int y = 0; y < 8; y++) {
        uint8_t a = (uint8_t)(y * 32 + f * 3);
        int x1 = 56 + isin(a) * 50 / 127, z1 = 56 + icos(a) * 50 / 127;
        int x2 = 112 - x1, z2 = 112 - z1;
        fb_dot(x1, y * 16, z1, RGB(40, 120, 255));
        fb_dot(x2, y * 16, z2, RGB(255, 60, 140));
        if (((y + f / 8) & 1) == 0)
            fb_line(x1, y * 16, z1, x2, y * 16, z2, hsv((uint8_t)(y * 32 + f), 200, 120));
    }
    fb_show();
}
