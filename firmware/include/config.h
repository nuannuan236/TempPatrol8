/**
 * @file config.h
 * @brief 全局配置：引脚分配、通道数、默认参数、时序常量
 *
 * 引脚分配与原理图 hardware/README.md 一致（Blue Pill 核心板）。
 */
#ifndef CONFIG_H
#define CONFIG_H

#include <stdint.h>

#define FW_VERSION          0x0100u     /* v1.0，输入寄存器 18 */

/* ---------------- 通道 ---------------- */
#define CH_NUM              8
#define TEMP_INVALID        ((int16_t)-32768)   /* 传感器故障时温度寄存器的值 */
#define TEMP_LIMIT_MIN      (-5500)     /* 上下限允许范围，0.01°C（TMP117 工作范围 -55~150°C） */
#define TEMP_LIMIT_MAX      15000

/* ---------------- 默认参数 ---------------- */
#define DEF_HIGH_LIMIT      6000        /* 60.00 °C */
#define DEF_LOW_LIMIT       0           /*  0.00 °C */
#define DEF_HYST            50          /*  0.50 °C */
#define DEF_SLAVE_ADDR      1
#define DEF_BAUD_CODE       0           /* 9600 */
#define HYST_MAX            1000        /* 10.00 °C */

/* ---------------- 调度周期 ---------------- */
#define PATROL_PERIOD_MS    1000u       /* 巡检周期 */
#define UI_PERIOD_MS        10u         /* 按键/LED/蜂鸣器刷新 */
#define SAVE_DELAY_MS       1000u       /* 参数最后一次修改后延迟写 Flash，减少擦写次数 */
#define FAULT_CONFIRM_CNT   3           /* 连续读失败次数达到后判定为传感器故障 */
#define KEY_RESTORE_MS      3000u       /* 上电按住按键多久恢复默认参数 */

/* ---------------- I2C / TMP117 ---------------- */
#define I2C_SPEED_HZ        100000u     /* 传感器经线缆连接，用 100 kHz */
#define I2C_TIMEOUT_MS      5u

/* ---------------- GPIO ---------------- */
/* 报警 LED1~8：PA0 PA1 PA4 PA5 PA6 PA7 PB0 PB1，高电平点亮 */
#define BUZZER_PORT         GPIOB       /* PB8，高电平鸣叫（S8050 低端驱动） */
#define BUZZER_PIN          GPIO_PIN_8
#define KEY_PORT            GPIOB       /* PB9，低电平有效，外部 10k 上拉 */
#define KEY_PIN             GPIO_PIN_9
#define RUN_LED_PORT        GPIOC       /* PC13 核心板自带 LED，低电平点亮 */
#define RUN_LED_PIN         GPIO_PIN_13
#define RS485_DE_PORT       GPIOA       /* PA8，高电平发送 */
#define RS485_DE_PIN        GPIO_PIN_8

/* ---------------- Flash 参数区 ---------------- */
/* STM32F103C8 为中容量器件，64 KB Flash，页大小 1 KB；使用最后一页 */
#define PARAM_FLASH_ADDR    0x0800FC00u
#define PARAM_FLASH_PAGE    1024u

#endif /* CONFIG_H */
