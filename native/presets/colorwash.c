/* Colour Wash: soft bands of colour flow upward from the floor, one layer at a time, endlessly blending. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 4;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    for (int y = 0; y < 8; y++) {
        uint8_t h = (uint8_t)(f * 2 - y * 18);
        for (int x = 0; x < 8; x++)
            for (int z = 0; z < 8; z++) {
                uint8_t ripple = sin8((uint8_t)(x * 20 + z * 20 + f * 3));
                cube.set(x, y, z, hsv((uint8_t)(h + ripple / 12), 220, (uint8_t)(70 + ripple / 4)));
            }
    }
}
