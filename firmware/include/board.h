/**
 * @file board.h
 * @brief 板级初始化：时钟、GPIO、I2C、看门狗
 */
#ifndef BOARD_H
#define BOARD_H

#include <stdbool.h>
#include <stdint.h>
#include "stm32f1xx_hal.h"

extern I2C_HandleTypeDef g_i2c[2];      /* [0]=I2C1(PB6/PB7) [1]=I2C2(PB10/PB11) */
extern bool g_clock_from_hse;           /* true: HSE 8MHz×9=72MHz；false: HSI 回退 64MHz */

void board_clock_init(void);
void board_gpio_init(void);
void board_i2c_init(void);
/** I2C 总线卡死恢复：SCL 打 9 个时钟 + STOP，再重新初始化外设 */
void board_i2c_recover(int bus);
void board_iwdg_init(void);
void board_iwdg_refresh(void);

void board_alarm_led(int ch, bool on);
void board_buzzer(bool on);
void board_run_led(bool on);
bool board_key_pressed(void);           /* 原始电平，true=按下 */

#endif
