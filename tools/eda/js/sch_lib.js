const SYS = await eda.lib_LibrariesList.getSystemLibraryUuid();
const POWER = {'GND': 'Ground', '+3V3': 'Power', '+5V': 'Power', 'VBUS': 'Power', '+5V_MCU': 'Power'};
const _devCache = {};
async function dev(cid) {
  if (_devCache[cid]) return _devCache[cid];
  const sp = await eda.lib_Device.searchByProperties({supplierId: cid});
  let d = (sp || []).find(x => x.supplierId === cid);
  if (!d) { const s = await eda.lib_Device.search(cid, SYS, undefined, undefined, 20, 1); d = (s || []).find(x => x.supplierId === cid); }
  if (!d) throw new Error('device not found ' + cid);
  return (_devCache[cid] = {libraryUuid: SYS, uuid: d.uuid});
}
const DIR = {0: [1, 0], 90: [0, 1], 180: [-1, 0], 270: [0, -1]};
const DIRNAME = {0: 'RIGHT', 90: 'UP', 180: 'LEFT', 270: 'DOWN'};
const norm = r => ((Math.round(r) % 360) + 360) % 360;
async function pinsOf(id) {
  return (await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id)).map(p => ({p, n: String(p.getState_PinNumber()), name: String(p.getState_PinName()), x: p.getState_X(), y: p.getState_Y(), r: norm(p.getState_Rotation())}));
}
// net spec: 'GND' power flag | 'L:NAME' force label | 'NAME' label | 'NC' no-connect
async function hook(pin, net, L = 20) {
  if (net === 'NC') { await eda.sch_PrimitivePin.modify(pin.p, {noConnected: true}); return 'NC'; }
  if (net === 'SKIP') return 'SKIP';
  if (net.includes('@')) { const i = net.lastIndexOf('@'); L = Number(net.slice(i + 1)); net = net.slice(0, i); }
  const [dx, dy] = DIR[pin.r];
  const ex = pin.x + dx * L, ey = pin.y + dy * L;
  const forceLabel = net.startsWith('L:');
  const name = forceLabel ? net.slice(2) : net;
  const ang = pin.r;
  if (!forceLabel && POWER[name]) {
    await eda.sch_PrimitiveWire.create([pin.x, pin.y, ex, ey]);
    const rot = POWER[name] === 'Ground' ? norm(270 - ang) : norm(90 - ang);
    await eda.sch_PrimitiveComponent.createNetFlag(POWER[name], name, ex, ey, rot, false);
    return name + '(flag)';
  }
  const w = await eda.sch_PrimitiveWire.create([pin.x, pin.y, ex, ey]);
  await eda.sch_PrimitiveAttribute.createNetLabel(ex, ey, name);
  const a = (await eda.sch_PrimitiveAttribute.getAll(w.getState_PrimitiveId())).find(a => a.getState_Key() === 'Name');
  if (a) {
    const prop = ang === 180 ? {alignMode: 9} : ang === 0 ? {alignMode: 3} : ang === 90 ? {rotation: 90, alignMode: 3} : {rotation: 90, alignMode: 9};
    await eda.sch_PrimitiveAttribute.modify(a.getState_PrimitiveId(), prop);
  }
  return name;
}
// nets keyed by pin number, pin name, or direction (UP/DOWN/LEFT/RIGHT for 2-pin parts)
function netFor(pin, nets) {
  if (nets[pin.n] !== undefined) return nets[pin.n];
  if (nets[pin.name] !== undefined) return nets[pin.name];
  if (nets[DIRNAME[pin.r]] !== undefined) return nets[DIRNAME[pin.r]];
  return undefined;
}
async function place(ref, cid, x, y, rot) {
  const c = await eda.sch_PrimitiveComponent.create(await dev(cid), x, y, '', rot || 0, false, true, true);
  if (!c) throw new Error('place failed ' + ref);
  const id = c.getState_PrimitiveId();
  await eda.sch_PrimitiveComponent.modify(id, {designator: ref});
  return id;
}
async function findByRef(ref) {
  return (await eda.sch_PrimitiveComponent.getAll()).find(c => c.getState_Designator() === ref);
}
async function wireUp(ref, nets, L) {
  const c = await findByRef(ref);
  if (!c) return {ref, err: 'not found'};
  const res = {};
  for (const pin of await pinsOf(c.getState_PrimitiveId())) {
    const net = netFor(pin, nets);
    res[pin.n + ':' + pin.name] = net === undefined ? 'UNASSIGNED' : await hook(pin, net, L);
  }
  return {ref, res};
}
async function pinXY(ref, pinKey) {
  const c = await findByRef(ref);
  const p = (await pinsOf(c.getState_PrimitiveId())).find(p => p.n === String(pinKey) || p.name === String(pinKey));
  if (!p) throw new Error('pin not found ' + ref + '.' + pinKey);
  return p;
}
// direct orthogonal wire between two pins (horizontal first, then vertical)
async function connect(refA, pinA, refB, pinB, net) {
  const a = await pinXY(refA, pinA), b = await pinXY(refB, pinB);
  const pts = (a.x === b.x || a.y === b.y) ? [a.x, a.y, b.x, b.y] : [a.x, a.y, b.x, a.y, b.x, b.y];
  const w = await eda.sch_PrimitiveWire.create(pts, net);
  return w ? refA + '.' + pinA + '-' + refB + '.' + pinB : 'FAIL ' + refA + '-' + refB;
}
async function moveTo(ref, x, y, rotation) {
  const c = await findByRef(ref);
  const prop = {x, y};
  if (rotation !== undefined) prop.rotation = rotation;
  await eda.sch_PrimitiveComponent.modify(c.getState_PrimitiveId(), prop);
}
async function describe(ids) {
  const out = [];
  for (const id of ids) {
    const c = await eda.sch_PrimitiveComponent.get(id);
    const b = await eda.sch_Primitive.getPrimitivesBBox([id]);
    out.push({ref: c.getState_Designator(), x: c.getState_X(), y: c.getState_Y(), bb: [b.minX, b.maxX, b.minY, b.maxY].map(v => Math.round(v)), pins: (await pinsOf(id)).map(p => p.n + '/' + p.name + '@' + p.x + ',' + p.y + ':' + DIRNAME[p.r])});
  }
  return out;
}
async function openPage(name) {
  const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
  const p = pages.find(p => p.name === name);
  if (!p) throw new Error('page not found ' + name);
  await eda.dmt_EditorControl.openDocument(p.uuid);
  await new Promise(r => setTimeout(r, 800));
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (doc.uuid !== p.uuid) throw new Error('page not active ' + name);
  return p.uuid;
}
async function label(x, y, text, size) {
  return await eda.sch_PrimitiveText.create(x, y, text, 0, null, null, size ? size : null, !!size, false, false, 3);
}
