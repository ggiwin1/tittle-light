/* Beat Rings (after "Ripple 1" in organisciak/cube-light, MIT): every beat sends a glowing sphere out from the
 * centre of the cube; its colour comes from the mix of bass, middle and treble at that moment. */
#include "../fx.h"
#include "../audio.h"
const uint32_t preset_timer = 2;
#define RINGS 8
static uint8_t dist[512];                /* distance from the centre, 1/16 voxel */
static int16_t rad[RINGS];
static uint8_t age[RINGS], hue[RINGS], power[RINGS], alive[RINGS];
static uint8_t quiet, last_level, drift;
static void spawn(uint8_t h, uint8_t p)
{
    for (int i = 0; i < RINGS; i++)
        if (!alive[i]) { alive[i] = 1; rad[i] = 0; age[i] = 0; hue[i] = h; power[i] = p; return; }
}
void preset_init(void)
{
    for (int x = 0; x < 8; x++)
        for (int y = 0; y < 8; y++)
            for (int z = 0; z < 8; z++) {
                int dx = x * 16 - 56, dy = y * 16 - 56, dz = z * 16 - 56;
                dist[x * 64 + y * 8 + z] = (uint8_t)isqrt((uint32_t)(dx * dx + dy * dy + dz * dz));
            }
    for (int i = 0; i < RINGS; i++) alive[i] = 0;
}
void preset_tick(uint32_t f)
{
    audio_update();
    drift++;
    int rising = au_level > last_level + 40;
    last_level = au_level;
    if (au_onset || rising) {
        int bass = au_band[0] + au_band[1], mid = au_band[3] + au_band[4], treble = au_band[6] + au_band[7];
        int pos = (mid * 128 + treble * 255) / (bass + mid + treble + 1);
        spawn((uint8_t)(pos + (drift >> 3)), (uint8_t)(180 + au_level / 4));
        quiet = 0;
    } else if (++quiet > 70) {                                 /* quiet room: a slow dim ring now and then */
        spawn((uint8_t)(drift + 128), 70);
        quiet = 0;
    }
    fb_clear();
    (void)f;
    for (int i = 0; i < RINGS; i++) {
        if (!alive[i]) continue;
        age[i]++;
        rad[i] = (int16_t)(rad[i] + 5 + au_level / 64);       /* about 9 voxels a second */
        if (age[i] > 63 || rad[i] > 112) { alive[i] = 0; continue; }
        int life = power[i] * (63 - age[i]) / 63;
        uint32_t base = hsv(hue[i], 240, (uint8_t)life);
        for (int v = 0; v < 512; v++) {
            int d = dist[v] - rad[i];
            if (d < 0) d = -d;
            if (d >= 13) continue;
            uint32_t c = dim(base, (uint8_t)((13 - d) * 255 / 13));
            int x = v >> 6, y = (v >> 3) & 7, z = v & 7;
            uint32_t o = fb_get(x, y, z);
            uint32_t m = RGB((c & 255) > (o & 255) ? c & 255 : o & 255,
                             ((c >> 8) & 255) > ((o >> 8) & 255) ? (c >> 8) & 255 : (o >> 8) & 255,
                             ((c >> 16) & 255) > ((o >> 16) & 255) ? (c >> 16) & 255 : (o >> 16) & 255);
            fb_put(x, y, z, m);
        }
    }
    fb_show();
}
