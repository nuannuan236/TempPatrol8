"""交叉验证：固件 C 代码（modbus_slave.c / regmap.c / params.c）与 Python 模拟器逐帧比对。

把固件协议层用 zig cc 编译成 DLL，对同一串随机请求，要求两边应答字节完全相同、参数状态完全相同。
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
from tempmon.slave_model import SlaveModel

FW = Path(__file__).resolve().parents[2] / "firmware"
SOURCES = ["host_tests/ffi_shim.c", "src/mb_crc.c", "src/regmap.c", "src/modbus_slave.c", "src/params.c"]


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


def random_frame(rnd: random.Random) -> bytes:
    addr = rnd.choice([1, 1, 1, 1, 0, 2])
    fc = rnd.choice([3, 4, 6, 6, 16, 16, 5])
    if fc in (3, 4):
        body = bytes((addr, fc)) + rnd.randrange(0, 32).to_bytes(2, "big") + rnd.choice([0, 1, 2, 8, 20, 29, 126]).to_bytes(2, "big")
    elif fc == 6:
        reg = rnd.randrange(0, 31)
        val = rnd.choice([rnd.randrange(65536), rnd.randrange(-3000, 9000) & 0xFFFF, rnd.randrange(3), 0xA55A])
        body = bytes((addr, fc)) + reg.to_bytes(2, "big") + val.to_bytes(2, "big")
    elif fc == 16:
        start, qty = rnd.randrange(0, 30), rnd.randrange(0, 6)
        vals = b"".join((rnd.randrange(-6000, 16000) & 0xFFFF).to_bytes(2, "big") for _ in range(qty))
        nbytes = qty * 2 if rnd.random() < 0.9 else qty * 2 + 2
        body = bytes((addr, fc)) + start.to_bytes(2, "big") + qty.to_bytes(2, "big") + bytes((nbytes,)) + vals
    else:
        body = bytes((addr, fc, 0, 0, 0xFF, 0))
    frame = append_crc(body)
    if rnd.random() < 0.03:                         # 偶尔制造 CRC 错误
        frame = frame[:-1] + bytes((frame[-1] ^ 0x55,))
    return frame


def test_firmware_and_simulator_identical(fwlib):
    rnd = random.Random(20261110)
    model = SlaveModel(slave_addr=1)
    fwlib.shim_reset()
    # 两边设置相同的运行状态（输入寄存器）
    for ch in range(rm.CH_NUM):
        t = rnd.randrange(-2000, 15000)
        st = rnd.choice([0, rm.ST_ENABLED, rm.ST_ENABLED | rm.ST_HIGH, rm.ST_ENABLED | rm.ST_LOW, rm.ST_ENABLED | rm.ST_FAULT])
        if st & rm.ST_FAULT:
            t = -32768
        model.temp[ch], model.status[ch] = t, st
        fwlib.shim_set_channel(ch, t, st)
    model.scan_count = 1234
    fwlib.shim_set_scan(1234)

    responded = exceptions = 0
    for i in range(3000):
        frame = random_frame(rnd)
        a = fw_process(fwlib, frame, 1)
        b = model.process_frame(frame)
        assert a == b, f"第 {i} 帧 {frame.hex(' ')}：固件 {a and a.hex(' ')} ≠ 模拟器 {b and b.hex(' ')}"
        fw_regs = fw_holding(fwlib)
        sim_regs = model.params.to_registers() + [1 if model.muted else 0, 0]
        assert fw_regs == sim_regs, f"第 {i} 帧后参数不一致"
        if a:
            responded += 1
            exceptions += a[1] >= 0x80
        if fwlib.shim_events() & 2:                 # 恢复默认命令：两边同时复位
            fwlib.shim_reset()
            for ch in range(rm.CH_NUM):
                fwlib.shim_set_channel(ch, model.temp[ch], model.status[ch])
            fwlib.shim_set_scan(1234)
            model.params = rm.Params()
            model.muted = False
            model.restore_requested = False
    # 确认随机用例既覆盖了正常应答也覆盖了异常应答
    assert responded > 1000 and exceptions > 300
