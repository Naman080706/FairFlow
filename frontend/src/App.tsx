import { useEffect, useState } from "react";

type RunSummary = { id: string; url: string; flow: string; status: string; stop_reason: string; steps: number };
type Action = { action: string; id?: number; text?: string; reason?: string } | null;
type Element = { id: number; text: string };
type Step = { index: number; url: string; screenshot: string; action: Action; prices: number[]; elements: Element[];
  cart?: { count: number | null; items: [string, number][] } };  // cart is absent in runs recorded before FR-2.4
type Run = RunSummary & { goal: string; steps: Step[] };

const describe = (s: Step) => {
  if (!s.action) return "stopped";
  const el = s.elements.find((e) => e.id === s.action?.id);
  return `${s.action.action}${el ? ` "${el.text.split("\n")[0]}"` : ""}`;
};

export default function App() {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [run, setRun] = useState<Run | null>(null);
  const [sel, setSel] = useState(0);

  useEffect(() => {
    fetch("/api/runs").then((r) => r.json()).then(setRuns).catch(() => setRuns([]));
  }, []);

  const open = (id: string) =>
    fetch(`/api/runs/${id}`).then((r) => r.json()).then((r: Run) => { setRun(r); setSel(r.steps.length - 1); });

  const step = run?.steps[sel];
  return (
    <main style={{ fontFamily: "system-ui", padding: 24, maxWidth: 1200 }}>
      <h1>FairFlow</h1>
      <h2>Runs</h2>
      {runs.length === 0 && <p>No runs yet. Start one with <code>python -m app.agent.runner &lt;url&gt;</code>.</p>}
      <ul>
        {runs.map((r) => (
          <li key={r.id}>
            <button onClick={() => open(r.id)} aria-pressed={run?.id === r.id}>
              {r.flow} · {r.url} · {r.status} ({r.steps} steps)
            </button>{" "}
            <small>{r.stop_reason}</small>
          </li>
        ))}
      </ul>

      {run && step && (
        <section>
          <h2>Flow timeline: {run.flow}</h2>
          <p>{run.status}: {run.stop_reason}</p>
          <div role="listbox" aria-label="Steps" style={{ display: "flex", gap: 8, overflowX: "auto", paddingBottom: 8 }}>
            {run.steps.map((s, i) => (
              <button key={i} role="option" aria-selected={i === sel} onClick={() => setSel(i)}
                style={{ flex: "0 0 160px", padding: 4, textAlign: "left", cursor: "pointer",
                  border: i === sel ? "2px solid #1f3a93" : "1px solid #ccc", borderRadius: 6, background: "#fff" }}>
                <img src={`/files/runs/${run.id}/${s.screenshot}`} alt={`Step ${i + 1}`} style={{ width: "100%" }} />
                <div style={{ fontSize: 12 }}>{i + 1}. {describe(s)}</div>
              </button>
            ))}
          </div>
          <h3>Step {sel + 1}: {describe(step)}</h3>
          <p><a href={step.url}>{step.url}</a> · prices seen: {step.prices.map((p) => `₹${p}`).join(", ") || "none"}</p>
          {step.cart && (step.cart.count !== null || step.cart.items.length > 0) && (
            <p>Cart{step.cart.count !== null && ` (${step.cart.count} items)`}
              {step.cart.items.length > 0 && ": " + step.cart.items.map(([n, p]) => `${n} ₹${p}`).join(", ")}</p>
          )}
          {step.action?.reason && <p>Agent's reason: {step.action.reason}</p>}
          <img src={`/files/runs/${run.id}/${step.screenshot}`} alt={`Screenshot of step ${sel + 1}`}
            style={{ width: "100%", border: "1px solid #ccc" }} />
        </section>
      )}
    </main>
  );
}
