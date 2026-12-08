// Thin typed wrapper around the AccessGraph REST API. Every component
// talks to the backend through these functions, so tests only need to
// mock `fetch` and nothing else.

export interface User { id: number; username: string; email: string; group_ids: number[] }
export interface Group { id: number; name: string; description: string; parent_ids: number[] }
export interface Resource { id: number; name: string; sensitivity: "low" | "high" | string }

export interface PolicyMatch {
  policy_id: number;
  subject_type: "USER" | "GROUP";
  subject_id: number;
  depth: number; // 0 = attached directly; N = inherited from a group N hops up
  effect: "ALLOW" | "DENY";
}
export interface Decision { allowed: boolean; reason: string; matches: PolicyMatch[] }

export interface AccessCheckRequest { user_id: number; resource_id: number; action: string; device_id?: number | null }

export interface AuditEntry {
  id: number; ts: string; actor: string; action: string;
  detail: string; // JSON string, exactly as it was hashed
  prev_hash: string; hash: string;
}
export interface VerifyResult { ok: boolean; broken_at: number | null }

export const API_BASE = __API_BASE__.replace(/\/$/, "");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    throw new Error(`${init?.method ?? "GET"} ${path} failed: ${res.status} ${await res.text()}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  listUsers: () => request<User[]>("/users"),
  listGroups: () => request<Group[]>("/groups"),
  listResources: () => request<Resource[]>("/resources"),
  checkAccess: (body: AccessCheckRequest) =>
    request<Decision>("/access-check", { method: "POST", body: JSON.stringify(body) }),
  auditLog: () => request<AuditEntry[]>("/audit-log"),
  verifyAuditLog: () => request<VerifyResult>("/audit-log/verify"),
};
