/**
 * @file regmap.h
 * @brief Modbus 寄存器映射（地址从 0 开始）
 *
 * 输入寄存器（功能码 04，只读）
 *   0~7    CH1~CH8 温度，int16，0.01 °C；故障时 -32768 (0x8000)
 *   8~15   CH1~CH8 状态：bit0 超上限 bit1 超下限 bit2 传感器故障 bit3 已使能
 *   16     报警汇总位图（bit i = 第 i+1 路超上限或超下限）
 *   17     故障汇总位图（bit i = 第 i+1 路传感器故障）
 *   18     固件版本（0x0100 = v1.0）
 *   19     巡检计数（每完成一轮巡检 +1，回绕；上位机可据此判断数据是否在刷新）
 *
 * 保持寄存器（功能码 03 读 / 06 写单个 / 16 写多个）
 *   0~7    CH1~CH8 上限，int16，0.01 °C，默认 6000
 *   8~15   CH1~CH8 下限，int16，0.01 °C，默认 0
 *   16~23  CH1~CH8 使能，0/1，默认 1
 *   24     报警回差，0.01 °C，0~1000，默认 50
 *   25     从机地址，1~247，默认 1，保存后重启生效
 *   26     波特率代码 0=9600 1=19200 2=38400 3=57600 4=115200，默认 0，保存后重启生效
 *   27     蜂鸣器消音，0/1，不保存
 *   28     命令：写 0xA55A 恢复默认参数并重启；读出恒为 0
 *
 * 异常码：01 非法功能码，02 非法地址（含越界），03 非法数据值（范围、下限>=上限、数量）
 * 写入合法时参数先在内存生效，约 1 s 后自动保存到 Flash。
 */
#ifndef REGMAP_H
#define REGMAP_H

#include <stdint.h>
#include <stdbool.h>

#define IR_TEMP_BASE        0
#define IR_STATUS_BASE      8
#define IR_ALARM_MAP        16
#define IR_FAULT_MAP        17
#define IR_FW_VERSION       18
#define IR_SCAN_COUNT       19
#define IR_COUNT            20

#define HR_HIGH_BASE        0
#define HR_LOW_BASE         8
#define HR_EN_BASE          16
#define HR_HYST             24
#define HR_SLAVE_ADDR       25
#define HR_BAUD             26
#define HR_MUTE             27
#define HR_COMMAND          28
#define HR_COUNT            29

#define CMD_RESTORE_DEFAULTS 0xA55Au

#define MB_EX_NONE              0x00
#define MB_EX_ILLEGAL_FUNCTION  0x01
#define MB_EX_ILLEGAL_ADDRESS   0x02
#define MB_EX_ILLEGAL_VALUE     0x03

/* 写操作产生的事件，由主循环处理 */
#define EV_PARAMS_CHANGED   (1u << 0)
#define EV_RESTORE_DEFAULTS (1u << 1)
extern volatile uint32_t g_regmap_events;

uint8_t regmap_read_input(uint16_t addr, uint16_t qty, uint16_t *out);
uint8_t regmap_read_holding(uint16_t addr, uint16_t qty, uint16_t *out);
/** 整体校验后原子生效：任一值非法则全部不生效 */
uint8_t regmap_write_holding(uint16_t addr, uint16_t qty, const uint16_t *vals);

#endif
