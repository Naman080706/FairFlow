import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import AuditPage from "@/pages/AuditPage";
import AuditsHome from "@/pages/AuditsHome";
import Compare from "@/pages/Compare";
import NewAudit from "@/pages/NewAudit";

const queryClient = new QueryClient();

const nav = ({ isActive }: { isActive: boolean }) =>
  `text-sm ${isActive ? "font-semibold text-foreground" : "text-muted-foreground hover:text-foreground"}`;

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <header className="border-b">
          <div className="mx-auto flex max-w-6xl items-center gap-6 px-6 py-3">
            <NavLink to="/" className="font-semibold">FairFlow</NavLink>
            <NavLink to="/" end className={nav}>Audits</NavLink>
            <NavLink to="/new" className={nav}>New audit</NavLink>
            <NavLink to="/compare" className={nav}>Compare</NavLink>
          </div>
        </header>
        <main className="mx-auto max-w-6xl px-6 py-6">
          <Routes>
            <Route path="/" element={<AuditsHome />} />
            <Route path="/new" element={<NewAudit />} />
            <Route path="/audits/:id" element={<AuditPage />} />
            <Route path="/compare" element={<Compare />} />
          </Routes>
        </main>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
