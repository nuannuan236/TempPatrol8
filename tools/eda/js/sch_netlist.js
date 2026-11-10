// 读取原理图网表（JSON 字符串）。网表只能在原理图页激活时读取，所以先切到第一页。
// python tools/eda/eda_run.py tools/eda/js/sch_netlist.js > netlist.json
// python tools/eda/py/netlist_summary.py netlist.json
const page = (await eda.dmt_Schematic.getAllSchematicPagesInfo())[0];
await eda.dmt_EditorControl.openDocument(page.uuid);
await new Promise(r => setTimeout(r, 800));
const n = await eda.sch_Netlist.getNetlist();
return typeof n === 'string' ? n : JSON.stringify(n);
