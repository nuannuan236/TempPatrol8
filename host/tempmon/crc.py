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


def crc8_maxim(data: bytes) -> int:
    """1-Wire CRC8（Maxim/Dallas，X^8+X^5+X^4+1，反射形式 0x8C，初值 0）。与固件 mb_crc.c 的 ow_crc8 相同。"""
    crc = 0
    for b in data:
        for _ in range(8):
            mix = (crc ^ b) & 1
            crc >>= 1
            if mix:
                crc ^= 0x8C
            b >>= 1
    return crc
