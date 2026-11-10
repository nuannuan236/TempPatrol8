/**
 * 主机端单元测试：CRC16/CRC8、DS18B20 换算与暂存器校验、带回差报警、参数与绑定表校验、
 * 寄存器映射、Modbus 从机协议层，以及在模拟 1-Wire 总线（ow_sim.c）上运行的 ROM 搜索与巡检状态机。
 * 只编译与硬件无关的源文件（-DUNIT_TEST 屏蔽 Flash 代码；onewire_hw.c 由 ow_sim.c 代替）。
 * 运行方法见 firmware/README.md。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "mb_crc.h"
#include "ds18b20.h"
#include "onewire.h"
#include "alarm.h"
#include "app.h"
#include "params.h"
#include "regmap.h"
#include "modbus_slave.h"
#include "patrol.h"
#include "ow_sim.h"

static int g_fail, g_pass;
#define CHECK(cond) do { if (cond) g_pass++; else { g_fail++; printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); } } while (0)

static size_t build(uint8_t *f, const uint8_t *body, size_t n)
{
    memcpy(f, body, n);
    uint16_t c = mb_crc16(f, n);
    f[n] = (uint8_t)(c & 0xFF);
    f[n + 1] = (uint8_t)(c >> 8);
    return n + 2;
}

static int resp_ok(const uint8_t *r, size_t n)
{
    if (n < 4) return 0;
    uint16_t c = mb_crc16(r, n - 2);
    return r[n - 2] == (c & 0xFF) && r[n - 1] == (c >> 8);
}

static void reset_state(void)
{
    params_set_defaults(&g_params);
    memset(&g_bind, 0, sizeof(g_bind));
    memset(&g_app, 0, sizeof(g_app));
    g_regmap_events = 0;
}

/* ---------------- 校验与换算 ---------------- */

static void test_crc(void)
{
    const uint8_t check[] = "123456789";
    CHECK(mb_crc16(check, 9) == 0x4B37);                 /* CRC-16/MODBUS 标准校验值 */
    const uint8_t req[] = {0x01, 0x03, 0x00, 0x00, 0x00, 0x0A};
    uint16_t c = mb_crc16(req, sizeof(req));
    CHECK((c & 0xFF) == 0xC5 && (c >> 8) == 0xCD);       /* 经典示例帧 01 03 00 00 00 0A C5 CD */
}

static void test_crc8(void)
{
    /* Maxim AN27 的 ROM 示例：02 1C B8 01 00 00 00 → CRC A2 */
    const uint8_t rom[] = {0x02, 0x1C, 0xB8, 0x01, 0x00, 0x00, 0x00};
    CHECK(ow_crc8(rom, 7) == 0xA2);
    /* DS18B20 上电后的暂存器：50 05 4B 46 7F FF 0C 10 → CRC 1C */
    const uint8_t sp[] = {0x50, 0x05, 0x4B, 0x46, 0x7F, 0xFF, 0x0C, 0x10};
    CHECK(ow_crc8(sp, 8) == 0x1C);
    CHECK(ow_crc8(rom, 0) == 0);
}

static void test_ds_conv(void)
{
    /* DS18B20 手册 Table 1 */
    CHECK(ds_raw_to_centi(0x07D0) == 12500);
    CHECK(ds_raw_to_centi(0x0550) == 8500);
    CHECK(ds_raw_to_centi(0x0191) == 2506);              /* 25.0625 → 25.06 */
    CHECK(ds_raw_to_centi(0x00A2) == 1013);              /* 10.125 → 10.13（四舍五入） */
    CHECK(ds_raw_to_centi(0x0008) == 50);
    CHECK(ds_raw_to_centi(0x0000) == 0);
    CHECK(ds_raw_to_centi((int16_t)0xFFF8) == -50);
    CHECK(ds_raw_to_centi((int16_t)0xFF5E) == -1013);    /* -10.125 → -10.13 */
    CHECK(ds_raw_to_centi((int16_t)0xFE6F) == -2506);
    CHECK(ds_raw_to_centi((int16_t)0xFC90) == -5500);
    CHECK(ds_raw_to_centi(1) == 6);                      /* 0.0625 → 0.06 */
}

static void make_sp(uint8_t sp[9], int16_t raw, uint8_t th, uint8_t tl, uint8_t cfg)
{
    uint8_t b[8] = {(uint8_t)raw, (uint8_t)((uint16_t)raw >> 8), th, tl, cfg, 0xFF, 0x0C, 0x10};
    memcpy(sp, b, 8);
    sp[8] = ow_crc8(sp, 8);
}

static void test_ds_check(void)
{
    uint8_t sp[9];
    int16_t t = 0;
    bool cfg = false, mk = false;
#define CHK(trusted, pv, prev) ds_check_scratchpad(sp, trusted, pv, prev, &t, &cfg, &mk)

    make_sp(sp, 0x0191, DS_MARK_TH, DS_MARK_TL, 0x7F);
    CHECK(CHK(true, false, 0) == RSN_OK && t == 2506 && !cfg && mk);

    memset(sp, 0xFF, 9);
    CHECK(CHK(true, false, 0) == RSN_NO_RESPONSE);     /* 探头掉线 */
    memset(sp, 0x00, 9);
    CHECK(CHK(true, false, 0) == RSN_NO_RESPONSE);     /* 全 0：CRC 也是 0，必须单独排除 */

    make_sp(sp, 0x0191, DS_MARK_TH, DS_MARK_TL, 0x7F);
    sp[0] ^= 0x01;
    CHECK(CHK(true, false, 0) == RSN_CRC);

    /* 能保存标记的探头：标记丢失 = 复位过，无论读数多少都丢弃（原厂上电 85 °C，有的仿品上电 25 °C） */
    make_sp(sp, 0x0550, 0x4B, 0x46, 0x7F);
    CHECK(CHK(true, true, 8450) == RSN_POR85 && cfg && !mk);
    make_sp(sp, 0x0190, 0x4B, 0x46, 0x7F);
    CHECK(CHK(true, true, 2500) == RSN_POR85 && cfg);  /* 25.00 °C 也丢弃 */
    /* 85 °C 但标记还在：探头没复位过，是真实读数 */
    make_sp(sp, 0x0550, DS_MARK_TH, DS_MARK_TL, 0x7F);
    CHECK(CHK(true, false, 0) == RSN_OK && t == 8500 && !cfg);

    /* 不能保存标记的探头：退回到 85 °C 规则 */
    make_sp(sp, 0x0550, 0x4B, 0x46, 0x7F);
    CHECK(CHK(false, false, 0) == RSN_POR85);           /* 没有上一次有效值 */
    CHECK(CHK(false, true, 2500) == RSN_POR85);         /* 与上次相差 60 °C */
    CHECK(CHK(false, true, 8001) == RSN_OK && t == 8500);   /* 相差 4.99 °C：接受 */
    CHECK(CHK(false, true, 8000) == RSN_POR85);         /* 相差 5.00 °C：不接受 */
    make_sp(sp, 0x0191, 0x4B, 0x46, 0x7F);
    CHECK(CHK(false, false, 0) == RSN_OK && t == 2506 && cfg);   /* 不是 85 °C：接受 */

    /* 9 位分辨率：低 3 位无定义，必须清掉；同时要求重新配置为 12 位 */
    make_sp(sp, 0x0197, DS_MARK_TH, DS_MARK_TL, 0x1F);
    CHECK(CHK(true, false, 0) == RSN_OK && t == 2500 && cfg);

    /* 超出 -55~125 °C */
    make_sp(sp, 2001, DS_MARK_TH, DS_MARK_TL, 0x7F);
    CHECK(CHK(true, false, 0) == RSN_RANGE);
    make_sp(sp, -881, DS_MARK_TH, DS_MARK_TL, 0x7F);
    CHECK(CHK(true, false, 0) == RSN_RANGE);
    make_sp(sp, -880, DS_MARK_TH, DS_MARK_TL, 0x7F);
    CHECK(CHK(true, false, 0) == RSN_OK && t == -5500);
#undef CHK
}

static void test_alarm(void)
{
    const int16_t H = 6000, L = 0; const uint16_t hy = 50;
    uint16_t s = 0;
    s = alarm_eval(s, 5999, true, true, H, L, hy); CHECK(s == 0);
    s = alarm_eval(s, 6000, true, true, H, L, hy); CHECK(s == 0);          /* 等于上限不报警 */
    s = alarm_eval(s, 6001, true, true, H, L, hy); CHECK(s == ST_HIGH);
    s = alarm_eval(s, 5960, true, true, H, L, hy); CHECK(s == ST_HIGH);    /* 回差区内保持 */
    s = alarm_eval(s, 5950, true, true, H, L, hy); CHECK(s == ST_HIGH);    /* 等于 H-回差 仍保持 */
    s = alarm_eval(s, 5949, true, true, H, L, hy); CHECK(s == 0);          /* 低于 H-回差 解除 */
    s = alarm_eval(s, -1, true, true, H, L, hy);   CHECK(s == ST_LOW);
    s = alarm_eval(s, 40, true, true, H, L, hy);   CHECK(s == ST_LOW);
    s = alarm_eval(s, 51, true, true, H, L, hy);   CHECK(s == 0);
    s = alarm_eval(ST_HIGH, 9000, true, false, H, L, hy); CHECK(s == 0);   /* 未使能不报警 */
    s = alarm_eval(ST_HIGH, 9000, false, true, H, L, hy); CHECK(s == 0);   /* 数据无效不判上下限 */
}

static void test_params(void)
{
    params_t p;
    params_set_defaults(&p);
    CHECK(params_valid(&p));
    p.low[3] = p.high[3]; CHECK(!params_valid(&p));
    params_set_defaults(&p); p.high[0] = 12501; CHECK(!params_valid(&p));    /* 上下限范围 -20~125 °C */
    params_set_defaults(&p); p.high[0] = 12500; CHECK(params_valid(&p));
    params_set_defaults(&p); p.low[0] = -2001; CHECK(!params_valid(&p));
    params_set_defaults(&p); p.low[0] = -2000; CHECK(params_valid(&p));
    params_set_defaults(&p); p.hyst = 1001; CHECK(!params_valid(&p));
    params_set_defaults(&p); p.slave_addr = 0; CHECK(!params_valid(&p));
    params_set_defaults(&p); p.baud_code = 5; CHECK(!params_valid(&p));
    CHECK(params_baud_from_code(4) == 115200);
}

static void test_bind(void)
{
    bind_t b;
    memset(&b, 0, sizeof(b));
    CHECK(bind_valid(&b));                                   /* 全部未绑定 */
    sim_make_rom(b.rom[0], 1);
    sim_make_rom(b.rom[5], 2);
    CHECK(bind_valid(&b));
    memcpy(b.rom[6], b.rom[0], 8);
    CHECK(!bind_valid(&b));                                  /* 同一探头绑两个工位 */
    memset(b.rom[6], 0, 8);
    b.rom[5][3] ^= 0x10;
    CHECK(!bind_rom_valid(b.rom[5]) && !bind_valid(&b));     /* CRC 错 */
    sim_make_rom(b.rom[5], 2);
    b.rom[5][0] = 0x10; b.rom[5][7] = ow_crc8(b.rom[5], 7);
    CHECK(!bind_rom_valid(b.rom[5]));                        /* 家族码不是 0x28（如 DS18S20） */
}

/* ---------------- Modbus 协议层与寄存器映射 ---------------- */

static void test_modbus(void)
{
    uint8_t f[MB_FRAME_MAX], r[MB_FRAME_MAX];
    size_t n, rn;

    /* FC03 读保持寄存器 0~2（默认上限 6000 = 0x1770） */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x03, 0x00, 0x00, 0x00, 0x03}, 6);
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 3 + 6 + 2 && resp_ok(r, rn) && r[1] == 0x03 && r[2] == 6 && r[3] == 0x17 && r[4] == 0x70);

    /* FC04 读输入寄存器：温度、故障值、固件版本 */
    reset_state();
    g_app.temp[0] = 2534; g_app.temp[1] = TEMP_INVALID; g_app.status[1] = ST_FAULT | ST_ENABLED;
    g_app.status[2] = ST_HIGH | ST_ENABLED;
    n = build(f, (const uint8_t[]){0x01, 0x04, 0x00, 0x00, 0x00, 0x14}, 6);
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 3 + 40 + 2 && resp_ok(r, rn));
    CHECK(r[3] == 0x09 && r[4] == 0xE6);                     /* 2534 */
    CHECK(r[5] == 0x80 && r[6] == 0x00);                     /* -32768 */
    CHECK(r[3 + 16 * 2] == 0x00 && r[4 + 16 * 2] == 0x04);   /* 报警汇总：CH3 */
    CHECK(r[3 + 17 * 2] == 0x00 && r[4 + 17 * 2] == 0x02);   /* 故障汇总：CH2 */
    CHECK(r[3 + 18 * 2] == 0x02 && r[4 + 18 * 2] == 0x00);   /* 版本 0x0200 */

    /* FC06 写 CH1 上限 = 50.00 °C，应答原样回显，并产生保存事件 */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x00, 0x13, 0x88}, 6);
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 8 && memcmp(r, f, 8) == 0 && g_params.high[0] == 5000 && (g_regmap_events & EV_PARAMS_CHANGED));

    /* FC06 写下限 >= 上限 → 异常 03，参数不变 */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x08, 0x17, 0x70}, 6);   /* 下限 = 60.00 */
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 5 && resp_ok(r, rn) && r[1] == 0x86 && r[2] == 0x03 && g_params.low[0] == 0 && g_regmap_events == 0);

    /* FC16 同时写 CH1 上下限：先下限 70.00 再上限 80.00，整体校验通过 */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x10, 0x00, 0x00, 0x00, 0x01, 0x02, 0x1F, 0x40}, 9);  /* 上限 80.00 */
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 8 && g_params.high[0] == 8000);
    n = build(f, (const uint8_t[]){0x01, 0x10, 0x00, 0x08, 0x00, 0x01, 0x02, 0x1B, 0x58}, 9);  /* 下限 70.00 */
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 8 && g_params.low[0] == 7000);

    /* FC16 跨区写：CH8 上限、CH1 下限……任一非法则全部不生效（原子性） */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x10, 0x00, 0x07, 0x00, 0x02, 0x04, 0x13, 0x88, 0x03, 0xE8}, 11); /* H8=5000, L1=1000 */
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 8 && g_params.high[7] == 5000 && g_params.low[0] == 1000);
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x10, 0x00, 0x07, 0x00, 0x02, 0x04, 0x13, 0x88, 0x17, 0x70}, 11); /* L1=6000 = H1 → 拒绝 */
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 5 && r[2] == 0x03 && g_params.high[7] == 6000 && g_params.low[0] == 0);
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x10, 0x00, 0x00, 0x00, 0x02, 0x04, 0x03, 0xE8, 0xFF, 0xFF}, 11); /* H1=1000, H2=-1 → H2<=L2 */
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 5 && r[2] == 0x03 && g_params.high[0] == 6000);

    /* 字节数与数量不符 → 异常 03 */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x10, 0x00, 0x00, 0x00, 0x02, 0x02, 0x00, 0x01}, 9);
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 5 && r[1] == 0x90 && r[2] == 0x03);

    /* 非法功能码 → 01；越界地址 → 02；数量 0 → 03 */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x05, 0x00, 0x00, 0xFF, 0x00}, 6);
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 5 && r[1] == 0x85 && r[2] == 0x01);
    n = build(f, (const uint8_t[]){0x01, 0x03, 0x00, 0x3C, 0x00, 0x02}, 6);    /* 60~61，61 越界 */
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 5 && r[1] == 0x83 && r[2] == 0x02);
    n = build(f, (const uint8_t[]){0x01, 0x03, 0x00, 0x00, 0x00, 0x3D}, 6);    /* 保持 0~60 全部 61 个 */
    CHECK(mb_slave_process(f, n, 1, r) == 3 + 122 + 2);
    n = build(f, (const uint8_t[]){0x01, 0x04, 0x00, 0x00, 0x00, 0x51}, 6);    /* 输入 0~80 全部 81 个 */
    CHECK(mb_slave_process(f, n, 1, r) == 3 + 162 + 2);
    n = build(f, (const uint8_t[]){0x01, 0x04, 0x00, 0x00, 0x00, 0x52}, 6);    /* 82 个越界 */
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 5 && r[1] == 0x84 && r[2] == 0x02);
    n = build(f, (const uint8_t[]){0x01, 0x04, 0x00, 0x00, 0x00, 0x00}, 6);
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 5 && r[1] == 0x84 && r[2] == 0x03);

    /* 从机地址、波特率、使能、回差范围 */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x19, 0x00, 0xF8}, 6);    /* 地址 248 非法 */
    CHECK(mb_slave_process(f, n, 1, r) == 5 && r[2] == 0x03);
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x1A, 0x00, 0x05}, 6);    /* 波特率代码 5 非法 */
    CHECK(mb_slave_process(f, n, 1, r) == 5 && r[2] == 0x03);
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x10, 0x00, 0x02}, 6);    /* 使能只能 0/1 */
    CHECK(mb_slave_process(f, n, 1, r) == 5 && r[2] == 0x03);
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x13, 0x00, 0x00}, 6);    /* 关闭 CH4 */
    CHECK(mb_slave_process(f, n, 1, r) == 8 && g_params.enable_mask == 0xF7);
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x18, 0x03, 0xE9}, 6);    /* 回差 1001 非法 */
    CHECK(mb_slave_process(f, n, 1, r) == 5 && r[2] == 0x03);

    /* 消音寄存器：写 1 后读回 1，不触发保存 */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x1B, 0x00, 0x01}, 6);
    CHECK(mb_slave_process(f, n, 1, r) == 8 && g_app.buzzer_muted && g_regmap_events == 0);

    /* 命令寄存器：0xA55A 恢复默认；其它值非法 */
    reset_state();
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x1C, 0xA5, 0x5A}, 6);
    CHECK(mb_slave_process(f, n, 1, r) == 8 && (g_regmap_events & EV_RESTORE_DEFAULTS));
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x1C, 0x12, 0x34}, 6);
    CHECK(mb_slave_process(f, n, 1, r) == 5 && r[2] == 0x03);

    /* 广播写：执行但不应答；广播读：不执行不应答 */
    reset_state();
    n = build(f, (const uint8_t[]){0x00, 0x06, 0x00, 0x18, 0x00, 0x64}, 6);    /* 回差 = 1.00 */
    CHECK(mb_slave_process(f, n, 1, r) == 0 && g_params.hyst == 100);
    n = build(f, (const uint8_t[]){0x00, 0x03, 0x00, 0x00, 0x00, 0x01}, 6);
    CHECK(mb_slave_process(f, n, 1, r) == 0);

    /* 地址不符、CRC 错误、帧太短：丢弃不应答 */
    reset_state();
    n = build(f, (const uint8_t[]){0x02, 0x03, 0x00, 0x00, 0x00, 0x01}, 6);
    CHECK(mb_slave_process(f, n, 1, r) == 0);
    n = build(f, (const uint8_t[]){0x01, 0x03, 0x00, 0x00, 0x00, 0x01}, 6);
    f[n - 1] ^= 0xFF;
    CHECK(mb_slave_process(f, n, 1, r) == 0);
    CHECK(mb_slave_process(f, 3, 1, r) == 0);
}

static size_t write_rom(uint8_t *f, uint16_t addr, const uint8_t rom[8])
{
    uint8_t body[7 + 8] = {0x01, 0x10, (uint8_t)(addr >> 8), (uint8_t)addr, 0x00, 0x04, 0x08};
    memcpy(body + 7, rom, 8);
    return build(f, body, sizeof(body));
}

static void test_regmap_ds(void)
{
    uint8_t f[MB_FRAME_MAX], r[MB_FRAME_MAX];
    size_t n;
    uint8_t rom1[8], rom2[8];
    sim_make_rom(rom1, 11);
    sim_make_rom(rom2, 22);

    /* 输入寄存器 20~30、扫描到的 ROM 与温度 */
    reset_state();
    g_app.bus_status = BUS_SHORT;
    g_app.reason[0] = RSN_CRC; g_app.reason[7] = RSN_UNBOUND;
    g_app.scan_seq = 7; g_app.scan_info = 2 | SCAN_INFO_ERR;
    memcpy(g_app.scan_rom[1], rom2, 8);
    g_app.scan_temp[0] = -1234; g_app.scan_temp[9] = TEMP_INVALID;
    uint16_t v[IR_COUNT];
    CHECK(regmap_read_input(0, IR_COUNT, v) == MB_EX_NONE);
    CHECK(v[IR_BUS_STATUS] == 1 && v[IR_REASON_BASE] == 5 && v[IR_REASON_BASE + 7] == 1);
    CHECK(v[IR_SCAN_SEQ] == 7 && v[IR_SCAN_INFO] == 0x4002);
    CHECK(v[IR_SCAN_ROM_BASE + 4] == (uint16_t)(rom2[0] << 8 | rom2[1]) && v[IR_SCAN_ROM_BASE + 7] == (uint16_t)(rom2[6] << 8 | rom2[7]));
    CHECK(v[IR_SCAN_ROM_BASE] == 0);
    CHECK(v[IR_SCAN_TEMP_BASE] == (uint16_t)-1234 && v[IR_SCAN_TEMP_BASE + 9] == 0x8000);
    CHECK(regmap_read_input(IR_SCAN_TEMP_BASE + 9, 1, v) == MB_EX_NONE);
    CHECK(regmap_read_input(IR_SCAN_TEMP_BASE + 9, 2, v) == MB_EX_ILLEGAL_ADDRESS);

    /* 绑定：功能码 16 写工位 3 的 4 个寄存器，读回一致，并产生保存事件 */
    reset_state();
    n = write_rom(f, HR_BIND_BASE + 2 * ROM_REGS, rom1);
    CHECK(mb_slave_process(f, n, 1, r) == 8 && memcmp(g_bind.rom[2], rom1, 8) == 0 && (g_regmap_events & EV_PARAMS_CHANGED));
    CHECK(regmap_read_holding(HR_BIND_BASE + 2 * ROM_REGS, ROM_REGS, v) == MB_EX_NONE &&
          v[0] == (uint16_t)(rom1[0] << 8 | rom1[1]) && v[3] == (uint16_t)(rom1[6] << 8 | rom1[7]));

    /* 同一探头再绑到工位 5 → 异常 03，绑定表不变 */
    g_regmap_events = 0;
    n = write_rom(f, HR_BIND_BASE + 4 * ROM_REGS, rom1);
    CHECK(mb_slave_process(f, n, 1, r) == 5 && r[2] == 0x03 && bind_rom_empty(g_bind.rom[4]) && g_regmap_events == 0);

    /* CRC 错 → 03 */
    uint8_t bad[8];
    memcpy(bad, rom2, 8); bad[7] ^= 1;
    n = write_rom(f, HR_BIND_BASE, bad);
    CHECK(mb_slave_process(f, n, 1, r) == 5 && r[2] == 0x03 && bind_rom_empty(g_bind.rom[0]));

    /* 功能码 06 只写一个寄存器：ROM 不完整，CRC 不对 → 03 */
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, HR_BIND_BASE, 0x28, 0x01}, 6);
    CHECK(mb_slave_process(f, n, 1, r) == 5 && r[2] == 0x03);

    /* 改绑：先解绑工位 3，再绑到工位 1 */
    uint8_t zero[8] = {0};
    n = write_rom(f, HR_BIND_BASE + 2 * ROM_REGS, zero);
    CHECK(mb_slave_process(f, n, 1, r) == 8 && bind_rom_empty(g_bind.rom[2]));
    n = write_rom(f, HR_BIND_BASE, rom1);
    CHECK(mb_slave_process(f, n, 1, r) == 8 && memcmp(g_bind.rom[0], rom1, 8) == 0);

    /* 写入相同内容：不产生保存事件 */
    g_regmap_events = 0;
    CHECK(mb_slave_process(f, n, 1, r) == 8 && g_regmap_events == 0);

    /* 命令：扫描总线 / 恢复默认（不动绑定表） / 清除绑定 */
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x1C, 0x53, 0x43}, 6);
    CHECK(mb_slave_process(f, n, 1, r) == 8 && (g_regmap_events & EV_SCAN_REQUEST) && !bind_rom_empty(g_bind.rom[0]));
    g_regmap_events = 0;
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x1C, 0xA5, 0x5A}, 6);
    CHECK(mb_slave_process(f, n, 1, r) == 8 && (g_regmap_events & EV_RESTORE_DEFAULTS));
    params_set_defaults(&g_params);                        /* 主循环恢复默认时只调用这个 */
    CHECK(!bind_rom_empty(g_bind.rom[0]));
    g_regmap_events = 0;
    n = build(f, (const uint8_t[]){0x01, 0x06, 0x00, 0x1C, 0x43, 0x42}, 6);
    CHECK(mb_slave_process(f, n, 1, r) == 8 && bind_rom_empty(g_bind.rom[0]) && (g_regmap_events & EV_PARAMS_CHANGED));
}

/* ---------------- 模拟总线上的 ROM 搜索 ---------------- */

static int rom_cmp(const void *a, const void *b) { return memcmp(a, b, 8); }

static void test_search(void)
{
    for (int count = 0; count <= 12; count += 4) {
        sim_clear();
        for (int i = 0; i < count; i++) sim_add((uint32_t)(100 + i * 7), 400);
        ow_search_t s;
        uint8_t found[16][8], rom[8];
        int n = 0, r;
        ow_search_begin(&s);
        while ((r = ow_search_next(&s, rom)) == 1 && n < 16) memcpy(found[n++], rom, 8);
        CHECK(r == 0 && n == count);
        /* 找到的集合与总线上的器件完全一致 */
        uint8_t want[16][8];
        for (int i = 0; i < count; i++) memcpy(want[i], g_sim[i].rom, 8);
        qsort(found, (size_t)n, 8, rom_cmp);
        qsort(want, (size_t)count, 8, rom_cmp);
        CHECK(memcmp(found, want, (size_t)count * 8) == 0);
    }
    /* 两个 ROM 只差一位（冲突出现在靠后的位置） */
    sim_clear();
    simdev_t *a = sim_add(1, 0), *b = sim_add(2, 0);
    memcpy(b->rom, a->rom, 7); b->rom[6] ^= 0x80; b->rom[7] = ow_crc8(b->rom, 7);
    ow_search_t s; uint8_t rom[8]; int n = 0;
    ow_search_begin(&s);
    while (ow_search_next(&s, rom) == 1) n++;
    CHECK(n == 2);
    /* 短路 → -1 */
    g_sim_short = true;
    ow_search_begin(&s);
    CHECK(ow_search_next(&s, rom) == -1 && s.bus == OW_SHORT);
    g_sim_short = false;
}

/* ---------------- 模拟总线上的巡检状态机 ---------------- */

static uint64_t s_max_step_us;

/* 主循环：每次调用 patrol_poll，再"空转" 1 ms；记录单步占用总线的最长时间 */
static void run_ms(uint32_t ms)
{
    uint64_t end = g_sim_us + (uint64_t)ms * 1000u;
    while (g_sim_us < end) {
        uint64_t t0 = g_sim_us;
        patrol_poll((uint32_t)(g_sim_us / 1000u));
        uint64_t dt = g_sim_us - t0;
        if (dt > s_max_step_us) s_max_step_us = dt;
        g_sim_us += 1000;
    }
}

/* 运行到下一轮巡检完成，返回这一轮从发 Convert T 到结束的时间（ms） */
static uint32_t run_cycle(void)
{
    uint16_t c = g_app.scan_count;
    for (int i = 0; i < 5000 && g_app.scan_count == c; i++) run_ms(1);
    return (uint32_t)((g_sim_us - g_sim_last_convert_us) / 1000u);
}

static void test_patrol(void)
{
    const int16_t raw[8] = {0x0191, 0x00A2, 0x0008, 0x0000, (int16_t)0xFFF8, (int16_t)0xFF5E, 0x0320, 0x0384};   /* 0x0384 = 56.25 °C，低于默认上限 */
    sim_clear();
    for (int i = 0; i < 8; i++) sim_add((uint32_t)(1000 + i), raw[i]);
    g_sim[3].conv_ms = 750;                                /* 最慢的一个用手册上限 */
    reset_state();
    for (int ch = 0; ch < CH_NUM; ch++) g_params.low[ch] = TEMP_LIMIT_MIN;   /* 有两个探头在 0 °C 以下，避免默认下限报警 */
    g_sim_us = 0;
    s_max_step_us = 0;
    patrol_init();

    /* 上电：先扫描，再转换、读取；全部工位未绑定 */
    uint32_t t = run_cycle();
    CHECK(g_app.scan_seq == 1 && (g_app.scan_info & 0xFF) == 8 && !(g_app.scan_info & (SCAN_INFO_ERR | SCAN_INFO_BUSY)));
    for (int ch = 0; ch < CH_NUM; ch++) {
        CHECK(g_app.status[ch] == (ST_UNBOUND | ST_ENABLED) && g_app.temp[ch] == TEMP_INVALID && g_app.reason[ch] == RSN_UNBOUND);
    }
    int ok = 0;
    for (int k = 0; k < 8; k++) {
        for (int i = 0; i < 8; i++) {
            if (memcmp(g_app.scan_rom[k], g_sim[i].rom, 8) == 0 && g_app.scan_temp[k] == ds_raw_to_centi(raw[i])) ok++;
        }
    }
    CHECK(ok == 8);                                        /* 扫描列表温度与各探头对应 */
    CHECK(g_app.scan_temp[8] == TEMP_INVALID && g_app.bus_status == BUS_OK);
    for (int i = 0; i < 8; i++) CHECK(g_sim[i].sp[2] == DS_MARK_TH && g_sim[i].sp[3] == DS_MARK_TL);   /* 已写配置与标记 */
    printf("  上电扫描 + 首轮巡检：%u ms（自 Convert T 起）\n", (unsigned)t);

    /* 绑定：工位 ch ← 探头 perm[ch]（打乱顺序，验证按 ROM 而不是按端子位置） */
    const int perm[8] = {5, 2, 7, 0, 4, 1, 6, 3};
    for (int ch = 0; ch < CH_NUM; ch++) memcpy(g_bind.rom[ch], g_sim[perm[ch]].rom, 8);
    uint32_t worst = 0;
    s_max_step_us = 0;
    for (int k = 0; k < 3; k++) { t = run_cycle(); if (t > worst) worst = t; }
    for (int ch = 0; ch < CH_NUM; ch++) {
        CHECK(g_app.temp[ch] == ds_raw_to_centi(raw[perm[ch]]) && g_app.status[ch] == ST_ENABLED && g_app.reason[ch] == RSN_OK);
    }
    printf("  8 路绑定后每轮：%u ms（Convert T → 读完），单步最长占用总线 %.1f ms\n",
           (unsigned)worst, (double)s_max_step_us / 1000.0);
    CHECK(worst < PATROL_PERIOD_MS);
    CHECK(s_max_step_us < 20000);                          /* 单步不超过 20 ms，主循环能及时处理 Modbus */

    /* 周期：两次 Convert T 间隔 1 s */
    uint64_t c0 = g_sim_last_convert_us;
    run_cycle();
    CHECK(g_sim_last_convert_us - c0 >= 999000u && g_sim_last_convert_us - c0 <= 1003000u);

    /* 超上限报警（工位 2 ← 探头 2，0x0008 = 0.50 °C） */
    g_params.high[1] = 40;
    run_cycle();
    CHECK(g_app.status[1] == (ST_ENABLED | ST_HIGH));
    g_params.high[1] = DEF_HIGH_LIMIT;
    run_cycle();
    CHECK(g_app.status[1] == ST_ENABLED);

    /* 拔掉探头 4（工位 5）：前两轮保留旧值，第 3 轮判故障；其他工位不受影响 */
    g_sim[4].present = false;
    run_cycle();
    CHECK(g_app.reason[4] == RSN_NO_RESPONSE && !(g_app.status[4] & ST_FAULT) && g_app.temp[4] == ds_raw_to_centi(raw[4]));
    run_cycle();
    CHECK(!(g_app.status[4] & ST_FAULT));
    run_cycle();
    CHECK((g_app.status[4] & ST_FAULT) && g_app.temp[4] == TEMP_INVALID && g_app.bus_status == BUS_OK);
    CHECK(g_app.status[0] == ST_ENABLED && g_app.temp[0] == ds_raw_to_centi(raw[5]));
    /* 插回（上电，标记丢失）：第一轮读数丢弃并重新写配置，第二轮恢复 */
    g_sim[4].present = true;
    sim_power_on(&g_sim[4]);
    run_cycle();
    CHECK(g_app.reason[4] == RSN_POR85 && (g_app.status[4] & ST_FAULT) && g_sim[4].sp[2] == DS_MARK_TH);
    run_cycle();
    CHECK(g_app.status[4] == ST_ENABLED && g_app.temp[4] == ds_raw_to_centi(raw[4]) && g_app.reason[4] == RSN_OK);

    /* 转换后探头掉电复位：读到 85 °C 且标记丢失 → 丢弃，保留旧值 */
    g_sim[0].por_on_convert = true;                        /* 工位 4 ← 探头 0 */
    run_cycle();
    CHECK(g_app.reason[3] == RSN_POR85 && g_app.temp[3] == ds_raw_to_centi(raw[0]) && g_app.fail_cnt[3] == 1);
    run_cycle();
    CHECK(g_app.reason[3] == RSN_OK && g_app.fail_cnt[3] == 0);

    /* 上电值为 25 °C 的仿品，同样在转换后掉电复位：25.00 °C 也被丢弃（只看数值的判断挡不住） */
    g_sim[0].por_raw = 0x0190;
    g_sim[0].por_on_convert = true;
    run_cycle();
    CHECK(g_app.reason[3] == RSN_POR85 && g_app.temp[3] == ds_raw_to_centi(raw[0]));
    run_cycle();
    CHECK(g_app.reason[3] == RSN_OK && g_app.temp[3] == ds_raw_to_centi(raw[0]));
    g_sim[0].por_raw = 0x0550;

    /* 真实的 85 °C（标记在）：接受，并超上限报警 */
    g_sim[0].temp_raw = 0x0550;
    run_cycle();
    CHECK(g_app.temp[3] == 8500 && g_app.reason[3] == RSN_OK && (g_app.status[3] & ST_HIGH));
    g_sim[0].temp_raw = raw[0];
    run_cycle();

    /* CRC 错误（工位 6 ← 探头 1） */
    g_sim[1].corrupt = true;
    run_cycle();
    CHECK(g_app.reason[5] == RSN_CRC);
    g_sim[1].corrupt = false;
    run_cycle();
    CHECK(g_app.reason[5] == RSN_OK);

    /* 9 位分辨率的探头（例如 EEPROM 被改过）：读数有效，并被改回 12 位 */
    g_sim[2].sp[4] = 0x1F; g_sim[2].sp[8] = ow_crc8(g_sim[2].sp, 8);   /* 工位 2 ← 探头 2 */
    run_cycle();
    CHECK(g_sim[2].sp[4] == DS_CFG_12BIT);
    run_cycle();
    CHECK(g_app.reason[1] == RSN_OK && g_app.temp[1] == ds_raw_to_centi(raw[2]));

    /* 总线短路：所有工位同一原因，总线状态 = 短路；3 轮后全部故障；短路消除后恢复 */
    g_sim_short = true;
    run_cycle();
    CHECK(g_app.bus_status == BUS_SHORT && g_app.reason[0] == RSN_BUS_SHORT && g_app.reason[7] == RSN_BUS_SHORT);
    run_cycle(); run_cycle();
    for (int ch = 0; ch < CH_NUM; ch++) CHECK(g_app.status[ch] & ST_FAULT);
    g_sim_short = false;
    run_cycle();
    CHECK(g_app.bus_status == BUS_OK);
    for (int ch = 0; ch < CH_NUM; ch++) CHECK(g_app.status[ch] == ST_ENABLED);

    /* 全部拔掉：无存在脉冲 */
    for (int i = 0; i < 8; i++) g_sim[i].present = false;
    run_cycle();
    CHECK(g_app.bus_status == BUS_NO_PRESENCE && g_app.reason[2] == RSN_NO_PRESENCE);
    for (int i = 0; i < 8; i++) { g_sim[i].present = true; sim_power_on(&g_sim[i]); }
    run_cycle();                                           /* 全部重新上电：第一轮读数丢弃 */
    CHECK(g_app.bus_status == BUS_OK && g_app.reason[2] == RSN_POR85);
    run_cycle();
    CHECK(g_app.reason[2] == RSN_OK);
    for (int ch = 0; ch < CH_NUM; ch++) CHECK(g_app.status[ch] == ST_ENABLED);

    /* 未使能的工位：读取失败也不报故障 */
    g_params.enable_mask = 0xFE;
    g_sim[5].present = false;                              /* 工位 1 ← 探头 5 */
    run_cycle(); run_cycle(); run_cycle();
    CHECK(g_app.status[0] == 0 && g_app.reason[0] == RSN_NO_RESPONSE);
    g_params.enable_mask = 0xFF;
    g_sim[5].present = true;

    /* 不能保存 TH/TL 的仿品（工位 3 ← 探头 7）：重新上电后前两轮丢弃，第三轮起按 85 °C 规则接受，不会误报故障 */
    g_sim[7].ignore_th_tl = true;
    g_sim[7].ee_th = 0x4B; g_sim[7].ee_tl = 0x46;
    sim_power_on(&g_sim[7]);
    run_cycle();
    CHECK(g_app.reason[2] == RSN_POR85);
    run_cycle();
    CHECK(g_app.reason[2] == RSN_POR85 && !(g_app.status[2] & ST_FAULT));
    run_cycle();
    CHECK(g_app.reason[2] == RSN_OK && g_app.temp[2] == ds_raw_to_centi(raw[7]) && g_app.status[2] == ST_ENABLED);
    for (int k = 0; k < 3; k++) run_cycle();
    CHECK(g_app.reason[2] == RSN_OK && g_app.fail_cnt[2] == 0);
    g_sim[7].temp_raw = 0x0550;                            /* 这种探头读到 85 °C：与上次差得远 → 仍按上电值丢弃 */
    run_cycle();
    CHECK(g_app.reason[2] == RSN_POR85);
    g_sim[7].temp_raw = raw[7];
    g_sim[7].ignore_th_tl = false;
    run_cycle();
    CHECK(g_app.reason[2] == RSN_OK);
    run_cycle();                                           /* 又能保存标记了：恢复严格判断 */
    CHECK(g_app.reason[2] == RSN_OK && g_sim[7].sp[2] == DS_MARK_TH);

    /* 解绑工位 8：显示未绑定，不报警 */
    memset(g_bind.rom[7], 0, 8);
    run_cycle();
    CHECK(g_app.status[7] == (ST_UNBOUND | ST_ENABLED) && g_app.temp[7] == TEMP_INVALID && g_app.reason[7] == RSN_UNBOUND);

    /* 最坏情况：8 个已绑定探头都不在总线上 + 扫描列表满 10 个（总线上共 16 个） */
    for (int i = 0; i < 8; i++) sim_add((uint32_t)(5000 + i), 0x0190);
    for (int ch = 0; ch < CH_NUM; ch++) sim_make_rom(g_bind.rom[ch], (uint32_t)(9000 + ch));
    patrol_request_scan();
    run_cycle();
    CHECK((g_app.scan_info & 0xFF) == SCAN_MAX && (g_app.scan_info & SCAN_INFO_TRUNC) && g_app.scan_seq == 2);
    t = run_cycle();
    printf("  最坏情况（8 个已绑定探头都不在总线上 + 扫描列表 10 个）：%u ms\n", (unsigned)t);
    CHECK(g_app.reason[0] == RSN_NO_RESPONSE);
    int valid = 0;
    for (int k = 0; k < SCAN_MAX; k++) if (g_app.scan_temp[k] != TEMP_INVALID) valid++;
    CHECK(valid == SCAN_MAX);
}

int main(void)
{
    test_crc();
    test_crc8();
    test_ds_conv();
    test_ds_check();
    test_alarm();
    test_params();
    test_bind();
    test_modbus();
    test_regmap_ds();
    test_search();
    test_patrol();
    printf("%d passed, %d failed\n", g_pass, g_fail);
    return g_fail ? 1 : 0;
}
