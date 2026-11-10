#include <string.h>
#include "ow_sim.h"
#include "onewire.h"
#include "mb_crc.h"

enum { S_IDLE, S_ROM, S_MATCH, S_SEARCH, S_FUNC, S_READSP, S_WRSP, S_CONV };

simdev_t g_sim[SIM_MAX];
int      g_sim_n;
bool     g_sim_short;
uint64_t g_sim_us;
uint64_t g_sim_last_convert_us;

void sim_clear(void)
{
    memset(g_sim, 0, sizeof(g_sim));
    g_sim_n = 0;
    g_sim_short = false;
}

void sim_make_rom(uint8_t rom[8], uint32_t seed)
{
    uint32_t x = seed * 2654435761u + 12345u;
    rom[0] = 0x28;
    for (int i = 1; i < 7; i++) {
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        rom[i] = (uint8_t)x;
    }
    rom[7] = ow_crc8(rom, 7);
}

static void sp_crc(simdev_t *d) { d->sp[8] = ow_crc8(d->sp, 8); }

void sim_power_on(simdev_t *d)
{
    const uint8_t init[8] = {(uint8_t)d->por_raw, (uint8_t)((uint16_t)d->por_raw >> 8),
                             d->ee_th, d->ee_tl, d->ee_cfg, 0xFF, 0x0C, 0x10};
    memcpy(d->sp, init, 8);
    sp_crc(d);
    d->st = S_IDLE;
}

simdev_t *sim_add(uint32_t seed, int16_t temp_raw)
{
    simdev_t *d = &g_sim[g_sim_n++];
    memset(d, 0, sizeof(*d));
    d->present = true;
    sim_make_rom(d->rom, seed);
    d->ee_th = 0x4B; d->ee_tl = 0x46; d->ee_cfg = 0x7F;   /* 常见出厂值 */
    d->temp_raw = temp_raw;
    d->conv_ms = 600;
    d->por_raw = 0x0550;
    sim_power_on(d);
    return d;
}

static int rom_bit(const simdev_t *d, int n) { return (d->rom[n / 8] >> (n % 8)) & 1; }

static void do_convert(simdev_t *d)
{
    int16_t raw = d->temp_raw;
    switch ((d->sp[4] >> 5) & 3) {
    case 0: raw = (int16_t)(raw & ~7); break;
    case 1: raw = (int16_t)(raw & ~3); break;
    case 2: raw = (int16_t)(raw & ~1); break;
    default: break;
    }
    d->sp[0] = (uint8_t)raw;
    d->sp[1] = (uint8_t)((uint16_t)raw >> 8);
    sp_crc(d);
    d->conv_start_us = g_sim_us;
    g_sim_last_convert_us = g_sim_us;
    d->conv_count++;
    d->st = S_CONV;
    if (d->por_on_convert) { sim_power_on(d); d->por_on_convert = false; }
}

static void dev_write(simdev_t *d, int bit)
{
    switch (d->st) {
    case S_ROM:
    case S_FUNC:
        d->acc |= (uint8_t)(bit << d->nb);
        if (++d->nb < 8) return;
        {
            uint8_t cmd = d->acc;
            d->acc = 0; d->nb = 0;
            if (d->st == S_ROM) {
                if (cmd == 0xCC) d->st = S_FUNC;
                else if (cmd == 0x55) { d->st = S_MATCH; d->idx = 0; d->match = true; }
                else if (cmd == 0xF0) { d->st = S_SEARCH; d->sbit = 0; d->sphase = 0; }
                else d->st = S_IDLE;
            } else {
                if (cmd == 0x44) do_convert(d);
                else if (cmd == 0xBE) { d->st = S_READSP; d->idx = 0; }
                else if (cmd == 0x4E) { d->st = S_WRSP; d->idx = 0; }
                else d->st = S_IDLE;
            }
        }
        return;
    case S_MATCH:
        if (bit != rom_bit(d, d->idx)) d->match = false;
        if (++d->idx == 64) d->st = d->match ? S_FUNC : S_IDLE;
        return;
    case S_SEARCH:
        if (d->sphase != 2 || bit != rom_bit(d, d->sbit)) { d->st = S_IDLE; return; }
        d->sphase = 0;
        if (++d->sbit == 64) d->st = S_IDLE;
        return;
    case S_WRSP: {
        uint8_t *b = &d->sp[2 + d->idx / 8];
        if (d->ignore_th_tl && d->idx < 16) b = &d->acc;        /* TH/TL 写入被丢弃 */
        if (bit) *b |= (uint8_t)(1u << (d->idx % 8)); else *b &= (uint8_t)~(1u << (d->idx % 8));
        if (++d->idx == 24) { sp_crc(d); d->st = S_IDLE; d->acc = 0; }
        return;
    }
    default:
        return;
    }
}

static int dev_read(simdev_t *d)
{
    switch (d->st) {
    case S_SEARCH:
        if (d->sphase == 0) { d->sphase = 1; return rom_bit(d, d->sbit); }
        if (d->sphase == 1) { d->sphase = 2; return !rom_bit(d, d->sbit); }
        return 1;
    case S_READSP: {
        uint8_t byte = d->sp[d->idx / 8];
        if (d->corrupt && d->idx / 8 == 0) byte ^= 1u;
        int b = (byte >> (d->idx % 8)) & 1;
        if (++d->idx == 72) d->st = S_IDLE;
        return b;
    }
    case S_CONV:
        return (g_sim_us - d->conv_start_us) >= (uint64_t)d->conv_ms * 1000u;
    default:
        return 1;
    }
}

/* ---------- 替换 onewire_hw.c ---------- */

void ow_hw_init(void) {}

ow_status_t ow_hw_reset(void)
{
    g_sim_us += 1000;
    if (g_sim_short) return OW_SHORT;
    bool any = false;
    for (int i = 0; i < g_sim_n; i++) {
        simdev_t *d = &g_sim[i];
        if (!d->present) continue;
        /* 复位会中断读时隙查询，但不会中断正在进行的转换：转换结束时间不变 */
        d->st = S_ROM; d->nb = 0; d->acc = 0;
        any = true;
    }
    return any ? OW_OK : OW_NO_PRESENCE;
}

void ow_hw_write_bit(uint8_t bit)
{
    g_sim_us += 70;
    if (g_sim_short) return;
    for (int i = 0; i < g_sim_n; i++) {
        if (g_sim[i].present) dev_write(&g_sim[i], bit);
    }
}

uint8_t ow_hw_read_bit(void)
{
    g_sim_us += 70;
    if (g_sim_short) return 0;
    int v = 1;
    for (int i = 0; i < g_sim_n; i++) {
        if (g_sim[i].present) v &= dev_read(&g_sim[i]);
    }
    return (uint8_t)v;
}
