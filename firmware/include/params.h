/**
 * @file params.h
 * @brief 可掉电保存的控制参数
 */
#ifndef PARAMS_H
#define PARAMS_H

#include <stdint.h>
#include <stdbool.h>
#include "config.h"

typedef struct {
    int16_t  high[CH_NUM];      /* 上限，0.01 °C */
    int16_t  low[CH_NUM];       /* 下限，0.01 °C */
    uint16_t enable_mask;       /* bit i = 通道 i 使能 */
    uint16_t hyst;              /* 报警回差，0.01 °C */
    uint8_t  slave_addr;        /* 1~247，重启后生效 */
    uint8_t  baud_code;         /* 0..4，重启后生效 */
} params_t;

extern params_t g_params;

/** 恢复出厂默认值（只改内存，不写 Flash） */
void params_set_defaults(params_t *p);

/** 检查整组参数是否合法（范围 + 每路下限 < 上限） */
bool params_valid(const params_t *p);

/** 由波特率代码得到波特率，非法代码返回 0 */
uint32_t params_baud_from_code(uint8_t code);

/** 从 Flash 读取；校验失败则载入默认值。返回 true 表示读到了有效记录 */
bool params_load(void);

/** 写入 Flash（擦除参数页后写入）。返回 true 表示成功并校验通过 */
bool params_save(void);

#endif
