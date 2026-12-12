// Screen 5: price drift (US-04), timer and stock proof (US-05), sign-up vs cancel effort (US-06).
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, FLOW_LABELS, type Audit } from "@/lib/api";
import { category } from "@/lib/categories";

const FEE = category("drip_pricing").color;

function PriceDrift({ audit }: { audit: Audit }) {
  const steps = useQuery({ queryKey: ["steps", audit.id], queryFn: () => api.steps(audit.id) });
  const findings = useQuery({ queryKey: ["findings", audit.id], queryFn: () => api.findings(audit.id) });
  const purchase = steps.data?.find((f) => f.flow === "purchase");
  if (!purchase || !findings.data) return <p className="text-sm text-muted-foreground">No purchase flow in this audit.</p>;
  const feeSteps = new Set(findings.data.filter((f) => f.ccpa_category === "drip_pricing").map((f) => f.step_id));
  const data = purchase.steps.filter((s) => s.total !== null)
    .map((s) => ({ step: `Step ${s.index + 1}`, total: s.total, fee: feeSteps.has(s.id), page: new URL(s.url).pathname }));
  if (data.length < 2) return <p className="text-sm text-muted-foreground">Too few priced steps to draw a trend.</p>;
  const first = data[0].total!, last = data[data.length - 1].total!;
  return (
    <>
      <p className="mb-2 text-sm">
        Price went from <strong>₹{first}</strong> to <strong>₹{last}</strong> ({last > first ? "+" : ""}₹{last - first}).
        Steps where a new fee appeared are marked with a large square.
      </p>
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={data} margin={{ top: 10, right: 20, bottom: 0, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="step" />
          <YAxis tickFormatter={(v) => `₹${v}`} width={64} />
          <Tooltip formatter={(v) => [`₹${v}`, "Price shown"]} labelFormatter={(l, p) => `${l} · ${p?.[0]?.payload.page ?? ""}`} />
          <Line type="stepAfter" dataKey="total" stroke="#1f2937" strokeWidth={2} isAnimationActive={false}
            dot={(p) => {
              const { cx, cy, payload } = p as { cx: number; cy: number; payload: { fee: boolean } };
              return payload.fee
                ? <rect key={`${cx}`} x={cx - 6} y={cy - 6} width={12} height={12} fill={FEE} />
                : <circle key={`${cx}`} cx={cx} cy={cy} r={4} fill="#1f2937" />;
            }} />
        </LineChart>
      </ResponsiveContainer>
    </>
  );
}

function UrgencyProof({ audit }: { audit: Audit }) {
  const probes = useQuery({ queryKey: ["probes", audit.id], queryFn: () => api.probes(audit.id) });
  if (!probes.data?.length) return <p className="text-sm text-muted-foreground">No timers or stock messages were seen.</p>;
  const label = (xs: { text: string }[]) => xs.map((x) => x.text).join(" · ") || "nothing shown";
  return (
    <div className="space-y-6">
      {probes.data.map((p) => (
        <div key={`${p.flow}-${p.url}`}>
          <p className="mb-2 text-sm font-medium">{new URL(p.url).pathname} ({FLOW_LABELS[p.flow]} flow)</p>
          <div className="grid gap-3 md:grid-cols-3">
            {[["First load", p.before], [`After reload, ${Math.round(p.elapsed_s)} s later`, p.after_reload],
              ["Fresh browser session", p.fresh_context]].map(([title, xs], i) => (
              <figure key={i}>
                <img src={p.screenshots[i]} alt={`${title}: ${label(xs as { text: string }[])}`} className="w-full rounded border" />
                <figcaption className="mt-1 text-xs"><strong>{title as string}:</strong> {label(xs as { text: string }[])}</figcaption>
              </figure>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function Asymmetry({ audit }: { audit: Audit }) {
  const up = audit.flow_runs.find((r) => r.flow === "subscription");
  const down = audit.flow_runs.find((r) => r.flow === "cancellation");
  if (!up || !down) return <p className="text-sm text-muted-foreground">Needs both the Subscription and the Cancellation flows.</p>;
  const data = [{ name: "Sign up", clicks: up.effort }, { name: "Cancel", clicks: down.effort }];
  return (
    <>
      <p className="mb-2 text-sm">
        Cancelling took <strong>{down.effort}</strong> clicks against <strong>{up.effort}</strong> to sign up
        {up.effort > 0 && ` (${(down.effort / up.effort).toFixed(1)}×)`}. Closing pop-ups is not counted.
      </p>
      <ResponsiveContainer width="100%" height={160}>
        <BarChart data={data} layout="vertical" margin={{ left: 10, right: 40 }}>
          <XAxis type="number" allowDecimals={false} />
          <YAxis type="category" dataKey="name" width={70} />
          <Bar dataKey="clicks" fill={category("subscription_trap").color} isAnimationActive={false}>
            <LabelList dataKey="clicks" position="right" />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </>
  );
}

export default function Evidence({ audit }: { audit: Audit }) {
  const sections = [
    ["Price at every step", "Drip pricing: fees that appear after the product page.", <PriceDrift audit={audit} />],
    ["Timers and stock messages", "False urgency: what the page showed before and after a reload, and to a new visitor.", <UrgencyProof audit={audit} />],
    ["Sign-up vs cancellation effort", "Subscription trap: clicks needed for each.", <Asymmetry audit={audit} />],
  ] as const;
  return (
    <div className="mt-4 space-y-4">
      {sections.map(([title, desc, body]) => (
        <Card key={title}>
          <CardHeader><CardTitle>{title}</CardTitle><CardDescription>{desc}</CardDescription></CardHeader>
          <CardContent>{body}</CardContent>
        </Card>
      ))}
    </div>
  );
}
