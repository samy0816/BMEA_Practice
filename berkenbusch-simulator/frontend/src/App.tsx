import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import "./App.css";
import { apiFetch, clearAuthToken, getAuthToken, readApiError, saveAuthToken } from "./api";
import AdminDashboard from "./pages/AdminDashboard";
import DriverDashboard from "./pages/DriverDashboard";
import SuperAdminDashboard from "./pages/SuperAdminDashboard";

type Role = "superadmin" | "admin" | "driver" | "inspector";

type User = {
  id: number;
  username: string;
  role: Role;
  admin_id: number | null;
};

const roleLabels: Record<Role, string> = {
  superadmin: "Super Admin",
  admin: "Admin",
  driver: "Driver",
  inspector: "Inspector",
};

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checkingSession, setCheckingSession] = useState(() => Boolean(getAuthToken()));
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loggingIn, setLoggingIn] = useState(false);

  useEffect(() => {
    if (!getAuthToken()) return;

    apiFetch("/api/auth/me")
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(await readApiError(response, "Your session has expired."));
        }
        setUser(await response.json());
      })
      .catch((sessionError: unknown) => {
        clearAuthToken();
        setError(
          sessionError instanceof Error
            ? sessionError.message
            : "Could not restore your session.",
        );
      })
      .finally(() => setCheckingSession(false));
  }, []);

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setLoggingIn(true);

    try {
      const response = await apiFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });

      if (!response.ok) {
        throw new Error(await readApiError(response, "Could not log in."));
      }

      const session: { token: string; user: User } = await response.json();
      saveAuthToken(session.token);
      setUser(session.user);
      setPassword("");
    } catch (loginError) {
      setError(
        loginError instanceof Error ? loginError.message : "Could not log in.",
      );
    } finally {
      setLoggingIn(false);
    }
  }

  async function handleLogout() {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
    } catch {
      setError("Could not reach the server to end your session; the local session was cleared.");
    } finally {
      clearAuthToken();
      setUser(null);
    }
  }

  if (checkingSession) {
    return <main className="auth-content">Checking your session…</main>;
  }

  if (!user) {
    return (
      <main className="auth-content">
        <form className="login-card" onSubmit={handleLogin}>
          <p className="eyebrow">BERKENBUSCH PLATFORM</p>
          <h1>Welcome back</h1>
          <p className="login-description">Sign in with the account provided by your super admin.</p>

          <label htmlFor="username">Username</label>
          <input
            id="username"
            autoComplete="username"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            required
          />

          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />

          {error && <div className="error-message" role="alert">{error}</div>}

          <button className="primary-button login-button" disabled={loggingIn}>
            {loggingIn ? "Signing in…" : "Sign in"}
          </button>
          <p className="login-hint">Local demo account: superadmin / superadmin</p>
        </form>
      </main>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <h2>Berkenbusch</h2>
          <span>Infrastructure Management Platform</span>
        </div>

        <div className="account-controls">
          <span className="account-name">{user.username}</span>
          <span className="role-badge">{roleLabels[user.role]}</span>
          <button className="logout-button" onClick={handleLogout}>Log out</button>
        </div>
      </header>

      <main className="content">
        {user.role === "superadmin" && <SuperAdminDashboard />}
        {user.role === "admin" && <AdminDashboard />}
        {user.role === "driver" && <DriverDashboard />}
        {user.role === "inspector" && (
          <section className="admin-panel">
            <p className="eyebrow">INSPECTOR PORTAL</p>
            <h1>Inspector workspace</h1>
            <p>Your inspector workflow will be added when it is defined.</p>
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
