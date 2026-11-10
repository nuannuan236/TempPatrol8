#include "ui.h"
#include "app.h"
#include "board.h"
#include "config.h"

static uint32_t s_tick;             /* 10 ms 计数 */
static uint16_t s_prev_active;      /* 上一次的报警/故障通道位图 */
static uint8_t  s_key_hist;         /* 按键消抖移位寄存器 */
static bool     s_key_state;

void ui_tick_10ms(void)
{
    s_tick++;
    bool blink_2hz = (s_tick % 50u) < 25u;      /* 500 ms 周期 */
    bool beep_1hz  = (s_tick % 100u) < 50u;     /* 1 s 周期 */

    uint16_t active = 0;
    for (int ch = 0; ch < CH_NUM; ch++) {
        uint16_t st = g_app.status[ch];
        bool alarm = (st & (ST_HIGH | ST_LOW)) != 0;
        bool fault = (st & ST_FAULT) != 0;
        if (alarm || fault) active |= (uint16_t)(1u << ch);
        board_alarm_led(ch, alarm ? true : (fault ? blink_2hz : false));
    }

    /* 出现新的报警通道时解除消音，保证新报警一定能被听到 */
    if (active & (uint16_t)~s_prev_active) g_app.buzzer_muted = false;
    s_prev_active = active;

    /* 按键消抖：连续 4 次（40 ms）一致才认为状态改变 */
    s_key_hist = (uint8_t)((s_key_hist << 1) | (board_key_pressed() ? 1u : 0u));
    if ((s_key_hist & 0x0F) == 0x0F && !s_key_state) {
        s_key_state = true;
        if (active) g_app.buzzer_muted = true;      /* 按下：消音 */
    } else if ((s_key_hist & 0x0F) == 0x00) {
        s_key_state = false;
    }

    board_buzzer(active && !g_app.buzzer_muted && beep_1hz);
    board_run_led((s_tick % 100u) < 50u);
}

bool ui_boot_restore_requested(void)
{
    if (!board_key_pressed()) return false;
    uint32_t t0 = HAL_GetTick();
    int step = 0;
    while (board_key_pressed()) {
        uint32_t t = HAL_GetTick() - t0;
        if (t >= KEY_RESTORE_MS) {
            for (int ch = 0; ch < CH_NUM; ch++) board_alarm_led(ch, false);
            return true;
        }
        int s = (int)(t / 100u) % CH_NUM;           /* 按住期间报警灯流水，提示正在计时 */
        if (s != step) { board_alarm_led(step, false); step = s; }
        board_alarm_led(step, true);
    }
    for (int ch = 0; ch < CH_NUM; ch++) board_alarm_led(ch, false);
    return false;
}

void ui_flash_all(int times)
{
    for (int i = 0; i < times; i++) {
        for (int ch = 0; ch < CH_NUM; ch++) board_alarm_led(ch, true);
        HAL_Delay(200);
        for (int ch = 0; ch < CH_NUM; ch++) board_alarm_led(ch, false);
        HAL_Delay(200);
    }
}
