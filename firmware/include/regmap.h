/**
 * @file regmap.h
 * @brief Modbus 寄存器映射（地址从 0 开始）
 *
 * 输入寄存器（功能码 04，只读）
 *   0~7    CH1~CH8 温度，int16，0.01 °C；故障或未绑定时 -32768 (0x8000)
 *   8~15   CH1~CH8 状态：bit0 超上限 bit1 超下限 bit2 传感器故障 bit3 已使能 bit4 未绑定
 *   16     报警汇总位图（bit i = 第 i+1 路超上限或超下限）
 *   17     故障汇总位图（bit i = 第 i+1 路传感器故障）
 *   18     固件版本（0x0200 = v2.0）
 *   19     巡检计数（每完成一轮巡检 +1，回绕；上位机可据此判断数据是否在刷新）
 *   20     1-Wire 总线状态：0 正常 1 短路（DQ 被拉低） 2 无存在脉冲
 *   21~28  CH1~CH8 最近一次读取结果：0 正常 1 未绑定 2 总线短路 3 无存在脉冲
 *          4 探头无应答（全 FF/全 00） 5 CRC 错误 6 疑似上电默认值 85 °C 7 超出 -55~125 °C
 *   29     扫描序号（每完成一次总线扫描 +1，回绕）
 *   30     扫描结果：低 8 位 = 找到的探头数；bit13 正在扫描 bit14 扫描出错 bit15 超过 10 个只列出前 10 个
 *   31~70  扫描到的探头 1~10 的 ROM 码，每个 4 个寄存器；寄存器高字节在前，
 *          按总线发送顺序排列（第 1 字节 = 家族码 0x28，第 8 字节 = CRC）；空位为 0
 *   71~80  扫描到的探头 1~10 的实时温度，int16，0.01 °C；读失败或空位 -32768
 *
 * 保持寄存器（功能码 03 读 / 06 写单个 / 16 写多个）
 *   0~7    CH1~CH8 上限，int16，0.01 °C，-2000~12500，默认 6000
 *   8~15   CH1~CH8 下限，int16，0.01 °C，-2000~12500，须小于上限，默认 0
 *   16~23  CH1~CH8 使能，0/1，默认 1
 *   24     报警回差，0.01 °C，0~1000，默认 50
 *   25     从机地址，1~247，默认 1，保存后重启生效
 *   26     波特率代码 0=9600 1=19200 2=38400 3=57600 4=115200，默认 0，保存后重启生效
 *   27     蜂鸣器消音，0/1，不保存
 *   28     命令（读出恒为 0）：0xA55A 恢复默认参数并重启（保留绑定）；
 *          0x5343 扫描总线；0x4342 清除全部绑定
 *   29~60  工位 1~8 绑定的 ROM 码，每工位 4 个寄存器（格式同输入寄存器 31~70），全 0 = 未绑定；
 *          须用功能码 16 一次写完 4 个。家族码不是 0x28、CRC8 错误、与其他工位重复 → 异常 03
 *
 * 异常码：01 非法功能码，02 非法地址（含越界），03 非法数据值（范围、下限>=上限、数量）
 * 写入合法时参数先在内存生效，约 1 s 后自动保存到 Flash（绑定表同样）。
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
#define IR_BUS_STATUS       20
#define IR_REASON_BASE      21
#define IR_SCAN_SEQ         29
#define IR_SCAN_INFO        30
#define IR_SCAN_ROM_BASE    31
#define IR_SCAN_TEMP_BASE   71
#define IR_COUNT            81

#define HR_HIGH_BASE        0
#define HR_LOW_BASE         8
#define HR_EN_BASE          16
#define HR_HYST             24
#define HR_SLAVE_ADDR       25
#define HR_BAUD             26
#define HR_MUTE             27
#define HR_COMMAND          28
#define HR_BIND_BASE        29
#define HR_COUNT            61

#define ROM_REGS            4       /* 一个 ROM 码占 4 个寄存器 */

#define CMD_RESTORE_DEFAULTS 0xA55Au
#define CMD_SCAN_BUS         0x5343u
#define CMD_CLEAR_BIND       0x4342u

#define MB_EX_NONE              0x00
#define MB_EX_ILLEGAL_FUNCTION  0x01
#define MB_EX_ILLEGAL_ADDRESS   0x02
#define MB_EX_ILLEGAL_VALUE     0x03

/* 写操作产生的事件，由主循环处理 */
#define EV_PARAMS_CHANGED   (1u << 0)
#define EV_RESTORE_DEFAULTS (1u << 1)
#define EV_SCAN_REQUEST     (1u << 2)
extern volatile uint32_t g_regmap_events;

uint8_t regmap_read_input(uint16_t addr, uint16_t qty, uint16_t *out);
uint8_t regmap_read_holding(uint16_t addr, uint16_t qty, uint16_t *out);
/** 整体校验后原子生效：任一值非法则全部不生效 */
uint8_t regmap_write_holding(uint16_t addr, uint16_t qty, const uint16_t *vals);

#endif
