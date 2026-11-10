"""交叉验证：固件 C 代码（modbus_slave.c / regmap.c / params.c / mb_crc.c）与 Python 模拟器逐帧比对。

把固件协议层用 zig cc 编译成 DLL，对同一串随机请求，要求两边应答字节完全相同、保持寄存器（含绑定表）完全相同。
随机请求覆盖：全部输入/保持寄存器的读取（含越界）、参数写入、绑定表写入（合法 ROM、重复 ROM、CRC 错误、
只写一部分）、扫描/清除绑定/恢复默认命令、广播、非法功能码、CRC 错误帧。
需要 `pip install ziglang`；未安装时自动跳过。
"""

import ctypes
import random
import subprocess
import sys
from pathlib import Path

import pytest

from tempmon import regmap as rm
from tempmon.crc import append_crc
from tempmon.slave_model import SlaveModel, make_rom

FW = Path(__file__).resolve().parents[2] / "firmware"
SOURCES = ["host_tests/ffi_shim.c", "src/mb_crc.c", "src/regmap.c", "src/modbus_slave.c", "src/params.c"]
EV_RESTORE_DEFAULTS = 1 << 1
EV_SCAN_REQUEST = 1 << 2


@pytest.fixture(scope="module")
def fwlib(tmp_path_factory):
    try:
        import ziglang  # noqa: F401
    except ImportError:
        pytest.skip("未安装 ziglang（pip install ziglang），跳过固件交叉验证")
    if not FW.exists():
        pytest.skip("未找到固件源码")
    out = tmp_path_factory.mktemp("fw") / ("fwproto.dll" if sys.platform == "win32" else "libfwproto.so")
    cmd = [sys.executable, "-m", "ziglang", "cc", "-shared", "-O1", "-std=c11", "-DUNIT_TEST",
           "-I", str(FW / "include"), "-o", str(out)] + [str(FW / s) for s in SOURCES]
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    lib = ctypes.CDLL(str(out))
    lib.shim_process.restype = ctypes.c_size_t
    lib.shim_process.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint8, ctypes.c_char_p]
    lib.shim_set_channel.argtypes = [ctypes.c_int, ctypes.c_int16, ctypes.c_uint16]
    lib.shim_set_scan.argtypes = [ctypes.c_uint16]
    lib.shim_set_bus.argtypes = [ctypes.c_uint16]
    lib.shim_set_reason.argtypes = [ctypes.c_int, ctypes.c_uint8]
    lib.shim_set_scan_result.argtypes = [ctypes.c_uint16, ctypes.c_uint16]
    lib.shim_set_scan_entry.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int16]
    lib.shim_events.restype = ctypes.c_uint32
    return lib


def fw_process(lib, frame: bytes, addr: int) -> bytes | None:
    buf = ctypes.create_string_buffer(256)
    n = lib.shim_process(frame, len(frame), addr, buf)
    return buf.raw[:n] if n else None


def fw_holding(lib) -> list[int]:
    arr = (ctypes.c_uint16 * rm.HR_COUNT)()
    lib.shim_holding(arr)
    return list(arr)


ROM_POOL = [make_rom(7000 + i) for i in range(5)]


def rom_words(rnd: random.Random) -> list[int]:
    k = rnd.random()
    if k < 0.6:
        rom = rnd.choice(ROM_POOL)                          # 合法，可能与其他工位重复
    elif k < 0.75:
        rom = bytes(8)                                      # 解绑
    elif k < 0.9:
        rom = bytearray(rnd.choice(ROM_POOL))
        rom[rnd.randrange(8)] ^= 1 << rnd.randrange(8)      # 单比特错误：CRC 或家族码不对
        rom = bytes(rom)
    else:
        rom = bytes(rnd.randrange(256) for _ in range(8))
    return rm.rom_to_regs(rom)


def random_frame(rnd: random.Random) -> bytes:
    addr = rnd.choice([1, 1, 1, 1, 0, 2])
    fc = rnd.choice([3, 4, 6, 6, 16, 16, 16, 5])
    if fc in (3, 4):
        count = rm.HR_COUNT if fc == 3 else rm.IR_COUNT
        start = rnd.randrange(0, count + 2)
        qty = rnd.choice([0, 1, 2, 4, 8, 20, 32, count - start, count - start + 1, 126])
        body = bytes((addr, fc)) + start.to_bytes(2, "big") + (qty & 0xFFFF).to_bytes(2, "big")
    elif fc == 6:
        reg = rnd.randrange(0, rm.HR_COUNT + 2)
        val = rnd.choice([rnd.randrange(65536), rnd.randrange(-3000, 13000) & 0xFFFF, rnd.randrange(3),
                          rm.CMD_RESTORE_DEFAULTS, rm.CMD_SCAN_BUS, rm.CMD_CLEAR_BIND])
        body = bytes((addr, fc)) + reg.to_bytes(2, "big") + val.to_bytes(2, "big")
    elif fc == 16:
        if rnd.random() < 0.5:                              # 绑定表：从某工位起写 1~3 个完整 ROM，偶尔错位
            st = rnd.randrange(0, rm.CH_NUM)
            start = rm.HR_BIND_BASE + st * rm.ROM_REGS + (rnd.choice([0, 0, 0, 1]))
            words = []
            for _ in range(rnd.randrange(1, 4)):
                words += rom_words(rnd)
            if rnd.random() < 0.2:                          # 连同命令寄存器一起写（清除绑定再写入）
                start -= 1
                words = [rm.CMD_CLEAR_BIND] + words
        else:
            start = rnd.randrange(0, rm.HR_COUNT)
            words = [rnd.randrange(-3000, 13000) & 0xFFFF for _ in range(rnd.randrange(0, 6))]
        qty = len(words)
        vals = b"".join(w.to_bytes(2, "big") for w in words)
        nbytes = qty * 2 if rnd.random() < 0.95 else qty * 2 + 2
        body = bytes((addr, fc)) + start.to_bytes(2, "big") + qty.to_bytes(2, "big") + bytes((nbytes & 0xFF,)) + vals
    else:
        body = bytes((addr, fc, 0, 0, 0xFF, 0))
    frame = append_crc(body)
    if rnd.random() < 0.03:                                 # 偶尔制造 CRC 错误
        frame = frame[:-1] + bytes((frame[-1] ^ 0x55,))
    return frame


def set_runtime_state(rnd: random.Random, model: SlaveModel, lib) -> None:
    """两边设置相同的运行状态（输入寄存器）。"""
    for ch in range(rm.CH_NUM):
        t = rnd.randrange(-2000, 12500)
        st = rnd.choice([0, rm.ST_ENABLED, rm.ST_ENABLED | rm.ST_HIGH, rm.ST_ENABLED | rm.ST_LOW,
                         rm.ST_ENABLED | rm.ST_FAULT, rm.ST_ENABLED | rm.ST_UNBOUND])
        if st & (rm.ST_FAULT | rm.ST_UNBOUND):
            t = -32768
        r = rnd.randrange(0, 8)
        model.temp[ch], model.status[ch], model.reason[ch] = t, st, r
        lib.shim_set_channel(ch, t, st)
        lib.shim_set_reason(ch, r)
    model.scan_count = 1234
    lib.shim_set_scan(1234)
    model.bus_status = rnd.randrange(3)
    lib.shim_set_bus(model.bus_status)
    n = 7
    model.scan_seq, model.scan_info = 42, n | rm.SCAN_INFO_ERR
    lib.shim_set_scan_result(model.scan_seq, model.scan_info)
    model.scan_rom = [make_rom(8000 + k) for k in range(n)]
    model.scan_temp = [rnd.randrange(-5500, 12500) if k < n else -32768 for k in range(rm.SCAN_MAX)]
    for k in range(rm.SCAN_MAX):
        rom = model.scan_rom[k] if k < n else bytes(8)
        lib.shim_set_scan_entry(k, rom, model.scan_temp[k])


def test_firmware_and_simulator_identical(fwlib):
    rnd = random.Random(20261111)
    model = SlaveModel(slave_addr=1, bind_all=False)
    model.scan_requested = False                           # 上电扫描由巡检执行，这里只比对 Modbus 产生的请求
    fwlib.shim_reset()
    set_runtime_state(rnd, model, fwlib)

    responded = exceptions = bind_ok = scans = 0
    for i in range(6000):
        frame = random_frame(rnd)
        before = list(model.bindings)
        a = fw_process(fwlib, frame, 1)
        b = model.process_frame(frame)
        assert a == b, f"第 {i} 帧 {frame.hex(' ')}：固件 {a and a.hex(' ')} ≠ 模拟器 {b and b.hex(' ')}"
        fw_regs = fw_holding(fwlib)
        assert fw_regs == model.holding_registers(), f"第 {i} 帧后保持寄存器（参数/绑定）不一致"
        if a:
            responded += 1
            exceptions += a[1] >= 0x80
        if model.bindings != before and any(model.bindings):
            bind_ok += 1
        ev = fwlib.shim_events()
        assert bool(ev & EV_SCAN_REQUEST) == model.scan_requested, f"第 {i} 帧后扫描请求不一致"
        if ev & EV_SCAN_REQUEST:
            scans += 1
            model.scan_requested = False
        if ev & EV_RESTORE_DEFAULTS:                        # 恢复默认命令：两边同时恢复（绑定保留）
            assert model.restore_requested
            fwlib.shim_restore()
            model.params = rm.Params()
            model.muted = False
            model.restore_requested = False
        fwlib.shim_clear_events()
    # 确认随机用例既覆盖了正常应答也覆盖了异常应答，并且绑定写入与扫描命令确实发生过
    assert responded > 2000 and exceptions > 600 and bind_ok > 50 and scans > 3
