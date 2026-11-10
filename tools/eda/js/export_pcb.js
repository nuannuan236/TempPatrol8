// 保存 PCB 并导出 Gerber（zip，不解压）、工程文件、PCB 画布截图（需 EDA 窗口可见）
// python tools/eda/eda_run.py tools/eda/js/export_pcb.js --out hardware/export_tmp
const b64 = async f => { const buf = new Uint8Array(await f.arrayBuffer()); let s = ''; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000)); return btoa(s); };
const pcb = (await eda.dmt_Pcb.getAllPcbsInfo())[0];
await eda.dmt_EditorControl.openDocument(pcb.uuid);
await new Promise(r => setTimeout(r, 1000));
await eda.pcb_Document.save();
const files = [];
const g = await eda.pcb_ManufactureData.getGerberFile('TempPatrol8_Gerber');
if (g) files.push({name: 'TempPatrol8_Gerber.zip', b64: await b64(g)});
const prj = await eda.sys_FileManager.getProjectFile('TempPatrol8', undefined, 'epro2');
if (prj) files.push({name: 'TempPatrol8.epro2', b64: await b64(prj)});
await eda.pcb_Document.zoomToBoardOutline();
await new Promise(r => setTimeout(r, 1500));
const shot = await eda.dmt_EditorControl.getCurrentRenderedAreaImage();
if (shot) files.push({name: 'pcb_top_view.png', b64: await b64(shot)});
return {files};
