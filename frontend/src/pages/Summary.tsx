// Screen 6: the 13 CCPA patterns as Found / Not found / Not tested, with exports (US-08, US-11).
import { useMutation, useQuery } from "@tanstack/react-query";
import { CircleCheck, CircleDashed, CircleX } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { api, type Audit, type Card as SummaryCard } from "@/lib/api";
import { category } from "@/lib/categories";

const STATUS = {
  found: { label: "Found", icon: CircleX, cls: "text-red-700" },
  not_found: { label: "Not found", icon: CircleCheck, cls: "text-green-700" },
  not_tested: { label: "Not tested", icon: CircleDashed, cls: "text-muted-foreground" },
} as const;

function PatternCard({ c }: { c: SummaryCard }) {
  const s = STATUS[c.status];
  const Icon = s.icon, Cat = category(c.key).icon;
  return (
    <div className="rounded-lg border p-3" style={{ borderLeft: `6px solid ${category(c.key).color}` }}>
      <p className="flex items-center gap-1.5 font-medium"><Cat className="size-4" aria-hidden /> {c.name}</p>
      <p className={`mt-1 flex items-center gap-1 text-sm ${s.cls}`}><Icon className="size-4" aria-hidden /> {s.label}</p>
      {c.status === "found" && <p className="text-xs text-muted-foreground">{c.confirmed} confirmed · {c.needs_review} need review</p>}
      {c.note && <p className="text-xs text-muted-foreground">{c.note}</p>}
    </div>
  );
}

export default function Summary({ audit }: { audit: Audit }) {
  const cards = useQuery({ queryKey: ["summary", audit.id], queryFn: () => api.summary(audit.id) });
  const report = useMutation({ mutationFn: () => api.report(audit.id), onSuccess: (r) => window.open(r.pdf, "_blank") });
  return (
    <div className="mt-4 space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => report.mutate()} disabled={report.isPending}>
          {report.isPending ? "Building the PDF…" : "Export PDF report"}
        </Button>
        <a className={buttonVariants({ variant: "outline" })} href={`/api/audits/${audit.id}/export?format=csv`}>Export CSV</a>
        <a className={buttonVariants({ variant: "outline" })} href={`/api/audits/${audit.id}/export?format=json`}>Export JSON</a>
        {report.error && <span role="alert" className="text-sm text-destructive">{report.error.message}</span>}
      </div>
      <p className="text-sm text-muted-foreground">
        The PDF includes Confirmed and Needs-review findings only. Findings are likely dark patterns under the CCPA
        guidelines, for human review, not legal judgments.
      </p>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
        {cards.data?.map((c) => <PatternCard key={c.key} c={c} />)}
      </div>
    </div>
  );
}
