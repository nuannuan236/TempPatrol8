"""Modbus 从机模型：按固件 regmap.c / modbus_slave.c / patrol.c 的规则实现，并模拟 1-Wire 总线上的 DS18B20 探头。

用途：没有硬件时，模拟器（simulator.py）用它应答上位机，实现联调。

与固件的对应关系：
  - 寄存器读写、校验、异常码：逐帧与固件 C 代码一致（tests/test_firmware_equivalence.py 交叉验证）；
  - 巡检：按工位绑定的 ROM 读取探头，读取结果码、连续 3 次失败判故障、未绑定、总线短路/无存在脉冲
    的规则与 patrol.c 相同；温度按 DS18B20 的 1/16 °C 量化后换算为 0.01 °C；
  - 不模拟位级时序、CRC 位翻转以外的总线细节（这些在固件单元测试的位级总线模拟中覆盖）。
"""

from __future__ import annotations

import math
import random
import threading
from dataclasses import dataclass, field

from . import regmap as rm
from .alarm import alarm_eval
from .crc import append_crc, check_crc, crc8_maxim

FW_VERSION = 0x0200
FAULT_CONFIRM_CNT = 3
MAX_READ = 125
MAX_WRITE = 123
TEMP_INVALID = rm.to_s16(rm.TEMP_INVALID_RAW)

EX_ILLEGAL_FUNCTION = 1
EX_ILLEGAL_ADDRESS = 2
EX_ILLEGAL_VALUE = 3


def make_rom(seed: int) -> bytes:
    """生成一个家族码 0x28、CRC8 正确的 ROM 码（模拟用）。"""
    rnd = random.Random(seed)
    body = bytes([rm.DS18B20_FAMILY]) + bytes(rnd.randrange(256) for _ in range(6))
    return body + bytes((crc8_maxim(body),))


def ds_centi(celsius: float) -> int:
    """按 DS18B20 12 位分辨率量化（1/16 °C），再换算为 0.01 °C（与固件 ds_raw_to_centi 相同的四舍五入）。"""
    raw = int(round(celsius * 16))
    v = raw * 25
    return (v + 2) // 4 if v >= 0 else -((-v + 2) // 4)


@dataclass
class ProbeSim:
    """一个 DS18B20 探头：基准温度 + 正弦波动 + 噪声；可模拟拔掉、CRC 错误、手捂加热。"""
    rom: bytes
    base: float
    amplitude: float = 0.5
    period_s: float = 60.0
    noise: float = 0.02
    present: bool = True
    crc_error: bool = False
    override: float | None = None       # 设定后固定输出该温度
    warm: float = 0.0                   # 额外升温（模拟手捂）
    phase: float = field(default_factory=lambda: random.uniform(0, 2 * math.pi))

    def value(self, t: float) -> float:
        if self.override is not None:
            return self.override + self.warm
        return (self.base + self.warm + self.amplitude * math.sin(2 * math.pi * t / self.period_s + self.phase)
                + random.gauss(0, self.noise))


def default_probes(n: int = rm.CH_NUM, seed: int = 18) -> list[ProbeSim]:
    """默认场景：第 3 个探头在 50~70 °C 慢速摆动（演示超上限与回差）；第 5 个在 -2~4 °C（演示超下限）。"""
    probes = [ProbeSim(make_rom(seed * 100 + i), base=22.0 + i * 2.5) for i in range(n)]
    if n > 2:
        probes[2].base, probes[2].amplitude, probes[2].period_s, probes[2].phase = 60.0, 10.0, 120.0, 0.0
    if n > 4:
        probes[4].base, probes[4].amplitude, probes[4].period_s, probes[4].phase = 1.0, 3.0, 90.0, 0.0
    return probes


class SlaveModel:
    def __init__(self, slave_addr: int = 1, probes: list[ProbeSim] | None = None, bind_all: bool = True):
        """bind_all=True：工位 i 预先绑定第 i 个探头（模拟已完成绑定的系统）。"""
        self.lock = threading.RLock()
        self.params = rm.Params(slave_addr=slave_addr)
        self.active_addr = slave_addr           # 运行中地址（修改后需"重启"才变化，同固件）
        self.probes = default_probes() if probes is None else probes
        self.bindings: list[bytes | None] = [None] * rm.CH_NUM
        if bind_all:
            for i, p in enumerate(self.probes[:rm.CH_NUM]):
                self.bindings[i] = p.rom
        self.bus_short = False
        self.temp = [TEMP_INVALID] * rm.CH_NUM
        self.status = [0 if self.bindings[i] else rm.ST_UNBOUND for i in range(rm.CH_NUM)]
        self.fail_cnt = [0] * rm.CH_NUM
        self.reason = [rm.RSN_OK if self.bindings[i] else rm.RSN_UNBOUND for i in range(rm.CH_NUM)]
        self.scan_count = 0
        self.bus_status = rm.BUS_OK
        self.scan_seq = 0
        self.scan_info = 0
        self.scan_rom: list[bytes] = []
        self.scan_temp = [TEMP_INVALID] * rm.SCAN_MAX
        self.scan_requested = True              # 固件上电先扫描一次
        self.muted = False
        self.restore_requested = False
        self.saved_params = rm.Params(slave_addr=slave_addr)   # 模拟 Flash
        self.saved_bindings = list(self.bindings)
        self.log: list[str] = []

    # ------------------------------------------------------------------ 探头
    def probe(self, rom: bytes) -> ProbeSim | None:
        return next((p for p in self.probes if p.rom == rom), None)

    def probe_of_station(self, ch: int) -> ProbeSim | None:
        rom = self.bindings[ch]
        return self.probe(rom) if rom else None

    # ------------------------------------------------------------------ 巡检
    def _scan(self) -> None:
        if self.bus_short:
            found, err = [], True
        else:
            found = sorted((p.rom for p in self.probes if p.present), key=rm.search_order_key)
            err = False
        n = min(len(found), rm.SCAN_MAX)
        self.scan_rom = found[:n]
        self.scan_temp = [TEMP_INVALID] * rm.SCAN_MAX
        self.scan_info = n | (rm.SCAN_INFO_TRUNC if len(found) > rm.SCAN_MAX else 0) | (rm.SCAN_INFO_ERR if err else 0)
        self.scan_seq = (self.scan_seq + 1) & 0xFFFF

    def _read(self, rom: bytes, t: float) -> tuple[int, int]:
        """读一个探头：返回 (原因码, 温度 0.01 °C)。"""
        if self.bus_short:
            return rm.RSN_BUS_SHORT, TEMP_INVALID
        if not any(p.present for p in self.probes):
            return rm.RSN_NO_PRESENCE, TEMP_INVALID
        p = self.probe(rom)
        if p is None or not p.present:
            return rm.RSN_NO_RESPONSE, TEMP_INVALID
        if p.crc_error:
            return rm.RSN_CRC, TEMP_INVALID
        c = ds_centi(p.value(t))
        if not -5500 <= c <= 12500:
            return rm.RSN_RANGE, TEMP_INVALID
        return rm.RSN_OK, c

    def patrol(self, t: float) -> None:
        """模拟一轮巡检（规则与固件 patrol.c 相同）。"""
        with self.lock:
            if self.scan_requested:
                self.scan_requested = False
                self._scan()
            if self.bus_short:
                self.bus_status = rm.BUS_SHORT
            elif not any(p.present for p in self.probes):
                self.bus_status = rm.BUS_NO_PRESENCE
            else:
                self.bus_status = rm.BUS_OK

            results: dict[bytes, tuple[int, int]] = {}
            for rom in [r for r in self.bindings if r] + self.scan_rom:
                if rom not in results:
                    results[rom] = self._read(rom, t)

            p = self.params
            for ch in range(rm.CH_NUM):
                enabled = p.enable[ch]
                rom = self.bindings[ch]
                if rom is None:
                    self.temp[ch] = TEMP_INVALID
                    self.fail_cnt[ch] = 0
                    self.reason[ch] = rm.RSN_UNBOUND
                    self.status[ch] = rm.ST_UNBOUND | (rm.ST_ENABLED if enabled else 0)
                    continue
                st = self.status[ch] & ~rm.ST_UNBOUND
                r, c = results[rom]
                self.reason[ch] = r
                if r == rm.RSN_OK:
                    self.temp[ch] = c
                    self.fail_cnt[ch] = 0
                    st &= ~rm.ST_FAULT
                else:
                    self.fail_cnt[ch] = min(self.fail_cnt[ch] + 1, 255)
                    if self.fail_cnt[ch] >= FAULT_CONFIRM_CNT:
                        self.temp[ch] = TEMP_INVALID
                        st |= rm.ST_FAULT
                if not enabled:
                    st &= ~rm.ST_FAULT
                valid = self.temp[ch] != TEMP_INVALID and not (st & rm.ST_FAULT)
                al = alarm_eval(st, self.temp[ch], valid, enabled, p.high[ch], p.low[ch], p.hyst)
                self.status[ch] = (st & rm.ST_FAULT) | al | (rm.ST_ENABLED if enabled else 0)
            for k in range(rm.SCAN_MAX):
                if k < len(self.scan_rom):
                    r, c = results[self.scan_rom[k]]
                    self.scan_temp[k] = c if r == rm.RSN_OK else TEMP_INVALID
                else:
                    self.scan_temp[k] = TEMP_INVALID
            self.scan_count = (self.scan_count + 1) & 0xFFFF
            if self.restore_requested:
                self.restore_requested = False
                self.params = rm.Params()
                self.saved_params = rm.Params()
                self.active_addr = self.params.slave_addr
                self.muted = False
                self.log.append("恢复默认参数并重启（绑定保留）")

    # ------------------------------------------------------------ 寄存器访问
    def input_registers(self) -> list[int]:
        with self.lock:
            regs = [rm.to_u16(v) for v in self.temp] + list(self.status)
            regs.append(sum(1 << i for i in range(rm.CH_NUM) if self.status[i] & (rm.ST_HIGH | rm.ST_LOW)))
            regs.append(sum(1 << i for i in range(rm.CH_NUM) if self.status[i] & rm.ST_FAULT))
            regs += [FW_VERSION, self.scan_count, self.bus_status] + list(self.reason)
            regs += [self.scan_seq, self.scan_info]
            for k in range(rm.SCAN_MAX):
                regs += rm.rom_to_regs(self.scan_rom[k] if k < len(self.scan_rom) else None)
            regs += [rm.to_u16(v) for v in self.scan_temp]
        assert len(regs) == rm.IR_COUNT
        return regs

    def holding_registers(self) -> list[int]:
        with self.lock:
            return self.params.to_registers() + [1 if self.muted else 0, 0] + rm.bindings_to_registers(self.bindings)

    def read_input(self, addr: int, qty: int) -> tuple[int, list[int]]:
        if not (qty >= 1 and addr + qty <= rm.IR_COUNT):
            return EX_ILLEGAL_ADDRESS, []
        return 0, self.input_registers()[addr:addr + qty]

    def read_holding(self, addr: int, qty: int) -> tuple[int, list[int]]:
        if not (qty >= 1 and addr + qty <= rm.HR_COUNT):
            return EX_ILLEGAL_ADDRESS, []
        return 0, self.holding_registers()[addr:addr + qty]

    def write_holding(self, addr: int, values: list[int]) -> int:
        qty = len(values)
        if not (qty >= 1 and addr + qty <= rm.HR_COUNT):
            return EX_ILLEGAL_ADDRESS
        with self.lock:
            regs = self.params.to_registers()
            bind_regs = rm.bindings_to_registers(self.bindings)
            mute = None
            restore = scan = False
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
                elif a == rm.HR_COMMAND:
                    if v == rm.CMD_RESTORE_DEFAULTS:
                        restore = True
                    elif v == rm.CMD_SCAN_BUS:
                        scan = True
                    elif v == rm.CMD_CLEAR_BIND:
                        bind_regs = [0] * len(bind_regs)
                    else:
                        return EX_ILLEGAL_VALUE
                else:
                    bind_regs[a - rm.HR_BIND_BASE] = v
            p = rm.Params.from_registers(regs)
            table = rm.bindings_from_registers(bind_regs)
            if p.validate() or rm.bindings_validate(table):
                return EX_ILLEGAL_VALUE
            if p != self.params or table != self.bindings:
                self.params = p
                self.bindings = table
                self.saved_params = rm.Params.from_registers(p.to_registers())
                self.saved_bindings = list(table)
                self.log.append("参数已修改并保存")
            if mute is not None:
                self.muted = mute
            if restore:
                self.restore_requested = True
            if scan:
                self.scan_requested = True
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
