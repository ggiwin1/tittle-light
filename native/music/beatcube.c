/* Beat Cube (after "Cube 1" in organisciak/cube-light, MIT): a wire-frame cube tumbles in the middle of the cube,
 * kicking outwards on every beat and breathing with the music. */
#include "../fx.h"
#include "../audio.h"
const uint32_t preset_timer = 2;
static uint32_t ra, rb;
static uint8_t hue0, kick;
static const int8_t E[12][2] = {{0, 1}, {2, 3}, {4, 5}, {6, 7}, {0, 2}, {1, 3}, {4, 6}, {5, 7}, {0, 4}, {1, 5}, {2, 6}, {3, 7}};
void preset_init(void) { ra = 0; rb = 0; fb_clear(); }
void preset_tick(uint32_t f)
{
    audio_update();
    ra += 9 + au_level / 32;
    rb += 7;
    if ((f & 3) == 0) hue0++;
    kick = (uint8_t)(au_beat > kick ? au_beat : kick > 20 ? kick - 20 : 0);
    int s = 30 + au_level * 10 / 255 + kick * 22 / 255;        /* half size, 1/16 voxel */
    int ca = icos((uint8_t)(ra >> 3)), sa = isin((uint8_t)(ra >> 3)), cb = icos((uint8_t)(rb >> 3)), sb = isin((uint8_t)(rb >> 3));
    int px[8], py[8], pz[8];
    for (int i = 0; i < 8; i++) {
        int x = (i & 1) ? s : -s, y = (i & 2) ? s : -s, z = (i & 4) ? s : -s;
        int x1 = (x * ca - z * sa) / 127, z1 = (x * sa + z * ca) / 127;
        int y1 = (y * cb - z1 * sb) / 127, z2 = (y * sb + z1 * cb) / 127;
        px[i] = x1 + 56; py[i] = y1 + 56; pz[i] = z2 + 56;
    }
    fb_fade(90);
    uint32_t col = hsv(hue0, 210, (uint8_t)(170 + kick / 3));
    for (int e = 0; e < 12; e++) {
        int a = E[e][0], b = E[e][1];
        fb_line(px[a], py[a], pz[a], px[b], py[b], pz[b], col);
    }
    fb_show();
}
