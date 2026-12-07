/* Soft rainbow plasma flowing through the whole cube, at the mid brightness the stock moods use. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 2;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    uint8_t t1 = (uint8_t)(f), t2 = (uint8_t)(f * 3 / 2), t3 = (uint8_t)(f / 2);
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                uint8_t a = sin8((uint8_t)(x * 23 + t1));
                uint8_t b = sin8((uint8_t)(y * 29 - t2));
                uint8_t c = sin8((uint8_t)(z * 19 + x * 11 + t3));
                uint8_t hue = (uint8_t)((a + b + c) / 3 * 2 + f / 4);
                uint8_t v = sin8((uint8_t)(a / 2 + b / 2 + c / 3 + f));
                cube.set(x, y, z, hsv(hue, 230, scale8(v, 150)));
            }
}
