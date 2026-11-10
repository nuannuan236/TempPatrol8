"""CRC16 测试：标准校验值、经典示例帧、与固件相同的测试向量。"""

import random

import pytest

from tempmon.crc import append_crc, check_crc, crc16


def test_check_value():
    # CRC-16/MODBUS 的标准校验值（输入 "123456789"）
    assert crc16(b"123456789") == 0x4B37


@pytest.mark.parametrize("body, crc_bytes", [
    (bytes.fromhex("01 03 00 00 00 0A"), bytes.fromhex("C5 CD")),       # 经典示例：读 10 个保持寄存器
    (bytes.fromhex("01 06 00 01 00 03"), bytes.fromhex("98 0B")),       # 写单个寄存器
    (bytes.fromhex("11 03 00 6B 00 03"), bytes.fromhex("76 87")),       # Modbus 规范文档中的示例帧
])
def test_known_frames(body, crc_bytes):
    assert append_crc(body)[-2:] == crc_bytes


def test_empty_is_init_value():
    assert crc16(b"") == 0xFFFF


def test_roundtrip_and_single_bit_errors():
    rnd = random.Random(1234)
    for _ in range(200):
        body = bytes(rnd.randrange(256) for _ in range(rnd.randrange(2, 60)))
        frame = append_crc(body)
        assert check_crc(frame)
        # 任意单比特翻转都必须被检出（CRC16 对单比特错误检出率 100%）
        i = rnd.randrange(len(frame))
        bad = bytearray(frame)
        bad[i] ^= 1 << rnd.randrange(8)
        assert not check_crc(bytes(bad))


def test_low_byte_first():
    frame = append_crc(b"\x01\x03\x00\x00\x00\x0A")
    c = crc16(frame[:-2])
    assert frame[-2] == c & 0xFF and frame[-1] == c >> 8


def test_too_short():
    assert not check_crc(b"\x01\x02")


def test_crc8_maxim():
    """1-Wire CRC8：Maxim AN27 的 ROM 示例、DS18B20 上电暂存器（与固件单元测试相同的向量）。"""
    from tempmon.crc import crc8_maxim
    assert crc8_maxim(bytes.fromhex("021CB801000000")) == 0xA2
    assert crc8_maxim(bytes.fromhex("50054B467FFF0C10")) == 0x1C
    assert crc8_maxim(b"") == 0
