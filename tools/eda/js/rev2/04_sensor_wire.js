// 改版 DS18B20 —— 温度传感器页：端子接线、R6 改作 DQ 上拉、更新说明文字
// XH 3P：1 = +3V3，2 = DQ（OW_DQ），3 = GND；8 个端子全部并联
await openPage('温度传感器');
const out = {};
for (const ref of ['J3', 'J4', 'J5', 'J6', 'J7', 'J8', 'J9', 'J10']) {
  out[ref] = (await wireUp(ref, {'1': 'L:+3V3', '2': 'OW_DQ', '3': 'L:GND'})).res;
}
// R6 下端（朝下的引脚）接 OW_DQ，上端原有 +3V3 电源符号保留
const r6 = await findByRef('R6');
const down = (await pinsOf(r6.getState_PrimitiveId())).find(p => p.r === 270);
out.R6 = await hook(down, 'OW_DQ');

const T = {
  '4cbc8ce0abc8a79b': 'DS18B20 防水探头接口：XH2.54-3P ×8，全部并联在一条 1-Wire 总线 OW_DQ（→ PB12），外部 3.3 V 供电（不用寄生供电）',
  '70e22d2fa1eb4252': '端子定义：1=+3V3  2=DQ  3=GND。探头线色以卖家标注为准（常见 红=VCC、黄/白=DQ、黑=GND）',
  'cdedfa72a633be44': '上拉 4.7kΩ：R6 = 1-Wire DQ（必焊）；R4/R5 = I2C1 扩展口（模块自带上拉时可不焊）',
};
const CH = {'74b39cb72f5b4942': 1, '00c98ce685bfbc12': 2, 'e8939697997d49f6': 3, 'f2bb13ecb20e21f4': 4,
  '6803481f8918edde': 5, '559257767aedd052': 6, '9ee2f17b1db65e76': 7, '0e4870b9061ce56c': 8};
for (const [id, n] of Object.entries(CH)) T[id] = `CH${n}（建议接工位 ${n} 的探头）`;
out.texts = {};
for (const [id, content] of Object.entries(T)) out.texts[id] = !!(await eda.sch_PrimitiveText.modify(id, {content}));

const NOTE = '注：8 个端子电气上完全并联，探头与工位的对应关系由固件按 ROM ID 绑定（存 Flash），与插在哪个端子无关；每根探头线建议 1~2 m';
const all = await eda.sch_PrimitiveText.getAll();
if (!all.some(t => t.getState_Content() === NOTE)) {
  const ref = all.find(t => t.getState_PrimitiveId() === '70e22d2fa1eb4252');
  const t = await label(40, 758, NOTE);
  if (t && ref) await eda.sch_PrimitiveText.modify(t.getState_PrimitiveId(), {fontSize: ref.getState_FontSize(), fontName: ref.getState_FontName(), textColor: ref.getState_TextColor()});
  out.note = !!t;
}
return out;
