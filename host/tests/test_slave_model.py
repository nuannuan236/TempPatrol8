"""从机模型（模拟器）协议测试：与固件 host_tests/test_logic.c 中的 Modbus 用例一一对应。"""

import pytest

from tempmon import regmap as rm
from tempmon.alarm import alarm_eval
from tempmon.crc import append_crc, check_crc
from tempmon.slave_model import ProbeSim, SlaveModel, ds_centi, make_rom, request_length


def quiet_probes(n=8):
    return [ProbeSim(make_rom(500 + i), base=20.0 + i, amplitude=0, noise=0) for i in range(n)]


@pytest.fixture
def m():
    return SlaveModel(slave_addr=1, probes=quiet_probes())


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
    assert regs[18] == 0x0200 and regs[19] == 1


def test_fault_after_three_failures(m):
    m.probes[1].present = False
    for k in range(3):
        m.patrol(k)
        _, regs = m.read_input(0, 20)
        if k < 2:
            assert not regs[9] & rm.ST_FAULT
    assert regs[1] == 0x8000 and regs[9] & rm.ST_FAULT and regs[17] == 0b10
    assert m.reason[1] == rm.RSN_NO_RESPONSE and m.bus_status == rm.BUS_OK
    m.probes[1].present = True
    m.patrol(4)
    _, regs = m.read_input(0, 20)
    assert regs[1] == 2100 and not regs[9] & rm.ST_FAULT    # 重新插上后自动恢复


def test_disabled_channel_no_fault_no_alarm(m):
    m.params.enable[0] = False
    m.probes[0].present = False
    for k in range(4):
        m.patrol(k)
    _, regs = m.read_input(8, 1)
    assert regs == [0]


def test_alarm_via_patrol(m):
    m.probes[2].override = 61.0
    m.patrol(0)
    _, regs = m.read_input(0, 20)
    assert regs[10] == rm.ST_ENABLED | rm.ST_HIGH and regs[16] == 0b100
    m.probes[2].override = 59.6         # 回差区内保持（量化后 59.63）
    m.patrol(1)
    assert m.status[2] & rm.ST_HIGH
    m.probes[2].override = 59.4         # 量化后 59.38 < 59.50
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
    (req(1, 3, 0, 60, 0, 2), 2),               # 保持寄存器 60~61 越界
    (req(1, 4, 0, 80, 0, 2), 2),               # 输入寄存器 80~81 越界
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
    assert m.bindings[0] == m.probes[0].rom                       # 恢复默认不清除绑定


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


# ---------------------------------------------------------------- DS18B20 / 绑定
def write_rom(m, station, rom):
    regs = rm.rom_to_regs(rom)
    body = [1, 0x10, 0, rm.HR_BIND_BASE + station * rm.ROM_REGS, 0, 4, 8]
    for r in regs:
        body += [r >> 8, r & 0xFF]
    return m.process_frame(req(*body))


def test_ds_quantization():
    assert ds_centi(25.0625) == 2506 and ds_centi(-10.125) == -1013 and ds_centi(85.0) == 8500
    assert ds_centi(20.03) == 2000          # 1/16 °C 分辨率


def test_default_bound_and_rom_registers(m):
    _, regs = m.read_holding(rm.HR_BIND_BASE, 4)
    assert rm.rom_from_regs(regs) == m.probes[0].rom
    m.patrol(0)
    _, ir = m.read_input(0, rm.IR_COUNT)
    assert ir[rm.IR_SCAN_SEQ] == 1 and ir[rm.IR_SCAN_INFO] == 8 and ir[rm.IR_BUS_STATUS] == rm.BUS_OK
    snap = rm.Snapshot.from_registers(ir)
    assert sorted(e.rom for e in snap.scanned) == sorted(p.rom for p in m.probes)
    assert [e.rom for e in snap.scanned] == sorted((p.rom for p in m.probes), key=rm.search_order_key)
    t = {e.rom: e.temp for e in snap.scanned}
    assert t[m.probes[3].rom] == 23.0


def test_unbound_station(m):
    m.bindings[6] = None
    m.patrol(0)
    assert m.status[6] == rm.ST_UNBOUND | rm.ST_ENABLED and m.temp[6] == -32768 and m.reason[6] == rm.RSN_UNBOUND
    assert not (m.read_input(rm.IR_FAULT_MAP, 1)[1][0] & (1 << 6))


def test_bind_by_rom_not_position(m):
    """工位 1 改绑探头 5（先清工位 5）：工位 1 显示探头 5 的温度。"""
    rom5 = m.probes[4].rom
    assert write_rom(m, 4, None) is not None
    assert write_rom(m, 0, rom5) is not None
    m.patrol(0)
    assert m.temp[0] == 2400 and m.bindings[4] is None and m.saved_bindings[0] == rom5


def test_bind_rejects_duplicate_and_bad_crc(m):
    r = write_rom(m, 1, m.probes[0].rom)                            # 已绑定在工位 1
    assert r[1:3] == bytes((0x90, 3)) and m.bindings[1] == m.probes[1].rom
    bad = m.probes[1].rom[:7] + bytes((m.probes[1].rom[7] ^ 0xFF,))
    r = write_rom(m, 1, bad)
    assert r[1:3] == bytes((0x90, 3))
    r = m.process_frame(req(1, 6, 0, rm.HR_BIND_BASE, 0x28, 0x01))   # 只写 1 个寄存器
    assert r[1:3] == bytes((0x86, 3))


def test_swap_two_stations_atomically(m):
    a, b = m.probes[0].rom, m.probes[1].rom
    regs = rm.rom_to_regs(b) + rm.rom_to_regs(a)
    body = [1, 0x10, 0, rm.HR_BIND_BASE, 0, 8, 16]
    for r in regs:
        body += [r >> 8, r & 0xFF]
    assert m.process_frame(req(*body)) is not None
    assert m.bindings[:2] == [b, a]


def test_clear_bindings_and_scan_command(m):
    m.patrol(0)
    assert m.process_frame(req(1, 6, 0, 28, 0x43, 0x42)) is not None
    assert m.bindings == [None] * 8 and m.saved_bindings == [None] * 8
    m.probes.append(ProbeSim(make_rom(999), base=30.0, amplitude=0, noise=0))
    assert m.process_frame(req(1, 6, 0, 28, 0x53, 0x43)) is not None
    m.patrol(1)
    assert m.scan_seq == 2 and m.scan_info & 0xFF == 9
    assert all(s == rm.ST_UNBOUND | rm.ST_ENABLED for s in m.status)


def test_scan_truncated_over_ten(m):
    m.probes += quiet_probes(12)[8:] + [ProbeSim(make_rom(900 + i), base=25.0) for i in range(2)]
    m.patrol(0)
    assert m.scan_info == rm.SCAN_MAX | rm.SCAN_INFO_TRUNC


def test_bus_short_and_no_presence(m):
    m.bus_short = True
    m.scan_requested = True
    for k in range(3):
        m.patrol(k)
    assert m.bus_status == rm.BUS_SHORT and all(r == rm.RSN_BUS_SHORT for r in m.reason)
    assert all(s & rm.ST_FAULT for s in m.status) and m.scan_info & rm.SCAN_INFO_ERR
    m.bus_short = False
    for p in m.probes:
        p.present = False
    m.patrol(3)
    assert m.bus_status == rm.BUS_NO_PRESENCE and m.reason[0] == rm.RSN_NO_PRESENCE


def test_crc_error_reason(m):
    m.probes[3].crc_error = True
    m.patrol(0)
    assert m.reason[3] == rm.RSN_CRC and not m.status[3] & rm.ST_FAULT


def test_hand_warming_shows_in_scan_temp(m):
    m.patrol(0)
    i = m.scan_rom.index(m.probes[6].rom)
    before = m.scan_temp[i]
    m.probes[6].warm = 6.0
    m.patrol(1)
    assert m.scan_temp[i] - before == 600
