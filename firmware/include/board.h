/**
 * @file board.h
 * @brief 板级初始化：时钟、GPIO、微秒延时、看门狗
 */
#ifndef BOARD_H
#define BOARD_H

#include <stdbool.h>
#include <stdint.h>
#include "stm32f1xx_hal.h"

extern bool g_clock_from_hse;           /* true: HSE 8MHz×9=72MHz；false: HSI 回退 64MHz */

void board_clock_init(void);
void board_gpio_init(void);
/** 微秒延时初始化：DWT 周期计数器，自检失败时改用 TIM3（须在时钟配置之后调用） */
void board_delay_init(void);
void board_delay_us(uint32_t us);
bool board_delay_uses_dwt(void);
void board_iwdg_init(void);
void board_iwdg_refresh(void);

void board_alarm_led(int ch, bool on);
void board_buzzer(bool on);
void board_run_led(bool on);
bool board_key_pressed(void);           /* 原始电平，true=按下 */

#endif
