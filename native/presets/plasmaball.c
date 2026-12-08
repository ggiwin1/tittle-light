/* Lightning Ball: like a plasma globe, violet sparks crackle out from a glowing core to the glass. */
#include "../fx.h"
const uint32_t preset_timer = 3;
#define A 5
static uint8_t ta[A], tb[A];
void preset_init(void) { for (int i = 0; i < A; i++) { ta[i] = (uint8_t)rnd(); tb[i] = (uint8_t)rnd(); } fb_clear(); }
void preset_tick(uint32_t f)
{
    (void)f;
    fb_fade(80);
    fb_ball(56, 56, 56, 20, RGB(160, 120, 255));
    for (int i = 0; i < A; i++) {
        ta[i] = (uint8_t)(ta[i] + (rnd() % 9) - 4); tb[i] = (uint8_t)(tb[i] + (rnd() % 7) - 3);
        int x = 56, y = 56, z = 56;
        for (int k = 1; k <= 6; k++) {
            uint8_t a = (uint8_t)(ta[i] + (rnd() % 21) - 10), b = (uint8_t)(tb[i] + (rnd() % 21) - 10);
            int nx = 56 + isin(a) * icos(b) / 127 * k * 10 / 127, ny = 56 + isin(b) * k * 10 / 127, nz = 56 + icos(a) * icos(b) / 127 * k * 10 / 127;
            fb_line(x, y, z, nx, ny, nz, RGB(200, 90, 255));
            x = nx; y = ny; z = nz;
        }
        fb_ball(x, y, z, 12, RGB(255, 160, 255));
    }
    fb_show();
}
