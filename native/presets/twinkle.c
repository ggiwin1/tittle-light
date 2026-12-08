/* Twinkle: hundreds of tiny stars fade in and out at random in warm and cool white, like a clear night sky. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 4;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                uint32_t h = (uint32_t)(x * 73 + y * 151 + z * 283) * 2654435761u;
                uint8_t ph = (uint8_t)(h >> 24), sp = (uint8_t)(1 + ((h >> 16) & 3));
                uint8_t s = sin8((uint8_t)(ph + f * sp));
                uint8_t v = s > 236 ? (uint8_t)((s - 236) * 9) : 0;
                uint32_t c = (h >> 8) & 1 ? RGB(v, v, (uint8_t)(v * 3 / 4)) : RGB((uint8_t)(v * 3 / 4), (uint8_t)(v * 4 / 5), v);
                cube.set(x, y, z, c);
            }
}
