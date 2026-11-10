"""寄存器映射测试：地址常量与固件一致、温度编解码、状态位、参数打包与校验。"""

import re
from pathlib import Path

import pytest

from tempmon import regmap as rm
from tempmon.crc import crc8_maxim

FIRMWARE_REGMAP = Path(__file__).resolve().parents[2] / "firmware" / "include" / "regmap.h"
FIRMWARE_CONFIG = Path(__file__).resolve().parents[2] / "firmware" / "include" / "config.h"
FIRMWARE_APP = Path(__file__).resolve().parents[2] / "firmware" / "include" / "app.h"


def c_defines(path: Path) -> dict[str, int]:
    """解析 #define NAME 值：支持十进制、十六进制、负数和 (1u << n)。"""
    out = {}
    text = path.read_text(encoding="utf-8")
    for m in re.finditer(r"^#define\s+(\w+)\s+\(?(-?(?:0x[0-9A-Fa-f]+|\d+))u?\)?", text, re.M):
        out[m.group(1)] = int(m.group(2), 0)
    for m in re.finditer(r"^#define\s+(\w+)\s+\(\s*1u?\s*<<\s*(\d+)\s*\)", text, re.M):
        out[m.group(1)] = 1 << int(m.group(2))
    return out


@pytest.mark.skipif(not FIRMWARE_REGMAP.exists(), reason="未找到固件源码")
def test_addresses_match_firmware():
    """上位机寄存器地址必须与固件 regmap.h 完全一致，防止两边改了一边。"""
    c = c_defines(FIRMWARE_REGMAP)
    names = ["IR_TEMP_BASE", "IR_STATUS_BASE", "IR_ALARM_MAP", "IR_FAULT_MAP", "IR_FW_VERSION", "IR_SCAN_COUNT",
             "IR_BUS_STATUS", "IR_REASON_BASE", "IR_SCAN_SEQ", "IR_SCAN_INFO", "IR_SCAN_ROM_BASE", "IR_SCAN_TEMP_BASE",
             "IR_COUNT", "HR_HIGH_BASE", "HR_LOW_BASE", "HR_EN_BASE", "HR_HYST", "HR_SLAVE_ADDR", "HR_BAUD",
             "HR_MUTE", "HR_COMMAND", "HR_BIND_BASE", "HR_COUNT", "ROM_REGS",
             "CMD_RESTORE_DEFAULTS", "CMD_SCAN_BUS", "CMD_CLEAR_BIND"]
    for n in names:
        assert getattr(rm, n) == c[n], n


@pytest.mark.skipif(not FIRMWARE_APP.exists(), reason="未找到固件源码")
def test_status_codes_match_firmware():
    """状态位、读取结果码、总线状态、扫描标志与固件 app.h 一致。"""
    c = c_defines(FIRMWARE_APP)
    names = ["ST_HIGH", "ST_LOW", "ST_FAULT", "ST_ENABLED", "ST_UNBOUND",
             "RSN_OK", "RSN_UNBOUND", "RSN_BUS_SHORT", "RSN_NO_PRESENCE", "RSN_NO_RESPONSE", "RSN_CRC", "RSN_POR85",
             "RSN_RANGE", "BUS_OK", "BUS_SHORT", "BUS_NO_PRESENCE", "SCAN_INFO_BUSY", "SCAN_INFO_ERR", "SCAN_INFO_TRUNC"]
    for n in names:
        assert getattr(rm, n) == c[n], n
    assert set(rm.REASON_TEXT) == {c[n] for n in names if n.startswith("RSN_")}


@pytest.mark.skipif(not FIRMWARE_CONFIG.exists(), reason="未找到固件源码")
def test_defaults_match_firmware():
    c = c_defines(FIRMWARE_CONFIG)
    assert rm.DEF_HIGH == c["DEF_HIGH_LIMIT"]
    assert rm.DEF_LOW == c["DEF_LOW_LIMIT"]
    assert rm.DEF_HYST == c["DEF_HYST"]
    assert rm.TEMP_LIMIT_MIN == c["TEMP_LIMIT_MIN"]
    assert rm.TEMP_LIMIT_MAX == c["TEMP_LIMIT_MAX"]
    assert rm.HYST_MAX == c["HYST_MAX"]
    assert rm.SCAN_MAX == c["SCAN_MAX"]
    assert rm.CH_NUM == c["CH_NUM"]


def test_register_layout():
    assert rm.IR_STATUS_BASE == rm.IR_TEMP_BASE + rm.CH_NUM
    assert rm.IR_ALARM_MAP == rm.IR_STATUS_BASE + rm.CH_NUM
    assert rm.HR_LOW_BASE == rm.HR_HIGH_BASE + rm.CH_NUM
    assert rm.HR_EN_BASE == rm.HR_LOW_BASE + rm.CH_NUM
    assert rm.HR_HYST == rm.HR_EN_BASE + rm.CH_NUM
    assert rm.HR_PARAM_COUNT == rm.HR_BAUD + 1
    assert rm.IR_REASON_BASE == rm.IR_BUS_STATUS + 1 and rm.IR_SCAN_SEQ == rm.IR_REASON_BASE + rm.CH_NUM
    assert rm.IR_SCAN_TEMP_BASE == rm.IR_SCAN_ROM_BASE + rm.SCAN_MAX * rm.ROM_REGS
    assert rm.IR_COUNT == rm.IR_SCAN_TEMP_BASE + rm.SCAN_MAX
    assert rm.HR_COUNT == rm.HR_BIND_BASE + rm.CH_NUM * rm.ROM_REGS


@pytest.mark.parametrize("raw, celsius", [
    (2534, 25.34), (0, 0.0), (15000, 150.0), (0xF830, -20.0), (0xFFFF, -0.01), (0x8000, None),
])
def test_decode_temp(raw, celsius):
    assert rm.decode_temp(raw) == celsius


@pytest.mark.parametrize("celsius, raw", [(25.34, 2534), (-20.0, 0xF830), (150.0, 15000), (-0.004, 0), (0.005, 0)])
def test_encode_centi(celsius, raw):
    assert rm.encode_centi(celsius) == raw


def test_s16_u16():
    assert rm.to_s16(0xFFFF) == -1
    assert rm.to_s16(0x7FFF) == 32767
    assert rm.to_u16(-1) == 0xFFFF


@pytest.mark.parametrize("word, text", [
    (0, "未使能"),
    (rm.ST_ENABLED, "正常"),
    (rm.ST_ENABLED | rm.ST_HIGH, "超上限"),
    (rm.ST_ENABLED | rm.ST_LOW, "超下限"),
    (rm.ST_ENABLED | rm.ST_FAULT, "传感器故障"),
    (rm.ST_ENABLED | rm.ST_FAULT | rm.ST_HIGH, "传感器故障"),   # 故障优先显示
    (rm.ST_ENABLED | rm.ST_UNBOUND, "未绑定"),
    (rm.ST_UNBOUND, "未绑定"),
])
def test_status_text(word, text):
    assert rm.ChannelStatus.from_word(word).text == text


def _rom(hex7: str) -> bytes:
    b = bytes.fromhex(hex7)
    return b + bytes((crc8_maxim(b),))


ROM_A = _rom("28FF641E0F1603")
ROM_B = _rom("28010203040506")


def test_snapshot_from_registers():
    regs = [2500, 0x8000, 6100, 0, 0, 0, 0, 0] + [8, 12, 9, 8, 8, 8, 8, 24] + [0b100, 0b10, 0x0200, 42]
    regs += [rm.BUS_OK] + [0, 4, 0, 0, 0, 0, 0, 1] + [3, 2 | rm.SCAN_INFO_TRUNC]
    regs += rm.rom_to_regs(ROM_A) + rm.rom_to_regs(ROM_B) + [0] * (rm.ROM_REGS * 8)
    regs += [rm.to_u16(-1234), 0x8000] + [0x8000] * 8
    assert len(regs) == rm.IR_COUNT
    s = rm.Snapshot.from_registers(regs)
    assert s.temps[:3] == [25.0, None, 61.0]
    assert s.status[1].fault and s.status[2].high and s.status[7].unbound
    assert s.alarm_map == 4 and s.fault_map == 2
    assert s.fw_text == "v2.0" and s.scan_count == 42
    assert s.reason_text(1) == "探头无应答" and s.reason_text(7) == "未绑定"
    assert s.scan_seq == 3 and s.scan_found == 2 and s.scan_truncated and not s.scan_error
    assert [e.rom for e in s.scanned] == [ROM_A, ROM_B] and s.scanned[0].temp == -12.34 and s.scanned[1].temp is None
    with pytest.raises(ValueError):
        rm.Snapshot.from_registers(regs[:20])


def test_rom_helpers():
    assert rm.rom_valid(ROM_A) and rm.rom_valid(ROM_B)
    assert not rm.rom_valid(ROM_A[:7] + bytes((ROM_A[7] ^ 1,)))               # CRC 错
    assert not rm.rom_valid(_rom("10FF641E0F1603"))                           # DS18S20 家族码
    regs = rm.rom_to_regs(ROM_A)
    assert regs[0] == 0x28FF and rm.rom_from_regs(regs) == ROM_A
    assert rm.rom_to_regs(None) == [0, 0, 0, 0] and rm.rom_from_regs([0, 0, 0, 0]) is None
    assert rm.rom_text(ROM_A) == f"28-FF641E0F1603-{ROM_A[7]:02X}" and rm.rom_text(None) == "—"
    assert rm.rom_parse(rm.rom_text(ROM_A)) == ROM_A and rm.rom_parse(ROM_A.hex(" ")) == ROM_A
    with pytest.raises(ValueError):
        rm.rom_parse("28-01")


def test_bindings():
    table = [ROM_A, None, ROM_B] + [None] * 5
    regs = rm.bindings_to_registers(table)
    assert len(regs) == rm.CH_NUM * rm.ROM_REGS and rm.bindings_from_registers(regs) == table
    assert rm.bindings_validate(table) == []
    assert any("同时绑定" in e for e in rm.bindings_validate([ROM_A, ROM_A] + [None] * 6))
    assert any("不合法" in e for e in rm.bindings_validate([ROM_A[:7] + bytes(1)] + [None] * 7))


def test_search_order():
    """搜索先走 0 分支、从最低位开始：第 0 字节都是 0x28 时由第 1 字节最低位先决定。"""
    lo, hi = _rom("28020000000000"), _rom("28010000000000")
    assert sorted([hi, lo], key=rm.search_order_key) == [lo, hi]


def test_params_roundtrip():
    p = rm.Params(high=[1000 * i - 1000 for i in range(8)], low=[-2000] * 8,
                  enable=[i % 2 == 0 for i in range(8)], hyst=123, slave_addr=17, baud_code=4)
    regs = p.to_registers()
    assert len(regs) == rm.HR_PARAM_COUNT
    assert regs[0] == 0xFC18                     # -1000 → 无符号 16 位
    assert regs[rm.HR_EN_BASE:rm.HR_HYST] == [1, 0, 1, 0, 1, 0, 1, 0]
    assert rm.Params.from_registers(regs) == p


def test_params_defaults_valid():
    assert rm.Params().validate() == []


@pytest.mark.parametrize("mutate, keyword", [
    (lambda p: p.low.__setitem__(2, p.high[2]), "CH3 下限"),
    (lambda p: p.high.__setitem__(0, 12501), "超出"),
    (lambda p: p.low.__setitem__(7, -2001), "超出"),
    (lambda p: setattr(p, "hyst", 1001), "回差"),
    (lambda p: setattr(p, "slave_addr", 0), "从机地址"),
    (lambda p: setattr(p, "slave_addr", 248), "从机地址"),
    (lambda p: setattr(p, "baud_code", 5), "波特率"),
])
def test_params_invalid(mutate, keyword):
    p = rm.Params()
    mutate(p)
    errs = p.validate()
    assert errs and any(keyword in e for e in errs)
