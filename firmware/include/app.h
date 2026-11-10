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
#define ST_FAULT    (1u << 2)   /* 传感器故障（连续 FAULT_CONFIRM_CNT 次读取失败） */
#define ST_ENABLED  (1u << 3)   /* 通道已使能 */
#define ST_UNBOUND  (1u << 4)   /* 工位未绑定探头：不测温、不报警 */

/* 每路最近一次读取结果（输入寄存器 21~28） */
#define RSN_OK          0       /* 正常 */
#define RSN_UNBOUND     1       /* 未绑定 */
#define RSN_BUS_SHORT   2       /* 总线短路（DQ 被拉低） */
#define RSN_NO_PRESENCE 3       /* 复位后无存在脉冲 */
#define RSN_NO_RESPONSE 4       /* 探头无应答（暂存器全 FF 或全 00） */
#define RSN_CRC         5       /* 暂存器 CRC8 错误 */
#define RSN_POR85       6       /* 探头自上次配置后复位过（TH/TL 标记丢失），读数可能是上电值，已丢弃 */
#define RSN_RANGE       7       /* 数据超出 -55~125 °C */

/* 总线状态（输入寄存器 20） */
#define BUS_OK          0
#define BUS_SHORT       1
#define BUS_NO_PRESENCE 2

/* 扫描结果（输入寄存器 30）：低 8 位 = 找到的探头数 */
#define SCAN_INFO_BUSY  (1u << 13)  /* 正在扫描 */
#define SCAN_INFO_ERR   (1u << 14)  /* 扫描出错（短路、中途掉线、ROM CRC 错误），列表可能不全 */
#define SCAN_INFO_TRUNC (1u << 15)  /* 找到超过 SCAN_MAX 个，只列出前 SCAN_MAX 个 */

typedef struct {
    int16_t  temp[CH_NUM];      /* 0.01 °C；故障或未绑定时为 TEMP_INVALID */
    uint16_t status[CH_NUM];    /* ST_* 位组合 */
    uint8_t  fail_cnt[CH_NUM];  /* 连续读失败次数 */
    uint8_t  reason[CH_NUM];    /* RSN_* */
    uint16_t scan_count;        /* 巡检次数（每完成一轮 +1，回绕） */
    bool     buzzer_muted;      /* 消音状态（按键或保持寄存器 27） */

    uint16_t bus_status;        /* BUS_* */
    uint16_t scan_seq;          /* 每完成一次总线扫描 +1 */
    uint16_t scan_info;         /* 找到的数量 | SCAN_INFO_* */
    uint8_t  scan_rom[SCAN_MAX][8];
    int16_t  scan_temp[SCAN_MAX];
} app_state_t;

extern app_state_t g_app;

#endif
