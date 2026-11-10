/**
 * @file mb_crc.h
 * @brief Modbus RTU CRC16（多项式 0xA001 反射，初值 0xFFFF，低字节在前发送）
 */
#ifndef MB_CRC_H
#define MB_CRC_H

#include <stdint.h>
#include <stddef.h>

uint16_t mb_crc16(const uint8_t *data, size_t len);

#endif
