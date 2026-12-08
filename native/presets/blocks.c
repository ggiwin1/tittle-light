/* Falling Blocks: coloured blocks drop from the sky and stack up on the floor; when a layer is full it flashes and clears. */
#include "../tittle_sdk.h"
const uint32_t preset_timer = 4;
static uint8_t grid[4][8][4];           /* 2x2 cells: [x][y][z] colour index, 0 = empty */
static int8_t px, pz, py;
static uint8_t pc, flash;
static const uint8_t pal[6][3] = { {220, 40, 40}, {40, 200, 60}, {40, 80, 230}, {220, 200, 40}, {200, 60, 200}, {40, 200, 200} };
void preset_init(void) { for (int i = 0; i < 4; i++) for (int j = 0; j < 8; j++) for (int k = 0; k < 4; k++) grid[i][j][k] = 0; py = -1; flash = 0; }
void preset_tick(uint32_t f)
{
    if (flash) { flash--; if (!flash) { for (int j = 0; j < 7; j++) for (int i = 0; i < 4; i++) for (int k = 0; k < 4; k++) grid[i][j][k] = grid[i][j + 1][k]; for (int i = 0; i < 4; i++) for (int k = 0; k < 4; k++) grid[i][7][k] = 0; } }
    else if ((f & 1) == 0) {
        if (py < 0) { px = (int8_t)(rnd() % 4); pz = (int8_t)(rnd() % 4); py = 7; pc = (uint8_t)(1 + rnd() % 6); }
        else if (py == 0 || grid[px][py - 1][pz]) {
            grid[px][py][pz] = pc; py = -1;
            if (grid[0][7][0]) preset_init();
            int full = 1; for (int i = 0; i < 4; i++) for (int k = 0; k < 4; k++) if (!grid[i][0][k]) full = 0;
            if (full) flash = 8;
        } else py--;
    }
    for (int x = 0; x < 8; x++) for (int y = 0; y < 8; y++) for (int z = 0; z < 8; z++) {
        int gx = x / 2, gy = y, gz = z / 2;
        uint8_t ci = grid[gx][gy][gz];
        if (py >= 0 && gx == px && gy == py && gz == pz) ci = pc;
        uint32_t c = 0;
        if (ci) c = RGB(pal[ci - 1][0], pal[ci - 1][1], pal[ci - 1][2]);
        if (flash && y == 0) c = (flash & 1) ? RGB(255, 255, 255) : 0;
        cube.set(x, y, z, dim(c, 150));
    }
}
