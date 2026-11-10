/**
 * @file main.c
 * @brief 8 工位温度巡检与控制系统 - 主程序
 *
 * 调度（基于 SysTick 1 ms 时基的前后台结构）：
 *   - 每 1000 ms 巡检一轮 8 路温度并更新报警；
 *   - 每 10 ms 刷新报警灯/蜂鸣器/按键/运行灯；
 *   - 随时处理 Modbus 请求帧（中断收帧，主循环解析应答）；
 *   - 参数被修改后静默 1 s 再写 Flash；
 *   - 独立看门狗约 2 s 超时。
 */
#include "stm32f1xx_hal.h"
#include "config.h"
#include "board.h"
#include "params.h"
#include "app.h"
#include "patrol.h"
#include "ui.h"
#include "mb_port.h"
#include "modbus_slave.h"
#include "regmap.h"

int main(void)
{
    HAL_Init();
    board_clock_init();
    board_gpio_init();

    params_load();
    if (ui_boot_restore_requested()) {
        params_set_defaults(&g_params);
        params_save();
        ui_flash_all(3);
    }

    /* 从机地址与波特率在上电时确定，运行中修改需保存后重启生效 */
    const uint8_t  slave_addr = g_params.slave_addr;
    const uint32_t baud = params_baud_from_code(g_params.baud_code);

    board_i2c_init();
    patrol_init();
    mb_port_init(baud);
    board_iwdg_init();

    uint32_t t_patrol = HAL_GetTick() - PATROL_PERIOD_MS + 300u;   /* 首轮等传感器完成第一次转换 */
    uint32_t t_ui = HAL_GetTick();
    uint32_t t_changed = 0;
    bool save_pending = false;
    bool restore_pending = false;
    static uint8_t req[MB_FRAME_MAX], resp[MB_FRAME_MAX];

    for (;;) {
        uint32_t now = HAL_GetTick();

        size_t n = mb_port_get_frame(req, sizeof(req));
        if (n) {
            size_t rn = mb_slave_process(req, n, slave_addr, resp);
            if (rn) mb_port_send(resp, rn);
            else mb_port_rx_release();
        }

        uint32_t ev = g_regmap_events;
        if (ev) {
            __disable_irq();
            g_regmap_events = 0;
            __enable_irq();
            if (ev & EV_PARAMS_CHANGED) { save_pending = true; t_changed = now; }
            if (ev & EV_RESTORE_DEFAULTS) restore_pending = true;
        }

        if (restore_pending && !mb_port_busy()) {      /* 等应答发完再恢复默认并重启 */
            params_set_defaults(&g_params);
            params_save();
            NVIC_SystemReset();
        }

        if (save_pending && (now - t_changed) >= SAVE_DELAY_MS && !mb_port_busy()) {
            params_save();
            save_pending = false;
        }

        if ((now - t_patrol) >= PATROL_PERIOD_MS) {
            t_patrol += PATROL_PERIOD_MS;
            if ((now - t_patrol) >= PATROL_PERIOD_MS) t_patrol = now;  /* 落后过多时重新对齐 */
            patrol_run();
        }

        if ((now - t_ui) >= UI_PERIOD_MS) {
            t_ui += UI_PERIOD_MS;
            if ((now - t_ui) >= UI_PERIOD_MS) t_ui = now;
            ui_tick_10ms();
        }

        board_iwdg_refresh();
    }
}
