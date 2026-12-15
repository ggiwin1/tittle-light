/* Beat Fireworks (after "Fireworks 2 - Beat Burst" in organisciak/cube-light, MIT): a rocket goes up on the beat
 * and bursts into a sphere of sparks that fall and fade; the louder the music, the bigger the burst. */
#include "../fx.h"
#include "../audio.h"
const uint32_t preset_timer = 2;
#define S 20
static int16_t px[S], py[S], pz[S], vx[S], vy[S], vz[S];
static int16_t rx, ry, rz, rvy;
static uint8_t state, life, hue, power, idle;
void preset_init(void) { state = 0; fb_clear(); }
void preset_tick(uint32_t f)
{
    audio_update();
    (void)f;
    fb_fade(175);
    if (state == 0 && (au_onset || ++idle > 80)) {
        idle = 0;
        rx = (int16_t)(32 + rnd() % 48); rz = (int16_t)(32 + rnd() % 48); ry = 0; rvy = (int16_t)(10 + rnd() % 3);
        state = 1; hue = (uint8_t)rnd(); power = (uint8_t)(160 + au_level / 3);
    }
    if (state == 1) {
        ry = (int16_t)(ry + rvy);
        fb_dot(rx, ry, rz, RGB(170, 120, 60));
        if (ry > 76 + (int)(rnd() % 20)) {
            int sp = 1300 + (255 - power) * 6;                  /* smaller number = faster sparks */
            for (int i = 0; i < S; i++) {
                uint8_t a = (uint8_t)(i * 37), b = (uint8_t)(i * 89 + 20);
                px[i] = rx; py[i] = ry; pz[i] = rz;
                vx[i] = (int16_t)(isin(a) * icos(b) / sp * 1); vz[i] = (int16_t)(icos(a) * icos(b) / sp);
                vy[i] = (int16_t)(isin(b) * 10 / (sp / 10));
            }
            state = 2; life = 0;
        }
    } else if (state == 2) {
        for (int i = 0; i < S; i++) {
            px[i] = (int16_t)(px[i] + vx[i]); py[i] = (int16_t)(py[i] + vy[i]); pz[i] = (int16_t)(pz[i] + vz[i]);
            if ((life & 1) == 0) vy[i] = (int16_t)(vy[i] - 1);
            fb_dot(px[i], py[i], pz[i], hsv((uint8_t)(hue + (i & 3) * 12), 220, (uint8_t)(255 - life * 5)));
        }
        if (++life > 44 || (au_onset && life > 14)) state = 0;
    }
    fb_show();
}
