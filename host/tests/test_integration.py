"""集成测试：模拟器（TCP，RTU 帧格式）+ 上位机通信层（pymodbus），不需要硬件。"""

import time

import pytest

from tempmon import regmap as rm
from tempmon.gui import export_csv
from tempmon.link import LinkConfig, LinkError, ModbusLink
from tempmon.slave_model import SlaveModel
from tempmon.simulator import Simulator


@pytest.fixture
def env():
    model = SlaveModel(slave_addr=3)
    model.probes[5].present = False
    sim = Simulator(model, period_s=0.05)
    sim.start_patrol()
    port = sim.start_tcp("127.0.0.1", 0)       # 0 = 由系统分配空闲端口
    time.sleep(0.3)
    link = ModbusLink(LinkConfig(mode="tcp", tcp_port=port, slave=3, timeout=1.0))
    link.connect()
    yield model, link, port
    link.close()
    sim.stop()


def test_read_snapshot(env):
    model, link, _ = env
    s = link.read_snapshot()
    assert s.fw_text == "v2.0" and s.bus_status == rm.BUS_OK and s.reasons[5] == rm.RSN_NO_RESPONSE
    assert s.temps[5] is None and s.status[5].fault and s.fault_map == 1 << 5
    assert all(t is not None for i, t in enumerate(s.temps) if i != 5)
    c1 = s.scan_count
    time.sleep(0.3)
    assert link.read_snapshot().scan_count != c1          # 巡检计数在增长


def test_write_and_read_params(env):
    model, link, _ = env
    p, mute = link.read_params()
    assert p == rm.Params(slave_addr=3) and not mute
    p.high[2] = 7000
    p.low[2] = -1000
    p.enable[7] = False
    p.hyst = 80
    link.write_params(p)
    p2, _ = link.read_params()
    assert p2 == p and model.saved_params == p


def test_device_exception_is_reported(env):
    _, link, _ = env
    with pytest.raises(LinkError) as ei:
        link.write_register(rm.HR_LOW_BASE, 6000)          # 下限 60.00 = 默认上限
    assert ei.value.exception_code == 3
    with pytest.raises(LinkError) as ei:
        link.read_inputs(0, rm.IR_COUNT + 1)
    assert ei.value.exception_code == 2


def test_local_validation_blocks_bad_params(env):
    _, link, _ = env
    p = rm.Params(slave_addr=3)
    p.low[0] = p.high[0]
    with pytest.raises(LinkError, match="参数不合法"):
        link.write_params(p)


def test_mute_and_restore(env):
    model, link, _ = env
    link.set_mute(True)
    assert link.read_params()[1] is True
    p = rm.Params(slave_addr=3)
    p.high[0] = 5000
    link.write_params(p)
    link.restore_defaults()
    time.sleep(0.2)                                         # 模拟器在下一轮巡检时执行恢复
    assert model.params == rm.Params()
    assert model.bindings[0] == model.probes[0].rom        # 绑定保留（从机地址已恢复为 1，不能再用地址 3 读）


def test_bindings_over_link(env):
    model, link, _ = env
    table = link.read_bindings()
    assert table == [p.rom for p in model.probes[:8]]
    table[0], table[1] = table[1], None                    # 工位 1 改绑探头 2，工位 2 解绑
    link.write_bindings(table)
    assert link.read_bindings() == table and model.bindings == table
    with pytest.raises(LinkError, match="绑定不合法"):
        link.write_bindings([table[0], table[0]] + [None] * 6)   # 本地校验：重复
    with pytest.raises(LinkError) as ei:                   # 绕过本地校验：下位机返回异常 03
        link.write_registers(rm.HR_BIND_BASE + 4, rm.rom_to_regs(table[0]))
    assert ei.value.exception_code == 3


def test_scan_over_link(env):
    model, link, _ = env
    seq = link.read_snapshot().scan_seq
    link.scan_bus()
    time.sleep(0.3)
    s = link.read_snapshot()
    assert s.scan_seq != seq and s.scan_found == 7          # 探头 6 已拔掉
    link.clear_bindings()
    assert link.read_bindings() == [None] * 8


def test_wrong_slave_address_times_out(env):
    _, _, port = env
    other = ModbusLink(LinkConfig(mode="tcp", tcp_port=port, slave=9, timeout=0.3))
    other.connect()
    try:
        with pytest.raises(LinkError):
            other.read_inputs()
    finally:
        other.close()


def test_export_csv(tmp_path):
    from datetime import datetime
    rows = [(datetime(2026, 11, 10, 8, 0, 0), [25.0, None] + [20.0] * 6, ["正常", "传感器故障"] + ["正常"] * 6)]
    path = tmp_path / "log.csv"
    assert export_csv(str(path), rows) == 1
    text = path.read_text(encoding="utf-8-sig").splitlines()
    assert text[0].startswith("时间,CH1(°C)")
    assert text[1].startswith("2026-11-10 08:00:00,25.00,,20.00")
    assert "传感器故障" in text[1]
