/**
 * @file mb_port.h
 * @brief Modbus RTU 物理层：USART1 + RS485 方向控制 + TIM2 帧间隔计时
 *
 * 帧界定（Modbus over Serial Line V1.02 §2.5.1.1）：
 *   - 字符间静默 > 3.5 字符时间 → 一帧结束；
 *   - 帧内字符间隔 > 1.5 字符时间 → 该帧作废；
 *   - 波特率 > 19200 时使用固定值 t1.5 = 750 µs、t3.5 = 1750 µs。
 * 字符时间按 11 位计算（规范要求每字符 11 位），对 8N1 的主机更宽松。
 * TIM2 以 1 MHz 计数：每收到一个字节清零，比较通道 1 在 t3.5 处触发中断。
 */
#ifndef MB_PORT_H
#define MB_PORT_H

#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

void mb_port_init(uint32_t baud);
/** 取一帧完整请求；无则返回 0。取走后接收缓冲区被锁定，直到 mb_port_send / mb_port_rx_release */
size_t mb_port_get_frame(uint8_t *buf, size_t max);
/** 发送应答（中断方式），发送完成后自动切回接收 */
void mb_port_send(const uint8_t *buf, size_t len);
/** 不应答时调用，重新开始接收 */
void mb_port_rx_release(void);
/** 是否正在发送 */
bool mb_port_busy(void);

void mb_port_uart_isr(void);
void mb_port_tim_isr(void);

#endif
