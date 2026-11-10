"""Modbus RTU 从机模拟器：没有硬件时代替下位机与上位机联调。

两种接入方式：
  TCP（默认）：在本机端口上以 RTU 帧格式通信（RTU over TCP），上位机选"TCP 模拟器"即可连接，
               不需要虚拟串口软件；
  串口：      配合虚拟串口对（如 com0com）或 USB-485 转换器，与真实下位机的接线方式完全相同。

示例（PowerShell）：
  python -m tempmon.simulator                       # TCP 127.0.0.1:5020，从机地址 1
  python -m tempmon.simulator --fault 6             # 模拟 CH6 传感器掉线
  python -m tempmon.simulator --serial COM5 --baud 9600
"""

from __future__ import annotations

import argparse
import socket
import socketserver
import threading
import time

from . import regmap as rm
from .slave_model import SlaveModel, request_length

IDLE_GAP_S = 0.02           # TCP 流在 20 ms 内无新数据时，把已收字节当作一帧处理


class Simulator:
    def __init__(self, model: SlaveModel, period_s: float = 1.0, verbose: bool = False):
        self.model = model
        self.period_s = period_s
        self.verbose = verbose
        self._stop = threading.Event()
        self._t0 = time.monotonic()
        self._threads: list[threading.Thread] = []
        self._server: socketserver.ThreadingTCPServer | None = None

    # ---------------------------------------------------------------- 巡检线程
    def start_patrol(self) -> None:
        def run():
            while not self._stop.is_set():
                self.model.patrol(time.monotonic() - self._t0)
                self._stop.wait(self.period_s)
        th = threading.Thread(target=run, name="patrol", daemon=True)
        th.start()
        self._threads.append(th)

    def _handle(self, frame: bytes) -> bytes | None:
        resp = self.model.process_frame(frame)
        if self.verbose:
            print(f"RX {frame.hex(' ')}  ->  TX {resp.hex(' ') if resp else '(无应答)'}")
        return resp

    # ---------------------------------------------------------------- TCP
    def start_tcp(self, host: str = "127.0.0.1", port: int = 5020) -> int:
        sim = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                sock: socket.socket = self.request
                sock.settimeout(IDLE_GAP_S)
                buf = b""
                while not sim._stop.is_set():
                    try:
                        chunk = sock.recv(512)
                        if not chunk:
                            return
                        buf += chunk
                    except socket.timeout:
                        if buf:                     # 静默超时：按一帧处理（等同串口 t3.5）
                            self._reply(sock, buf)
                            buf = b""
                        continue
                    except OSError:
                        return
                    while buf:                      # 已能按功能码判断长度时立即切帧
                        n = request_length(buf)
                        if n is None or len(buf) < n:
                            break
                        self._reply(sock, buf[:n])
                        buf = buf[n:]

            def _reply(self, sock, frame):
                resp = sim._handle(frame)
                if resp:
                    sock.sendall(resp)

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self._server = socketserver.ThreadingTCPServer((host, port), Handler)
        self._server.daemon_threads = True
        th = threading.Thread(target=self._server.serve_forever, name="tcp", daemon=True)
        th.start()
        self._threads.append(th)
        return self._server.server_address[1]

    # ---------------------------------------------------------------- 串口
    def start_serial(self, port: str, baud: int) -> None:
        import serial  # pyserial

        char_s = 11.0 / baud
        t35 = 0.00175 if baud > 19200 else 3.5 * char_s
        ser = serial.Serial(port, baud, bytesize=8, parity="N", stopbits=1, timeout=0.1, inter_byte_timeout=t35)

        def run():
            while not self._stop.is_set():
                frame = ser.read(256)       # 字符间隔超过 t3.5 即返回一帧
                if frame:
                    resp = self._handle(frame)
                    if resp:
                        ser.write(resp)
                        ser.flush()
            ser.close()
        th = threading.Thread(target=run, name="serial", daemon=True)
        th.start()
        self._threads.append(th)

    def stop(self) -> None:
        self._stop.set()
        if self._server:
            self._server.shutdown()
            self._server.server_close()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="8 工位温度巡检系统 Modbus RTU 从机模拟器")
    ap.add_argument("--host", default="127.0.0.1", help="TCP 监听地址（默认 127.0.0.1）")
    ap.add_argument("--port", type=int, default=5020, help="TCP 端口（默认 5020）")
    ap.add_argument("--serial", metavar="COMx", help="改用串口，例如 COM5")
    ap.add_argument("--baud", type=int, default=9600, choices=rm.BAUD_RATES, help="串口波特率")
    ap.add_argument("--addr", type=int, default=1, help="从机地址（默认 1）")
    ap.add_argument("--fault", type=int, action="append", default=[], metavar="CH", help="模拟某路传感器掉线（1~8，可重复）")
    ap.add_argument("--verbose", action="store_true", help="打印每一帧收发内容")
    args = ap.parse_args(argv)

    model = SlaveModel(slave_addr=args.addr)
    for ch in args.fault:
        model.channels[ch - 1].unplugged = True
    sim = Simulator(model, verbose=args.verbose)
    sim.start_patrol()
    if args.serial:
        sim.start_serial(args.serial, args.baud)
        where = f"串口 {args.serial} {args.baud} 8N1"
    else:
        port = sim.start_tcp(args.host, args.port)
        where = f"TCP {args.host}:{port}（RTU 帧格式）"
    print(f"模拟器已启动：{where}，从机地址 {args.addr}。按 Ctrl+C 退出。")
    print("场景：CH3 在 50~70 °C 摆动（演示超上限与回差），CH5 在 -2~4 °C 摆动（演示超下限）"
          + (f"，CH{','.join(map(str, args.fault))} 掉线" if args.fault else ""))
    try:
        while True:
            time.sleep(5)
            with model.lock:
                temps = " ".join("----" if t == -32768 else f"{t / 100:5.1f}" for t in model.temp)
            print(f"[{time.strftime('%H:%M:%S')}] {temps}")
    except KeyboardInterrupt:
        sim.stop()


if __name__ == "__main__":
    main()
