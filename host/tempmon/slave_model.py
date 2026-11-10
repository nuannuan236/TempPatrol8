"""Modbus 从机模型：按固件 regmap.c / modbus_slave.c 的规则实现，并模拟 8 路温度。

用途：没有硬件时，模拟器（simulator.py）用它应答上位机，实现联调。
"""

from __future__ import annotations

import math
import random
import threading
from dataclasses import dataclass, field

from . import regmap as rm
from .alarm import alarm_eval
from .crc import append_crc, check_crc

FW_VERSION = 0x0100
FAULT_CONFIRM_CNT = 3
MAX_READ = 125
MAX_WRITE = 123

EX_ILLEGAL_FUNCTION = 1
EX_ILLEGAL_ADDRESS = 2
EX_ILLEGAL_VALUE = 3


@dataclass
class ChannelSim:
    """单路温度模拟：基准温度 + 正弦波动 + 噪声；可模拟掉线。"""
    base: float
    amplitude: float = 0.5
    period_s: float = 60.0
    noise: float = 0.02
    unplugged: bool = False
    override: float | None = None       # 设定后固定输出该温度
    phase: float = field(default_factory=lambda: random.uniform(0, 2 * math.pi))

    def value(self, t: float) -> float:
        if self.override is not None:
            return self.override
        return self.base + self.amplitude * math.sin(2 * math.pi * t / self.period_s + self.phase) + random.gauss(0, self.noise)


def default_channels() -> list[ChannelSim]:
    """默认场景：CH3 在 50~70 °C 之间慢速摆动，可演示超上限报警与回差；CH5 演示超下限。"""
    chs = [ChannelSim(base=22.0 + i * 2.5) for i in range(rm.CH_NUM)]
    chs[2] = ChannelSim(base=60.0, amplitude=10.0, period_s=120.0, phase=0.0)
    chs[4] = ChannelSim(base=1.0, amplitude=3.0, period_s=90.0, phase=0.0)
    return chs


class SlaveModel:
    def __init__(self, slave_addr: int = 1, channels: list[ChannelSim] | None = None):
        self.lock = threading.RLock()
        self.params = rm.Params(slave_addr=slave_addr)
        self.active_addr = slave_addr           # 运行中地址（修改后需"重启"才变化，同固件）
        self.channels = channels or default_channels()
        self.temp = [rm.to_s16(rm.TEMP_INVALID_RAW)] * rm.CH_NUM
        self.status = [0] * rm.CH_NUM
        self.fail_cnt = [0] * rm.CH_NUM
        self.scan_count = 0
        self.muted = False
        self.restore_requested = False
        self.saved_params = rm.Params(slave_addr=slave_addr)   # 模拟 Flash
        self.log: list[str] = []

    # ------------------------------------------------------------------ 巡检
    def patrol(self, t: float) -> None:
        """模拟一轮巡检（与固件 patrol.c 逻辑相同）。"""
        with self.lock:
            p = self.params
            for ch in range(rm.CH_NUM):
                sim = self.channels[ch]
                enabled = p.enable[ch]
                st = self.status[ch]
                if not sim.unplugged:
                    self.temp[ch] = int(round(sim.value(t) * 100))
                    self.fail_cnt[ch] = 0
                    st &= ~rm.ST_FAULT
                else:
                    self.fail_cnt[ch] = min(self.fail_cnt[ch] + 1, 255)
                    if self.fail_cnt[ch] >= FAULT_CONFIRM_CNT:
                        self.temp[ch] = rm.to_s16(rm.TEMP_INVALID_RAW)
                        st |= rm.ST_FAULT
                if not enabled:
                    st &= ~rm.ST_FAULT
                valid = self.temp[ch] != rm.to_s16(rm.TEMP_INVALID_RAW) and not (st & rm.ST_FAULT)
                al = alarm_eval(st, self.temp[ch], valid, enabled, p.high[ch], p.low[ch], p.hyst)
                self.status[ch] = (st & rm.ST_FAULT) | al | (rm.ST_ENABLED if enabled else 0)
            self.scan_count = (self.scan_count + 1) & 0xFFFF
            if self.restore_requested:
                self.restore_requested = False
                self.params = rm.Params()
                self.saved_params = rm.Params()
                self.active_addr = self.params.slave_addr
                self.muted = False
                self.log.append("恢复默认参数并重启")

    # ------------------------------------------------------------ 寄存器访问
    def read_input(self, addr: int, qty: int) -> tuple[int, list[int]]:
        if not (qty >= 1 and addr + qty <= rm.IR_COUNT):
            return EX_ILLEGAL_ADDRESS, []
        with self.lock:
            alarm_map = sum(1 << i for i in range(rm.CH_NUM) if self.status[i] & (rm.ST_HIGH | rm.ST_LOW))
            fault_map = sum(1 << i for i in range(rm.CH_NUM) if self.status[i] & rm.ST_FAULT)
            out = []
            for a in range(addr, addr + qty):
                if a < rm.IR_STATUS_BASE:
                    v = rm.to_u16(self.temp[a])
                elif a < rm.IR_ALARM_MAP:
                    v = self.status[a - rm.IR_STATUS_BASE]
                elif a == rm.IR_ALARM_MAP:
                    v = alarm_map
                elif a == rm.IR_FAULT_MAP:
                    v = fault_map
                elif a == rm.IR_FW_VERSION:
                    v = FW_VERSION
                else:
                    v = self.scan_count
                out.append(v)
        return 0, out

    def read_holding(self, addr: int, qty: int) -> tuple[int, list[int]]:
        if not (qty >= 1 and addr + qty <= rm.HR_COUNT):
            return EX_ILLEGAL_ADDRESS, []
        with self.lock:
            regs = self.params.to_registers() + [1 if self.muted else 0, 0]
        return 0, regs[addr:addr + qty]

    def write_holding(self, addr: int, values: list[int]) -> int:
        qty = len(values)
        if not (qty >= 1 and addr + qty <= rm.HR_COUNT):
            return EX_ILLEGAL_ADDRESS
        with self.lock:
            regs = self.params.to_registers()
            mute = None
            restore = False
            for k, v in enumerate(values):
                a = addr + k
                v &= 0xFFFF
                if a < rm.HR_EN_BASE:
                    regs[a] = v
                elif a < rm.HR_HYST:
                    if v > 1:
                        return EX_ILLEGAL_VALUE
                    regs[a] = v
                elif a == rm.HR_HYST:
                    regs[a] = v
                elif a == rm.HR_SLAVE_ADDR:
                    if not 1 <= v <= 247:
                        return EX_ILLEGAL_VALUE
                    regs[a] = v
                elif a == rm.HR_BAUD:
                    if v >= len(rm.BAUD_RATES):
                        return EX_ILLEGAL_VALUE
                    regs[a] = v
                elif a == rm.HR_MUTE:
                    if v > 1:
                        return EX_ILLEGAL_VALUE
                    mute = bool(v)
                else:
                    if v != rm.CMD_RESTORE_DEFAULTS:
                        return EX_ILLEGAL_VALUE
                    restore = True
            p = rm.Params.from_registers(regs)
            if p.validate():
                return EX_ILLEGAL_VALUE
            if p != self.params:
                self.params = p
                self.saved_params = rm.Params.from_registers(p.to_registers())
                self.log.append("参数已修改并保存")
            if mute is not None:
                self.muted = mute
            if restore:
                self.restore_requested = True
        return 0

    # ------------------------------------------------------------ 协议层
    def process_frame(self, req: bytes) -> bytes | None:
        """输入完整 RTU 请求帧，返回应答帧；None 表示不应答（与 modbus_slave.c 相同）。"""
        if len(req) < 4 or len(req) > 256 or not check_crc(req):
            return None
        addr, fc = req[0], req[1]
        broadcast = addr == 0
        if not broadcast and addr != self.active_addr:
            return None
        pdu = req[2:-2]

        def exc(code: int) -> bytes | None:
            return None if broadcast else append_crc(bytes((addr, fc | 0x80, code)))

        if fc in (0x03, 0x04):
            if broadcast:
                return None
            if len(pdu) != 4:
                return exc(EX_ILLEGAL_VALUE)
            start, qty = int.from_bytes(pdu[0:2], "big"), int.from_bytes(pdu[2:4], "big")
            if not 1 <= qty <= MAX_READ:
                return exc(EX_ILLEGAL_VALUE)
            ex, regs = (self.read_holding if fc == 0x03 else self.read_input)(start, qty)
            if ex:
                return exc(ex)
            body = bytes((addr, fc, qty * 2)) + b"".join(r.to_bytes(2, "big") for r in regs)
            return append_crc(body)
        if fc == 0x06:
            if len(pdu) != 4:
                return exc(EX_ILLEGAL_VALUE)
            ex = self.write_holding(int.from_bytes(pdu[0:2], "big"), [int.from_bytes(pdu[2:4], "big")])
            if broadcast:
                return None
            return exc(ex) if ex else append_crc(req[:6])
        if fc == 0x10:
            if len(pdu) < 5:
                return exc(EX_ILLEGAL_VALUE)
            start, qty, nbytes = int.from_bytes(pdu[0:2], "big"), int.from_bytes(pdu[2:4], "big"), pdu[4]
            if not 1 <= qty <= MAX_WRITE or nbytes != qty * 2 or len(pdu) != 5 + nbytes:
                return exc(EX_ILLEGAL_VALUE)
            vals = [int.from_bytes(pdu[5 + i * 2:7 + i * 2], "big") for i in range(qty)]
            ex = self.write_holding(start, vals)
            if broadcast:
                return None
            return exc(ex) if ex else append_crc(req[:6])
        return exc(EX_ILLEGAL_FUNCTION)


def request_length(buf: bytes) -> int | None:
    """根据功能码推算请求帧总长度；数据不够判断时返回 None（用于 TCP 流切帧）。"""
    if len(buf) < 2:
        return None
    fc = buf[1]
    if fc in (0x03, 0x04, 0x06, 0x05, 0x01, 0x02):
        return 8
    if fc in (0x10, 0x0F):
        return 9 + buf[6] if len(buf) >= 7 else None
    return None
