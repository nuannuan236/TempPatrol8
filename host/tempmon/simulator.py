"""Modbus RTU 从机模拟器：没有硬件时代替下位机与上位机联调。

两种接入方式：
  TCP（默认）：在本机端口上以 RTU 帧格式通信（RTU over TCP），上位机选"TCP 模拟器"即可连接，
               不需要虚拟串口软件；
  串口：      配合虚拟串口对（如 com0com）或 USB-485 转换器，与真实下位机的接线方式完全相同。

示例（PowerShell）：
  python -m tempmon.simulator                       # TCP 127.0.0.1:5020，从机地址 1，8 个探头已绑定到工位 1~8
  python -m tempmon.simulator --fault 6             # 拔掉工位 6 的探头
  python -m tempmon.simulator --unbound --extra 2   # 未绑定、总线上 10 个探头：演示绑定页
  python -m tempmon.simulator --unbound --plug-demo # 探头一开始都没插，每 8 s 插上一个：演示"逐个插入"向导
  python -m tempmon.simulator --serial COM5 --baud 9600
"""

from __future__ import annotations

import argparse
import socket
import socketserver
import threading
import time

from . import regmap as rm
from .slave_model import SlaveModel, default_probes, request_length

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
    ap.add_argument("--fault", type=int, action="append", default=[], metavar="CH", help="拔掉工位 CH 的探头（1~8，可重复）")
    ap.add_argument("--unbound", action="store_true", help="启动时所有工位都未绑定（演示绑定页）")
    ap.add_argument("--extra", type=int, default=0, metavar="N", help="总线上另有 N 个备用探头（默认 0）")
    ap.add_argument("--short", action="store_true", help="模拟总线短路")
    ap.add_argument("--plug-demo", action="store_true", help="探头一开始都没插，每 8 s 插上一个（演示逐个插入向导）")
    ap.add_argument("--verbose", action="store_true", help="打印每一帧收发内容")
    args = ap.parse_args(argv)

    model = SlaveModel(slave_addr=args.addr, probes=default_probes(8 + max(0, args.extra)), bind_all=not args.unbound)
    for ch in args.fault:
        model.probes[ch - 1].present = False
    model.bus_short = args.short
    if args.plug_demo:
        for p in model.probes:
            p.present = False

        def plug():
            for p in model.probes:
                time.sleep(8)
                with model.lock:
                    p.present = True
                print(f"[{time.strftime('%H:%M:%S')}] 插上探头 {p.rom.hex(' ').upper()}")
        threading.Thread(target=plug, name="plug", daemon=True).start()
    sim = Simulator(model, verbose=args.verbose)
    sim.start_patrol()
    if args.serial:
        sim.start_serial(args.serial, args.baud)
        where = f"串口 {args.serial} {args.baud} 8N1"
    else:
        port = sim.start_tcp(args.host, args.port)
        where = f"TCP {args.host}:{port}（RTU 帧格式）"
    print(f"模拟器已启动：{where}，从机地址 {args.addr}。按 Ctrl+C 退出。")
    print(f"总线上 {len(model.probes)} 个探头；" + ("全部未绑定" if args.unbound else "探头 1~8 已绑定到工位 1~8")
          + "。第 3 个探头在 50~70 °C 摆动（超上限与回差），第 5 个在 -2~4 °C 摆动（超下限）"
          + (f"，工位 {','.join(map(str, args.fault))} 的探头已拔掉" if args.fault else "")
          + ("，总线短路" if args.short else "") + ("，逐个插入演示" if args.plug_demo else ""))
    try:
        while True:
            time.sleep(5)
            with model.lock:
                temps = " ".join("----" if t == -32768 else f"{t / 100:5.1f}" for t in model.temp)
                temps += f"  总线 {rm.BUS_TEXT[model.bus_status]}"
            print(f"[{time.strftime('%H:%M:%S')}] {temps}")
    except KeyboardInterrupt:
        sim.stop()


if __name__ == "__main__":
    main()
