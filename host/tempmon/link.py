"""上位机通信层：基于 pymodbus（3.16）的 Modbus RTU 主站封装。

支持两种传输：串口（接 USB-485 → 下位机）与 TCP（RTU 帧格式，连接本机模拟器）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from pymodbus import FramerType
from pymodbus.client import ModbusSerialClient, ModbusTcpClient
from pymodbus.exceptions import ModbusException

from . import regmap as rm

logging.getLogger("pymodbus").setLevel(logging.CRITICAL)


class LinkError(Exception):
    """通信失败或下位机返回异常应答。exception_code 为 Modbus 异常码（无则为 None）。"""

    def __init__(self, msg: str, exception_code: int | None = None):
        super().__init__(msg)
        self.exception_code = exception_code


@dataclass
class LinkConfig:
    mode: str = "serial"            # "serial" 或 "tcp"
    port: str = "COM3"
    baud: int = 9600
    host: str = "127.0.0.1"
    tcp_port: int = 5020
    slave: int = 1
    timeout: float = 0.5

    def describe(self) -> str:
        if self.mode == "tcp":
            return f"TCP {self.host}:{self.tcp_port}，从机 {self.slave}"
        return f"{self.port} {self.baud} 8N1，从机 {self.slave}"


class ModbusLink:
    def __init__(self, cfg: LinkConfig):
        self.cfg = cfg
        if cfg.mode == "tcp":
            self.client = ModbusTcpClient(cfg.host, port=cfg.tcp_port, framer=FramerType.RTU,
                                          timeout=cfg.timeout, retries=1)
        else:
            self.client = ModbusSerialClient(cfg.port, framer=FramerType.RTU, baudrate=cfg.baud, bytesize=8,
                                             parity="N", stopbits=1, timeout=cfg.timeout, retries=1)

    def connect(self) -> None:
        if not self.client.connect():
            raise LinkError(f"无法打开 {self.cfg.describe()}")

    def close(self) -> None:
        self.client.close()

    @property
    def connected(self) -> bool:
        return bool(self.client.connected)

    def _check(self, rr, what: str):
        if rr is None:
            raise LinkError(f"{what}：无应答")
        if rr.isError():
            code = getattr(rr, "exception_code", None)
            if code:
                raise LinkError(f"{what}：下位机返回异常 {code:02d}（{rm.EXCEPTION_TEXT.get(code, '未知')}）", code)
            raise LinkError(f"{what}：{rr}")
        return rr

    def _call(self, what: str, fn, *args, **kwargs):
        try:
            return self._check(fn(*args, device_id=self.cfg.slave, **kwargs), what)
        except ModbusException as e:
            raise LinkError(f"{what}：{e}") from e

    def read_inputs(self, address: int = 0, count: int = rm.IR_COUNT) -> list[int]:
        return list(self._call("读输入寄存器", self.client.read_input_registers, address, count=count).registers)

    def read_holdings(self, address: int = 0, count: int = rm.HR_COUNT) -> list[int]:
        return list(self._call("读保持寄存器", self.client.read_holding_registers, address, count=count).registers)

    def write_register(self, address: int, value: int) -> None:
        self._call("写单个寄存器", self.client.write_register, address, value & 0xFFFF)

    def write_registers(self, address: int, values: list[int]) -> None:
        self._call("写多个寄存器", self.client.write_registers, address, [v & 0xFFFF for v in values])

    # ---------------------------------------------------------------- 业务封装
    def read_snapshot(self) -> rm.Snapshot:
        return rm.Snapshot.from_registers(self.read_inputs())

    def read_params(self) -> tuple[rm.Params, bool]:
        regs = self.read_holdings(0, rm.HR_COUNT)
        return rm.Params.from_registers(regs), bool(regs[rm.HR_MUTE])

    def write_params(self, p: rm.Params) -> None:
        errs = p.validate()
        if errs:
            raise LinkError("参数不合法：" + "；".join(errs))
        self.write_registers(0, p.to_registers())

    def set_mute(self, mute: bool) -> None:
        self.write_register(rm.HR_MUTE, 1 if mute else 0)

    def restore_defaults(self) -> None:
        """恢复默认参数并重启下位机（工位绑定保留）。"""
        self.write_register(rm.HR_COMMAND, rm.CMD_RESTORE_DEFAULTS)

    # ---------------------------------------------------------------- 探头绑定
    def read_bindings(self) -> list[bytes | None]:
        regs = self.read_holdings(rm.HR_BIND_BASE, rm.CH_NUM * rm.ROM_REGS)
        return rm.bindings_from_registers(regs)

    def write_bindings(self, table: list[bytes | None]) -> None:
        """整表一次写入（功能码 16，32 个寄存器），下位机整体校验后原子生效，可同时完成"换工位"。"""
        if len(table) != rm.CH_NUM:
            raise LinkError(f"绑定表应有 {rm.CH_NUM} 项")
        errs = rm.bindings_validate(table)
        if errs:
            raise LinkError("绑定不合法：" + "；".join(errs))
        self.write_registers(rm.HR_BIND_BASE, rm.bindings_to_registers(table))

    def scan_bus(self) -> None:
        """请求下位机在下一个巡检周期开始时扫描总线；完成后输入寄存器 29（扫描序号）加 1。"""
        self.write_register(rm.HR_COMMAND, rm.CMD_SCAN_BUS)

    def clear_bindings(self) -> None:
        self.write_register(rm.HR_COMMAND, rm.CMD_CLEAR_BIND)
