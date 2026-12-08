# AccessGraph

A small, self-contained identity, access-control, and device-compliance
engine. You describe an org as users, nested groups, resources, and
allow/deny policies; AccessGraph answers "can this user do this action
on this resource, right now, from this device" and tells you exactly
which rule made that decision.

It's not affiliated with any commercial product. It's built to explore
a genuinely hard part of identity and access management -- policy
evaluation over inherited group membership, with device posture folded
in -- using real algorithms and data structures rather than a handful
of `if` statements.

## Why this exists

Access control looks simple until you add nested groups. The moment a
user's permissions can come from a group, which comes from a parent
group, which comes from a grandparent group, "can Alice read this
file" turns into a graph traversal problem: walk the membership graph,
collect every policy that could apply, and resolve conflicts when a
broad group grants something a narrower group or the user explicitly
had revoked. Real directory and IAM products (Okta, JumpCloud, AWS
IAM, Google Workspace) all have some version of this evaluator at
their core. I built a minimal version of one from scratch to actually
understand the mechanics: cycle-safe graph traversal, conflict
resolution rules, a compliance state machine, and a tamper-evident
audit trail -- the boring-sounding infrastructure that security
products live or die on.

## What it does

- **Nested group inheritance.** Groups can have parent groups. A
  user's effective permissions include everything granted to any
  ancestor group, computed with a cycle-safe BFS (`app/graph.py`).
- **Policy evaluation with a real precedence model.** Default deny;
  explicit `DENY` always beats `ALLOW`, no matter how deeply nested;
  every decision returns a full trace of which policies were
  considered and why (`app/policy.py`).
- **Device-compliance gating.** Resources can be marked `high`
  sensitivity, in which case access additionally requires the
  requesting device to be in a `COMPLIANT` state -- modeled as an
  explicit finite-state machine (`app/device_fsm.py`), the same shape
  MDM enrollment lifecycles use in practice.
- **Tamper-evident audit log.** Every policy change and every access
  check (allowed or denied) is written to an append-only, SHA-256
  hash-chained log. Editing or deleting a row breaks the chain, and
  `/audit-log/verify` proves it (`app/audit.py`).
- **A small REST API** (FastAPI) over all of the above, plus a
  zero-setup demo script that runs the interesting scenarios end to
  end without needing a server.

## Architecture

```
app/
  models.py     SQLAlchemy schema: User, Group, Resource, Device, Policy, AuditLog
  graph.py       Cycle-safe BFS over the group-parent graph + a version-stamped cache
  policy.py      Access-decision engine: gathers matching policies, applies precedence
  device_fsm.py  Explicit state machine for device enrollment/compliance
  audit.py       Hash-chained append-only log + chain verification
  main.py        FastAPI routes wiring the above together
  seed.py        A small realistic org used by the demo and for manual testing
scripts/
  demo.py        Runs the seed data through five access checks end to end, no server needed
tests/           15 tests covering the graph, policy engine, FSM, audit log, and the API
```

### The permission-resolution algorithm

Given `(user, resource, action, device?)`:

1. If the resource is `high` sensitivity, check the device's state
   first. No device, unknown device, or a non-`COMPLIANT` device is an
   immediate deny -- this check happens before any policy lookup, so a
   compromised device can't be argued around by a generous policy.
2. BFS the group-parent graph starting from the user's direct group
   memberships, recording each reachable group and its distance
   (depth) from the user. The BFS tracks the shortest known distance to
   each node and only re-queues a node when a strictly shorter path is
   found, so a cycle in the group graph (which nothing prevents you
   from creating) terminates instead of looping.
3. Collect every policy attached to the user directly (depth 0) or to
   any reachable group (depth = BFS distance), where the action
   matches (or the policy is a wildcard `*`).
4. If any matching policy is a `DENY`, deny -- regardless of depth.
   Otherwise, if any is an `ALLOW`, allow. Otherwise, default deny.
5. Return the full list of matching policies (with subject, depth, and
   effect) alongside the decision, so "why was this denied" is always
   answerable without re-deriving it by hand.

### Design decisions worth defending in an interview

- **Deny-always-wins vs. most-specific-wins.** Some IAM systems resolve
  conflicts by specificity (closest group wins, deny or allow). I
  chose "any deny wins" instead, because it fails safe: a distant,
  broad `ALLOW` can never silently override a narrow, deliberate
  `DENY` that someone added on purpose. The trade-off is that you
  can't grant a specific exception back with a nearer `ALLOW` -- if you
  need that, the model would need an explicit priority field instead
  of relying purely on effect + depth.
- **Cache invalidation by version bump, not by key.** `MembershipCache`
  bumps a single version counter on any membership or hierarchy
  change and treats every previously cached result as stale. That's
  O(1) to invalidate and trivially correct, at the cost of being
  coarser than necessary -- changing one user's groups invalidates
  everyone's cached lookups, not just theirs. For a real directory
  with a large org this would need to be scoped (e.g. invalidate only
  the affected subtree), which is exactly the kind of thing I'd bring
  up as a "here's what I'd change for scale" answer.
- **Hash-chained audit log instead of a plain table.** A plain audit
  table can be edited or have rows deleted without leaving a trace.
  Chaining each entry's hash to the previous one means tampering with
  any entry breaks every hash after it, which `verify_chain()` detects
  in O(n). It doesn't prevent tampering (an attacker with DB write
  access could still recompute the whole chain), but it does mean
  tampering leaves unavoidable evidence for anyone re-verifying from a
  point they trust.
- **SQLite over Postgres.** Kept the project runnable with zero
  external services. The schema and queries don't rely on
  anything SQLite-specific, so swapping the `DATABASE_URL` in
  `app/db.py` for a Postgres connection string is close to a one-line
  change.

## Running it

```bash
pip install -r requirements.txt

# Option A: zero-setup demo (no server) -- seeds sample data and runs
# five access checks that exercise inheritance, explicit deny, and the
# device-compliance gate.
python -m scripts.demo

# Option B: run the API and hit it yourself
uvicorn app.main:app --reload
# then, in another terminal:
curl -X POST localhost:8000/users -H 'Content-Type: application/json' \
  -d '{"username": "alice", "email": "alice@example.com"}'

# Run the test suite (15 tests)
pytest
```

Interactive API docs are at `http://localhost:8000/docs` once the
server is running (FastAPI generates this automatically from the
Pydantic schemas).

## Sample output

Running `python -m scripts.demo` produces something like:

```
--- 2. Bob tries prod-db from a COMPLIANT device (Engineering allows it,
       but Bob has an explicit per-user DENY -- deny wins over the
       inherited allow) ---
{
  "allowed": false,
  "reason": "explicit_deny",
  "matches": [
    {"policy_id": 2, "subject_type": "GROUP", "subject_id": 2, "depth": 0, "effect": "ALLOW"},
    {"policy_id": 4, "subject_type": "USER",  "subject_id": 2, "depth": 0, "effect": "DENY"}
  ]
}
```

## What I'd add next

- Scope cache invalidation to the affected user/subtree instead of a
  global version bump.
- Session/token issuance (short-lived signed tokens with an explicit
  revocation list) to simulate SSO login rather than passing a raw
  `user_id` on every call.
- A `priority` field on policies so a narrow `ALLOW` could deliberately
  override a broader `DENY` when that's actually the intent, instead
  of deny always winning unconditionally.
- Swap SQLite for Postgres and add proper migrations (Alembic) instead
  of `create_all`.
- A tiny web UI that visualizes the group graph and highlights the
  path an `ALLOW`/`DENY` decision came from.

## Tech stack

Python, FastAPI, SQLAlchemy 2.0, Pydantic, pytest, SQLite.
