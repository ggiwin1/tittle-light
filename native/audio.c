#include "audio.h"
extern uint32_t fw_state[32];

uint8_t au_band[8], au_smooth[8], au_level, au_beat, au_onset;
static uint16_t peak = 200;
static uint8_t hist[96];
static uint8_t hist_n, hist_head, last_bass, since_beat = 255;

void audio_update(void)
{
    const uint16_t *raw = (const uint16_t *)((const uint8_t *)fw_state + 8);
    uint16_t top = 0;
    for (int i = 0; i < 8; i++) {
        uint16_t v = raw[i];
        if (v > 2000) v = 2000;
        if (v > top) top = v;
    }
    /* automatic gain: follow the loudest band, falling back slowly (about 8 s) */
    if (top > peak) peak = top;
    else peak = (uint16_t)(peak - (peak >> 8) - 1);
    if (peak < 60) peak = 60;
    uint32_t sum = 0;
    for (int i = 0; i < 8; i++) {
        uint32_t v = raw[i] > 2000 ? 2000 : raw[i];
        uint32_t n = v * 255 / peak;
        if (n > 255) n = 255;
        au_band[i] = (uint8_t)n;
        sum += n;
        if (n > au_smooth[i]) au_smooth[i] = (uint8_t)((au_smooth[i] + 3 * n) / 4);     /* attack */
        else au_smooth[i] = (uint8_t)((au_smooth[i] * 7 + n) / 8);                       /* release */
    }
    uint32_t lvl = sum / 8;
    au_level = (uint8_t)((au_level * 3 + lvl) / 4);

    /* beat detector */
    uint8_t bass = au_band[0] > au_band[1] ? au_band[0] : au_band[1];
    uint32_t floor_sum = 0;
    int cnt = 0;
    for (int i = 5; i < hist_n; i++) {                        /* skip the newest 5 */
        floor_sum += hist[(hist_head + 96 - 1 - i) % 96];
        cnt++;
    }
    uint32_t floor_avg = cnt ? floor_sum / cnt : 255;
    au_onset = 0;
    if (since_beat < 255) since_beat++;
    if (cnt > 10 && bass * 10 > floor_avg * 13 && bass >= last_bass + 10 && bass > 26 && since_beat >= 6) {
        au_onset = 1;
        since_beat = 0;
        au_beat = 255;
    } else {
        au_beat = au_beat > 32 ? (uint8_t)(au_beat - 32) : 0;
    }
    last_bass = bass;
    hist[hist_head] = bass;
    hist_head = (uint8_t)((hist_head + 1) % 96);
    if (hist_n < 96) hist_n++;
}
