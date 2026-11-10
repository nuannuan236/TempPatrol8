/**
 * @file tmp117.h
 * @brief TI TMP117 数字温度传感器驱动（依据 TI 数据手册 SNOSD82D）
 *
 * 寄存器：0x00 温度结果（7.8125 m°C/LSB，二进制补码，上电首次转换完成前读出 0x8000）
 *         0x01 配置（MOD[11:10] CONV[9:7] AVG[6:5]，出厂 0x0220）
 *         0x0F 器件 ID（低 12 位 0x117）
 * I2C 地址由 ADD0 决定：GND=0x48 V+=0x49 SDA=0x4A SCL=0x4B（Table 7-2）
 */
#ifndef TMP117_H
#define TMP117_H

#include <stdint.h>
#include <stdbool.h>

#define TMP117_REG_TEMP     0x00
#define TMP117_REG_CONFIG   0x01
#define TMP117_REG_ID       0x0F
#define TMP117_DEVICE_ID    0x0117u
#define TMP117_TEMP_NOT_READY ((int16_t)0x8000)

/* 连续转换(MOD=00) + CONV=010 + AVG=01（8 次平均）→ 每 250 ms 更新一次结果（Table 7-7） */
#define TMP117_CONFIG_VALUE 0x0120u

/** 0.0078125 °C 原始值 → 0.01 °C，四舍五入（raw × 25 / 32） */
int16_t tmp117_raw_to_centi(int16_t raw);

#ifndef UNIT_TEST
#include "stm32f1xx_hal.h"
typedef enum { TMP117_OK = 0, TMP117_ERR_BUS, TMP117_ERR_ID } tmp117_status_t;

/** 读 ID 校验并写入配置 */
tmp117_status_t tmp117_init(I2C_HandleTypeDef *h, uint8_t addr7, HAL_StatusTypeDef *hal_out);
/** 读温度原始值 */
tmp117_status_t tmp117_read_raw(I2C_HandleTypeDef *h, uint8_t addr7, int16_t *raw, HAL_StatusTypeDef *hal_out);
#endif

#endif
