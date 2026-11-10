# 嘉立创EDA 自动化脚本

通过 `easyeda-api-skill` 的桥接服务，在嘉立创EDA 专业版中执行 JS。使用前：

1. 启动桥接：`cd easyeda-api-skill; npm run server`；
2. EDA 中已加载 Run API Gateway 扩展并连接上；
3. **EDA 窗口保持可见**。

API 的坑见根目录 `CLAUDE.md`。

## 运行器

```powershell
python tools/eda/eda_run.py tools/eda/js/status.js                       # EDA 状态
python tools/eda/eda_run.py --lib tools/eda/js/sch_lib.js my_page.js     # 先拼接原理图辅助库
python tools/eda/eda_run.py tools/eda/js/export_sch.js --out hardware/export_tmp
```

## JS（`js/`）

| 文件 | 用途 |
|---|---|
| `status.js` | 版本、窗口可见性、当前工程、文档、页面列表 |
| `sch_lib.js` | 原理图辅助库（用 `--lib` 拼接），提供以下函数： |
| | `place(ref, Cxxx, x, y, rot)`：按 LCSC 编号放置器件并设位号 |
| | `wireUp(ref, {引脚号/引脚名/UP\|DOWN\|LEFT\|RIGHT: 网络})`：给每个引脚画引线并接网络标签或电源符号；网络写法 `'GND'` 表示电源符号，`'L:GND'` 强制用标签，`'NC'` 表示不连接，`'SKIP'` 表示跳过，`'GND@60'` 表示引线长 60 |
| | `connect(refA, pinA, refB, pinB, net)`：两引脚之间直接连线 |
| | `openPage(name)`、`label(x, y, text, size)`、`describe(ids)`、`moveTo` 等 |
| `sch_netlist.js` | 读网表，配合 `py/netlist_summary.py` 汇总 |
| `sch_drc.js` | 原理图 DRC（详细结果） |
| `export_sch.js` | 保存各页，导出 PNG、BOM、工程文件 |
| `export_pcb.js` | 保存 PCB，导出 Gerber、工程文件、PCB 截图 |
| `pcb_dump.js` | 导出器件包围盒、焊盘、走线、过孔，配合 `py/pcb_render.py` 画俯视示意图并检查重叠与越界 |
| `pcb_autoroute_start.js` / `pcb_autoroute_poll.js` | 后台自动布线并轮询 |
| `pcb_drc_start.js` / `pcb_drc_poll.js` | 后台 PCB DRC 并轮询，配合 `py/pcb_drc_summary.py` 汇总 |
| `pcb_pour_rebuild.js` | 重建 GND 铺铜填充 |

## Python（`py/`，需要 Pillow 的用 `host/.venv`，或另装 `pip install pillow`）

| 文件 | 用途 |
|---|---|
| `netlist_summary.py` | 按网络列出引脚，并列出未连接引脚 |
| `pcb_drc_summary.py` | PCB DRC 结果按类别统计，并收集出错对象 ID |
| `pcb_render.py` | 根据 `pcb_dump` 输出画布局示意图，报告重叠与越界 |
| `crop_sch_png.py` | 从导出的原理图 PNG 中按 EDA 坐标裁剪局部 |
