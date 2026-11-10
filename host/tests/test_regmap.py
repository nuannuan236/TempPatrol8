"""寄存器映射测试：地址常量与固件一致、温度编解码、状态位、参数打包与校验。"""

import re
from pathlib import Path

import pytest

from tempmon import regmap as rm

FIRMWARE_REGMAP = Path(__file__).resolve().parents[2] / "firmware" / "include" / "regmap.h"
FIRMWARE_CONFIG = Path(__file__).resolve().parents[2] / "firmware" / "include" / "config.h"


def c_defines(path: Path) -> dict[str, int]:
    out = {}
    for m in re.finditer(r"^#define\s+(\w+)\s+\(?(-?(?:0x[0-9A-Fa-f]+|\d+))u?\)?", path.read_text(encoding="utf-8"), re.M):
        out[m.group(1)] = int(m.group(2), 0)
    return out


@pytest.mark.skipif(not FIRMWARE_REGMAP.exists(), reason="未找到固件源码")
def test_addresses_match_firmware():
    """上位机寄存器地址必须与固件 regmap.h 完全一致，防止两边改了一边。"""
    c = c_defines(FIRMWARE_REGMAP)
    names = ["IR_TEMP_BASE", "IR_STATUS_BASE", "IR_ALARM_MAP", "IR_FAULT_MAP", "IR_FW_VERSION", "IR_SCAN_COUNT",
             "IR_COUNT", "HR_HIGH_BASE", "HR_LOW_BASE", "HR_EN_BASE", "HR_HYST", "HR_SLAVE_ADDR", "HR_BAUD",
             "HR_MUTE", "HR_COMMAND", "HR_COUNT", "CMD_RESTORE_DEFAULTS"]
    for n in names:
        assert getattr(rm, n) == c[n], n


@pytest.mark.skipif(not FIRMWARE_CONFIG.exists(), reason="未找到固件源码")
def test_defaults_match_firmware():
    c = c_defines(FIRMWARE_CONFIG)
    assert rm.DEF_HIGH == c["DEF_HIGH_LIMIT"]
    assert rm.DEF_LOW == c["DEF_LOW_LIMIT"]
    assert rm.DEF_HYST == c["DEF_HYST"]
    assert rm.TEMP_LIMIT_MIN == c["TEMP_LIMIT_MIN"]
    assert rm.TEMP_LIMIT_MAX == c["TEMP_LIMIT_MAX"]
    assert rm.HYST_MAX == c["HYST_MAX"]


def test_register_layout():
    assert rm.IR_STATUS_BASE == rm.IR_TEMP_BASE + rm.CH_NUM
    assert rm.IR_ALARM_MAP == rm.IR_STATUS_BASE + rm.CH_NUM
    assert rm.HR_LOW_BASE == rm.HR_HIGH_BASE + rm.CH_NUM
    assert rm.HR_EN_BASE == rm.HR_LOW_BASE + rm.CH_NUM
    assert rm.HR_HYST == rm.HR_EN_BASE + rm.CH_NUM
    assert rm.HR_PARAM_COUNT == rm.HR_BAUD + 1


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
])
def test_status_text(word, text):
    assert rm.ChannelStatus.from_word(word).text == text


def test_snapshot_from_registers():
    regs = [2500, 0x8000, 6100, 0, 0, 0, 0, 0] + [8, 12, 9, 8, 8, 8, 8, 8] + [0b100, 0b10, 0x0100, 42]
    s = rm.Snapshot.from_registers(regs)
    assert s.temps[:3] == [25.0, None, 61.0]
    assert s.status[1].fault and s.status[2].high
    assert s.alarm_map == 4 and s.fault_map == 2
    assert s.fw_text == "v1.0" and s.scan_count == 42
    with pytest.raises(ValueError):
        rm.Snapshot.from_registers(regs[:10])


def test_params_roundtrip():
    p = rm.Params(high=[1000 * i - 2000 for i in range(8)], low=[-5000] * 8,
                  enable=[i % 2 == 0 for i in range(8)], hyst=123, slave_addr=17, baud_code=4)
    regs = p.to_registers()
    assert len(regs) == rm.HR_PARAM_COUNT
    assert regs[0] == 0xF830                     # -2000 → 无符号 16 位
    assert regs[rm.HR_EN_BASE:rm.HR_HYST] == [1, 0, 1, 0, 1, 0, 1, 0]
    assert rm.Params.from_registers(regs) == p


def test_params_defaults_valid():
    assert rm.Params().validate() == []


@pytest.mark.parametrize("mutate, keyword", [
    (lambda p: p.low.__setitem__(2, p.high[2]), "CH3 下限"),
    (lambda p: p.high.__setitem__(0, 15001), "超出"),
    (lambda p: p.low.__setitem__(7, -5501), "超出"),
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
