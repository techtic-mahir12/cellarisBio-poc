import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";

import { testDataUrl } from "./api";
import ApprovalQueue from "./pages/ApprovalQueue";
import AuditLog from "./pages/AuditLog";
import { ContactPage } from "./pages/Contacts";
import Dashboard from "./pages/Dashboard";
import DealDetail from "./pages/DealDetail";
import DemoSite from "./pages/DemoSite";
import Pipeline from "./pages/Pipeline";
import Workflows from "./pages/Workflows";

// The seven screens of the spec (screen 3 Deal detail and screen 4 Contact detail open from the others),
// plus the demo website that hosts the chatbot widget (M7).
const NAV: { title: string; links: [string, string][] }[] = [
  { title: "Daily work", links: [["/queue", "Approval queue"], ["/pipeline", "Pipeline"], ["/workflows", "Workflows"]] },
  { title: "Overview", links: [["/dashboard", "Dashboard"], ["/audit", "Audit log"]] },
  { title: "Website", links: [["/demo-site", "Demo website"]] },
];

export default function App() {
  const loc = useLocation();
  if (loc.pathname.startsWith("/demo-site")) return <DemoSite />;
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <div>
            <b>CellarisBio</b>
            <span>Sales operations</span>
          </div>
        </div>
        <nav aria-label="Main">
          {NAV.map((g) => (
            <div className="nav-group" key={g.title}>
              <div className="nav-group-title">{g.title}</div>
              {g.links.map(([to, label]) => (
                <NavLink key={to} to={to} className={({ isActive }) => (isActive ? "active" : "")}>
                  {label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="demo-user">Signed in as Demo user</div>
      </aside>
      <div className="main">
        <header className="topbar">
          <span className="spacer" />
          <span className="syn-badge" title="Every person, organisation and domain in this app is fictional">
            SYNTHETIC DATA
          </span>
          <a className="btn" href={testDataUrl} download title="Zip of the synthetic test data the app runs on (no answers)">
            Test data download
          </a>
        </header>
        <main className="content">
          <Routes>
            <Route path="/" element={<Navigate to="/queue" replace />} />
            <Route path="/queue" element={<ApprovalQueue />} />
            <Route path="/pipeline" element={<Pipeline />} />
            <Route path="/deals/:id" element={<DealDetail />} />
            <Route path="/contacts/:id" element={<ContactPage />} />
            <Route path="/workflows" element={<Workflows />} />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/audit" element={<AuditLog />} />
            <Route path="*" element={<div className="state">This page does not exist. Use the menu on the left.</div>} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
