/**
 * @file alarm.h
 * @brief 带回差的上下限报警判断（纯逻辑，无硬件依赖）
 *
 * 规则（以上限为例）：
 *   未报警时，温度 > 上限      → 置位超上限报警；
 *   已报警时，温度 < 上限-回差 → 清除报警；
 *   介于两者之间保持原状态，避免温度在门限附近抖动导致报警反复跳变。
 * 下限对称处理：温度 < 下限置位，温度 > 下限+回差清除。
 * 通道未使能或数据无效（故障）时清除上下限报警位。
 */
#ifndef ALARM_H
#define ALARM_H

#include <stdint.h>
#include <stdbool.h>

/**
 * @param prev_status 上一次的状态位（只使用 ST_HIGH / ST_LOW）
 * @param temp        当前温度，0.01 °C
 * @param valid       温度是否有效
 * @param enabled     通道是否使能
 * @return 新的 ST_HIGH / ST_LOW 位
 */
uint16_t alarm_eval(uint16_t prev_status, int16_t temp, bool valid, bool enabled,
                    int16_t high, int16_t low, uint16_t hyst);

#endif
