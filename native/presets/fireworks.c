/* Fireworks Show: rockets climb from the floor and burst into spheres of coloured sparks that fall and fade. */
#include "../fx.h"
const uint32_t preset_timer = 3;
#define S 18
static int16_t px[S], py[S], pz[S], vx[S], vy[S], vz[S];
static int16_t rx, ry, rz, rvy;
static uint8_t state, life, hue;
void preset_init(void) { state = 0; ry = 0; rvy = 0; fb_clear(); }
void preset_tick(uint32_t f)
{
    (void)f;
    fb_fade(170);
    if (state == 0) { rx = (int16_t)(32 + rnd() % 48); rz = (int16_t)(32 + rnd() % 48); ry = 0; rvy = (int16_t)(9 + rnd() % 3); state = 1; hue = (uint8_t)rnd(); }
    if (state == 1) {
        ry = (int16_t)(ry + rvy); rvy = (int16_t)(rvy - (rvy > 3 ? 0 : 0));
        fb_dot(rx, ry, rz, RGB(180, 120, 60));
        if (ry > 80 + (int)(rnd() % 20)) {
            for (int i = 0; i < S; i++) {
                uint8_t a = (uint8_t)(i * 37), b = (uint8_t)(i * 89 + 20);
                px[i] = rx; py[i] = ry; pz[i] = rz;
                vx[i] = (int16_t)(isin(a) * icos(b) / 1600); vz[i] = (int16_t)(icos(a) * icos(b) / 1600); vy[i] = (int16_t)(isin(b) / 13);
            }
            state = 2; life = 0;
        }
    } else if (state == 2) {
        for (int i = 0; i < S; i++) {
            px[i] = (int16_t)(px[i] + vx[i]); py[i] = (int16_t)(py[i] + vy[i]); pz[i] = (int16_t)(pz[i] + vz[i]);
            vy[i] = (int16_t)(vy[i] - 1);
            fb_dot(px[i], py[i], pz[i], hsv((uint8_t)(hue + (i & 3) * 10), 220, (uint8_t)(255 - life * 6)));
        }
        if (++life > 36) state = 0;
    }
    fb_show();
}
