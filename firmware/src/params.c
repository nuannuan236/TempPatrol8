/**
 * @file params.c
 * @brief 参数默认值、合法性检查与 Flash 存储
 *
 * Flash 记录格式（写在 PARAM_FLASH_ADDR 页首，半字对齐）：
 *   magic(4) | version(2) | size(2) | params_t | bind_t | crc16(2)
 * 读取时 magic、version、size、CRC 任一不符即视为无效，载入默认值、绑定表清空。
 * 版本 2 = DS18B20 版（增加绑定表）；TMP117 版（版本 1）的记录会被视为无效。
 */
#include <string.h>
#include "params.h"
#include "mb_crc.h"

#define DS18B20_FAMILY  0x28    /* 与 ds18b20.h 的 DS_FAMILY_CODE 相同；这里不引用驱动头文件，协议层保持独立 */

#ifndef UNIT_TEST
#include "stm32f1xx_hal.h"
#endif

#define PARAM_MAGIC     0x31385054u   /* "TP81" */
#define PARAM_VERSION   2u

typedef struct {
    uint32_t magic;
    uint16_t version;
    uint16_t size;
    params_t p;
    bind_t   b;
    uint16_t crc;
} param_record_t;

params_t g_params;
bind_t   g_bind;

void params_set_defaults(params_t *p)
{
    memset(p, 0, sizeof(*p));
    for (int i = 0; i < CH_NUM; i++) {
        p->high[i] = DEF_HIGH_LIMIT;
        p->low[i]  = DEF_LOW_LIMIT;
    }
    p->enable_mask = (uint16_t)((1u << CH_NUM) - 1u);
    p->hyst        = DEF_HYST;
    p->slave_addr  = DEF_SLAVE_ADDR;
    p->baud_code   = DEF_BAUD_CODE;
}

uint32_t params_baud_from_code(uint8_t code)
{
    static const uint32_t table[] = {9600u, 19200u, 38400u, 57600u, 115200u};
    return code < sizeof(table) / sizeof(table[0]) ? table[code] : 0u;
}

bool params_valid(const params_t *p)
{
    for (int i = 0; i < CH_NUM; i++) {
        if (p->high[i] < TEMP_LIMIT_MIN || p->high[i] > TEMP_LIMIT_MAX) return false;
        if (p->low[i]  < TEMP_LIMIT_MIN || p->low[i]  > TEMP_LIMIT_MAX) return false;
        if (p->low[i] >= p->high[i]) return false;
    }
    if (p->enable_mask >> CH_NUM) return false;
    if (p->hyst > HYST_MAX) return false;
    if (p->slave_addr < 1 || p->slave_addr > 247) return false;
    if (params_baud_from_code(p->baud_code) == 0) return false;
    return true;
}

bool bind_rom_empty(const uint8_t rom[8])
{
    for (int i = 0; i < 8; i++) if (rom[i]) return false;
    return true;
}

bool bind_rom_valid(const uint8_t rom[8])
{
    if (bind_rom_empty(rom)) return true;
    return rom[0] == DS18B20_FAMILY && ow_crc8(rom, 7) == rom[7];
}

bool bind_valid(const bind_t *b)
{
    for (int i = 0; i < CH_NUM; i++) {
        if (!bind_rom_valid(b->rom[i])) return false;
        if (bind_rom_empty(b->rom[i])) continue;
        for (int j = 0; j < i; j++) {
            if (memcmp(b->rom[i], b->rom[j], 8) == 0) return false;   /* 同一探头不能绑两个工位 */
        }
    }
    return true;
}

#ifndef UNIT_TEST

static uint16_t record_crc(const param_record_t *r)
{
    return mb_crc16((const uint8_t *)r, offsetof(param_record_t, crc));
}

bool params_load(void)
{
    param_record_t r;
    memcpy(&r, (const void *)PARAM_FLASH_ADDR, sizeof(r));
    if (r.magic == PARAM_MAGIC && r.version == PARAM_VERSION &&
        r.size == sizeof(params_t) + sizeof(bind_t) && r.crc == record_crc(&r) &&
        params_valid(&r.p) && bind_valid(&r.b)) {
        g_params = r.p;
        g_bind = r.b;
        return true;
    }
    params_set_defaults(&g_params);
    memset(&g_bind, 0, sizeof(g_bind));
    return false;
}

bool params_save(void)
{
    param_record_t r;
    memset(&r, 0xFF, sizeof(r));
    r.magic   = PARAM_MAGIC;
    r.version = PARAM_VERSION;
    r.size    = sizeof(params_t) + sizeof(bind_t);
    r.p       = g_params;
    r.b       = g_bind;
    r.crc     = record_crc(&r);

    FLASH_EraseInitTypeDef erase = {
        .TypeErase   = FLASH_TYPEERASE_PAGES,
        .PageAddress = PARAM_FLASH_ADDR,
        .NbPages     = 1,
    };
    uint32_t page_err = 0;
    bool ok = true;

    HAL_FLASH_Unlock();
    if (HAL_FLASHEx_Erase(&erase, &page_err) != HAL_OK) {
        ok = false;
    } else {
        const uint16_t *src = (const uint16_t *)&r;
        size_t n = (sizeof(r) + 1u) / 2u;
        for (size_t i = 0; i < n && ok; i++) {
            if (HAL_FLASH_Program(FLASH_TYPEPROGRAM_HALFWORD, PARAM_FLASH_ADDR + i * 2u, src[i]) != HAL_OK) {
                ok = false;
            }
        }
    }
    HAL_FLASH_Lock();

    return ok && memcmp((const void *)PARAM_FLASH_ADDR, &r, sizeof(r)) == 0;
}

#endif /* UNIT_TEST */
