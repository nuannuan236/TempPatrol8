"""从机模型（模拟器）协议测试：与固件 host_tests/test_logic.c 中的 Modbus 用例一一对应。"""

import pytest

from tempmon import regmap as rm
from tempmon.alarm import alarm_eval
from tempmon.crc import append_crc, check_crc
from tempmon.slave_model import ChannelSim, SlaveModel, request_length


@pytest.fixture
def m():
    return SlaveModel(slave_addr=1, channels=[ChannelSim(base=20.0 + i, amplitude=0, noise=0) for i in range(8)])


def req(*b):
    return append_crc(bytes(b))


def regs_of(resp):
    n = resp[2] // 2
    return [int.from_bytes(resp[3 + 2 * i:5 + 2 * i], "big") for i in range(n)]


# ---------------------------------------------------------------- 报警回差
def test_alarm_hysteresis_sequence():
    H, L, hy = 6000, 0, 50
    seq = [(5999, 0), (6000, 0), (6001, rm.ST_HIGH), (5960, rm.ST_HIGH), (5950, rm.ST_HIGH), (5949, 0),
           (-1, rm.ST_LOW), (40, rm.ST_LOW), (51, 0)]
    s = 0
    for t, expect in seq:
        s = alarm_eval(s, t, True, True, H, L, hy)
        assert s == expect, t
    assert alarm_eval(rm.ST_HIGH, 9000, True, False, H, L, hy) == 0
    assert alarm_eval(rm.ST_HIGH, 9000, False, True, H, L, hy) == 0


# ---------------------------------------------------------------- 读
def test_fc03_read_defaults(m):
    r = m.process_frame(req(1, 3, 0, 0, 0, 3))
    assert check_crc(r) and r[:3] == bytes((1, 3, 6)) and regs_of(r) == [6000] * 3


def test_fc04_read_inputs(m):
    m.patrol(0)
    r = m.process_frame(req(1, 4, 0, 0, 0, 20))
    regs = regs_of(r)
    assert regs[0] == 2000 and regs[7] == 2700
    assert regs[8] == rm.ST_ENABLED
    assert regs[18] == 0x0100 and regs[19] == 1


def test_fault_after_three_failures(m):
    m.channels[1].unplugged = True
    for k in range(3):
        m.patrol(k)
        _, regs = m.read_input(0, 20)
        if k < 2:
            assert not regs[9] & rm.ST_FAULT
    assert regs[1] == 0x8000 and regs[9] & rm.ST_FAULT and regs[17] == 0b10
    m.channels[1].unplugged = False
    m.patrol(4)
    _, regs = m.read_input(0, 20)
    assert regs[1] == 2100 and not regs[9] & rm.ST_FAULT    # 重新插上后自动恢复


def test_disabled_channel_no_fault_no_alarm(m):
    m.params.enable[0] = False
    m.channels[0].unplugged = True
    m.channels[0].override = 99.0
    for k in range(4):
        m.patrol(k)
    _, regs = m.read_input(8, 1)
    assert regs == [0]


def test_alarm_via_patrol(m):
    m.channels[2].override = 61.0
    m.patrol(0)
    _, regs = m.read_input(0, 20)
    assert regs[10] == rm.ST_ENABLED | rm.ST_HIGH and regs[16] == 0b100
    m.channels[2].override = 59.6         # 回差区内保持
    m.patrol(1)
    assert m.status[2] & rm.ST_HIGH
    m.channels[2].override = 59.4
    m.patrol(2)
    assert not m.status[2] & rm.ST_HIGH


# ---------------------------------------------------------------- 写
def test_fc06_write_echo(m):
    f = req(1, 6, 0, 0, 0x13, 0x88)          # CH1 上限 50.00
    assert m.process_frame(f) == f and m.params.high[0] == 5000


def test_fc06_low_not_below_high(m):
    r = m.process_frame(req(1, 6, 0, 8, 0x17, 0x70))      # CH1 下限 60.00 = 上限
    assert r[1:3] == bytes((0x86, 3)) and m.params.low[0] == 0


def test_fc16_write_and_atomicity(m):
    f = req(1, 0x10, 0, 7, 0, 2, 4, 0x13, 0x88, 0x03, 0xE8)  # H8=50.00, L1=10.00
    assert m.process_frame(f) == append_crc(f[:6])
    assert m.params.high[7] == 5000 and m.params.low[0] == 1000
    m2 = SlaveModel()
    r = m2.process_frame(req(1, 0x10, 0, 0, 0, 2, 4, 0x03, 0xE8, 0xFF, 0xFF))   # H2=-0.01 <= L2 → 整体拒绝
    assert r[1:3] == bytes((0x90, 3)) and m2.params.high[0] == 6000


def test_fc16_bytecount_mismatch(m):
    r = m.process_frame(req(1, 0x10, 0, 0, 0, 2, 2, 0, 1))
    assert r[1:3] == bytes((0x90, 3))


@pytest.mark.parametrize("frame, code", [
    (req(1, 5, 0, 0, 0xFF, 0), 1),             # 不支持的功能码
    (req(1, 3, 0, 28, 0, 2), 2),               # 28~29 越界
    (req(1, 4, 0, 19, 0, 2), 2),               # 输入寄存器 19~20 越界
    (req(1, 4, 0, 0, 0, 0), 3),                # 数量 0
    (req(1, 3, 0, 0, 0, 126), 3),              # 数量超过 125
    (req(1, 6, 0, 25, 0, 248), 3),             # 从机地址 248
    (req(1, 6, 0, 26, 0, 5), 3),               # 波特率代码 5
    (req(1, 6, 0, 16, 0, 2), 3),               # 使能只能 0/1
    (req(1, 6, 0, 24, 0x03, 0xE9), 3),         # 回差 10.01
    (req(1, 6, 0, 28, 0x12, 0x34), 3),         # 命令值非法
])
def test_exceptions(m, frame, code):
    r = m.process_frame(frame)
    assert check_crc(r) and r[1] == frame[1] | 0x80 and r[2] == code


def test_mute_and_command(m):
    assert m.process_frame(req(1, 6, 0, 27, 0, 1)) is not None and m.muted
    assert regs_of(m.process_frame(req(1, 3, 0, 27, 0, 2))) == [1, 0]
    m.params.high[0] = 5000
    m.process_frame(req(1, 6, 0, 28, 0xA5, 0x5A))
    m.patrol(0)
    assert m.params.high[0] == 6000 and not m.muted


def test_address_change_takes_effect_after_restart(m):
    m.process_frame(req(1, 6, 0, 25, 0, 9))
    assert m.params.slave_addr == 9
    assert m.process_frame(req(1, 3, 0, 0, 0, 1)) is not None      # 运行中仍用旧地址
    assert m.process_frame(req(9, 3, 0, 0, 0, 1)) is None


def test_broadcast(m):
    assert m.process_frame(req(0, 6, 0, 24, 0, 100)) is None and m.params.hyst == 100
    assert m.process_frame(req(0, 3, 0, 0, 0, 1)) is None


def test_discard_bad_frames(m):
    assert m.process_frame(req(2, 3, 0, 0, 0, 1)) is None          # 地址不符
    bad = bytearray(req(1, 3, 0, 0, 0, 1))
    bad[-1] ^= 0xFF
    assert m.process_frame(bytes(bad)) is None                     # CRC 错误
    assert m.process_frame(b"\x01\x03\x00") is None                # 太短


def test_request_length():
    assert request_length(req(1, 3, 0, 0, 0, 1)) == 8
    assert request_length(req(1, 0x10, 0, 0, 0, 2, 4, 0, 1, 0, 2)) == 13
    assert request_length(b"\x01\x10\x00") is None
    assert request_length(b"\x01") is None
