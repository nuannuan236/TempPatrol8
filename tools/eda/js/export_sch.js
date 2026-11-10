// 保存全部原理图页，导出各页 PNG（zip，自动解压）、BOM（csv/xlsx）、工程文件 epro2
// python tools/eda/eda_run.py tools/eda/js/export_sch.js --out hardware/export_tmp
const b64 = async f => { const buf = new Uint8Array(await f.arrayBuffer()); let s = ''; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000)); return btoa(s); };
for (const p of await eda.dmt_Schematic.getAllSchematicPagesInfo()) {
  await eda.dmt_EditorControl.openDocument(p.uuid);
  await new Promise(r => setTimeout(r, 600));
  await eda.sch_Document.save();
}
const files = [];
const png = await eda.sch_ManufactureData.getPngFile('sch', {width: 4096});
if (png) files.push({name: 'sch_png.zip', b64: await b64(png), unzip: true});
const bom = await eda.sch_ManufactureData.getBomFile('TempPatrol8_BOM', 'csv');
if (bom) files.push({name: 'TempPatrol8_BOM.csv', b64: await b64(bom)});
const bomx = await eda.sch_ManufactureData.getBomFile('TempPatrol8_BOM', 'xlsx');
if (bomx) files.push({name: 'TempPatrol8_BOM.xlsx', b64: await b64(bomx)});
const prj = await eda.sys_FileManager.getProjectFile('TempPatrol8', undefined, 'epro2');
if (prj) files.push({name: 'TempPatrol8.epro2', b64: await b64(prj)});
return {files};
