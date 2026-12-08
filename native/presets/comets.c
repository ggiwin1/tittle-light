/* Comets: three bright comets loop through the cube on curving paths, dragging long fading tails. */
#include "../fx.h"
const uint32_t preset_timer = 3;
void preset_init(void) { fb_clear(); }
void preset_tick(uint32_t f)
{
    fb_fade(205);
    for (int i = 0; i < 3; i++) {
        uint8_t a = (uint8_t)(f * (3 + i) + i * 85), b = (uint8_t)(f * (2 + i) / 2 + i * 40);
        int x = 56 + isin(a) * 52 / 127, y = 56 + isin(b) * 50 / 127, z = 56 + icos((uint8_t)(a + b / 2)) * 52 / 127;
        fb_dot(x, y, z, hsv((uint8_t)(i * 85 + f / 4), 120, 255));
    }
    fb_show();
}
