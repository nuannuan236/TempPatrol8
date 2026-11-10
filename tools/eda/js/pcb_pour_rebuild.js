const out = [];
for (const p of await eda.pcb_PrimitivePour.getAll('GND')) {
  const t = Date.now();
  try { const r = await p.rebuildCopperRegion(); out.push([p.getState_Layer(), r ? 'ok' : String(r), Date.now() - t].join(' ')); }
  catch (e) { out.push('ERR ' + e.message); }
}
return {out, poured: (await eda.pcb_PrimitivePoured.getAll()).length};
