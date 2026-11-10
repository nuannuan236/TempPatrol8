/**
 * @file onewire.c
 * @brief 1-Wire 协议层（与硬件无关，时隙由 ow_hw_* 提供）
 */
#include <string.h>
#include "onewire.h"
#include "mb_crc.h"

void ow_write_byte(uint8_t b)
{
    for (int i = 0; i < 8; i++) {           /* 低位先发 */
        ow_hw_write_bit(b & 1u);
        b >>= 1;
    }
}

uint8_t ow_read_byte(void)
{
    uint8_t b = 0;
    for (int i = 0; i < 8; i++) {
        if (ow_hw_read_bit()) b |= (uint8_t)(1u << i);
    }
    return b;
}

ow_status_t ow_select(const uint8_t rom[8])
{
    ow_status_t st = ow_hw_reset();
    if (st != OW_OK) return st;
    if (rom == NULL) {
        ow_write_byte(OW_CMD_SKIP_ROM);
    } else {
        ow_write_byte(OW_CMD_MATCH_ROM);
        for (int i = 0; i < 8; i++) ow_write_byte(rom[i]);
    }
    return OW_OK;
}

void ow_search_begin(ow_search_t *s)
{
    memset(s, 0, sizeof(*s));
}

int ow_search_next(ow_search_t *s, uint8_t rom_out[8])
{
    if (s->last_device) return 0;

    s->bus = ow_hw_reset();
    if (s->bus == OW_NO_PRESENCE) { s->last_device = true; return 0; }
    if (s->bus != OW_OK) { s->last_device = true; return -1; }

    ow_write_byte(OW_CMD_SEARCH_ROM);
    int last_zero = 0;
    for (int n = 1; n <= 64; n++) {         /* n：ROM 位序号，1 起 */
        uint8_t id_bit  = ow_hw_read_bit();
        uint8_t cmp_bit = ow_hw_read_bit();
        uint8_t *byte = &s->rom[(n - 1) / 8];
        uint8_t mask = (uint8_t)(1u << ((n - 1) % 8));
        uint8_t dir;

        if (id_bit && cmp_bit) {            /* 没有器件应答：搜索中途器件被拔掉 */
            s->last_device = true;
            return -1;
        }
        if (id_bit != cmp_bit) {
            dir = id_bit;                   /* 所有剩余器件这一位相同 */
        } else {                            /* 冲突：两种取值都有 */
            if (n < s->last_discrepancy) dir = (*byte & mask) ? 1u : 0u;
            else dir = (n == s->last_discrepancy) ? 1u : 0u;
            if (dir == 0) last_zero = n;
        }
        if (dir) *byte |= mask; else *byte &= (uint8_t)~mask;
        ow_hw_write_bit(dir);
    }
    s->last_discrepancy = last_zero;
    if (last_zero == 0) s->last_device = true;

    if (ow_crc8(s->rom, 7) != s->rom[7]) {  /* 干扰导致读错位 */
        s->last_device = true;
        return -1;
    }
    memcpy(rom_out, s->rom, 8);
    return 1;
}
