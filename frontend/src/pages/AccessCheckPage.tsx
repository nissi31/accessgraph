// Screen 2: ask "can user U do action A on resource R (from device D)?"
// and show the decision plus the trace of policies that produced it.
import { FormEvent, useEffect, useState } from "react";
import { api, Decision, Group, Resource, User } from "../api";

export default function AccessCheckPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [resources, setResources] = useState<Resource[]>([]);

  // Form fields are kept as strings, the way <input>/<select> hand them back.
  const [userId, setUserId] = useState("");
  const [resourceId, setResourceId] = useState("");
  const [action, setAction] = useState("read");
  const [deviceId, setDeviceId] = useState("");

  const [decision, setDecision] = useState<Decision | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Populate the dropdowns, preselecting the first user/resource.
  useEffect(() => {
    Promise.all([api.listUsers(), api.listGroups(), api.listResources()])
      .then(([u, g, r]) => {
        setUsers(u); setGroups(g); setResources(r);
        if (u.length) setUserId(String(u[0].id));
        if (r.length) setResourceId(String(r[0].id));
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setDecision(null);
    try {
      setDecision(await api.checkAccess({
        user_id: Number(userId),
        resource_id: Number(resourceId),
        action: action.trim(),
        device_id: deviceId ? Number(deviceId) : null, // blank = no device
      }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  // Turn a trace row's (subject_type, subject_id) into a readable name.
  const subjectName = (type: string, id: number) =>
    type === "USER"
      ? `user ${users.find((u) => u.id === id)?.username ?? `#${id}`}`
      : `group ${groups.find((g) => g.id === id)?.name ?? `#${id}`}`;

  return (
    <div>
      <form onSubmit={onSubmit} className="form">
        <label>User
          <select value={userId} onChange={(e) => setUserId(e.target.value)} required>
            {users.map((u) => <option key={u.id} value={u.id}>{u.username}</option>)}
          </select>
        </label>
        <label>Resource
          <select value={resourceId} onChange={(e) => setResourceId(e.target.value)} required>
            {resources.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.sensitivity})</option>)}
          </select>
        </label>
        <label>Action
          <input value={action} onChange={(e) => setAction(e.target.value)} required />
        </label>
        <label>Device ID (optional)
          <input type="number" min={1} value={deviceId} onChange={(e) => setDeviceId(e.target.value)} />
        </label>
        <button type="submit" disabled={submitting || !userId || !resourceId}>
          {submitting ? "Checking…" : "Check access"}
        </button>
      </form>

      {error && <p role="alert" className="error">{error}</p>}

      {decision && (
        <section aria-label="decision">
          <div role="status" className={`decision ${decision.allowed ? "allow" : "deny"}`}>
            {decision.allowed ? "ALLOWED" : "DENIED"} <span className="reason">reason: {decision.reason}</span>
          </div>

          <h3>Decision trace</h3>
          {decision.matches.length === 0 ? (
            // Device-gate and default-deny decisions have no matching policies.
            <p>No policies matched; the decision came from the rule named in the reason.</p>
          ) : (
            <table aria-label="decision trace">
              <thead><tr><th>Policy</th><th>Attached to</th><th>Depth</th><th>Effect</th></tr></thead>
              <tbody>
                {decision.matches.map((m) => (
                  <tr key={`${m.policy_id}-${m.subject_type}-${m.subject_id}`}>
                    <td>#{m.policy_id}</td>
                    <td>{subjectName(m.subject_type, m.subject_id)}</td>
                    <td>{m.depth === 0 ? "0 (direct)" : `${m.depth} hop${m.depth > 1 ? "s" : ""} up`}</td>
                    <td><span className={`badge ${m.effect.toLowerCase()}`}>{m.effect}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}
    </div>
  );
}
