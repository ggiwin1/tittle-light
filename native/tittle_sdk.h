/* Tittle cube on-board program SDK (worked out from the 126 stock ET_STM32.bin programs).
 * Programs run on the cube's Cortex-M3 (no FPU). This SDK sticks to integer maths. */
#ifndef TITTLE_SDK_H
#define TITTLE_SDK_H
#include <stdint.h>

typedef struct {
    uint8_t  firmware_area[0x650];      /* owned by the firmware (frame buffer and friends) */
    int32_t  size;                      /* +0x650: 8 */
    void     (*set)(int x, int y, int z, uint32_t rgb);         /* +0x654 */
    void     (*set_f)(uint32_t x, uint32_t y, uint32_t z, uint32_t rgb); /* +0x658 (floats; unused here) */
    uint32_t (*get)(int x, int y, int z);                        /* +0x65C */
    uint32_t (*get_f)(uint32_t x, uint32_t y, uint32_t z);       /* +0x660 */
    void     *unknown_664[8];           /* +0x664..+0x680: line, sphere and helpers */
    void     (*fill)(uint32_t rgb);     /* +0x684 */
    void     *unknown_688[2];           /* +0x688, +0x68C */
    void     (*begin)(void);            /* +0x690 */
    void     (*show)(void);             /* +0x694 */
    uint8_t  reserve[0x68];             /* room in case the firmware writes past +0x694 */
} tittle_cube_t;

extern tittle_cube_t cube;

/* Coordinates: x left->right, y bottom->top, z front->back, each 0..7.  rgb = r | g << 8 | b << 16 */
static inline uint32_t RGB(uint32_t r, uint32_t g, uint32_t b) { return (r & 255) | (g & 255) << 8 | (b & 255) << 16; }

/* ---- small FastLED-style helpers (8-bit maths) ---- */
static inline uint8_t scale8(uint8_t v, uint8_t s) { return (uint8_t)(((uint16_t)v * (uint16_t)(s + 1)) >> 8); }
static inline uint8_t qadd8(int a, int b) { int s = a + b; return s > 255 ? 255 : (uint8_t)s; }
uint8_t sin8(uint8_t theta);            /* 0..255 -> 0..255, 128 at theta 0 */
uint8_t cos8(uint8_t theta);
uint32_t hsv(uint8_t h, uint8_t s, uint8_t v);  /* rainbow hue wheel like the stock programs */
uint32_t rnd(void);                     /* xorshift random */
uint32_t blend(uint32_t a, uint32_t b, uint8_t t);
uint32_t dim(uint32_t c, uint8_t s);
uint32_t addc(uint32_t a, uint32_t b);

/* Each preset provides these. TIMER = redraw timer in cube ticks (the stock moods use 1-5). */
void preset_init(void);
void preset_tick(uint32_t frame);
extern const uint32_t preset_timer;
#endif
