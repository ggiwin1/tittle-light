/* Floor Waves (after "Floor Waves" and "Wavy base" in organisciak/cube-light, MIT): a rippling sheet of light near
 * the floor. Loud music makes the waves taller, the bass sends rings out from the middle and every beat throws up
 * a bump in the centre. The sheet slowly turns. */
#include "../fx.h"
#include "../audio.h"
const uint32_t preset_timer = 2;
static uint32_t wt, rot;
static uint8_t bass_s, beat_s, hue0;
static uint8_t rdist[64];
void preset_init(void)
{
    wt = 0; rot = 0;
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            int dx = x * 16 - 56, dz = z * 16 - 56;
            rdist[x * 8 + z] = (uint8_t)isqrt((uint32_t)(dx * dx + dz * dz));
        }
}
void preset_tick(uint32_t f)
{
    audio_update();
    bass_s = (uint8_t)((bass_s * 3 + au_smooth[0]) / 4);
    beat_s = (uint8_t)((beat_s + au_beat) / 2);
    wt += 2 + au_level / 64;                                    /* wave travel, 1/256 turn steps */
    rot += 1 + au_beat / 128;
    if ((f & 15) == 0) hue0++;
    int cr = icos((uint8_t)(rot >> 3)), sr = isin((uint8_t)(rot >> 3));
    int amp = 14 + au_level * 40 / 255;                         /* wave height, 1/16 voxel */
    for (int x = 0; x < 8; x++)
        for (int z = 0; z < 8; z++) {
            int a0 = x * 2 - 7, b0 = z * 2 - 7;                 /* half voxels from the middle */
            int da = (a0 * cr - b0 * sr) / 127, db = (a0 * sr + b0 * cr) / 127;
            int r = rdist[x * 8 + z];
            int w = isin((uint8_t)(da * 12 + (wt >> 1))) * 70 + isin((uint8_t)(db * 12 - (wt * 2 / 5))) * 70;
            w += icos((uint8_t)(r * 7 / 4 - wt)) * bass_s * 160 / 255;
            w = w / 127 * amp / 128;
            int bump = beat_s * (112 - r) / 112;                   /* centre bump on the beat */
            if (bump < 0) bump = 0;
            int surf = 30 + w + bump * 40 / 255;                    /* height of the sheet, 1/16 voxel */
            for (int y = 0; y < 8; y++) {
                int d = y * 16 - surf;
                if (d < 0) d = -d;
                uint32_t c = 0;
                if (d < 18) c = hsv((uint8_t)(hue0 + 150 - y * 16), 230, (uint8_t)((18 - d) * 13));
                else if (y < surf / 16) c = hsv((uint8_t)(hue0 + 150), 255, 10);   /* faint water below */
                cube.set(x, y, z, c);
            }
        }
}
