import { useState } from "react";
import Overview from "./pages/Overview";
import Alerts from "./pages/Alerts";
import Users from "./pages/Users";
import Reports from "./pages/Reports";
import Settings from "./pages/Settings";

// Placeholder navigation. Login, alert detail and user detail pages are in src/pages and get wired up in Phase 7.
const pages = { Overview, Alerts, Users, Reports, Settings };
type PageName = keyof typeof pages;

export default function App() {
  const [page, setPage] = useState<PageName>("Overview");
  const Page = pages[page];
  return (
    <div style={{ fontFamily: "system-ui, sans-serif", padding: 24 }}>
      <h1>Drift Mining</h1>
      <nav style={{ display: "flex", gap: 12, marginBottom: 16 }}>
        {(Object.keys(pages) as PageName[]).map((name) => (
          <button key={name} onClick={() => setPage(name)} disabled={name === page}>
            {name}
          </button>
        ))}
      </nav>
      <Page />
    </div>
  );
}
