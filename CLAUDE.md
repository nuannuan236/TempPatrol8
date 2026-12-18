# 项目交接说明（给后续会话）

课程设计：基于 Modbus RTU 的 8 工位温度巡检与控制系统。用户用中文交流，命令一律用 PowerShell 7 语法，文件统一 UTF-8。

## 用户定下的工作规则（必须遵守）

- 分阶段做：原理图 → PCB → 固件 → 上位机 → 文档。**每个阶段结束都要停下来**，给出证据（截图、编译输出、测试结果），等用户确认后才继续。
- 每个阶段结束用 git 提交一次（提交信息用中文，结尾加 Co-Authored-By 行）。
- **删除对象等不可逆的 EDA 操作，执行前先问用户。** 例外：本次 DS18B20 改版已获批"整批删除旧传感器相关内容并整板重新布线"，见下文。
- 不确定的器件参数要查数据手册，不要凭记忆。遇到不清楚的地方先问，不要猜。
- **不要替用户下单打板。**
- 汇报要如实：哪些在实物上没验证过，要说清楚。

## 结项（2026-12-18）

课程设计已结题。仓库已公开到 GitHub：`nuannuan236/TempPatrol8`。推送前重写过 git 历史（作者邮箱改为 GitHub noreply，去掉了 EDA 账号名和本机路径），所以**下文提到的 commit 号都已失效**，以 `git log` 为准；标签 `v1-tmp117` 仍有效。本机的 `host/.venv`、`firmware/.pio`、`easyeda-api-skill/` 已删除，重新开发前按 README 重建。

## 当前状态（2026-11-10）

TMP117 版五个阶段已全部完成并提交，已打标签 **`v1-tmp117`**（commit 5b40e5c）。

| 部分 | 位置 | 状态 |
|---|---|---|
| 原理图 / PCB | 嘉立创EDA 工程 `TempPatrol8`；导出在 `hardware/` | 原理图 ERC 0 错误；PCB DRC 0 错误；Gerber 已导出，**未下单** |
| 固件 | `firmware/`（PlatformIO + STM32Cube HAL） | `pio run` 0 警告；主机单元测试 58 项通过 |
| 上位机 | `host/`（PySide6 + pymodbus 3.16） | pytest 75 项通过 |
| 文档 | `docs/01~05`，以及根目录、各子目录的 README | 完成 |

**DS18B20 改版进度（v2）**：

| 阶段 | 状态 |
|---|---|
| 原理图 | 已完成，用户已确认（commit 6840966）。改版脚本 `tools/eda/js/rev2/01~04`；ERC 0 错误 1 警告（H1/H2 的 ATTRMATCHCODE） |
| PCB | 已完成，用户已确认（commit 25f18d9）。37/37 网络布通，DRC 0 错误；Gerber 已重新导出，**未下单** |
| 固件 | 已完成，用户已确认（commit 8432cfa），文档阶段后修补了复位检测。`pio run` 0 警告（Flash 10.9 KB）；主机单元测试 210 项通过 |
| 上位机 | 已完成，用户已确认（commit 72381dd）。pytest 101 项通过 |
| 文档 | 已完成（commit ecefb2d）。docs/01~05 改写，新增 `docs/06_精度限制与升级方案.md`；根目录与 hardware README 更新 |

PCB 改版要点：J3~J10（3P）放在原 5P 中心，rot 0（1 脚在左）；整板删线重布；电源加宽后用 DRC 结果把冲突段改回 10 mil（`py/drc_conflict_ids.py` + `rev2/08`）；丝印标题改 V2.0，底边加端子定义。XH 3P 封装孔 0.9 mm 已对照 JST XH 手册（φ0.9 +0.1/0）。注意：PCB DRC 结果里铺铜类错误在铺铜重建前是假错误，先 `pcb_pour_rebuild.js` 再判断。

原理图改版要点（已做）：
- J3~J10 换成 XH 3P（JST B3B-XH-A(LF)(SN)，**C144394**），放置 rot 90（引脚朝右、1 脚在上）；1=+3V3，2=OW_DQ，3=GND。
- R6 改作 DQ 上拉（OW_DQ ↔ +3V3），R7 已删；R4/R5 + J11 保留给 I2C1。
- 电源与主控页：H1.15/16（PB10/PB11）改为 NC；H2.20（PB12）接 OW_DQ。
- H1/H2 只改采购属性为 HCTL PM254-1-20-Z-8.5（**C2897383**，LCSC 2026-11-10 库存 2770），仍用原封装 HDR-TH_20P-P2.54-V-F。该料号在库里的官方封装是 `HDR-TH_20P-P2.54-V-F-2`，PCB 阶段核对两者孔径/焊盘是否一致。

DS18B20 手册核实结果（ADI 官方 DS18B20.pdf）：VDD 3.0~5.5 V（外部供电）；误差 ±0.5 °C（−10~+85 °C）、±1 °C（−30~+100 °C）、±2 °C（−55~+125 °C）；tCONV 93.75/187.5/375/750 ms（9~12 位）；上电温度寄存器 = +85 °C（0550h）；外部供电时 Convert T 后读时隙返回 0 = 转换中、1 = 完成；暂存器 9 字节，第 9 字节为 CRC，多项式 X⁸+X⁵+X⁴+1；时序 tRSTL ≥ 480 µs、tPDHIGH 15~60 µs、tPDLOW 60~240 µs、tSLOT 60~120 µs、tREC ≥ 1 µs、tLOW0 60~120 µs、tLOW1 1~15 µs、tRDV 15 µs；IDD 1~1.5 mA（转换中），待机 750~1000 nA。

固件改版要点：`onewire_hw.c`（时隙，PB12 开漏，DWT/TIM3 微秒延时）+ `onewire.c`（协议、ROM 搜索）+ `ds18b20.c` + `patrol.c`（非阻塞状态机，`patrol_poll(now)`）；绑定表 `g_bind` 与参数同存 Flash（记录版本 2），恢复默认不清绑定；85 °C 用 TH/TL 标记 0x5A/0xA5 判断探头是否复位过。单元测试命令见 `firmware/README.md`（源文件列表比 v1 多了 onewire/ds18b20/patrol/ow_sim）。`host_tests/ffi_shim.c` 已加 `shim_set_bus/reason/scan_result/scan_entry` 给上位机交叉验证用；上位机的 `test_firmware_equivalence.py` 的 SOURCES 列表不用改。

上位机改版要点：`regmap.py` 加新寄存器、ROM 工具、绑定表；`slave_model.py` 改为按探头（`ProbeSim`，带 ROM）模拟、按绑定巡检，规则同 patrol.c；`simulator.py` 新参数 `--unbound --extra N --plug-demo --short`；绑定页在 `binding_page.py`（扫描、手捂高亮 ≥ 2 °C、绑定/换工位/解绑、逐个插入向导）；精度工具默认允差改 0.5 °C。`ffi_shim.c` 加了 `shim_restore`、`shim_clear_events`。

文档阶段查到的资料（写文档时引用过）：Chris Petrich《counterfeit_DS18B20》（GitHub，CC BY）——eBay/AliExpress 探头全为仿品；部分家族 0 °C 偏差 −3.5~−1.8 °C；原厂 ROM 规律 28-xx-xx-xx-xx-00-00-xx；**Family D 上电值为 25 °C 而非 85 °C**（已修复：标记丢失一律丢弃，见下）。Maxim AN148：分支 < 3 m 为线性拓扑，不推荐星形；电阻上拉网络总线长约 200 m。DS18B20 手册：CIN/OUT 25 pF、灌电流 4 mA@0.4 V、VIH 2.2 V、漂移 ±0.2 °C、tERR 为 3σ 值。JST XH 手册：3 针及以上孔径 φ0.9 +0.1/0，额定 −25~85 °C。

文档阶段之后的固件修补（用户批准）：TH/TL 标记丢失时本次读数一律丢弃（RSN_POR85，文字改为"探头复位过，本次读数丢弃"）；`patrol.c` 按 ROM 记录每个探头"写配置后仍无标记"的次数（`s_mk`，`MARKER_TRY_MAX` = 2），达到后判定不能保存标记，退回 85 °C 规则。固件单元测试 210 项。

**DS18B20 改版五个阶段与修补均已提交。剩余工作只有实物验证（未打板、未购件）。**

---

## 待办：改用 DS18B20（用户 2026-11-10 提出，尚未动手）

### 用户原始要求（原文要点）

- 传感器：8 个 DS18B20 防水探头，三线制（VCC/DQ/GND），**不用寄生供电**。
- 8 个探头并联在同一条 1-Wire 总线上，占 1 个 GPIO；DQ 接 4.7 kΩ 上拉到 3.3 V。底板放 8 个 XH2.54 **3P** 端子，每个工位一个。
- 删除 TMP117 及 I2C 的内容，原理图、PCB 相应修改。
- 固件：
  - 每个周期先发 Skip ROM + Convert T，8 个探头同时转换；等 750 ms（12 位）后，用 Match ROM 逐个读取，保证巡检周期 ≤ 1 s。
  - 读数做 CRC8 校验。探头断线、读数异常（−127、上电默认的 85 °C 等）作为"传感器故障"上报，并单独报警。
  - 1-Wire 时序用定时器或 DWT 做微秒延时，关中断的临界区尽量短，不能影响 Modbus 串口接收。
  - 工位绑定：提供"扫描总线 → 把每个探头的 ROM ID 绑定到工位 1~8"的功能，绑定关系存 Flash；上位机可以查看并重新绑定。
- 指标调整：测温范围按 −20~125 °C 实现，精度以 DS18B20 规格为准。文档里说明这一限制，并写出改用 TMP117 或 PT1000 的升级方案（TMP117 方案见标签 `v1-tmp117`）。

### 已和用户确认的决定

| 问题 | 决定 |
|---|---|
| PCB 是否已下单 | **未下单**：直接重新设计并重新导出 Gerber |
| 总线结构 | **单总线**（按用户原设计）。我提示过：一个探头短路会拖垮全部 8 路，星形拓扑不利于 1-Wire；固件要能区分"总线短路"和"单个探头掉线"，并建议每根探头线 1~2 m |
| I2C / J11 | **保留 I2C1（PB6/PB7）和 J11 扩展口**（给可选的 SHT40/OLED），保留 2 个 I2C1 上拉；**删除 I2C2**；1-Wire 改用其他引脚（建议 PB12） |
| EDA 删除 | **已批准整批删除**旧传感器相关内容（J3~J10 的 5P 端子、多余上拉、相关导线和标签），并**整板重新布线** |
| 换 DHT11？ | 用户问过"要不要换 DHT11 糊弄一下"。我建议**不换**：DHT11 只能测 0~50 °C（达不到 −20 °C），±2 °C，不能寻址（8 个要 8 个 GPIO），读一次要占 CPU 约 4 ms。DS18B20 的仿品功能上基本可用，适合课设演示。**新会话开始时先请用户确认是否按 DS18B20 继续。** |

### 我提出、用户未反对的默认方案

- DQ 用 **PB12**（H2 第 20 脚，5 V 容忍），4.7 kΩ 上拉到底板 +3V3。探头 VCC 用 +3V3（DS18B20 手册写 3.0~5.5 V，写文档前再核实）。
- XH 3P 端子定义：1 = +3V3，2 = DQ，3 = GND。探头线色因卖家而异，常见红 VCC、黄/白 DQ、黑 GND，以卖家标注为准。
- 每个端子旁的 100 nF 去耦（C5~C12）保留；原 4 个 4.7 kΩ（R4~R7）中，一个改作 DQ 上拉，两个保留给 I2C1，其余删除。
- 时序：12 位，Convert T 后等 750 ms（可在转换期间用读时隙查询是否完成），再逐个 Match ROM + Read Scratchpad，读 8 个约 100 ms，整周期约 0.86 s。
- 故障判定：
  - 无存在脉冲 → 总线故障或探头全掉；
  - CRC8 错误、暂存器全为 FF → 单路故障；
  - 85.00 °C 只在与上一次有效值连续（例如相差 < 5 °C）时才接受，否则视为上电默认值；
  - −127 是 Arduino 库的约定，不是传感器的输出。
  - 沿用连续 3 次失败才判定故障的规则。
- 新增状态：工位未绑定探头时显示"未绑定"，不报警。
- 绑定方式：上位机新增绑定页。扫描后列出每个 ROM ID 及其实时温度，用户用手捂热某个探头来辨认，再指定工位；另做"逐个插入，自动绑定到下一个工位"向导。Modbus 寄存器（ROM ID 显示、扫描和绑定命令）在固件阶段先出寄存器表给用户确认。
- 文档要写清：
  - DS18B20 精度（手册：−10~85 °C 为 ±0.5 °C，全范围误差更大，**写之前查手册核实**）；
  - 仿品问题与挑选建议；
  - PVC 线只耐约 80~105 °C，要到 125 °C 需选硅胶或特氟龙线探头；
  - 原 ±0.3 °C 指标不再满足，以及改用 TMP117 / PT1000 的升级方案。

### 其他待办

- ~~BOM 缺料：H1/H2 排母 C50984~~ 已在原理图改版中换成 C2897383（见上文）。
- `docs/05_采购清单.md`（另一个会话写的，commit 5b40e5c）要同步改：去掉 TMP117，加 DS18B20 防水探头和 XH 3P 端子线，并写上挑选建议。
- 改版涉及的文件：原理图"温度传感器"页、PCB 下半部分；固件 `patrol.c`、`tmp117.*`（换成 `onewire.*` / `ds18b20.*` / 绑定模块）、`board.c`（I2C2 删除，加 1-Wire 引脚和微秒延时）、`regmap.*`、`params.*`（加 ROM 绑定表，记录版本号要加 1）；上位机 `regmap.py`、`slave_model.py`、`gui.py`（绑定页）、测试；`docs/01~05`、README。
- `host/tests/test_regmap.py` 会自动比对固件的 `regmap.h` / `config.h`，改寄存器时两边要一起改。`test_firmware_equivalence.py` 会把固件协议层编译成 DLL，与模拟器逐帧比对，模拟器规则必须和固件保持一致。

---

## 环境

- Windows 10，PowerShell 7；Git、Node v26、Python 3.12、PlatformIO 6.2 都已装好。
- **嘉立创EDA 专业版客户端**：API 报告版本 4.1.97（用户称 4.2），**半离线模式**，本地工程目录 `%USERPROFILE%\Documents\LCEDA-Pro\projects`，工程名 `TempPatrol8`。
- **EDA 桥接**：
  - `easyeda-api-skill/` 是官方 skill 仓库，已被 .gitignore 忽略。API 文档在 `easyeda-api-skill/references/`（`_quick-reference.md`、`classes/*.md`），调用前先查签名。
  - 启动桥接：`cd easyeda-api-skill; npm run server`（建议后台运行）。
  - EDA 里需加载扩展 **Run API Gateway v1.0.8**，并开启"允许外部交互"和"显示在顶部菜单"。连不上时点顶部菜单 API Gateway → 重新连接。
- **执行 EDA 脚本**：`python tools/eda/eda_run.py [--lib tools/eda/js/sch_lib.js] script.js [--out 目录]`，详见 `tools/eda/README.md`。
- 固件编译：`cd firmware; pio run`。主机单元测试需要 `pip install ziglang`，命令见 `firmware/README.md`。
- 上位机：`host/.venv` 已建好（已装 ziglang），运行 `cd host; .\.venv\Scripts\python.exe -m pytest -q`。

## 嘉立创EDA API 踩过的坑（4.1.97，务必先看）

**通用**

1. 每次 `/execute` 请求超时 **30 s**。耗时操作（自动布线、PCB DRC）用 `globalThis` 保存 Promise 后台跑，再轮询，见 `tools/eda/js/*_start.js` / `*_poll.js`。
2. **EDA 窗口必须可见**（不能最小化，也不能被完全遮挡）。窗口隐藏时，`document.visibilityState === 'hidden'`，放置器件、PCB DRC、铺铜填充、截图会卡住或返回 undefined。先跑 `tools/eda/js/status.js` 检查。
3. 本地模式下 `dmt_Project.createProject` 总是失败，工程要让用户手动新建。
4. `lib_Device.getByLcscIds` 在 4.x 返回空。用 `lib_Device.searchByProperties({supplierId: 'Cxxxx'})`，找不到再 `search(cid, 系统库uuid)` 按 supplierId 过滤（已封装在 `sch_lib.js` 的 `dev()`）。
4a. `lib_Device.search` 用某些 C 编号做关键字会抛 `reading 'lists'`，改用型号关键字（如 `B3B-XH-A`）搜，再按 supplierId 过滤。JS 出错时桥接返回 HTTP 500，`eda_run.py` 已改为打印错误正文。
5. 系统库元件的 `lib_Symbol.getDocumentSource` 返回空，看不到符号源码。要确认极性等细节，就导出 PNG 后裁剪查看（`tools/eda/py/crop_sch_png.py`）。

**原理图**

6. 坐标单位 0.01 inch，**Y 轴向上**；A4 图框 1170×825；标题栏占右下角（x ≥ 590、y ≤ 195）。
7. 引脚坐标是引脚的外端点（连线点）；引脚方向 0 = 右，90 = 上，180 = 左，270 = 下。
8. **放置后再用 `modify` 改 rotation，方向与 `create` 时相反**。曾因此把 LED 放反，造成一条对地短路。务必在 `create` 时就定好角度，放完立即读引脚方向核对，最后用网表逐网络检查。
9. 电源 / 地符号（netflag）**不能被 modify**，只能删除重建。朝向公式：地 `rot = (270 − 引脚角) mod 360`，电源 `rot = (90 − 引脚角) mod 360`。
10. 网络标签：用 `sch_PrimitiveAttribute.createNetLabel`（v4 起才有）放在**无网络名的导线**端点上，导线的网络就由标签决定。导线如果创建时就带了网络名，再加标签会显示两遍。标签属性的 key 是 `Name`；向左的引线要设置 `alignMode: 9`（右下对齐），否则文字会压到器件上。
11. **网络标签跨页全局生效**。任何页上残留的测试器件都会并入真实网络（曾导致测试用的 SP3485 进了网表），必须删干净。
12. 清除一条导线的网络名，会把整个相连导线组的名字一起清掉。同一导线组有两个 `Name` 属性时 DRC 报 ONENETNAME。
13. `sch_Netlist.getNetlist()` 必须在原理图页激活时才有内容。
14. 截图：原理图画布截图常常是空白，用 `sch_ManufactureData.getPngFile('sch', {width: 4096})` 导出（返回 zip，里面的文件名是 GBK 编码）。
15. 新建页后 `modifySchematicPageName` 偶尔失败，需重试并用 `getSchematicPageInfo` 核对。

**PCB**

16. 单位 mil，**Y 轴向上**（俯视）。`pcb_Document.importChanges(undefined, true)` 是异步的，返回 true 后要等几秒，器件才出现。
17. 设计规则配置不能通过 API 保存或覆盖（`saveRuleConfiguration` / `overwriteCurrentRuleConfiguration` 返回 false）。网络规则 `overwriteNetRules` 可以写，但不要引用不存在的规则名。电源加粗的做法：布线后用 `pcb_PrimitiveLine.modify(lineWidth)` 加粗，再按 DRC 结果把冲突的线段改回去（见 `tools/eda/js` 里的思路）。
18. 自动布线：`pcb_Document.autoRouting({RoutingNets?, layers:[1,2], cornerStyle:0, optimization:1, existingPrimitiveMode:'keep'})`，全板约 2.5 分钟。
19. 铺铜：`pcb_PrimitivePour.create('GND', 层, polygon, ...)`，填充用 `pour.rebuildCopperRegion()`（窗口须可见）。
20. PCB DRC 用 `pcb_Drc.check(true, false, true)`，返回的是树形结构，用 `tools/eda/py/pcb_drc_summary.py` 汇总。
21. 光追 3D 导出（`pcb_RayTracerEngine`）会超时；元件 3D 朝向请用户在 EDA 里按 3 看。
22. KF301 端子封装上的丝印箭头一侧就是进线口（已在 3D 视图验证）。

## 现有设计关键数据（v1-tmp117）

**原理图 4 页**（P1 测试页已删）：

- **电源与主控**：J1 Type-C（C456012）、F1、U1 AMS1117（输出 C2 22 µF 钽电容，C11366，pin1 为 +）、D1 SS14 → 核心板 5V、LED9 电源灯、H1/H2 核心板排母。
- **温度传感器**：J3~J10 XH 5P、C5~C12 100 nF、R4~R7 4.7 kΩ、J11 扩展口。
- **RS485通信**：U2 SP3485、R8/R9 10 kΩ、R10/R11 20 kΩ 偏置、R12 120 Ω + JP1、D3 PSM712、J2 KF301。
- **报警与人机**：R13~R20 + LED1~8、R21/R22/Q1 S8050/D2/BZ1、SW1/R23/C14。

**引脚分配**：

| 功能 | 引脚 |
|---|---|
| I2C1 | PB6 / PB7 |
| I2C2（将删除） | PB10 / PB11 |
| USART1 | PA9 TX / PA10 RX，PA8 = DE |
| 报警 LED1~8 | PA0 PA1 PA4 PA5 PA6 PA7 PB0 PB1 |
| 蜂鸣器 | PB8 |
| 按键 | PB9 |
| 运行灯 | PC13 |

Blue Pill 引脚依据 stm32-base.org：H1 = VB, C13, C14, C15, A0~A7, B0, B1, B10, B11, R, 3.3, G, G；H2 = 3.3, G, 5V, B9~B3, A15, A12~A8, B15~B12。

**PCB**（100×100 mm，双层）：

- H1/H2：rot 180，中心 x = 65.87 mm，y 分别为 91.0 / 75.76 mm，两排间距 15.24 mm（照片换算，待实物复核），1 脚在东端（SWD 端）。
- J1：(14, 94.8) mm，rot 180，开口朝上边沿。
- J2：(5.5, 64) mm，rot 270（已从 90 改过来，使进线口朝左边沿；从上到下为 A、B、GND）。
- 传感器端子：J3~J6 在 y = 30 mm，J7~J10 在 y = 12 mm，x = 12/32/52/72 mm。
- 安装孔：四角 3.5 mm 处的 GND 过孔（孔径 3.2 mm，外径 6 mm）。
- 双面铺 GND。

**固件**：`firmware/README.md` 有完整结构说明与寄存器表。协议层（`modbus_slave.c`、`regmap.c`、`alarm.c`、`params.c` 校验部分）与硬件无关，可在主机上测试。

**上位机**：`host/README.md`。模拟器在 TCP 5020 端口，用 RTU 帧格式通信。
