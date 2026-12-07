#include "tittle_sdk.h"

static const uint8_t b_m16_interleave[] = {0, 49, 49, 41, 90, 27, 117, 10};

uint8_t sin8(uint8_t theta)                      /* FastLED sin8_C */
{
    uint8_t offset = theta;
    if (theta & 0x40) offset = (uint8_t)255 - offset;
    offset &= 0x3F;
    uint8_t secoffset = offset & 0x0F;
    if (theta & 0x40) ++secoffset;
    uint8_t section = offset >> 4;
    uint8_t s2 = section * 2;
    const uint8_t *p = b_m16_interleave + s2;
    uint8_t b = p[0], m16 = p[1];
    uint8_t mx = (uint8_t)((m16 * secoffset) >> 4);
    int8_t y = (int8_t)(mx + b);
    if (theta & 0x80) y = -y;
    return (uint8_t)(y + 128);
}

uint8_t cos8(uint8_t theta) { return sin8((uint8_t)(theta + 64)); }

uint32_t hsv(uint8_t hue, uint8_t sat, uint8_t val)  /* FastLED hsv2rgb_rainbow, simplified */
{
    uint8_t offset = hue & 0x1F, offset8 = (uint8_t)(offset << 3);
    uint8_t third = scale8(offset8, 85);
    uint8_t r = 0, g = 0, b = 0;
    switch (hue >> 5) {
    case 0: r = 255 - third; g = third; break;
    case 1: r = 171; g = 85 + third; break;
    case 2: { uint8_t twothirds = scale8(offset8, 170); r = 171 - twothirds; g = 170 + third; } break;
    case 3: r = 0; g = 255 - third; b = third; break;
    case 4: { uint8_t twothirds = scale8(offset8, 170); g = 171 - twothirds; b = 85 + twothirds; } break;
    case 5: r = third; b = 255 - third; break;
    case 6: r = 85 + third; b = 171 - third; break;
    default: r = 170 + third; b = 85 - third; break;
    }
    if (sat != 255) {
        uint8_t desat = 255 - sat, floor = scale8(desat, desat);
        r = qadd8(scale8(r, sat), floor); g = qadd8(scale8(g, sat), floor); b = qadd8(scale8(b, sat), floor);
    }
    r = scale8(r, val); g = scale8(g, val); b = scale8(b, val);
    return RGB(r, g, b);
}

static uint32_t rnd_state = 2463534242u;
uint32_t rnd(void)
{
    uint32_t x = rnd_state;
    if (x == 0)
        x = 2463534242u;      /* RAM may not be initialised by the firmware */
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    return rnd_state = x;
}

uint32_t dim(uint32_t c, uint8_t s)
{
    return RGB(scale8(c & 255, s), scale8((c >> 8) & 255, s), scale8((c >> 16) & 255, s));
}

uint32_t addc(uint32_t a, uint32_t b)
{
    return RGB(qadd8(a & 255, b & 255), qadd8((a >> 8) & 255, (b >> 8) & 255), qadd8((a >> 16) & 255, (b >> 16) & 255));
}

uint32_t blend(uint32_t a, uint32_t b, uint8_t t)
{
    uint8_t u = 255 - t;
    return RGB(scale8(a & 255, u) + scale8(b & 255, t), scale8((a >> 8) & 255, u) + scale8((b >> 8) & 255, t),
               scale8((a >> 16) & 255, u) + scale8((b >> 16) & 255, t));
}
