/* Rainbow Snake: a long rainbow snake slithers through all three dimensions, turning before it hits the walls. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 4;
#define L 18
static int8_t sx[L], sy[L], sz[L];
static int8_t dx, dy, dz;
void preset_init(void) { for (int i = 0; i < L; i++) { sx[i] = 3; sy[i] = 3; sz[i] = 3; } dx = 1; dy = 0; dz = 0; }
static int free_at(int x, int y, int z)
{
    if (x < 0 || x > 7 || y < 0 || y > 7 || z < 0 || z > 7) return 0;
    for (int i = 0; i < L - 1; i++) if (sx[i] == x && sy[i] == y && sz[i] == z) return 0;
    return 1;
}
void preset_tick(uint32_t f)
{
    if ((f & 1) == 0) {
        static const int8_t dirs[6][3] = { {1,0,0}, {-1,0,0}, {0,1,0}, {0,-1,0}, {0,0,1}, {0,0,-1} };
        int turn = (rnd() % 6) == 0 || !free_at(sx[0] + dx, sy[0] + dy, sz[0] + dz);
        if (turn) {
            int start = (int)(rnd() % 6);
            for (int k = 0; k < 6; k++) {
                const int8_t *d = dirs[(start + k) % 6];
                if (d[0] == -dx && d[1] == -dy && d[2] == -dz) continue;
                if (free_at(sx[0] + d[0], sy[0] + d[1], sz[0] + d[2])) { dx = d[0]; dy = d[1]; dz = d[2]; break; }
            }
        }
        if (free_at(sx[0] + dx, sy[0] + dy, sz[0] + dz)) {
            for (int i = L - 1; i > 0; i--) { sx[i] = sx[i - 1]; sy[i] = sy[i - 1]; sz[i] = sz[i - 1]; }
            sx[0] = (int8_t)(sx[0] + dx); sy[0] = (int8_t)(sy[0] + dy); sz[0] = (int8_t)(sz[0] + dz);
        } else preset_init();
    }
    cube.fill(0);
    for (int i = L - 1; i >= 0; i--)
        cube.set(sx[i], sy[i], sz[i], hsv((uint8_t)(i * 12 + f * 2), 255, (uint8_t)(i == 0 ? 230 : 190 - i * 8)));
}
