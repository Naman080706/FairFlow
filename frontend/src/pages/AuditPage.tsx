// One audit: live run while it runs, then timeline, evidence and compliance summary (screens 3 to 6).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, type Progress } from "@/lib/api";
import { StatusBadge } from "@/pages/AuditsHome";
import Evidence from "@/pages/Evidence";
import LiveRun from "@/pages/LiveRun";
import Summary from "@/pages/Summary";
import Timeline from "@/pages/Timeline";

/** Live status and progress pushed by the API (US-02). */
function useAuditEvents(id: number, active: boolean) {
  const [progress, setProgress] = useState<Progress>(null);
  const qc = useQueryClient();
  useEffect(() => {
    if (!active) return;
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/audits/${id}`);
    ws.onmessage = (m) => {
      const ev = JSON.parse(m.data) as { status: string; progress: Progress };
      setProgress(ev.progress);
      qc.invalidateQueries({ queryKey: ["audit", id] });
    };
    return () => ws.close();
  }, [id, active, qc]);
  return progress;
}

export default function AuditPage() {
  const id = Number(useParams().id);
  const audit = useQuery({ queryKey: ["audit", id], queryFn: () => api.audit(id) });
  const a = audit.data;
  const live = a?.status === "queued" || a?.status === "running";
  const progress = useAuditEvents(id, live);
  const [tab, setTab] = useState<string | null>(null);

  if (audit.error) return <p className="text-destructive">Could not load the audit: {audit.error.message}</p>;
  if (!a) return <p className="text-muted-foreground">Loading…</p>;
  const current = tab ?? (live ? "live" : "timeline");

  return (
    <section>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">{a.url}</h1>
        <StatusBadge status={a.status} />
        <span className="text-sm text-muted-foreground">
          audit #{a.id} · {a.findings} findings{a.llm_model && ` · ${a.llm_model}, temperature ${a.temperature}`}
        </span>
      </div>
      {a.status === "failed" && <pre className="mb-4 whitespace-pre-wrap rounded bg-destructive/10 p-3 text-xs">{a.error}</pre>}
      <Tabs value={current} onValueChange={(v) => setTab(String(v))}>
        <TabsList>
          {live && <TabsTrigger value="live">Live run</TabsTrigger>}
          <TabsTrigger value="timeline" disabled={live}>Flow timeline</TabsTrigger>
          <TabsTrigger value="evidence" disabled={live}>Evidence</TabsTrigger>
          <TabsTrigger value="summary" disabled={live}>Compliance summary</TabsTrigger>
        </TabsList>
        {live && <TabsContent value="live"><LiveRun audit={a} progress={progress} /></TabsContent>}
        {!live && (
          <>
            <TabsContent value="timeline"><Timeline audit={a} /></TabsContent>
            <TabsContent value="evidence"><Evidence audit={a} /></TabsContent>
            <TabsContent value="summary"><Summary audit={a} /></TabsContent>
          </>
        )}
      </Tabs>
    </section>
  );
}
