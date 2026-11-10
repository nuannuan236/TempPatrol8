/**
 * @file app.h
 * @brief 运行时状态（供 Modbus 输入寄存器读取）
 */
#ifndef APP_H
#define APP_H

#include <stdint.h>
#include <stdbool.h>
#include "config.h"

/* 每路状态位（输入寄存器 8~15） */
#define ST_HIGH     (1u << 0)   /* 超上限 */
#define ST_LOW      (1u << 1)   /* 超下限 */
#define ST_FAULT    (1u << 2)   /* 传感器故障（掉线/无应答/ID 错误） */
#define ST_ENABLED  (1u << 3)   /* 通道已使能 */

typedef struct {
    int16_t  temp[CH_NUM];      /* 0.01 °C；故障时为 TEMP_INVALID */
    uint16_t status[CH_NUM];    /* ST_* 位组合 */
    uint8_t  fail_cnt[CH_NUM];  /* 连续读失败次数 */
    uint16_t scan_count;        /* 巡检次数（每完成一轮 +1，回绕） */
    bool     buzzer_muted;      /* 消音状态（按键或保持寄存器 27） */
} app_state_t;

extern app_state_t g_app;

#endif
