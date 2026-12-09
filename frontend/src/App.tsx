import { useState } from "react";

import DashboardScreen from "./DashboardScreen";
import ReviewScreen from "./ReviewScreen";
import UploadScreen from "./UploadScreen";

type Screen =
  | { name: "upload" }
  | { name: "dashboard"; id: number }
  | { name: "review"; id: number; category: string };

const STEPS: [Screen["name"], string][] = [
  ["upload", "Upload package"],
  ["dashboard", "Review summary"],
  ["review", "Findings & report"],
];

function Stepper({ current }: { current: Screen["name"] }) {
  const at = STEPS.findIndex(([name]) => name === current);
  return (
    <ol className="stepper" aria-label="Progress">
      {STEPS.map(([name, label], i) => (
        <li key={name} className={i < at ? "done" : i === at ? "current" : ""}>
          <span className="dot">{i < at ? "✓" : i + 1}</span>
          {label}
        </li>
      ))}
    </ol>
  );
}

export default function App() {
  const [screen, setScreen] = useState<Screen>({ name: "upload" });
  const toUpload = () => setScreen({ name: "upload" });
  return (
    <div className="app">
      <header className="topbar">
        <div>
          <strong>PPAP Technical Validation Assistant</strong>
          <span className="sub">Cross-checks supplier PPAP documents and points engineers to technical issues</span>
        </div>
        <span className="pill-note">AI-assisted review · not a PPAP approval</span>
      </header>
      <Stepper current={screen.name} />
      <main>
        {screen.name === "upload" && <UploadScreen onStarted={(id) => setScreen({ name: "dashboard", id })} />}
        {screen.name === "dashboard" && (
          <DashboardScreen
            id={screen.id}
            onDetails={(category = "all") => setScreen({ name: "review", id: screen.id, category })}
            onNew={toUpload}
          />
        )}
        {screen.name === "review" && (
          <ReviewScreen
            id={screen.id}
            initialCategory={screen.category}
            onBack={() => setScreen({ name: "dashboard", id: screen.id })}
            onNew={toUpload}
          />
        )}
      </main>
    </div>
  );
}
