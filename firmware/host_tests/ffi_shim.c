/**
 * 供上位机 pytest 交叉验证用的导出接口：把固件的 Modbus 协议层编译成 DLL，
 * 与 Python 模拟器（host/tempmon/slave_model.py）逐帧比对应答，确保两者行为一致。
 */
#include <string.h>
#include "app.h"
#include "params.h"
#include "regmap.h"
#include "modbus_slave.h"

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

app_state_t g_app;

EXPORT void shim_reset(void)
{
    params_set_defaults(&g_params);
    memset(&g_bind, 0, sizeof(g_bind));
    memset(&g_app, 0, sizeof(g_app));
    g_regmap_events = 0;
}

/* 模拟"恢复默认并重启"：参数恢复默认、消音清除、事件清零，绑定表保留（与 main.c 一致） */
EXPORT void shim_restore(void)
{
    params_set_defaults(&g_params);
    g_app.buzzer_muted = false;
    g_regmap_events = 0;
}

EXPORT void shim_clear_events(void) { g_regmap_events = 0; }

EXPORT void shim_set_channel(int ch, int16_t temp, uint16_t status)
{
    g_app.temp[ch] = temp;
    g_app.status[ch] = status;
}

EXPORT void shim_set_scan(uint16_t n) { g_app.scan_count = n; }

/* DS18B20 版新增的运行状态 */
EXPORT void shim_set_bus(uint16_t s) { g_app.bus_status = s; }
EXPORT void shim_set_reason(int ch, uint8_t r) { g_app.reason[ch] = r; }
EXPORT void shim_set_scan_result(uint16_t seq, uint16_t info) { g_app.scan_seq = seq; g_app.scan_info = info; }
EXPORT void shim_set_scan_entry(int i, const uint8_t *rom, int16_t temp)
{
    memcpy(g_app.scan_rom[i], rom, 8);
    g_app.scan_temp[i] = temp;
}

EXPORT size_t shim_process(const uint8_t *req, size_t len, uint8_t addr, uint8_t *resp)
{
    return mb_slave_process(req, len, addr, resp);
}

/* 读出全部保持寄存器（0~60，含绑定表），用于比对参数状态 */
EXPORT void shim_holding(uint16_t *out)
{
    regmap_read_holding(0, HR_COUNT, out);
}

EXPORT uint32_t shim_events(void) { return g_regmap_events; }
