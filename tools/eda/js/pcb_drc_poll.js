const a = globalThis.__drc;
if (!a) return {state: 'none'};
return {state: a.state, elapsed: Math.round(((a.t1 || Date.now()) - a.t0) / 1000), n: a.result ? a.result.length : null, result: a.result, error: a.error};
