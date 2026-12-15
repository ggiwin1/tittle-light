/* Program layout matching the stock programs: entry at offset 0, vector table at 0x3C. */
#include "tittle_sdk.h"

#define FW_REGISTER_STATE ((void (*)(void *))0x08004351)
#define FW_REGISTER_CUBE  ((void (*)(void *))0x08004371)
#define FW_TIMER_SET      ((void (*)(int, int))0x08004341)
#define FW_TIMER_BUSY     ((int (*)(int))0x08004331)

__attribute__((section(".ram_cube"))) tittle_cube_t cube;
__attribute__((section(".ram_state"))) uint32_t fw_state[32];
static uint32_t frame_no;

/* "TSPD" + a timer value: the desktop app's speed slider patches byte 4 (0 = the preset's own preset_timer). */
__attribute__((used, aligned(4))) static const volatile uint8_t speed_block[8] = {'T', 'S', 'P', 'D', 0, 0, 0, 0};

static int timer_ticks(void)
{
    int t = speed_block[4];
    return t ? t : (int)preset_timer;
}

__attribute__((noinline)) static void do_init(void);
__attribute__((noinline)) static void do_tick(void);

__attribute__((section(".entry"), used, noinline)) int tittle_entry(int cmd)
{
    FW_REGISTER_STATE(fw_state);
    FW_REGISTER_CUBE(&cube);
    if (cmd == 0) { do_init(); return 1; }
    if (cmd == 1) { do_tick(); return 1; }
    return 0;
}

extern uint32_t _sidata[], _sdata[], _edata[], _sbss[], _ebss[], _estack[];

__attribute__((noreturn)) void reset_handler(void)
{
    uint32_t *s = _sidata, *d = _sdata;
    while (d < _edata) *d++ = *s++;
    for (d = _sbss; d < _ebss; ) *d++ = 0;
    for (;;) { }            /* the stock programs also end in an endless loop here */
}

__attribute__((noreturn)) void default_handler(void) { for (;;) { } }

__attribute__((section(".vectors"), used)) void *const vectors[76] = {
    (void *)_estack, (void *)reset_handler,
    [2 ... 75] = (void *)default_handler,
};

static void do_init(void)
{
    frame_no = 0;
    cube.begin();
    preset_init();
    FW_TIMER_SET(6, timer_ticks());
}

static void do_tick(void)
{
    if (FW_TIMER_BUSY(6))
        return;
    FW_TIMER_SET(6, timer_ticks());
    preset_tick(frame_no++);
    cube.show();
}

/* the compiler may emit calls to these */
void *memset(void *p, int v, unsigned n) { uint8_t *b = p; while (n--) *b++ = (uint8_t)v; return p; }
void *memcpy(void *d, const void *s, unsigned n) { uint8_t *a = d; const uint8_t *b = s; while (n--) *a++ = *b++; return d; }
