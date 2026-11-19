import { useEffect, useState } from "react";

import { getHealth, Health } from "./api";

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getHealth().then(setHealth).catch((e: Error) => setError(e.message));
  }, []);

  return (
    <main>
      <h1>{health?.app ?? "POC Starter"}</h1>
      <p>
        Backend status:{" "}
        <strong data-testid="status">{health ? health.status : error ? `error (${error})` : "checking..."}</strong>
      </p>
    </main>
  );
}
