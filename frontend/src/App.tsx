import { useState } from "react";

import DashboardScreen from "./DashboardScreen";
import ReviewScreen from "./ReviewScreen";
import UploadScreen from "./UploadScreen";

type Screen = { name: "upload" } | { name: "dashboard"; id: number } | { name: "review"; id: number };

export default function App() {
  const [screen, setScreen] = useState<Screen>({ name: "upload" });
  return (
    <div className="app">
      <header className="topbar">
        <strong>PPAP Technical Validation Assistant</strong>
        <span className="muted">AI-assisted review; not a PPAP approval</span>
      </header>
      <main>
        {screen.name === "upload" && <UploadScreen onStarted={(id) => setScreen({ name: "dashboard", id })} />}
        {screen.name === "dashboard" && (
          <DashboardScreen
            id={screen.id}
            onDetails={() => setScreen({ name: "review", id: screen.id })}
            onNew={() => setScreen({ name: "upload" })}
          />
        )}
        {screen.name === "review" && (
          <ReviewScreen
            id={screen.id}
            onBack={() => setScreen({ name: "dashboard", id: screen.id })}
            onNew={() => setScreen({ name: "upload" })}
          />
        )}
      </main>
    </div>
  );
}
