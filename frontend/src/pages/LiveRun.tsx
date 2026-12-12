// Screen 3: the current screenshot, the action log, a step counter and a stop button (US-02).
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { api, FLOW_LABELS, type Audit, type Progress } from "@/lib/api";

export default function LiveRun({ audit, progress }: { audit: Audit; progress: Progress }) {
  const stop = useMutation({ mutationFn: () => api.stop(audit.id) });
  if (!progress) {
    return <p className="mt-4 text-muted-foreground">{audit.status === "queued" ? "Waiting to start…" : "Opening the site…"}</p>;
  }
  return (
    <div className="mt-4 grid gap-4 lg:grid-cols-[2fr_1fr]">
      <figure>
        <img src={progress.screenshot} alt={`Current page: ${progress.url}`} className="w-full rounded border" />
        <figcaption className="mt-1 truncate text-sm text-muted-foreground">{progress.url}</figcaption>
      </figure>
      <div className="space-y-3">
        <p className="text-sm">
          <span className="font-medium">{FLOW_LABELS[progress.flow]}</span> · step {progress.step} of at most {audit.step_limit}
        </p>
        <Button variant="destructive" onClick={() => stop.mutate()} disabled={stop.isPending || stop.isSuccess}>
          {stop.isSuccess ? "Stopping after this step…" : "Stop audit"}
        </Button>
        <ol aria-live="polite" className="max-h-[480px] space-y-1 overflow-y-auto text-sm">
          {[...progress.log].reverse().map((line, i) => <li key={i} className="border-b pb-1">{line}</li>)}
        </ol>
      </div>
    </div>
  );
}
