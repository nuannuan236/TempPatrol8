#include <string.h>
#include "regmap.h"
#include "params.h"
#include "app.h"

volatile uint32_t g_regmap_events;

static bool range_ok(uint16_t addr, uint16_t qty, uint16_t count)
{
    return qty >= 1 && (uint32_t)addr + qty <= count;
}

/* ROM 码的第 k 个寄存器（k = 0..3）：高字节 = rom[2k]，低字节 = rom[2k+1] */
static uint16_t rom_reg(const uint8_t rom[8], unsigned k)
{
    return (uint16_t)((uint16_t)rom[2 * k] << 8 | rom[2 * k + 1]);
}

uint8_t regmap_read_input(uint16_t addr, uint16_t qty, uint16_t *out)
{
    if (!range_ok(addr, qty, IR_COUNT)) return MB_EX_ILLEGAL_ADDRESS;
    uint16_t alarm_map = 0, fault_map = 0;
    for (int i = 0; i < CH_NUM; i++) {
        if (g_app.status[i] & (ST_HIGH | ST_LOW)) alarm_map |= (uint16_t)(1u << i);
        if (g_app.status[i] & ST_FAULT) fault_map |= (uint16_t)(1u << i);
    }
    for (uint16_t k = 0; k < qty; k++) {
        uint16_t a = (uint16_t)(addr + k), v = 0;
        if (a < IR_STATUS_BASE)          v = (uint16_t)g_app.temp[a - IR_TEMP_BASE];
        else if (a < IR_ALARM_MAP)       v = g_app.status[a - IR_STATUS_BASE];
        else if (a == IR_ALARM_MAP)      v = alarm_map;
        else if (a == IR_FAULT_MAP)      v = fault_map;
        else if (a == IR_FW_VERSION)     v = FW_VERSION;
        else if (a == IR_SCAN_COUNT)     v = g_app.scan_count;
        else if (a == IR_BUS_STATUS)     v = g_app.bus_status;
        else if (a < IR_SCAN_SEQ)        v = g_app.reason[a - IR_REASON_BASE];
        else if (a == IR_SCAN_SEQ)       v = g_app.scan_seq;
        else if (a == IR_SCAN_INFO)      v = g_app.scan_info;
        else if (a < IR_SCAN_TEMP_BASE) {
            unsigned i = (unsigned)(a - IR_SCAN_ROM_BASE);
            v = rom_reg(g_app.scan_rom[i / ROM_REGS], i % ROM_REGS);
        } else                           v = (uint16_t)g_app.scan_temp[a - IR_SCAN_TEMP_BASE];
        out[k] = v;
    }
    return MB_EX_NONE;
}

uint8_t regmap_read_holding(uint16_t addr, uint16_t qty, uint16_t *out)
{
    if (!range_ok(addr, qty, HR_COUNT)) return MB_EX_ILLEGAL_ADDRESS;
    for (uint16_t k = 0; k < qty; k++) {
        uint16_t a = (uint16_t)(addr + k), v = 0;
        if (a < HR_LOW_BASE)           v = (uint16_t)g_params.high[a - HR_HIGH_BASE];
        else if (a < HR_EN_BASE)       v = (uint16_t)g_params.low[a - HR_LOW_BASE];
        else if (a < HR_HYST)          v = (g_params.enable_mask >> (a - HR_EN_BASE)) & 1u;
        else if (a == HR_HYST)         v = g_params.hyst;
        else if (a == HR_SLAVE_ADDR)   v = g_params.slave_addr;
        else if (a == HR_BAUD)         v = g_params.baud_code;
        else if (a == HR_MUTE)         v = g_app.buzzer_muted ? 1u : 0u;
        else if (a == HR_COMMAND)      v = 0;   /* 命令寄存器读出为 0 */
        else {
            unsigned i = (unsigned)(a - HR_BIND_BASE);
            v = rom_reg(g_bind.rom[i / ROM_REGS], i % ROM_REGS);
        }
        out[k] = v;
    }
    return MB_EX_NONE;
}

uint8_t regmap_write_holding(uint16_t addr, uint16_t qty, const uint16_t *vals)
{
    if (!range_ok(addr, qty, HR_COUNT)) return MB_EX_ILLEGAL_ADDRESS;

    params_t p = g_params;
    bind_t b = g_bind;
    int mute = -1;
    bool restore = false, scan = false;

    for (uint16_t k = 0; k < qty; k++) {
        uint16_t a = (uint16_t)(addr + k), v = vals[k];
        if (a < HR_LOW_BASE) {
            p.high[a - HR_HIGH_BASE] = (int16_t)v;
        } else if (a < HR_EN_BASE) {
            p.low[a - HR_LOW_BASE] = (int16_t)v;
        } else if (a < HR_HYST) {
            if (v > 1u) return MB_EX_ILLEGAL_VALUE;
            uint16_t bit = (uint16_t)(1u << (a - HR_EN_BASE));
            p.enable_mask = v ? (uint16_t)(p.enable_mask | bit) : (uint16_t)(p.enable_mask & ~bit);
        } else if (a == HR_HYST) {
            p.hyst = v;
        } else if (a == HR_SLAVE_ADDR) {
            if (v < 1u || v > 247u) return MB_EX_ILLEGAL_VALUE;
            p.slave_addr = (uint8_t)v;
        } else if (a == HR_BAUD) {
            if (params_baud_from_code((uint8_t)v) == 0 || v > 0xFFu) return MB_EX_ILLEGAL_VALUE;
            p.baud_code = (uint8_t)v;
        } else if (a == HR_MUTE) {
            if (v > 1u) return MB_EX_ILLEGAL_VALUE;
            mute = (int)v;
        } else if (a == HR_COMMAND) {
            if (v == CMD_RESTORE_DEFAULTS) restore = true;
            else if (v == CMD_SCAN_BUS) scan = true;
            else if (v == CMD_CLEAR_BIND) memset(&b, 0, sizeof(b));
            else return MB_EX_ILLEGAL_VALUE;
        } else {
            unsigned i = (unsigned)(a - HR_BIND_BASE);
            uint8_t *rom = b.rom[i / ROM_REGS];
            unsigned j = (i % ROM_REGS) * 2u;
            rom[j] = (uint8_t)(v >> 8);
            rom[j + 1] = (uint8_t)(v & 0xFFu);
        }
    }
    /* 上下限范围、下限 < 上限、回差范围；绑定表 ROM 合法且不重复 —— 整体校验 */
    if (!params_valid(&p) || !bind_valid(&b)) return MB_EX_ILLEGAL_VALUE;

    bool changed = memcmp(&p, &g_params, sizeof(p)) != 0 || memcmp(&b, &g_bind, sizeof(b)) != 0;

    g_params = p;
    g_bind = b;
    if (changed) g_regmap_events |= EV_PARAMS_CHANGED;
    if (mute >= 0) g_app.buzzer_muted = (mute == 1);
    if (restore) g_regmap_events |= EV_RESTORE_DEFAULTS;
    if (scan) g_regmap_events |= EV_SCAN_REQUEST;
    return MB_EX_NONE;
}
