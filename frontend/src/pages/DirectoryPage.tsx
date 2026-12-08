// Screen 1: read-only view of users, groups and resources.
import { useEffect, useState } from "react";
import { api, Group, Resource, User } from "../api";

export default function DirectoryPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [resources, setResources] = useState<Resource[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // Load all three lists in parallel.
    Promise.all([api.listUsers(), api.listGroups(), api.listResources()])
      .then(([u, g, r]) => { setUsers(u); setGroups(g); setResources(r); })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  // The API returns IDs for memberships/parents; show names instead.
  const groupName = (id: number) => groups.find((g) => g.id === id)?.name ?? `#${id}`;
  const names = (ids: number[]) => (ids.length ? ids.map(groupName).join(", ") : "—");

  if (loading) return <p>Loading…</p>;
  if (error) return <p role="alert" className="error">{error}</p>;

  return (
    <div className="grid">
      <section>
        <h2>Users ({users.length})</h2>
        <table aria-label="users">
          <thead><tr><th>ID</th><th>Username</th><th>Email</th><th>Direct groups</th></tr></thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id}><td>{u.id}</td><td>{u.username}</td><td>{u.email}</td><td>{names(u.group_ids)}</td></tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h2>Groups ({groups.length})</h2>
        <table aria-label="groups">
          <thead><tr><th>ID</th><th>Name</th><th>Inherits from</th><th>Description</th></tr></thead>
          <tbody>
            {groups.map((g) => (
              <tr key={g.id}><td>{g.id}</td><td>{g.name}</td><td>{names(g.parent_ids)}</td><td>{g.description || "—"}</td></tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h2>Resources ({resources.length})</h2>
        <table aria-label="resources">
          <thead><tr><th>ID</th><th>Name</th><th>Sensitivity</th></tr></thead>
          <tbody>
            {resources.map((r) => (
              <tr key={r.id}>
                <td>{r.id}</td><td>{r.name}</td>
                <td><span className={`badge ${r.sensitivity}`}>{r.sensitivity}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
