/* Shared drawing helpers for the native presets that keep their own frame buffer (fx.c).
 * Positions in 1/16 voxel ("fixed"): 0 = the first voxel's centre, 112 = the last one's. */
#ifndef TITTLE_FX_H
#define TITTLE_FX_H
#include "tittle_sdk.h"
#define FX 16
extern uint8_t fb[8][8][8][3];                  /* [x][y][z] = r, g, b; y is up */
void fb_clear(void);
void fb_fade(uint8_t keep);                     /* scale every voxel by keep/256 (trails) */
void fb_put(int x, int y, int z, uint32_t c);
void fb_add(int x, int y, int z, uint32_t c);   /* saturating add */
uint32_t fb_get(int x, int y, int z);
void fb_show(void);                             /* copy to the cube */
void fb_dot(int fx, int fy, int fz, uint32_t c);            /* spread over the 8 nearest voxels */
void fb_ball(int fx, int fy, int fz, int r, uint32_t c);    /* soft glowing ball, radius r (fixed) */
void fb_line(int x0, int y0, int z0, int x1, int y1, int z1, uint32_t c);   /* fixed-point ends */
int isin(uint8_t a);                            /* -127..127 */
int icos(uint8_t a);
int iabs(int v);
uint32_t isqrt(uint32_t v);
#endif
