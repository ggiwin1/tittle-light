/* Breathing Glow: the whole cube slowly breathes in and out, drifting through soft pastel colours. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 4;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    uint8_t breath = sin8((uint8_t)(f * 2));
    uint8_t v = (uint8_t)(20 + scale8(breath, 120));
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                int dx = 2 * x - 7, dy = 2 * y - 7, dz = 2 * z - 7;
                int d = (dx * dx + dy * dy + dz * dz);          /* 3..147 */
                uint8_t k = (uint8_t)(255 - d * 150 / 147);
                cube.set(x, y, z, hsv((uint8_t)(f / 3 + d / 4), 150, scale8(v, k)));
            }
}
