/* Pond Ripple: drops land on a calm pool in the middle of the cube and send rings of colour out to the edges. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 3;
static uint8_t cx, cz, age, hue;
void preset_init(void) { cx = 3; cz = 4; age = 0; hue = 140; }
void preset_tick(uint32_t f)
{
    (void)f;
    if (++age > 70) { age = 0; cx = (uint8_t)(1 + rnd() % 6); cz = (uint8_t)(1 + rnd() % 6); hue = (uint8_t)(hue + 40 + rnd() % 60); }
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            int dx = x - cx, dz = z - cz;
            int d = (dx * dx + dz * dz) * 4;             /* squared, x4 */
            int r = age * 3 / 4;                         /* ring radius x... */
            int wave = (int)sin8((uint8_t)(d * 3 - age * 12));
            int fade = 255 - age * 3; if (fade < 0) fade = 0;
            int near = (d / 4 <= r * r / 16 + 1) ? 1 : 0;
            int lvl = 3 + ((wave - 128) * (near ? fade : 0)) / (255 * 60);
            if (lvl < 2) lvl = 2;
            if (lvl > 5) lvl = 5;
            for (int y = 0; y < 8; y++) {
                uint32_t c = 0;
                if (y < lvl) c = hsv((uint8_t)(hue + y * 4), 255, 40);
                else if (y == lvl) c = hsv((uint8_t)(hue + wave / 8), 200, (uint8_t)(60 + (near ? wave * fade / 600 : 0)));
                cube.set(x, y, z, c);
            }
        }
}
