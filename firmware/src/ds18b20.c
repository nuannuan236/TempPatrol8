/**
 * @file ds18b20.c
 * @brief DS18B20 驱动：暂存器校验（纯逻辑）与总线操作（经 onewire 协议层）
 */
#include "ds18b20.h"
#include "mb_crc.h"
#include "app.h"
#include "config.h"

int16_t ds_raw_to_centi(int16_t raw)
{
    int32_t v = (int32_t)raw * 25;          /* raw × 6.25 = raw × 25 / 4 */
    v = (v >= 0) ? (v + 2) / 4 : (v - 2) / 4;
    return (int16_t)v;
}

uint8_t ds_check_scratchpad(const uint8_t sp[9], bool marker_trusted, bool prev_valid, int16_t prev_centi,
                            int16_t *centi, bool *need_config, bool *marker_out)
{
    bool all_ff = true, all_00 = true;
    for (int i = 0; i < 9; i++) {
        if (sp[i] != 0xFFu) all_ff = false;
        if (sp[i] != 0x00u) all_00 = false;
    }
    *need_config = false;
    *marker_out = false;
    /* 全 FF：Match ROM 后没有器件应答（探头掉线）；全 00：有器件一直拉低（CRC 也会"通过"，必须单独排除） */
    if (all_ff || all_00) return RSN_NO_RESPONSE;
    if (ow_crc8(sp, 8) != sp[8]) return RSN_CRC;

    uint8_t cfg = sp[4];
    bool marker = (sp[2] == DS_MARK_TH && sp[3] == DS_MARK_TL);
    *marker_out = marker;
    *need_config = !marker || (cfg & 0x60u) != 0x60u;

    int16_t raw = (int16_t)((uint16_t)sp[1] << 8 | sp[0]);
    switch ((cfg >> 5) & 3u) {              /* 低分辨率时清掉无定义的低位 */
    case 0: raw = (int16_t)(raw & ~7); break;
    case 1: raw = (int16_t)(raw & ~3); break;
    case 2: raw = (int16_t)(raw & ~1); break;
    default: break;
    }
    if (raw < DS_RAW_MIN || raw > DS_RAW_MAX) return RSN_RANGE;

    int16_t t = ds_raw_to_centi(raw);
    if (!marker) {
        if (marker_trusted) {
            /* 这个探头能保存标记，标记丢失 = 自上次配置以来复位过。读数可能是上电值
             * （原厂为 85 °C，有的仿品为 25 °C），无论数值是多少都丢弃 */
            return RSN_POR85;
        }
        if (raw == DS_RAW_POR) {
            /* 不能保存标记的探头（部分仿品）：退回到"85.00 °C 且与上次有效值相差 ≥ 5 °C 才丢弃" */
            int32_t d = (int32_t)t - prev_centi;
            if (d < 0) d = -d;
            if (!prev_valid || d >= POR_JUMP_LIMIT) return RSN_POR85;
        }
    }
    *centi = t;
    return RSN_OK;
}

ow_status_t ds_convert_all(void)
{
    ow_status_t st = ow_select(NULL);
    if (st == OW_OK) ow_write_byte(DS_CMD_CONVERT_T);
    return st;
}

bool ds_conversion_done(void)
{
    return ow_hw_read_bit() != 0u;
}

ow_status_t ds_read_scratchpad(const uint8_t rom[8], uint8_t sp[9])
{
    ow_status_t st = ow_select(rom);
    if (st != OW_OK) return st;
    ow_write_byte(DS_CMD_READ_SP);
    for (int i = 0; i < 9; i++) sp[i] = ow_read_byte();
    return OW_OK;
}

ow_status_t ds_configure(const uint8_t rom[8])
{
    ow_status_t st = ow_select(rom);
    if (st != OW_OK) return st;
    ow_write_byte(DS_CMD_WRITE_SP);
    ow_write_byte(DS_MARK_TH);
    ow_write_byte(DS_MARK_TL);
    ow_write_byte(DS_CFG_12BIT);
    return OW_OK;
}
