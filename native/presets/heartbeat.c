/* Heartbeat: a red heart in the middle of the cube beats with a double thump, glowing out on every beat. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 3;
static const uint8_t heart[8] = { 0x00, 0x66, 0xFF, 0xFF, 0xFF, 0x7E, 0x3C, 0x18 };   /* rows top to bottom */
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    uint32_t t = f % 60;                       /* one beat cycle */
    int pulse = t < 6 ? 255 - t * 30 : (t >= 12 && t < 18) ? 200 - (t - 12) * 30 : 40;
    if (pulse < 40) pulse = 40;
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                int in = (heart[7 - y] >> (7 - x)) & 1;
                int dz = z < 4 ? 3 - z : z - 4;          /* 0 in the middle two layers */
                uint32_t c = 0;
                if (in && dz <= 1) c = RGB((uint8_t)pulse, 0, (uint8_t)(pulse / 10));
                else if (in && dz == 2 && pulse > 120) c = RGB((uint8_t)(pulse / 5), 0, 0);
                cube.set(x, y, z, c);
            }
}
