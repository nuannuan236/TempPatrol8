/**
 * @file modbus_slave.h
 * @brief Modbus RTU 从机协议层（纯逻辑：输入一帧请求，输出一帧应答）
 *
 * 支持功能码 03/04/06/16；地址 0 为广播（只执行写操作，不应答）。
 * CRC 错误、地址不符、帧长不足的请求直接丢弃（不应答），符合 Modbus 规范。
 */
#ifndef MODBUS_SLAVE_H
#define MODBUS_SLAVE_H

#include <stdint.h>
#include <stddef.h>

#define MB_FRAME_MAX        256
#define MB_MAX_READ_REGS    125
#define MB_MAX_WRITE_REGS   123

/**
 * @param req      请求帧（含地址与 CRC）
 * @param len      请求帧长度
 * @param my_addr  本机从机地址
 * @param resp     应答缓冲区（至少 MB_FRAME_MAX 字节）
 * @return 应答帧长度；0 表示不应答
 */
size_t mb_slave_process(const uint8_t *req, size_t len, uint8_t my_addr, uint8_t *resp);

#endif
