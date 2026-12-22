import type { IncidentInsight } from "../types/insights";
import { fallbackMessages } from "../services/insights";

function References({ refs }: { refs: string[] }) {
  return refs.length > 0 ? <span className="mt-2 flex flex-wrap gap-2" aria-label="Evidence references">
    {refs.map((ref, index) => <a key={`${ref}-${index}`} href={`#insight-evidence-${ref}`}
      className="rounded bg-slate-100 px-2 py-1 text-xs font-semibold text-brand underline underline-offset-2">{ref}</a>)}
  </span> : null;
}

function TextList({ title, items, empty }: { title: string; items: string[]; empty: string }) {
  return <section className="min-w-0">
    <h4 className="text-sm font-semibold text-ink">{title}</h4>
    {items.length ? <ul className="mt-2 list-disc space-y-2 pl-5 text-sm leading-6 text-slate-600">
      {items.map((text, index) => <li key={index} className="whitespace-pre-wrap break-words">{text}</li>)}
    </ul> : <p className="mt-2 text-sm text-slate-500">{empty}</p>}
  </section>;
}

export default function AIInsightResult({ result }: { result: IncidentInsight }) {
  const label = result.provider === "gemini" ? "Gemini-generated analysis"
    : result.provider === "local" ? "Local model analysis"
      : result.fallback_reason ? "Deterministic fallback" : "Deterministic evidence summary";
  return <div className="min-w-0 space-y-5" aria-label="Analysis result">
    <div className={`rounded-lg border p-4 ${result.provider === "deterministic"
      ? "border-amber-200 bg-amber-50" : "border-blue-200 bg-blue-50"}`}>
      <h3 className="text-sm font-semibold text-ink">{label}</h3>
      <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-2 text-xs text-slate-600">
        <div><dt className="inline font-semibold">Provider: </dt><dd className="inline">{result.provider}</dd></div>
        <div><dt className="inline font-semibold">Requested provider: </dt><dd className="inline">{result.requested_provider}</dd></div>
        <div className="break-all"><dt className="inline font-semibold">Model: </dt><dd className="inline">{result.model ?? "Not used"}</dd></div>
      </dl>
      {result.fallback_reason && <p role="status" className="mt-3 text-sm text-amber-900">{fallbackMessages[result.fallback_reason]}</p>}
      {result.provider !== "deterministic" && <p className="mt-3 text-xs text-slate-600">Generated draft. Verify every finding against the linked evidence.</p>}
    </div>
    <section className="rounded-r-xl border-l-4 border-cyan-500 bg-slate-50 p-4">
      <h4 className="text-sm font-semibold text-ink">Summary</h4>
      <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-6 text-slate-600">{result.summary}</p>
      <References refs={result.evidence_refs} />
    </section>
    <section>
      <h4 className="text-sm font-semibold text-ink">Observations</h4>
      {result.observations.length ? <ul className="mt-2 space-y-3">
        {result.observations.map((observation, index) => <li key={index} className="rounded-lg border border-slate-100 p-3">
          <p className="whitespace-pre-wrap break-words text-sm leading-6 text-slate-600">{observation.text}</p>
          <References refs={observation.evidence_refs} />
        </li>)}
      </ul> : <p className="mt-2 text-sm text-slate-500">No additional observations were returned.</p>}
    </section>
    <div className="grid gap-5 xl:grid-cols-2">
      <TextList title="Uncertainties" items={result.uncertainties} empty="No uncertainties were returned." />
      <TextList title="Suggested checks — advisory only" items={result.suggested_checks} empty="No suggested checks were returned." />
    </div>
    {result.knowledge && <section className="rounded-lg border border-amber-200 bg-amber-50/60 p-4">
      <h4 className="text-sm font-semibold text-ink">Knowledge references</h4>
      <p className="mt-1 text-xs text-amber-900">{result.knowledge.notice}</p>
      {result.knowledge.articles.length ? <ul className="mt-3 space-y-3">
        {result.knowledge.articles.map((article) => <li key={article.article_id} className="rounded-lg border border-amber-200 bg-white p-3">
          <div className="flex flex-wrap justify-between gap-2"><strong className="break-words text-sm">{article.title}</strong><span className="text-xs text-slate-500">{article.version && "Revision "+article.version+" / "}{article.match === "linked" ? "Linked incident" : article.match === "concept" ? "Related concept" : "Similarity "+article.score.toFixed(2)}</span></div>
          <p className="mt-2 text-xs text-slate-600">{article.recommended_actions}</p>
          <p className="mt-2 text-xs font-semibold text-amber-900">{article.verification === "operator_attested" ? "Operator-attested outcome" : "No verified outcome recorded"}</p>
          <a href={`/knowledge?article=${encodeURIComponent(article.article_id)}`} className="mt-2 inline-block text-xs font-semibold text-brand underline underline-offset-2">Open knowledge article</a>
        </li>)}
      </ul> : <p className="mt-3 text-sm text-slate-500">No matching knowledge articles were found.</p>}
      {result.knowledge.similar_incidents.length > 0 && <ul className="mt-3 space-y-1 break-words text-xs text-slate-600">
        {result.knowledge.similar_incidents.map(i => <li key={i.incident_id}>
          {i.same_http_signal ? "Same resource HTTP 500" : "Similar incident"} · {i.detected_at} · {i.status} · {i.incident_id}
        </li>)}
      </ul>}
    </section>}
    <section>
      <h4 className="text-sm font-semibold text-ink">Evidence used</h4>
      <p className="mt-1 text-xs text-slate-500">Snapshot of linked measurements at generation time.</p>
      {result.evidence.length ? <ul className="mt-3 grid gap-3 sm:grid-cols-2">
        {result.evidence.map((item) => <li id={`insight-evidence-${item.reference}`} key={item.reference}
          className="min-w-0 scroll-mt-5 rounded-lg border border-slate-200 p-3">
          <p className="text-xs font-semibold text-brand">{item.reference}</p>
          <p className="mt-1 break-words text-xs text-slate-500">{item.observed_at}</p>
          <dl className="mt-3 space-y-2 text-xs">
            {Object.entries(item.metrics).map(([key, value]) => <div key={key} className="flex flex-wrap justify-between gap-2">
              <dt className="break-all text-slate-500">{key}</dt><dd className="break-all font-medium text-slate-700">{value}</dd>
            </div>)}
          </dl>
        </li>)}
      </ul> : <p className="mt-3 text-sm text-slate-500">No linked measurement evidence is available.</p>}
    </section>
  </div>;
}
