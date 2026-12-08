/* Sine Surface: a rainbow sheet ripples like a flag in the wind through the middle of the cube. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 3;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            int h = (sin8((uint8_t)(x * 28 + f * 4)) + sin8((uint8_t)(z * 22 + f * 3))) * 7 / 2;   /* 0..1785 */
            h = h * 112 / 1785;                                  /* surface height in 1/16 */
            for (int y = 0; y < 8; y++) {
                int d = y * 16 - h; if (d < 0) d = -d;
                uint8_t v = d < 16 ? (uint8_t)(200 - d * 12) : 0;
                cube.set(x, y, z, hsv((uint8_t)(x * 16 + z * 16 + f), 240, v));
            }
        }
}
