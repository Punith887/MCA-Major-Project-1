import { useEffect, useState } from "react";
import { api, getApiErrorMessage } from "../services/api";

type Trial = {
  id:number; at:string; mode:"manual"|"aiops"; batch:string; detection_s:number;
  recovery_s:number; downtime_s:number; journeys:number; checkout_attempts:number;
  checkout_success:number; checkout_ms:Record<string,number|null>; interventions:string[];
  incident:string; execution:string|null; samples: {sample_time:number}[];
  verified:number; first_probe_500:number;
};
type Investigation = {
  id?:number; incident?:string; summary:string; reason:string|null; outcome:string;
  logs?:{total:number; errors:number; truncated:boolean}|null; articles:string[];
  evidence:{reference:string; observed_at:string; metrics:Record<string,number>}[];
};
type Report = {trials:Trial[]; investigations:Investigation[]};

export default function Comparison({project,revision}:{project:string;revision:number}) {
  const [data,setData] = useState<Report>();
  const [error,setError] = useState("");
  const [batch,select] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setData(undefined); setError("");
    api.get<Report>("/management/comparison/"+project,{signal:controller.signal})
      .then(r => { if (!controller.signal.aborted) setData(r.data); })
      .catch(e => { if (!controller.signal.aborted) setError(getApiErrorMessage(e,"Comparison unavailable.")); });
    return () => controller.abort();
  },[project,revision]);
  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Loading comparison evidence...</p>;
  if (!Array.isArray(data.trials) || !Array.isArray(data.investigations)) {
    return <p role="status">Comparison unavailable. Incomplete evidence response.</p>;
  }
  const batches = Array.from(new Set(data.trials.map(t=>t.batch)));
  const current = batches.includes(batch) ? batch : batches[0];
  const rows = data.trials.filter(t=>t.batch===current).sort((a,b)=>a.id-b.id);
  return <section className="panel space-y-4 p-5 text-sm">
    <h3 className="font-semibold">Manual DevOps vs Intelligent AIOps</h3>
    {project==="isolated" && <p>Archived GCP evidence is separate from live projects. Expand an audit entry for its recorded actions and verification samples.</p>}
    {!rows.length ? <p>No recorded trials for this project.</p> : <>
      <label>Isolated run <select className="max-w-full rounded border p-2" value={current} onChange={e=>select(e.target.value)}>
        {batches.map(key=><option key={key} value={key}>{key}</option>)}
      </select></label>
      {rows.length!==2 || new Set(rows.map(t=>t.mode)).size!==2 && <p>Incomplete pair. No comparison can be inferred.</p>}
      <div className="overflow-x-auto"><table className="w-full text-left tabular-nums">
        <thead><tr>{["Mode","Detection","Recovery","Downtime","Checkout success","Latency p50 / p95","Interventions"].map(h=><th className="px-2 py-3" key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map(t=><tr key={t.id} className={t.mode==="aiops" ? "bg-blue-50" : "border-t"}>
          <th className="p-2">{t.mode==="manual"?"Manual DevOps":"Intelligent AIOps"}</th>
          {[t.detection_s,t.recovery_s,t.downtime_s].map((s,i)=><td className="p-2" key={i}>{s.toFixed(2)} s</td>)}
          <td className="p-2">{t.checkout_success}/{t.journeys} journeys</td>
          <td className="p-2">{t.checkout_ms["50"] ?? "unknown"} / {t.checkout_ms["95"] ?? "unknown"} ms</td>
          <td className="p-2">{t.interventions.length}</td>
        </tr>)}</tbody></table></div>
      <p>Detection starts at the first failed probe. Recovery runs from detection to sustained verification.
        Downtime spans the first failed journey through the first success after the final failure, sampled every five seconds.
        Manual actions are scripted. Counts exclude setup, fault injection and verification.</p>
      {rows.map(t=><details key={t.id} className="break-all"><summary>Audit #{t.id} / {new Date(t.at).toLocaleString()}</summary>
        <p>Incident {t.incident} / Execution {t.execution ?? "none"}</p>
        <p>Actions {t.interventions.join(", ") || "none"} / {t.checkout_attempts} checkout attempts</p>
        <p>Verified samples {t.samples.map(s=>new Date(s.sample_time*1000).toISOString()).join(", ")}</p>
      </details>)}
    </>}
    <h3 className="font-semibold">Recent automatic investigations</h3>
    {!data.investigations.length && <p>No completed investigations recorded.</p>}
    {data.investigations.map(i=><details key={i.id ?? "archive"} className="break-words">
      <summary>{i.id ? "Audit #"+i.id+" / incident "+i.incident : "Archived investigation"} / {i.outcome}</summary>
      <p>{i.summary}</p>{i.reason && <p>Fallback reason: {i.reason}</p>}
      <p>{i.logs ? i.logs.errors+" HTTP errors in "+i.logs.total+" log events"+(i.logs.truncated?" (limited)":"") : "Log counts unavailable"}</p>
      <p>Knowledge references {i.articles.join(", ") || "none"}</p>
      {i.evidence.map(e=><p key={e.reference}>{e.reference} / {e.observed_at} / {Object.entries(e.metrics).map(([k,v])=>k+" "+v).join(", ")}</p>)}
    </details>)}
  </section>;
}
