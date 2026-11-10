"""Modbus RTU CRC16：多项式 0xA001（反射），初值 0xFFFF，低字节在前发送。与固件 mb_crc.c 相同。"""


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc


def append_crc(frame: bytes) -> bytes:
    """在帧末尾附加 CRC（低字节在前）。"""
    c = crc16(frame)
    return bytes(frame) + bytes((c & 0xFF, c >> 8))


def check_crc(frame: bytes) -> bool:
    """校验以 CRC 结尾的完整帧。"""
    if len(frame) < 3:
        return False
    c = crc16(frame[:-2])
    return frame[-2] == (c & 0xFF) and frame[-1] == (c >> 8)
