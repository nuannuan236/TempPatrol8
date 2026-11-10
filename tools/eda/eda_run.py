"""在嘉立创EDA中执行 JS：自动发现桥接服务端口（49620~49629），POST /execute。

用法（PowerShell，在项目根目录）：
  python tools/eda/eda_run.py tools/eda/js/status.js
  python tools/eda/eda_run.py --lib tools/eda/js/sch_lib.js my_script.js      # 先拼接辅助库
  python tools/eda/eda_run.py tools/eda/js/export_sch_png.js --out hardware/screenshots

JS 的返回值若含 {files: [{name, b64}]}，用 --out 指定目录即把文件解码保存（zip 自动解压）。
桥接请求有 30 s 超时；耗时操作（自动布线、PCB DRC）用 *_start.js 后台启动、*_poll.js 轮询。
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile


def find_port() -> int:
    for port in range(49620, 49630):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=0.5) as r:
                d = json.loads(r.read().decode("utf-8"))
                if d.get("service") == "easyeda-bridge":
                    if not d.get("edaConnected"):
                        sys.exit(f"桥接服务在 {port}，但 EDA 未连接：EDA 顶部菜单 API Gateway → 重新连接")
                    return port
        except OSError:
            continue
    sys.exit("没找到桥接服务：cd easyeda-api-skill; npm run server")


def run(code: str, timeout: float = 60) -> dict:
    port = find_port()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/execute", data=json.dumps({"code": code}).encode("utf-8"),
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:   # JS 出错时桥接返回 500，正文里有错误信息
        sys.exit(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')}")


def save_files(files: list[dict], out: str) -> None:
    os.makedirs(out, exist_ok=True)
    for f in files:
        data = base64.b64decode(f["b64"])
        if data[:2] == b"PK" and f.get("unzip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for i, n in enumerate(z.namelist()):
                    raw = z.read(n)
                    name = os.path.basename(n)
                    try:   # 嘉立创导出的 zip 文件名是 GBK 编码
                        name = n.encode("cp437").decode("gbk")
                    except (UnicodeEncodeError, UnicodeDecodeError):
                        pass
                    open(os.path.join(out, os.path.basename(name)), "wb").write(raw)
                    print("  解压", name)
        else:
            p = os.path.join(out, f["name"])
            open(p, "wb").write(data)
            print("  保存", p, len(data))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("script", nargs="+", help="要执行的 JS 文件（按顺序拼接）")
    ap.add_argument("--lib", action="append", default=[], help="先拼接的辅助库，如 tools/eda/js/sch_lib.js")
    ap.add_argument("--out", help="保存返回文件的目录")
    args = ap.parse_args()
    code = "\n".join(open(p, encoding="utf-8").read() for p in args.lib + args.script)
    d = run(code)
    r = d.get("result")
    if isinstance(r, dict) and "files" in r:
        if args.out:
            save_files(r.pop("files"), args.out)
        else:
            r["files"] = [f["name"] for f in r["files"]]
    print(json.dumps(d, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
