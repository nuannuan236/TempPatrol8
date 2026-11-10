/**
 * @file patrol.h
 * @brief 8 工位温度巡检：8 个 DS18B20 并联在一条 1-Wire 总线上，按工位绑定的 ROM 码逐个读取
 *
 * 非阻塞状态机，主循环每次调用 patrol_poll()，每次只做一小步（最长约 15 ms），
 * 中间主循环可以处理 Modbus 请求。每个周期（PATROL_PERIOD_MS = 1 s）：
 *   1. （有扫描请求时）Search ROM，每步找一个探头；结束后给所有探头写 12 位配置与复位标记；
 *   2. Skip ROM + Convert T，所有探头同时转换；
 *   3. 每 10 ms 发一个读时隙查询是否转换完成（最多等 800 ms）；
 *   4. 每步用 Match ROM 读一个探头的暂存器（已绑定工位 + 扫描列表，去重）；
 *   5. 全部读完后更新各工位温度、故障与报警状态。
 * 上电后第一个周期先扫描一次总线。
 */
#ifndef PATROL_H
#define PATROL_H

#include <stdint.h>

void patrol_init(void);
/** 主循环中反复调用；now_ms 为毫秒时基（HAL_GetTick） */
void patrol_poll(uint32_t now_ms);
/** 请求在下一个周期开始时扫描总线（保持寄存器 28 写 0x5343） */
void patrol_request_scan(void);

#endif
