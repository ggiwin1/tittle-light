/* Digital Rain: green code streams down every column at its own pace, with a bright leading glyph. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 4;
static int8_t head[8][8];
static uint8_t speed[8][8], cnt[8][8];
void preset_init(void) { for (int x = 0; x < 8; x++) for (int z = 0; z < 8; z++) { head[x][z] = (int8_t)(rnd() % 20); speed[x][z] = (uint8_t)(1 + rnd() % 3); cnt[x][z] = 0; } }
void preset_tick(uint32_t f)
{
    (void)f;
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            if (++cnt[x][z] >= speed[x][z]) { cnt[x][z] = 0; head[x][z]--; }
            if (head[x][z] < -6) { head[x][z] = (int8_t)(8 + rnd() % 10); speed[x][z] = (uint8_t)(1 + rnd() % 3); }
            for (int y = 0; y < 8; y++) {
                int d = y - head[x][z];                       /* trail above the head */
                uint32_t c = 0;
                if (d == 0) c = RGB(120, 255, 140);
                else if (d > 0 && d < 6) c = RGB(0, (uint8_t)(150 - d * 25), (uint8_t)(10 - d));
                cube.set(x, y, z, dim(c, 170));
            }
        }
}
