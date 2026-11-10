/**
 * 主机端单元测试：CRC16、温度换算、带回差报警、寄存器映射、Modbus 从机协议层。
 * 只编译与硬件无关的源文件（-DUNIT_TEST 屏蔽 Flash 与 I2C 代码）。
 * 运行方法见 firmware/README.md。
 */
#include <stdio.h>
#include <string.h>
#include "mb_crc.h"
#include "tmp117.h"
#include "alarm.h"
#include "app.h"
#include "params.h"
#include "regmap.h"
#include "modbus_slave.h"

app_state_t g_app;      /* 固件中定义在 patrol.c，测试中单独定义 */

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
    memset(&g_app, 0, sizeof(g_app));
    g_regmap_events = 0;
}

static void test_crc(void)
{
    const uint8_t check[] = "123456789";
    CHECK(mb_crc16(check, 9) == 0x4B37);                 /* CRC-16/MODBUS 标准校验值 */
    const uint8_t req[] = {0x01, 0x03, 0x00, 0x00, 0x00, 0x0A};
    uint16_t c = mb_crc16(req, sizeof(req));
    CHECK((c & 0xFF) == 0xC5 && (c >> 8) == 0xCD);       /* 经典示例帧 01 03 00 00 00 0A C5 CD */
}

static void test_tmp117_conv(void)
{
    CHECK(tmp117_raw_to_centi(3200) == 2500);            /* 25 °C */
    CHECK(tmp117_raw_to_centi(19200) == 15000);          /* 150 °C */
    CHECK(tmp117_raw_to_centi(-2560) == -2000);          /* -20 °C */
    CHECK(tmp117_raw_to_centi(1) == 1);                  /* 0.0078 °C → 0.01 */
    CHECK(tmp117_raw_to_centi(-1) == -1);
    CHECK(tmp117_raw_to_centi(0) == 0);
    CHECK(tmp117_raw_to_centi(13) == 10);                /* 0.1016 °C → 0.10 */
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
    params_set_defaults(&p); p.high[0] = 15001; CHECK(!params_valid(&p));
    params_set_defaults(&p); p.hyst = 1001; CHECK(!params_valid(&p));
    params_set_defaults(&p); p.slave_addr = 0; CHECK(!params_valid(&p));
    params_set_defaults(&p); p.baud_code = 5; CHECK(!params_valid(&p));
    CHECK(params_baud_from_code(4) == 115200);
}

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
    CHECK(r[3 + 18 * 2] == 0x01 && r[4 + 18 * 2] == 0x00);   /* 版本 0x0100 */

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
    n = build(f, (const uint8_t[]){0x01, 0x03, 0x00, 0x1C, 0x00, 0x02}, 6);    /* 28~29，29 越界 */
    rn = mb_slave_process(f, n, 1, r);
    CHECK(rn == 5 && r[1] == 0x83 && r[2] == 0x02);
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

int main(void)
{
    test_crc();
    test_tmp117_conv();
    test_alarm();
    test_params();
    test_modbus();
    printf("%d passed, %d failed\n", g_pass, g_fail);
    return g_fail ? 1 : 0;
}
