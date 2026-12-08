// App shell: a title and three tabs. Plain state instead of a router,
// since there are only three screens and no deep links needed.
import { useState } from "react";
import DirectoryPage from "./pages/DirectoryPage";
import AccessCheckPage from "./pages/AccessCheckPage";
import AuditLogPage from "./pages/AuditLogPage";
import { API_BASE } from "./api";

const TABS = [
  { id: "directory", label: "Users, groups & resources", Component: DirectoryPage },
  { id: "access", label: "Access check", Component: AccessCheckPage },
  { id: "audit", label: "Audit log", Component: AuditLogPage },
] as const;

export default function App() {
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("directory");
  const Active = TABS.find((t) => t.id === tab)!.Component;

  return (
    <main>
      <header>
        <h1>AccessGraph</h1>
        <small>API: {API_BASE}</small>
      </header>
      <nav role="tablist">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>
      <Active />
    </main>
  );
}
