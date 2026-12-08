/* Glowworms (shown under this name so it is not confused with the stock Fairies): soft glowing dots that wander through the cube, pulse, and leave fading trails. */
#include "../tittle_sdk.h"
#define N 7
const uint32_t preset_timer = 3;
static int32_t px[N], py[N], pz[N], vx[N], vy[N], vz[N];   /* 1/256 voxel fixed point */
static uint8_t hue[N], phase[N];

static int32_t rr(int32_t lo, int32_t hi) { return lo + (int32_t)(rnd() % (uint32_t)(hi - lo)); }

void preset_init(void)
{
    for (int i = 0; i < N; i++) {
        px[i] = rr(256, 6 * 256); py[i] = rr(256, 6 * 256); pz[i] = rr(256, 6 * 256);
        vx[i] = rr(-10, 10); vy[i] = rr(-10, 10); vz[i] = rr(-10, 10);
        hue[i] = (uint8_t)(40 + rr(0, 40));        /* warm yellow-greens */
        phase[i] = (uint8_t)rr(0, 255);
    }
    cube.fill(0);
}

static void glow(int32_t fx, int32_t fy, int32_t fz, uint32_t c)
{
    /* spread the dot over the 8 voxels around its exact position, so it glides instead of jumping */
    int x0 = fx >> 8, y0 = fy >> 8, z0 = fz >> 8;
    uint8_t ax = fx & 255, ay = fy & 255, az = fz & 255;
    for (int dx = 0; dx < 2; dx++)
        for (int dy = 0; dy < 2; dy++)
            for (int dz = 0; dz < 2; dz++) {
                uint8_t w = scale8(scale8(dx ? ax : 255 - ax, dy ? ay : 255 - ay), dz ? az : 255 - az);
                int x = x0 + dx, y = y0 + dy, z = z0 + dz;
                if (x < 0 || x > 7 || y < 0 || y > 7 || z < 0 || z > 7 || w < 4)
                    continue;
                cube.set(x, y, z, addc(cube.get(x, y, z), dim(c, w)));
            }
}

void preset_tick(uint32_t f)
{
    /* fade everything a little: trails */
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                uint32_t c = cube.get(x, y, z);
                if (c)
                    cube.set(x, y, z, dim(c, 225));
            }
    for (int i = 0; i < N; i++) {
        if ((rnd() & 31) == 0) { vx[i] += rr(-4, 5); vy[i] += rr(-4, 5); vz[i] += rr(-4, 5); }
        if (vx[i] > 14) vx[i] = 14; if (vx[i] < -14) vx[i] = -14;
        if (vy[i] > 10) vy[i] = 10; if (vy[i] < -10) vy[i] = -10;
        if (vz[i] > 14) vz[i] = 14; if (vz[i] < -14) vz[i] = -14;
        px[i] += vx[i]; py[i] += vy[i]; pz[i] += vz[i];
        if (px[i] < 0) { px[i] = 0; vx[i] = -vx[i]; } if (px[i] > 7 * 256 - 1) { px[i] = 7 * 256 - 1; vx[i] = -vx[i]; }
        if (py[i] < 0) { py[i] = 0; vy[i] = -vy[i]; } if (py[i] > 7 * 256 - 1) { py[i] = 7 * 256 - 1; vy[i] = -vy[i]; }
        if (pz[i] < 0) { pz[i] = 0; vz[i] = -vz[i]; } if (pz[i] > 7 * 256 - 1) { pz[i] = 7 * 256 - 1; vz[i] = -vz[i]; }
        uint8_t pulse = sin8((uint8_t)(phase[i] + f * 2));
        glow(px[i], py[i], pz[i], hsv(hue[i], 200, (uint8_t)(40 + scale8(pulse, 140))));
    }
}
