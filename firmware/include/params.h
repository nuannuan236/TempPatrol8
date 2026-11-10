/**
 * @file params.h
 * @brief 可掉电保存的控制参数与工位绑定表
 *
 * 两者存在同一条 Flash 记录里。"恢复默认参数"只重置 params_t，不清除绑定；
 * 清除绑定用单独的命令（保持寄存器 28 写 0x4342）。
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

/* 工位绑定：rom[i] = 绑定到工位 i+1 的 DS18B20 ROM 码（总线发送顺序：家族码在前、CRC 在后），全 0 = 未绑定 */
typedef struct {
    uint8_t rom[CH_NUM][8];
} bind_t;

extern bind_t g_bind;

bool bind_rom_empty(const uint8_t rom[8]);
/** 单个 ROM 合法：全 0（未绑定），或家族码 0x28 且 CRC8 正确 */
bool bind_rom_valid(const uint8_t rom[8]);
/** 整表合法：每项合法，且非空项互不重复 */
bool bind_valid(const bind_t *b);

/** 恢复出厂默认值（只改内存，不写 Flash） */
void params_set_defaults(params_t *p);

/** 检查整组参数是否合法（范围 + 每路下限 < 上限） */
bool params_valid(const params_t *p);

/** 由波特率代码得到波特率，非法代码返回 0 */
uint32_t params_baud_from_code(uint8_t code);

/** 从 Flash 读取参数与绑定表；校验失败则载入默认参数、绑定表清空。返回 true 表示读到了有效记录 */
bool params_load(void);

/** 参数与绑定表写入 Flash（擦除参数页后写入）。返回 true 表示成功并校验通过 */
bool params_save(void);

#endif
