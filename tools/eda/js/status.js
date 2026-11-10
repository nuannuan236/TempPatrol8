// 查看 EDA 状态：版本、窗口是否可见、当前工程与文档、原理图页
const proj = await eda.dmt_Project.getCurrentProjectInfo();
const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
return {
  version: eda.sys_Environment.getEditorCurrentVersion(),
  visibility: document.visibilityState,      // 'hidden' 时放置器件/DRC/铺铜会卡住，需把 EDA 窗口置前
  project: proj && proj.friendlyName,
  doc: doc && {type: doc.documentType, uuid: doc.uuid},   // 1=原理图页 3=PCB
  pages: (await eda.dmt_Schematic.getAllSchematicPagesInfo()).map(p => [p.uuid, p.name]),
  pcbs: (await eda.dmt_Pcb.getAllPcbsInfo()).map(p => [p.uuid, p.name]),
};
