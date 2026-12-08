/* Pinwheel: rainbow blades spin around the middle of the cube, sweeping colour through every layer. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 3;
static uint8_t atan8(int x, int z)          /* angle of (x, z) as 0..255 */
{
    int ax = x < 0 ? -x : x, az = z < 0 ? -z : z;
    if (ax == 0 && az == 0) return 0;
    int a = ax >= az ? (az * 32) / ax : 64 - (ax * 32) / az;   /* 0..64 within the quadrant */
    if (x < 0) a = 128 - a;
    if (z < 0) a = 256 - a;
    return (uint8_t)a;
}
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            uint8_t a = atan8(2 * x - 7, 2 * z - 7);
            for (int y = 0; y < 8; y++) {
                uint8_t blade = sin8((uint8_t)(a * 4 - f * 5 + y * 10));
                uint8_t v = blade > 150 ? (uint8_t)((blade - 150) * 2) : 0;
                cube.set(x, y, z, hsv((uint8_t)(a + y * 8 + f), 230, scale8(v, 190)));
            }
        }
}
