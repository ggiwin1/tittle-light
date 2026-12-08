#include "fx.h"
uint8_t fb[8][8][8][3];

void fb_clear(void)
{
    uint8_t *p = &fb[0][0][0][0];
    for (int i = 0; i < 1536; i++) p[i] = 0;
}

void fb_fade(uint8_t keep)
{
    uint8_t *p = &fb[0][0][0][0];
    for (int i = 0; i < 1536; i++) p[i] = (uint8_t)((p[i] * keep) >> 8);
}

static int inb(int x, int y, int z) { return x >= 0 && x < 8 && y >= 0 && y < 8 && z >= 0 && z < 8; }

void fb_put(int x, int y, int z, uint32_t c)
{
    if (!inb(x, y, z)) return;
    fb[x][y][z][0] = c & 255; fb[x][y][z][1] = (c >> 8) & 255; fb[x][y][z][2] = (c >> 16) & 255;
}

void fb_add(int x, int y, int z, uint32_t c)
{
    if (!inb(x, y, z)) return;
    fb[x][y][z][0] = qadd8(fb[x][y][z][0], c & 255);
    fb[x][y][z][1] = qadd8(fb[x][y][z][1], (c >> 8) & 255);
    fb[x][y][z][2] = qadd8(fb[x][y][z][2], (c >> 16) & 255);
}

uint32_t fb_get(int x, int y, int z)
{
    if (!inb(x, y, z)) return 0;
    return RGB(fb[x][y][z][0], fb[x][y][z][1], fb[x][y][z][2]);
}

void fb_show(void)
{
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++)
                cube.set(x, y, z, RGB(fb[x][y][z][0], fb[x][y][z][1], fb[x][y][z][2]));
}

void fb_dot(int fx, int fy, int fz, uint32_t c)
{
    if (fx < -15 || fy < -15 || fz < -15 || fx > 127 || fy > 127 || fz > 127) return;
    int x0 = (fx + 16) / 16 - 1, y0 = (fy + 16) / 16 - 1, z0 = (fz + 16) / 16 - 1;
    int ax = fx - x0 * 16, ay = fy - y0 * 16, az = fz - z0 * 16;      /* 0..15 */
    for (int dx = 0; dx < 2; dx++)
        for (int dy = 0; dy < 2; dy++)
            for (int dz = 0; dz < 2; dz++) {
                int w = (dx ? ax : 16 - ax) * (dy ? ay : 16 - ay) * (dz ? az : 16 - az);   /* 0..4096 */
                if (w > 0)
                    fb_add(x0 + dx, y0 + dy, z0 + dz, dim(c, (uint8_t)(w >= 4096 ? 255 : w >> 4)));
            }
}

void fb_ball(int fx, int fy, int fz, int r, uint32_t c)
{
    int lo_x = (fx - r) / 16 - 1, hi_x = (fx + r) / 16 + 1;
    int lo_y = (fy - r) / 16 - 1, hi_y = (fy + r) / 16 + 1;
    int lo_z = (fz - r) / 16 - 1, hi_z = (fz + r) / 16 + 1;
    int r2 = r * r;
    if (r2 <= 0) r2 = 1;
    for (int x = lo_x; x <= hi_x; x++)
        for (int y = lo_y; y <= hi_y; y++)
            for (int z = lo_z; z <= hi_z; z++) {
                if (!inb(x, y, z)) continue;
                int dx = x * 16 - fx, dy = y * 16 - fy, dz = z * 16 - fz;
                int d2 = dx * dx + dy * dy + dz * dz;
                if (d2 >= r2) continue;
                int k = 255 - (d2 * 255) / r2;                  /* 255 at the centre, 0 at the edge */
                fb_add(x, y, z, dim(c, (uint8_t)k));
            }
}

void fb_line(int x0, int y0, int z0, int x1, int y1, int z1, uint32_t c)
{
    int n = iabs(x1 - x0);
    if (iabs(y1 - y0) > n) n = iabs(y1 - y0);
    if (iabs(z1 - z0) > n) n = iabs(z1 - z0);
    n = n / 8 + 1;
    for (int i = 0; i <= n; i++)
        fb_dot(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, z0 + (z1 - z0) * i / n, dim(c, 140));
}

int isin(uint8_t a) { return (int)sin8(a) - 128; }
int icos(uint8_t a) { return (int)cos8(a) - 128; }
int iabs(int v) { return v < 0 ? -v : v; }

uint32_t isqrt(uint32_t v)
{
    uint32_t r = 0, b = 1u << 30;
    while (b > v) b >>= 2;
    while (b) {
        if (v >= r + b) { v -= r + b; r = (r >> 1) + b; } else r >>= 1;
        b >>= 2;
    }
    return r;
}
