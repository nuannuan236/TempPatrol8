const a = globalThis.__ar;
if (!a) return {state: 'none'};
return {state: a.state, elapsed: Math.round(((a.t1 || Date.now()) - a.t0) / 1000), result: a.result, error: a.error, tracks: (await eda.pcb_PrimitiveLine.getAll()).length};
