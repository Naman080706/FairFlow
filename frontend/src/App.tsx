import { useEffect, useState } from "react";

export default function App() {
  const [api, setApi] = useState("checking…");

  useEffect(() => {
    fetch("/api/health")
      .then((r) => r.json())
      .then((d) => setApi(`ok (v${d.version})`))
      .catch(() => setApi("unreachable"));
  }, []);

  return (
    <main style={{ fontFamily: "system-ui", padding: 24 }}>
      <h1>FairFlow</h1>
      <p>API: {api}</p>
    </main>
  );
}
