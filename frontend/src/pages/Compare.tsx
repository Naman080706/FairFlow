// Screen 7: two audits of a site side by side: new, fixed and unchanged findings (FR-6.3, US-09).
// shortcut: the multi-site category grid (FR-6.4) is not built; add it with real-site audits in M4.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Label } from "@/components/ui/label";
import { api, type Finding } from "@/lib/api";
import { CategoryTag } from "@/lib/categories";

function Column({ title, items, hint }: { title: string; items: Finding[]; hint: string }) {
  return (
    <div className="rounded-lg border p-3">
      <h2 className="font-medium">{title} ({items.length})</h2>
      <p className="mb-2 text-xs text-muted-foreground">{hint}</p>
      <ul className="space-y-2 text-sm">
        {items.map((f) => <li key={f.id}><CategoryTag k={f.ccpa_category} /><p className="mt-0.5">{f.explanation}</p></li>)}
      </ul>
    </div>
  );
}

export default function Compare() {
  const audits = useQuery({ queryKey: ["audits"], queryFn: api.audits });
  const done = audits.data?.filter((a) => a.status === "done") ?? [];
  const [a, setA] = useState<number | null>(null);
  const [b, setB] = useState<number | null>(null);
  const cmp = useQuery({ queryKey: ["compare", a, b], queryFn: () => api.compare(a!, b!), enabled: a !== null && b !== null });
  const pick = (id: string, value: number | null, set: (n: number) => void, label: string) => (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <select id={id} className="h-8 rounded-lg border bg-background px-2 text-sm" value={value ?? ""}
        onChange={(e) => set(Number(e.target.value))}>
        <option value="" disabled>Choose an audit</option>
        {done.map((x) => <option key={x.id} value={x.id}>#{x.id} {x.url} ({new Date(x.created_at).toLocaleDateString()})</option>)}
      </select>
    </div>
  );
  return (
    <section className="space-y-4">
      <h1 className="text-xl font-semibold">Compare two audits</h1>
      {done.length < 2 && <p className="text-sm text-muted-foreground">Compare needs two finished audits.</p>}
      <div className="flex flex-wrap gap-4">
        {pick("before", a, setA, "Before (earlier audit)")}
        {pick("after", b, setB, "After (later audit)")}
      </div>
      {cmp.error && <p role="alert" className="text-destructive">{cmp.error.message}</p>}
      {cmp.data && (
        <div className="grid gap-3 md:grid-cols-3">
          <Column title="New" items={cmp.data.new} hint="Only in the later audit." />
          <Column title="Fixed" items={cmp.data.fixed} hint="Gone in the later audit." />
          <Column title="Unchanged" items={cmp.data.unchanged} hint="In both audits." />
        </div>
      )}
    </section>
  );
}
