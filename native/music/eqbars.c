/* EQ Bars (after "Bars" in organisciak/cube-light, MIT): a 4x4 grid of columns, 2x2 lights each, bass in one
 * corner and treble in the opposite one. Each column jumps with its part of the music and sinks back slowly,
 * with a soft glowing crest; the colours drift round the rainbow. */
#include "../fx.h"
#include "../audio.h"
const uint32_t preset_timer = 2;
static uint8_t lvl[16];
static uint8_t hue0;
void preset_init(void) { for (int i = 0; i < 16; i++) lvl[i] = 0; hue0 = 0; }
void preset_tick(uint32_t f)
{
    audio_update();
    if ((f & 7) == 0) hue0++;
    for (int bz = 0; bz < 4; bz++)
        for (int bx = 0; bx < 4; bx++) {
            int i = bz * 4 + bx;
            int pos = (bx + bz) * 7 * 16 / 6;                  /* where on the 8 bands, 1/16 steps */
            int b0 = pos >> 4, fr = pos & 15, b1 = b0 < 7 ? b0 + 1 : 7;
            int target = (au_band[b0] * (16 - fr) + au_band[b1] * fr) >> 4;
            target = target * target / 255 + au_beat / 6;      /* emphasise peaks, kick on the beat */
            if (target > 255) target = 255;
            int cur = lvl[i];
            cur = target > cur ? (cur + 3 * target) / 4 : cur - (cur - target + 5) / 6;
            lvl[i] = (uint8_t)cur;
            int top = 6 + cur * 122 / 255;                     /* bar height in 1/16 voxel: a dim base at rest */
            uint8_t hue = (uint8_t)(hue0 + (bx + bz) * 18);
            for (int y = 0; y < 8; y++) {
                int cover = top - y * 16;
                uint32_t c = 0;
                if (cover > 0) {
                    if (cover > 16) cover = 16;
                    c = hsv((uint8_t)(hue + y * 4), 235, (uint8_t)(cover * 13 + (y == 0 ? 20 : 0)));
                }
                for (int ox = 0; ox < 2; ox++)
                    for (int oz = 0; oz < 2; oz++)
                        cube.set(bx * 2 + ox, y, bz * 2 + oz, c);
            }
        }
}
