/* Formula player: one program that runs any colour formula made by the desktop app's Preset Generator.
 * The app writes the formula's bytecode into the TFML block below and sends the program to the cube.
 * Every frame, for every voxel, the bytecode works out the colour. Maths is 16.16 fixed point, mirrored byte for
 * byte by desktop-app/tittle_formula.py (which also has the opcode list). The VM checks its stack and slots,
 * so a bad formula can only give wrong colours, never write outside the program's memory. */
#include "../tittle_sdk.h"
#include "formula_tables.h"

const uint32_t preset_timer = 1;           /* redraw as often as the cube allows: 10 ms timer + 10 ms to show */

#define MAX_CODE 1200
/* "TFML", format 2, mode (0 = h/s/v, 1 = r/g/b), code length (u16), dt (i32, seconds per frame in 16.16),
 * wrap (u32, frames after which t starts again from 0), then the code: u16 length of the frame part, the frame part
 * (run once a frame), the voxel part (run for every light). The app works out dt from how long a frame takes, so t
 * runs in real seconds. Default: a slow rainbow (formula_tables.h). */
__attribute__((used, aligned(4))) static const volatile uint8_t formula[16 + MAX_CODE] = { TFML_DEFAULT };

#define ONE 65536
#define I32_MAX 2147483647
#define I32_MIN (-2147483647)

static int32_t sat32(int64_t v) { return v > I32_MAX ? I32_MAX : v < I32_MIN ? I32_MIN : (int32_t)v; }

static uint64_t udiv64(uint64_t n, uint32_t d)
{
    uint64_t q = 0, r = 0;
    int i = 63;
    while (i > 0 && !((n >> i) & 1)) i--;
    for (; i >= 0; i--) {
        r = (r << 1) | ((n >> i) & 1);
        if (r >= d) { r -= d; q |= (uint64_t)1 << i; }
    }
    return q;
}

static int32_t f_mul(int32_t a, int32_t b) { return sat32(((int64_t)a * (int64_t)b) >> 16); }

static int32_t f_div(int32_t a, int32_t b)
{
    if (b == 0) return 0;
    int neg = (a < 0) != (b < 0);
    uint64_t n = (uint64_t)(a < 0 ? -(int64_t)a : a) << 16;
    uint32_t d = (uint32_t)(b < 0 ? -(int64_t)b : b);
    uint64_t q = udiv64(n, d);
    if (q > (uint64_t)I32_MAX) q = I32_MAX;
    return neg ? -(int32_t)q : (int32_t)q;
}

static int32_t f_mod(int32_t a, int32_t b)
{
    if (b == 0) return 0;
    int32_t r = a % b;
    if (r != 0 && ((r < 0) != (b < 0))) r += b;
    return r;
}

static int32_t sin_idx(int32_t i)
{
    i &= 1023;
    int32_t q = i >> 8, j = i & 255;
    if (q == 0) return SIN_Q[j];
    if (q == 1) return SIN_Q[256 - j];
    if (q == 2) return -SIN_Q[j];
    return -SIN_Q[256 - j];
}

static int32_t f_sin(int32_t a)
{
    int32_t p = f_mul(a, 10430) & 0xFFFF;
    int32_t i = p >> 6, fr = p & 63;
    int32_t v0 = sin_idx(i), v1 = sin_idx(i + 1);
    return v0 + (((v1 - v0) * fr) >> 6);
}

static int32_t f_sqrt(int32_t a)
{
    if (a <= 0) return 0;
    uint64_t n = (uint64_t)a << 16, res = 0, bit = (uint64_t)1 << 62;
    while (bit > n) bit >>= 2;
    while (bit) {
        if (n >= res + bit) { n -= res + bit; res = (res >> 1) + bit; }
        else res >>= 1;
        bit >>= 2;
    }
    return (int32_t)res;
}

static int32_t f_hash(int32_t a)
{
    uint32_t h = (uint32_t)(a >> 16) * 2654435761u;
    h ^= h >> 15;
    h *= 0x2C1B3C6Du;
    h ^= h >> 12;
    return (int32_t)(h & 0xFFFF);
}

static uint8_t to_byte(int32_t v) { return v <= 0 ? 0 : v >= 65280 ? 255 : (uint8_t)(v >> 8); }

static int32_t V[64];
static uint8_t prog[MAX_CODE];              /* the code, copied to RAM (faster than reading flash) */
static int prog_len, prog_split;

void preset_init(void)
{
    int len = formula[6] | formula[7] << 8;
    if (len > MAX_CODE) len = MAX_CODE;
    for (int i = 0; i < len; i++) prog[i] = formula[16 + i];
    int split = len >= 2 ? (prog[0] | prog[1] << 8) : 0;
    if (split > len - 2) split = len - 2;
    if (split < 0) split = 0;
    prog_len = len;
    prog_split = split;
}

static void run(int pc, int end, int32_t X, int32_t Y, int32_t Z, int32_t T, int32_t R, int32_t A)
{
    int32_t st[18];
    int sp = 0;
    while (pc < end) {
        uint8_t op = prog[pc++];
        int32_t a, b, c;
        if (op == 0) break;
        if (sp > 16) break;                       /* never overflow the stack */
        switch (op) {
        case 1:
            if (pc + 4 > end) { pc = end; break; }
            st[sp++] = (int32_t)(prog[pc] | prog[pc + 1] << 8 | prog[pc + 2] << 16 | (uint32_t)prog[pc + 3] << 24);
            pc += 4; break;
        case 2: st[sp++] = X; break;
        case 3: st[sp++] = Y; break;
        case 4: st[sp++] = Z; break;
        case 5: st[sp++] = T; break;
        case 6: st[sp++] = R; break;
        case 7: st[sp++] = A; break;
        case 8: st[sp++] = (int32_t)(rnd() & 0xFFFF); break;
        case 40: if (pc >= end) { pc = end; break; } st[sp++] = V[prog[pc++] & 63]; break;
        case 41: if (sp < 1 || pc >= end) { pc = end; break; } V[prog[pc++] & 63] = st[--sp]; break;
        default:
            if (op >= 10 && op <= 18) {
                if (sp < 2) { pc = end; break; }
                b = st[--sp]; a = st[--sp];
                switch (op) {
                case 10: a = sat32((int64_t)a + b); break;
                case 11: a = sat32((int64_t)a - b); break;
                case 12: a = f_mul(a, b); break;
                case 13: a = f_div(a, b); break;
                case 14: a = f_mod(a, b); break;
                case 15: a = a < b ? a : b; break;
                case 16: a = a > b ? a : b; break;
                case 17: a = a < b ? ONE : 0; break;
                default: a = a > b ? ONE : 0; break;
                }
                st[sp++] = a;
            } else if (op >= 20 && op <= 28) {
                if (sp < 1) { pc = end; break; }
                a = st[--sp];
                switch (op) {
                case 20: a = sat32(-(int64_t)a); break;
                case 21: a = sat32(a < 0 ? -(int64_t)a : a); break;
                case 22: a = f_sin(a); break;
                case 23: a = f_sin(sat32((int64_t)a + 102944)); break;
                case 24: a = (int32_t)((uint32_t)a & 0xFFFF0000u); break;
                case 25: a = a & 0xFFFF; break;
                case 26: a = f_sqrt(a); break;
                case 27: a = a < 0 ? 0 : a > ONE ? ONE : a; break;
                default: a = f_hash(a); break;
                }
                st[sp++] = a;
            } else if (op >= 30 && op <= 32) {
                if (sp < 3) { pc = end; break; }
                c = st[--sp]; b = st[--sp]; a = st[--sp];
                if (op == 30) a = sat32((int64_t)a + f_mul(sat32((int64_t)b - a), c));
                else if (op == 31) a = a > 0 ? b : c;
                else a = a < b ? b : a > c ? c : a;
                st[sp++] = a;
            } else {
                pc = end;                         /* unknown opcode: stop */
            }
        }
    }
}

void preset_tick(uint32_t frame)
{
    int mode = formula[5];
    int32_t dt = (int32_t)(formula[8] | formula[9] << 8 | formula[10] << 16 | (uint32_t)formula[11] << 24);
    uint32_t wrap = formula[12] | formula[13] << 8 | formula[14] << 16 | (uint32_t)formula[15] << 24;
    if (wrap == 0) wrap = 1;
    int32_t T = sat32((int64_t)(frame % wrap) * dt);
    for (int i = 0; i < 64; i++) V[i] = 0;
    run(2, 2 + prog_split, 0, 0, 0, T, 0, 0);
    int vstart = 2 + prog_split, vend = prog_len;
    for (int y = 0; y < 8; y++)
        for (int z = 0; z < 8; z++)
            for (int x = 0; x < 8; x++) {
                run(vstart, vend, x << 16, y << 16, z << 16, T, R_TAB[y * 64 + z * 8 + x], A_TAB[z * 8 + x]);
                uint32_t rgb;
                if (mode == 1) rgb = RGB(to_byte(V[8]), to_byte(V[9]), to_byte(V[10]));
                else rgb = hsv((uint8_t)((V[8] >> 8) & 255), to_byte(V[9]), to_byte(V[10]));
                cube.set(x, y, z, rgb);
            }
}
