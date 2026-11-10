/**
 * @file mb_crc.h
 * @brief 校验算法
 *   - Modbus RTU CRC16（多项式 0xA001 反射，初值 0xFFFF，低字节在前发送）
 *   - 1-Wire CRC8（Maxim/Dallas，多项式 X^8+X^5+X^4+1，反射形式 0x8C，初值 0；
 *     DS18B20 手册 "CRC Generation"）：用于 ROM 码（前 7 字节 → 第 8 字节）和暂存器（前 8 字节 → 第 9 字节）
 */
#ifndef MB_CRC_H
#define MB_CRC_H

#include <stdint.h>
#include <stddef.h>

uint16_t mb_crc16(const uint8_t *data, size_t len);
uint8_t  ow_crc8(const uint8_t *data, size_t len);

#endif
