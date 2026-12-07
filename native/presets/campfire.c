/* Campfire: heat rises from glowing embers, cools as it climbs and flickers, coloured through a
 * black-body palette (deep red -> orange -> yellow), with sparks now and then. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 4;
static uint8_t heat[8][8][8];          /* [x][y][z] */

void preset_init(void)
{
    for (int x = 0; x < 8; x++) for (int y = 0; y < 8; y++) for (int z = 0; z < 8; z++) heat[x][y][z] = 0;
}

static uint32_t heat_color(uint8_t t)
{
    uint8_t s = scale8(t, 191);                 /* 0..191 in three bands */
    uint8_t ramp = (uint8_t)((s & 63) << 2);
    uint32_t c;
    if (s & 0x80) c = RGB(255, 255, ramp / 3);   /* hottest: yellow-white */
    else if (s & 0x40) c = RGB(255, ramp, 0);    /* middle: orange */
    else c = RGB(ramp, 0, 0);                    /* coolest: red */
    return dim(c, 150);
}

void preset_tick(uint32_t f)
{
    (void)f;
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            int dx = 2 * x - 7, dz = 2 * z - 7;
            int d2 = dx * dx + dz * dz;               /* 2..98: distance from the middle */
            /* cool down, more the higher and further out */
            for (int y = 0; y < 8; y++) {
                int cool = (int)(rnd() % 36) + y * 5 + d2 / 3;
                heat[x][y][z] = heat[x][y][z] > cool ? (uint8_t)(heat[x][y][z] - cool) : 0;
            }
            /* heat drifts up */
            for (int y = 7; y >= 2; y--)
                heat[x][y][z] = (uint8_t)((heat[x][y - 1][z] + heat[x][y - 2][z] * 2 + heat[x][y][z]) / 4);
            /* embers in the middle of the floor */
            if (d2 < 20 && (rnd() % 100) < 45)
                heat[x][0][z] = qadd8(heat[x][0][z], 150 + (int)(rnd() % 105));
        }
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++)
                cube.set(x, y, z, heat_color(heat[x][y][z]));
    if ((rnd() % 9) == 0) {                         /* a spark */
        int x = 2 + (int)(rnd() % 4), z = 2 + (int)(rnd() % 4), y = 4 + (int)(rnd() % 4);
        cube.set(x, y, z, RGB(140, 90, 20));
    }
}
