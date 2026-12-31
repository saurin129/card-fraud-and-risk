import { useEffect, useState } from "react";

type Status = "checking" | "ready" | "asleep";

const messages: Record<Status, string> = {
  checking: "Checking whether the demo is running.",
  ready: "The demo is running. The database and cache are connected.",
  asleep: "The demo is asleep or still starting. Try again in a few minutes.",
};

export function App() {
  const [status, setStatus] = useState<Status>("checking");

  useEffect(() => {
    const request = new AbortController();
    fetch("/api/status", { signal: request.signal })
      .then((response) => setStatus(response.ok ? "ready" : "asleep"))
      .catch(() => {
        if (!request.signal.aborted) setStatus("asleep");
      });
    return () => request.abort();
  }, []);

  return (
    <main>
      <h1>Card fraud and risk demo</h1>
      <p role="status">{messages[status]}</p>
      <p className="disclaimer">
        Demonstration only. All people, charges and scores are made up. Never enter a real card
        number.
      </p>
    </main>
  );
}
