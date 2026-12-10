import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { apiFetch, readApiError } from "../api";
import "./SuperAdminDashboard.css";

type UserRole = "admin" | "driver" | "inspector";

type ManagedUser = {
  id: number;
  username: string;
  role: UserRole;
  admin_id: number | null;
  admin_username: string | null;
};

const roleLabels: Record<UserRole, string> = {
  admin: "Admin",
  driver: "Driver",
  inspector: "Inspector",
};

function SuperAdminDashboard() {
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("admin");
  const [adminId, setAdminId] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function loadUsers() {
    const response = await apiFetch("/api/superadmin/users");
    if (!response.ok) {
      throw new Error(await readApiError(response, "Could not load users."));
    }
    setUsers(await response.json());
  }

  useEffect(() => {
    Promise.resolve()
      .then(loadUsers)
      .catch((loadError: unknown) => {
        setError(loadError instanceof Error ? loadError.message : "Could not load users.");
      })
      .finally(() => setLoading(false));
  }, []);

  const admins = users.filter((user) => user.role === "admin");

  async function handleCreateUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setMessage("");
    setSaving(true);

    try {
      const response = await apiFetch("/api/superadmin/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          password,
          role,
          admin_id: role === "admin" ? null : adminId,
        }),
      });

      if (!response.ok) {
        throw new Error(await readApiError(response, "Could not create user."));
      }

      await response.json();
      setUsername("");
      setPassword("");
      setMessage("Account created.");
      await loadUsers();
    } catch (createError) {
      setError(createError instanceof Error ? createError.message : "Could not create user.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="superadmin-page">
      <section className="page-heading">
        <div>
          <p className="eyebrow">PLATFORM ACCESS</p>
          <h1>User management</h1>
          <p>Create accounts and connect drivers or inspectors to their admin.</p>
        </div>
      </section>

      <section className="admin-panel">
        <div className="section-heading">
          <div>
            <h2>Create an account</h2>
            <p>There is no public sign-up. Accounts are created here.</p>
          </div>
        </div>

        <form className="account-form" onSubmit={handleCreateUser}>
          <label>
            Username
            <input value={username} onChange={(event) => setUsername(event.target.value)} required />
          </label>
          <label>
            Password
            <input
              type="password"
              minLength={8}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </label>
          <label>
            Role
            <select value={role} onChange={(event) => setRole(event.target.value as UserRole)}>
              <option value="admin">Admin</option>
              <option value="driver">Driver</option>
              <option value="inspector">Inspector</option>
            </select>
          </label>
          {role !== "admin" && (
            <label>
              Assigned admin
              <select value={adminId} onChange={(event) => setAdminId(event.target.value)} required>
                <option value="">Choose an admin</option>
                {admins.map((admin) => (
                  <option key={admin.id} value={admin.id}>{admin.username}</option>
                ))}
              </select>
            </label>
          )}
          <button className="primary-button" disabled={saving}>
            {saving ? "Creating…" : "Create account"}
          </button>
        </form>

        {error && <div className="error-message" role="alert">{error}</div>}
        {message && <div className="success-message" role="status">{message}</div>}
      </section>

      <section className="admin-panel">
        <div className="section-heading">
          <div>
            <h2>Accounts</h2>
            <p>{users.length} account{users.length === 1 ? "" : "s"} created</p>
          </div>
        </div>
        {loading ? (
          <p>Loading accounts…</p>
        ) : users.length === 0 ? (
          <p>No accounts yet. Create an admin to get started.</p>
        ) : (
          <div className="user-table-wrap">
            <table className="user-table">
              <thead>
                <tr><th>Username</th><th>Role</th><th>Assigned admin</th></tr>
              </thead>
              <tbody>
                {users.map((user) => (
                  <tr key={user.id}>
                    <td>{user.username}</td>
                    <td>{roleLabels[user.role]}</td>
                    <td>{user.admin_username ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export default SuperAdminDashboard;
