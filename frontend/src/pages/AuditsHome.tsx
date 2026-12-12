// Screen 1: every audit with its status and findings by confidence.
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, FLOW_LABELS, type Audit } from "@/lib/api";

export function StatusBadge({ status }: { status: Audit["status"] }) {
  const variant = status === "failed" ? "destructive" : status === "done" ? "default" : "secondary";
  return <Badge variant={variant}>{{ queued: "Queued", running: "Running", done: "Done", failed: "Failed" }[status]}</Badge>;
}

export default function AuditsHome() {
  const { data, isLoading, error } = useQuery({ queryKey: ["audits"], queryFn: api.audits, refetchInterval: 5000 });
  return (
    <section>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Audits</h1>
        <Link to="/new" className={buttonVariants()}>New audit</Link>
      </div>
      {isLoading && <p className="text-muted-foreground">Loading audits…</p>}
      {error && <p className="text-destructive">Could not load audits: {String(error.message)}</p>}
      {data && data.length === 0 && (
        <p className="text-muted-foreground">No audits yet. Start one with <Link to="/new" className="underline">New audit</Link>.</p>
      )}
      {data && data.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Site</TableHead><TableHead>Flows</TableHead><TableHead>Started</TableHead>
              <TableHead>Status</TableHead><TableHead className="text-right">Findings (high / medium / low)</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.map((a) => (
              <TableRow key={a.id}>
                <TableCell><Link to={`/audits/${a.id}`} className="font-medium underline-offset-4 hover:underline">{a.url}</Link></TableCell>
                <TableCell>{a.flows.map((f) => FLOW_LABELS[f]).join(", ")}</TableCell>
                <TableCell>{new Date(a.started_at ?? a.created_at).toLocaleString()}</TableCell>
                <TableCell><StatusBadge status={a.status} /></TableCell>
                <TableCell className="text-right tabular-nums">
                  {a.findings} ({a.findings_by_confidence.high ?? 0} / {a.findings_by_confidence.medium ?? 0} / {a.findings_by_confidence.low ?? 0})
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  );
}
