/* Jellyfish: a glowing violet jellyfish pulses its bell and drifts upward, trailing wavy tentacles, then sinks back down. */
#include "../fx.h"
const uint32_t preset_timer = 3;
void preset_init(void) { fb_clear(); }
void preset_tick(uint32_t f)
{
    fb_fade(120);
    int pulse = sin8((uint8_t)(f * 6));
    int cy = 40 + isin((uint8_t)(f / 2)) * 40 / 127;
    int cx = 56 + isin((uint8_t)(f / 3)) * 14 / 127, cz = 56 + icos((uint8_t)(f / 4)) * 14 / 127;
    int r = 30 + pulse * 14 / 255;
    for (int x = 0; x < 8; x++) for (int y = 0; y < 8; y++) for (int z = 0; z < 8; z++) {
        int dx = x * 16 - cx, dy = y * 16 - cy, dz = z * 16 - cz;
        if (dy < -4) continue;                                    /* only the dome */
        int d = (int)isqrt((uint32_t)(dx * dx + dy * dy * 2 + dz * dz));
        int e = iabs(d - r);
        if (e < 12) fb_add(x, y, z, RGB((uint8_t)(150 - e * 10), (uint8_t)(40 - e * 3), (uint8_t)(220 - e * 15)));
    }
    for (int t = 0; t < 4; t++) {
        uint8_t a = (uint8_t)(t * 64 + 32);
        int tx = cx + isin(a) * 18 / 127, tz = cz + icos(a) * 18 / 127;
        for (int k = 1; k < 6; k++) {
            int sw = isin((uint8_t)(f * 5 + k * 30 + t * 50)) * k / 60;
            fb_dot(tx + sw, cy - k * 12, tz - sw, RGB((uint8_t)(90 - k * 12), (uint8_t)(20 + k * 6), (uint8_t)(150 - k * 15)));
        }
    }
    fb_show();
}
