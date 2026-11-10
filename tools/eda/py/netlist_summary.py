"""网表摘要：按网络列出所连引脚，并列出未连接引脚。

用法：
  python tools/eda/eda_run.py tools/eda/js/sch_netlist.js > netlist.json
  python tools/eda/py/netlist_summary.py netlist.json
"""
import collections
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")
d = json.load(open(sys.argv[1], encoding="utf-8"))
if "result" in d:                       # eda_run.py 的输出：result 是网表 JSON 字符串
    d = json.loads(d["result"])
nets = collections.defaultdict(list)
unconnected = []
for cid, c in d["components"].items():
    ref = c["props"].get("Designator") or c["props"].get("Unique ID")
    for p in c["pinInfoMap"].values():
        if p["net"]:
            nets[p["net"]].append(f"{ref}.{p['number']}")
        else:
            unconnected.append(f"{ref}.{p['number']}({p['name']})")
print("器件数", len(d["components"]))
for k in sorted(nets):
    print(f"{k:12s} [{len(nets[k]):2d}] " + " ".join(sorted(nets[k])))
print("\n未连接引脚:", len(unconnected))
print(" ".join(unconnected))
