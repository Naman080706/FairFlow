// Screen 2: URL, flows, goal hint, limits, and "Log in first" (FR-1.1 to FR-1.3, US-01, US-13).
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, FLOW_LABELS, type Flow } from "@/lib/api";

const ALL: Flow[] = ["purchase", "subscription", "cancellation", "account_deletion"];

export default function NewAudit() {
  const nav = useNavigate();
  const [url, setUrl] = useState("http://localhost:8100");
  const [flows, setFlows] = useState<Flow[]>(["purchase"]);
  const [goal, setGoal] = useState("");
  const [steps, setSteps] = useState(40);
  const [minutes, setMinutes] = useState(10);
  const [draft, setDraft] = useState<number | null>(null); // audit created for "Log in first", not started

  const body = (start: boolean) => ({ url, flows, goal, step_limit: steps, time_limit_s: minutes * 60, start });
  const create = useMutation({ mutationFn: () => api.create(body(true)), onSuccess: (a) => nav(`/audits/${a.id}`) });
  const login = useMutation({
    mutationFn: async () => {
      const a = draft ?? (await api.create(body(false))).id;
      setDraft(a);
      return api.openLogin(a);
    },
  });
  const session = useQuery({
    queryKey: ["session", draft], queryFn: () => api.loginStatus(draft!), enabled: draft !== null, refetchInterval: 1500,
  });
  const start = useMutation({ mutationFn: () => api.start(draft!), onSuccess: (a) => nav(`/audits/${a.id}`) });
  const error = create.error ?? login.error ?? start.error;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (draft !== null) start.mutate();
    else create.mutate();
  };
  const toggle = (f: Flow, on: boolean) => setFlows(on ? ALL.filter((x) => x === f || flows.includes(x)) : flows.filter((x) => x !== f));

  return (
    <form onSubmit={submit} className="max-w-xl space-y-5">
      <h1 className="text-xl font-semibold">New audit</h1>
      <div className="space-y-1.5">
        <Label htmlFor="url">Website address</Label>
        <Input id="url" type="url" required value={url} onChange={(e) => setUrl(e.target.value)} disabled={draft !== null} />
      </div>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Flows to run</legend>
        {ALL.map((f) => (
          <label key={f} className="flex items-center gap-2 text-sm">
            <Checkbox checked={flows.includes(f)} onCheckedChange={(on) => toggle(f, on)} disabled={draft !== null} />
            {FLOW_LABELS[f]}
          </label>
        ))}
        {flows.includes("cancellation") && !flows.includes("subscription") && (
          <p className="text-xs text-muted-foreground">Cancellation needs an active membership: add Subscription, or log in with an account that has one.</p>
        )}
      </fieldset>
      <div className="space-y-1.5">
        <Label htmlFor="goal">Goal hint (optional)</Label>
        <Input id="goal" placeholder="buy the cheapest T-shirt" value={goal} onChange={(e) => setGoal(e.target.value)} maxLength={300} />
      </div>
      <div className="flex gap-4">
        <div className="space-y-1.5">
          <Label htmlFor="steps">Step limit per flow</Label>
          <Input id="steps" type="number" min={1} max={200} value={steps} onChange={(e) => setSteps(Number(e.target.value))} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="minutes">Time limit per flow (minutes)</Label>
          <Input id="minutes" type="number" min={1} max={60} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} />
        </div>
      </div>

      <div className="rounded-lg border p-4 text-sm">
        <p className="font-medium">Log in first (optional)</p>
        <p className="mb-3 text-muted-foreground">
          A browser window opens on the site. Log in with a test account, then close the window. FairFlow keeps the
          session, never your password.
        </p>
        <Button type="button" variant="outline" onClick={() => login.mutate()} disabled={!flows.length || login.isPending || session.data?.open}>
          {session.data?.open ? "Window open: log in, then close it" : session.data?.saved ? "Log in again" : "Log in first"}
        </Button>
        {session.data?.saved && !session.data.open && <p className="mt-2 text-green-700">Session saved. The audit will start logged in.</p>}
      </div>

      {error && <p role="alert" className="text-sm text-destructive">{error.message}</p>}
      <Button type="submit" disabled={!flows.length || create.isPending || start.isPending || session.data?.open}>
        Start audit
      </Button>
    </form>
  );
}
