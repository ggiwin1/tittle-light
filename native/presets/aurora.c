/* Northern lights: green-to-violet curtains rippling slowly across the top of the cube,
 * with a faint glow reflected on the floor. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 3;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            /* curtain position and brightness for this column */
            uint8_t wave = sin8((uint8_t)(x * 18 + z * 7 + f / 2));
            uint8_t fold = sin8((uint8_t)(z * 31 - x * 9 + f * 3 / 4));
            uint8_t bright = scale8(wave, fold);                       /* 0..255 */
            uint8_t hue = (uint8_t)(96 + scale8(sin8((uint8_t)(x * 9 + f / 3)), 100));  /* green..violet */
            int bottom = 3 + (sin8((uint8_t)(x * 25 + z * 13 + f)) >> 6);           /* 3..6 */
            for (int y = 0; y < 8; y++) {
                uint32_t c = 0;
                if (y >= bottom) {
                    int fade = 255 - (y - bottom) * 40;                   /* bright lower edge, fading up */
                    c = hsv((uint8_t)(hue + (y - bottom) * 6), 220, scale8(bright, (uint8_t)(fade < 40 ? 40 : fade)));
                    c = dim(c, 180);
                } else if (y == 0) {
                    c = hsv(hue, 255, scale8(bright, 22));                /* reflection on the floor */
                }
                cube.set(x, y, z, c);
            }
        }
}
