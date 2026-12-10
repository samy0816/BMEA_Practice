
import { useState } from "react";
import "./App.css";
import AdminDashboard from "./pages/AdminDashboard";
import DriverDashboard from "./pages/DriverDashboard";

type ViewId = "admin" | "driver";

const views: { id: ViewId; label: string; badge: string }[] = [
  { id: "admin", label: "Admin", badge: "ADMIN" },
  { id: "driver", label: "Driver", badge: "DRIVER" },
];

function App() {
  const [activeView, setActiveView] = useState<ViewId>("admin");

  const currentView =
    views.find((view) => view.id === activeView) ?? views[0];

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <h2>Berkenbusch</h2>
          <span>Infrastructure Management Platform</span>
        </div>

        <nav className="view-nav" aria-label="Dashboard">
          {views.map((view) => (
            <button
              key={view.id}
              type="button"
              className={
                view.id === activeView
                  ? "view-tab is-active"
                  : "view-tab"
              }
              aria-pressed={view.id === activeView}
              onClick={() => setActiveView(view.id)}
            >
              {view.label}
            </button>
          ))}
        </nav>

        <span className="role-badge">{currentView.badge}</span>
      </header>

      <main className="content">
        {activeView === "admin" ? (
          <AdminDashboard />
        ) : (
          <DriverDashboard />
        )}
      </main>
    </div>
  );
}

export default App;
