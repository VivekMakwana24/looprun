// Read-only report of runs in a time window, printed as GitHub notices (one line per run).
// Prints timings, counts, status and accuracy statistics only: no coordinates, no names, no ids beyond a prefix.
const from = Number(process.env.DIAG_FROM_MS), to = Number(process.env.DIAG_TO_MS);
const runs = db.runs.find({ started_at: { $gte: from, $lt: to } }).sort({ started_at: 1 }).toArray();
print(`::notice::diag runs in window: ${runs.length}`);
const ist = (ms) => new Date(ms + 5.5 * 3600e3).toISOString().slice(5, 19).replace("T", " ");
for (const r of runs) {
  const fx = db.run_fixes.findOne({ _id: r._id });
  let acc = "fixes gone";
  if (fx && fx.fixes && fx.fixes.length) {
    const a = fx.fixes.map((f) => f[3]).sort((x, y) => x - y);
    const q = (p) => a[Math.min(a.length - 1, Math.floor(p * a.length))].toFixed(0);
    const ts = fx.fixes.map((f) => f[2]).sort((x, y) => x - y);
    let gap = 0;
    for (let i = 1; i < ts.length; i++) gap = Math.max(gap, ts[i] - ts[i - 1]);
    const ok = a.filter((v) => v <= 30).length;
    acc = `acc p10/p50/p90/max=${q(0.1)}/${q(0.5)}/${q(0.9)}/${a[a.length - 1].toFixed(0)} m, <=30m: ${ok}/${a.length}, ` +
      `first-last fix ${((ts[ts.length - 1] - ts[0]) / 1000).toFixed(0)} s, max gap ${(gap / 1000).toFixed(0)} s`;
  }
  const flags = (r.flags || []).map((f) => `${f.code}(${f.detail})`).join("; ");
  print(`::notice::run ${String(r._id).slice(0, 8)} user ${String(r.user_id).slice(0, 6)} start ${ist(r.started_at)} IST, ` +
    `length ${((r.ended_at - r.started_at) / 1000).toFixed(0)} s, fixes sent ${r.fix_count}, status ${r.status}, ` +
    `dist ${(r.distance_m || 0).toFixed(0)} m, moving ${r.moving_seconds} s, loops ${(r.loops || []).length}, ` +
    `received ${ist(r.received_at)} IST | ${acc} | flags: ${flags || "none"}`);
}
