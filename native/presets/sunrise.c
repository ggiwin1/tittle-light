/* Sunrise: a glowing sun climbs through a sky that turns from deep night blue to warm morning gold, then sets again. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 5;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    uint8_t day = sin8((uint8_t)(f / 2 - 64));          /* 0 night .. 255 noon */
    int sun_y = -16 + day * 120 / 255;                   /* sun height (1/16) */
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                uint32_t sky = blend(RGB(4, 6, 30), RGB(25, 55, 120), day);
                uint32_t warm = blend(RGB(140, 40, 10), RGB(200, 140, 40), day);
                uint8_t low = (uint8_t)(255 - y * 32);
                uint32_t c = blend(sky, warm, scale8(low, (uint8_t)(255 - day / 2)));
                int dx = x * 16 - 56, dy = y * 16 - sun_y, dz = z * 16 - 104;
                int d2 = dx * dx + dy * dy + dz * dz;
                if (d2 < 1600) c = addc(c, dim(RGB(255, 200, 80), (uint8_t)(255 - d2 * 255 / 1600)));
                cube.set(x, y, z, dim(c, 120));
            }
}
