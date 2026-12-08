/* Lava Flow: glowing blobs of molten rock rise and sink, merging like a lava lamp, red through orange. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 3;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    int bx[4], by[4], bz[4];
    for (int i = 0; i < 4; i++) {
        bx[i] = 56 + (int)sin8((uint8_t)(f / 3 + i * 70)) * 70 / 255 - 35;
        by[i] = (int)sin8((uint8_t)(f / 2 + i * 64)) * 112 / 255;
        bz[i] = 56 + (int)cos8((uint8_t)(f / 4 + i * 50)) * 70 / 255 - 35;
    }
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                int field = 0;
                for (int i = 0; i < 4; i++) {
                    int dx = x * 16 - bx[i], dy = y * 16 - by[i], dz = z * 16 - bz[i];
                    int d2 = dx * dx + dy * dy + dz * dz + 200;
                    field += 300000 / d2;                       /* metaball field */
                }
                uint32_t c = 0;
                if (field > 1100) c = RGB(255, 170, 30);
                else if (field > 600) c = RGB(220, (uint8_t)((field - 600) * 140 / 500), 0);
                else if (field > 380) c = RGB((uint8_t)((field - 380) * 220 / 220), 0, 0);
                else if (y == 0) c = RGB(20, 0, 0);
                cube.set(x, y, z, dim(c, 170));
            }
}
