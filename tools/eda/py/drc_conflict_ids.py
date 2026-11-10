"""从 PCB DRC 结果（pcb_drc_poll.js 的输出）里取出非铺铜类错误涉及的对象 ID，输出 JSON 数组。

用法：python tools/eda/py/drc_conflict_ids.py drc.json > ids.json
配合 tools/eda/js/rev2/08_pcb_power_revert.js：把其中的电源走线改回 10 mil。
"""
import json
import sys

d = json.load(open(sys.argv[1], encoding="utf-8"))["result"]
ids = set()


def walk(node, path):
    if isinstance(node, dict) and "errorType" in node:
        if not any("Copper Region" in p for p in path):
            ids.update(node.get("objs") or [])
        return
    if isinstance(node, dict):
        for x in node.get("list", []):
            walk(x, path + [node.get("name", "")])
    elif isinstance(node, list):
        for x in node:
            walk(x, path)


walk(d.get("result") or [], [])
print(json.dumps(sorted(ids)))
