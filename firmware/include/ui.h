/**
 * @file ui.h
 * @brief 报警灯、蜂鸣器、按键、运行灯（每 10 ms 调用一次）
 *
 * 报警灯：超上限/超下限常亮；传感器故障 2 Hz 闪烁；正常或未使能熄灭。
 * 蜂鸣器：任一使能通道报警或故障时 0.5 s 响 / 0.5 s 停；
 *         按键或写保持寄存器 27=1 消音；出现新的报警通道时自动解除消音。
 * 运行灯：PC13 1 Hz 闪烁。
 */
#ifndef UI_H
#define UI_H

#include <stdbool.h>

void ui_tick_10ms(void);
/** 上电检测：按住按键 KEY_RESTORE_MS 返回 true（期间报警灯流水提示） */
bool ui_boot_restore_requested(void);
/** 恢复默认成功后的提示：8 个报警灯同时闪 3 次 */
void ui_flash_all(int times);

#endif
