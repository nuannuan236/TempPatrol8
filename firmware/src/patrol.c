#include "patrol.h"
#include "app.h"
#include "params.h"
#include "alarm.h"
#include "board.h"
#include "tmp117.h"

app_state_t g_app;

static const uint8_t s_addr[4] = {0x48, 0x49, 0x4A, 0x4B};
static bool s_ready[CH_NUM];            /* 传感器已初始化（ID 正确、配置已写入） */

static inline int ch_bus(int ch)  { return ch / 4; }
static inline uint8_t ch_addr(int ch) { return s_addr[ch % 4]; }

void patrol_init(void)
{
    for (int ch = 0; ch < CH_NUM; ch++) {
        g_app.temp[ch] = TEMP_INVALID;
        g_app.status[ch] = 0;
        g_app.fail_cnt[ch] = 0;
        HAL_StatusTypeDef hs;
        s_ready[ch] = (tmp117_init(&g_i2c[ch_bus(ch)], ch_addr(ch), &hs) == TMP117_OK);
    }
}

void patrol_run(void)
{
    bool bus_stuck[2] = {false, false};

    for (int ch = 0; ch < CH_NUM; ch++) {
        I2C_HandleTypeDef *h = &g_i2c[ch_bus(ch)];
        HAL_StatusTypeDef hs = HAL_OK;
        bool ok = false;
        int16_t raw = 0;

        if (!s_ready[ch]) {
            s_ready[ch] = (tmp117_init(h, ch_addr(ch), &hs) == TMP117_OK);
        }
        if (s_ready[ch]) {
            ok = (tmp117_read_raw(h, ch_addr(ch), &raw, &hs) == TMP117_OK) && raw != TMP117_TEMP_NOT_READY;
        }
        if (hs == HAL_BUSY || hs == HAL_TIMEOUT) bus_stuck[ch_bus(ch)] = true;

        bool enabled = (g_params.enable_mask >> ch) & 1u;
        uint16_t st = g_app.status[ch];

        if (ok) {
            g_app.temp[ch] = tmp117_raw_to_centi(raw);
            g_app.fail_cnt[ch] = 0;
            st &= (uint16_t)~ST_FAULT;
        } else {
            if (g_app.fail_cnt[ch] < 255) g_app.fail_cnt[ch]++;
            if (g_app.fail_cnt[ch] >= FAULT_CONFIRM_CNT) {
                g_app.temp[ch] = TEMP_INVALID;
                st |= ST_FAULT;
                s_ready[ch] = false;        /* 下一轮重新探测、重新配置（热插拔恢复） */
            }
        }
        if (!enabled) st &= (uint16_t)~ST_FAULT;   /* 未使能的通道不报故障 */

        bool valid = (g_app.temp[ch] != TEMP_INVALID) && !(st & ST_FAULT);
        uint16_t al = alarm_eval(st, g_app.temp[ch], valid, enabled,
                                 g_params.high[ch], g_params.low[ch], g_params.hyst);
        st = (uint16_t)((st & ST_FAULT) | al | (enabled ? ST_ENABLED : 0));
        g_app.status[ch] = st;
    }

    for (int bus = 0; bus < 2; bus++) {
        if (bus_stuck[bus]) board_i2c_recover(bus);
    }
    g_app.scan_count++;
}
