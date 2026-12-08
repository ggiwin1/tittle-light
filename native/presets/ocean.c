/* Ocean Swell: deep blue water with rolling swells, a lighter cyan surface and white foam on the crests. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 3;
void preset_init(void) { }
void preset_tick(uint32_t f)
{
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            int h = (sin8((uint8_t)(x * 20 + z * 9 + f * 2)) + sin8((uint8_t)(z * 27 - x * 6 + f * 3 / 2))) / 2;  /* 0..255 */
            int top = 2 + h * 4 / 256;                         /* surface 2..5 (in 1/1) */
            int frac = (h * 4) % 256;
            for (int y = 0; y < 8; y++) {
                uint32_t c = 0;
                if (y < top) {
                    int depth = top - y;
                    c = RGB(0, (uint8_t)(18 + 14 * (4 - (depth > 4 ? 4 : depth))), (uint8_t)(80 + 25 * (4 - (depth > 4 ? 4 : depth))));
                } else if (y == top) {
                    c = RGB(0, (uint8_t)(40 + frac / 4), (uint8_t)(120 + frac / 4));
                    if (h > 215) c = RGB(150, 190, 210);         /* foam on the crest */
                }
                cube.set(x, y, z, c);
            }
        }
}
