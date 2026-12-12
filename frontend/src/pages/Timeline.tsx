// Screen 4: step cards; the selected step large with boxes over findings; review each finding (US-03, US-07).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  api, CONFIDENCE_LABELS, FLOW_LABELS, REVIEW_LABELS, type Audit, type Finding, type ReviewStatus, type Step,
} from "@/lib/api";
import { category, CategoryTag } from "@/lib/categories";

const VIEW_W = 1280, VIEW_H = 800; // the agent's viewport, the frame bboxes are measured in

export function describe(step: Step): string {
  const a = step.action;
  if (!a) return "Stopped here";
  return a.reason ? `${a.action}: ${a.reason}` : a.action;
}

export function ReviewControls({ f, auditId }: { f: Finding; auditId: number }) {
  const qc = useQueryClient();
  const [note, setNote] = useState(f.review_note);
  const review = useMutation({
    mutationFn: (s: ReviewStatus) => api.review(f.id, s, note),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["findings", auditId] }),
  });
  return (
    <div className="mt-2 space-y-2">
      <Input aria-label="Reviewer note" placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="flex flex-wrap gap-2">
        {(["confirmed", "false_positive", "needs_review"] as ReviewStatus[]).map((s) => (
          <Button key={s} size="sm" variant={f.review_status === s ? "default" : "outline"}
            aria-pressed={f.review_status === s} onClick={() => review.mutate(s)} disabled={review.isPending}>
            {REVIEW_LABELS[s]}
          </Button>
        ))}
      </div>
    </div>
  );
}

export default function Timeline({ audit }: { audit: Audit }) {
  const steps = useQuery({ queryKey: ["steps", audit.id], queryFn: () => api.steps(audit.id) });
  const findings = useQuery({ queryKey: ["findings", audit.id], queryFn: () => api.findings(audit.id) });
  const [flowIdx, setFlowIdx] = useState(0);
  const [sel, setSel] = useState(0);
  const [hover, setHover] = useState<number | null>(null);

  if (!steps.data || !findings.data) return <p className="mt-4 text-muted-foreground">Loading steps…</p>;
  if (!steps.data.length) return <p className="mt-4 text-muted-foreground">No flows were recorded.</p>;
  const flow = steps.data[Math.min(flowIdx, steps.data.length - 1)];
  const step = flow.steps[Math.min(sel, flow.steps.length - 1)];
  const byStep = (id: number) => findings.data.filter((f) => f.step_id === id);
  const here = byStep(step.id);

  return (
    <div className="mt-4 space-y-4">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Flow">
        {steps.data.map((f, i) => (
          <Button key={f.flow_run_id} size="sm" variant={i === flowIdx ? "default" : "outline"}
            onClick={() => { setFlowIdx(i); setSel(0); }}>
            {FLOW_LABELS[f.flow]} ({f.steps.length} steps)
          </Button>
        ))}
      </div>

      <ol className="flex gap-2 overflow-x-auto pb-2" aria-label="Steps">
        {flow.steps.map((s, i) => {
          const n = byStep(s.id).length;
          return (
            <li key={s.id} className="shrink-0">
              <button onClick={() => setSel(i)} aria-current={i === sel}
                className={`w-40 rounded border p-1 text-left text-xs ${i === sel ? "ring-2 ring-primary" : ""}`}>
                <img src={s.screenshot} alt="" className="mb-1 w-full rounded-sm" loading="lazy" />
                <span className="block font-medium">Step {i + 1}{n > 0 && ` · ${n} finding${n > 1 ? "s" : ""}`}</span>
                <span className="line-clamp-2 text-muted-foreground">{describe(s)}</span>
              </button>
            </li>
          );
        })}
      </ol>

      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        <figure>
          <div className="relative">
            <img src={step.screenshot} alt={`Screenshot of step ${sel + 1}: ${step.url}`} className="w-full rounded border" />
            {here.filter((f) => f.bbox).map((f) => {
              const [x, y, w, h] = f.bbox!;
              const c = category(f.ccpa_category);
              return (
                <div key={f.id} tabIndex={0} aria-label={`${c.name}: ${f.explanation}`}
                  onMouseEnter={() => setHover(f.id)} onMouseLeave={() => setHover(null)}
                  onFocus={() => setHover(f.id)} onBlur={() => setHover(null)}
                  className="absolute border-[3px] outline-none"
                  style={{ left: `${(x / VIEW_W) * 100}%`, top: `${(y / VIEW_H) * 100}%`, width: `${(w / VIEW_W) * 100}%`,
                    height: `${(h / VIEW_H) * 100}%`, borderColor: c.color }}>
                  {hover === f.id && (
                    <div role="tooltip" className="absolute top-full left-0 z-10 mt-1 w-72 rounded bg-popover p-2 text-xs text-popover-foreground shadow-lg ring-1 ring-border">
                      <CategoryTag k={f.ccpa_category} /> <span className="ml-1">{CONFIDENCE_LABELS[f.confidence]} confidence</span>
                      <p className="mt-1">{f.explanation}</p>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          <figcaption className="mt-1 text-sm text-muted-foreground">
            <a href={step.url} className="underline">{step.url}</a>
            {step.total !== null && ` · price shown ₹${step.total}`}
            {step.cart.count !== null && ` · cart ${step.cart.count} items`}
          </figcaption>
          <p className="mt-1 text-sm">{describe(step)}</p>
        </figure>

        <div className="space-y-3">
          <h2 className="font-medium">Findings on this step</h2>
          {here.length === 0 && <p className="text-sm text-muted-foreground">None.</p>}
          {here.map((f) => (
            <div key={f.id} className={`rounded border p-3 text-sm ${hover === f.id ? "ring-2 ring-primary" : ""}`}
              onMouseEnter={() => setHover(f.id)} onMouseLeave={() => setHover(null)}>
              <div className="flex flex-wrap items-center gap-2">
                <CategoryTag k={f.ccpa_category} />
                <Badge variant="outline">{CONFIDENCE_LABELS[f.confidence]} confidence</Badge>
                <Badge variant="secondary">{REVIEW_LABELS[f.review_status]}</Badge>
              </div>
              <p className="mt-2">{f.explanation}</p>
              <ReviewControls f={f} auditId={audit.id} />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
