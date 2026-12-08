// Screen 3: the hash-chained audit log, plus a button that asks the
// server to recompute every hash and report the first broken link.
import { useCallback, useEffect, useState } from "react";
import { api, AuditEntry, VerifyResult } from "../api";

const short = (hash: string) => `${hash.slice(0, 10)}…`;

export default function AuditLogPage() {
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [verify, setVerify] = useState<VerifyResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);

  const load = useCallback(() => {
    setError(null);
    api.auditLog().then(setEntries).catch((e: Error) => setError(e.message));
  }, []);

  useEffect(load, [load]);

  async function onVerify() {
    setVerifying(true);
    setError(null);
    try {
      setVerify(await api.verifyAuditLog());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setVerifying(false);
    }
  }

  return (
    <div>
      <div className="toolbar">
        <button onClick={onVerify} disabled={verifying}>{verifying ? "Verifying…" : "Verify chain"}</button>
        <button onClick={load} className="secondary">Refresh</button>
        {verify && (
          <span role="status" className={`decision ${verify.ok ? "allow" : "deny"}`}>
            {verify.ok
              ? `Chain intact: all ${entries.length} entries verified`
              : `Chain broken at entry #${verify.broken_at}`}
          </span>
        )}
      </div>

      {error && <p role="alert" className="error">{error}</p>}

      <table aria-label="audit log">
        <thead>
          <tr><th>#</th><th>Time (UTC)</th><th>Actor</th><th>Action</th><th>Detail</th><th>Prev hash</th><th>Hash</th></tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            // Highlight the row where verification found the break.
            <tr key={e.id} className={verify && !verify.ok && verify.broken_at === e.id ? "broken" : undefined}>
              <td>{e.id}</td>
              <td>{e.ts.replace("T", " ").slice(0, 19)}</td>
              <td>{e.actor}</td>
              <td>{e.action}</td>
              <td><code>{e.detail}</code></td>
              <td><code title={e.prev_hash}>{short(e.prev_hash)}</code></td>
              <td><code title={e.hash}>{short(e.hash)}</code></td>
            </tr>
          ))}
        </tbody>
      </table>
      {entries.length === 0 && !error && <p>No audit entries yet.</p>}
    </div>
  );
}
