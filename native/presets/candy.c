/* Candy Stripes: diagonal pink, white and mint stripes wind around the cube like a spinning candy cane. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 3;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                int band = ((x + y + z) * 16 + (int)f * 2) % 96;     /* three stripes */
                uint32_t c = band < 32 ? RGB(230, 30, 90) : band < 64 ? RGB(160, 160, 160) : RGB(30, 200, 110);
                int edge = band % 32;
                uint8_t v = (uint8_t)(edge < 4 ? 70 + edge * 30 : edge > 28 ? 70 + (32 - edge) * 30 : 190);
                cube.set(x, y, z, dim(c, scale8(v, 120)));
            }
}
