# Agent Architecture

> Status: **Implemented (Milestone 6A)**: `backend/app/domains/agent/` (tools, graph, prompts,
> checkpointer, service, router). Verified live against Gemini 3.5 Flash-Lite on 2026-11-18. The
> design notes below are the original Milestone 0 plan; the **As built** section is authoritative.

## As built (6A)

```mermaid
stateDiagram-v2
    [*] --> agent
    agent --> tools: tool calls (model_calls < 6)
    agent --> ground: final text
    agent --> fail_safe: tool calls at step limit
    tools --> confirm: any consequential call (save_job, update_candidate_preferences)
    tools --> agent: all results ready
    confirm --> agent: interrupt() resumed: executed, or "declined_by_user"
    ground --> agent: ungrounded, 1 corrective retry
    ground --> [*]: final {text, grounded, issues}
    fail_safe --> [*]
```

| Concern | Implementation |
|---|---|
| LLM protocol | Gemini REST Interactions API, **stateless** (`store: false`): our full history is replayed each call, with model steps (including `thought` signatures) unchanged. Parallel `function_call`s supported. Verified live. |
| Tool I/O | 12 tools, Pydantic input (`extra="forbid"`) and output models; errors are structured results, never exceptions |
| Identity | `candidate_id` comes from the authenticated request; an LLM-supplied `candidate_id` is an *invalid argument* (tested) |
| Confirmation | `interrupt()` in the confirm node; **no side effects before it** (the node re-runs on resume, verified); `POST /agent/conversations/{id}/confirm`; new messages are blocked (409) while an action is pending |
| Grounding | Deterministic: every job_id in the answer must have appeared in a tool result; "saved"/"updated" claims require that tool to have succeeded this turn. One corrective retry; if it persists, `grounded=false` + issues are returned, never hidden |
| Memory | Candidate context (profile + stated/learned preferences) is rebuilt from Postgres **every model call**; conversation history is in LangGraph checkpoints (`langgraph` schema) plus the `messages` table (ordered by a `seq` identity, not `created_at`) |
| Limits | Max 6 model calls per turn (`fail_safe`); every outstanding call gets a result before stopping |
| Failure | LLM unavailable → 503; tool DB error → rollback + `tool_failed` result |
| No retries of failures | Within one turn, an identical call that already failed, or any call to a tool that hit `tool_failed`, returns `repeated_failure` without running; a declined action isn't proposed again. Resets on the next user message (added 2026-11-28; tested) |

**Live run (2026-11-18), the brief's two examples:** "backend jobs in Bangalore, Python, distributed
systems, preferably above 15 LPA" → `search_jobs(city=Bengaluru, min_salary=1500000, …)`, 3 real
jobs cited by id, grounded. "Save the first one" → paused → approved → saved (DB-verified). "Remember
I prefer backend over frontend" → `role_categories {prefer:[backend], avoid:[frontend]}` → confirmed
→ stored (`source=agent`) → recalled in a **new** conversation. Latency 1-11 s per turn.
**Observed weaknesses** (to measure in Milestone 7): it added an unrequested `employment_type=full_time`,
and it treated "preferably above 15 LPA" as a hard filter.

**Fixed 2026-11-28 (prompt `agent_v2` + the retry guard), measured on the same 23 cases:**

| | Before (2 runs, 11-17) | After (2 runs, 11-28) |
|---|---|---|
| Cases with unrequested filters | 1/6, 2/6 | **0/6, 0/6** |
| `search_jobs` calls in the outage case | 3, 4 | **1, 1** |
| Tool success rate | 0.786 (run 2) | 0.88, 0.88 |
| Tasks passed | 23/23, 23/23 | 23/23, 22/23 |
| Factual consistency (title + company + id on one line) | 40/40, 39/39 | 36/38, 38/39 |

The filter fix is a prompt rule, so it is measured, not guaranteed; the retry fix is code and is unit-tested.
Not caused by these changes as far as I can tell, but reported: run 2 answered `job_details` with
`explain_job_match` instead of `get_job_details` (facts right, required tool missing), and the factual
misses are lines that cited a job without its title on the same line. Reports:
`eval/reports/2026-11-28-agent-benchmark-run{1,2}.md`.

**2.0 Phase 2 (2026-12-01, prompt `agent_v3`, dataset `agent_v2` = v1 + 3 cases, stricter "−5 LPA" case):**
run 1 25/26, run 2 **26/26**; factual consistency 41/41 and 42/42; unrequested filters 0/6 twice. Run 1's one
failure was a bug in the grounding check, not the agent: "the job was **not** added to your saved list" matched
the "added to your saved" claim pattern. Negated claims are now ignored (tested both ways), and run 2 was made
after that fix. Reports: `eval/reports/2026-12-01-agent-benchmark-v2-run{1,2}.md`.


## State

```python
class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    candidate_id: str
    candidate_context: CandidateContext | None   # profile + explicit/derived prefs, loaded once per turn
    pending_action: PendingAction | None         # consequential tool call awaiting confirmation
    tool_iterations: int                         # loop guard
    retrieved_job_ids: set[str]                  # every job ID any tool returned this turn (grounding)
```

## Graph

```mermaid
stateDiagram-v2
    [*] --> load_context
    load_context --> agent
    agent --> route
    state route <<choice>>
    route --> validate_tool_args: tool_calls present
    route --> grounding_check: final answer
    route --> fail_safe: tool_iterations > MAX (6)
    validate_tool_args --> agent: invalid args → error ToolMessage
    validate_tool_args --> confirm: consequential tool
    validate_tool_args --> execute_tools: read-only tool
    confirm --> execute_tools: user approved (resume=True)
    confirm --> agent: user declined → ToolMessage "cancelled by user"
    execute_tools --> agent: results / structured errors
    grounding_check --> persist: all cited job IDs ∈ retrieved_job_ids
    grounding_check --> agent: ungrounded → corrective message (max 1 retry)
    fail_safe --> persist
    persist --> [*]
```

| Node | Responsibility |
|---|---|
| `load_context` | Reads the profile and preferences from Postgres (not from chat history). Ownership is fixed to the authenticated candidate. |
| `agent` | LLM call with tools bound. The system prompt states: only mention jobs returned by tools; never claim an action succeeded without a tool result. |
| `validate_tool_args` | Parses every tool call into its Pydantic input model. A failure becomes a `ToolMessage` describing the error, so the LLM can correct itself. It counts toward the *invalid tool argument rate*. |
| `confirm` | Calls `interrupt({"action": ..., "summary": ...})`. Resume uses `Command(resume=bool)`. Per the docs, the node re-runs from its start on resume, so it performs **no side effects** before the interrupt. |
| `execute_tools` | Runs tools with timeouts and catches **specific** exceptions. Each output is validated against the tool's output model. A tool returns `{ok: false, error_code}` instead of raising. |
| `grounding_check` | Deterministic: extracts job IDs and titles mentioned in the answer and checks them against `retrieved_job_ids` and the DB records. |
| `persist` | Writes user/assistant/tool messages to the `messages` table. |

Checkpointer: `PostgresSaver` (`langgraph-checkpoint-postgres`), with `thread_id = conversation_id`.

## Tools

| Tool | Consequential? | Backed by |
|---|---|---|
| `search_jobs(query, filters, top_k)` | no | retrieval engine |
| `get_job_details(job_id)` | no | jobs repository |
| `rank_jobs(job_ids)` | no | ranking engine |
| `analyze_candidate_profile()` | no | profile + skill-gap computation |
| `explain_job_match(job_id)` | no | ranking feature contributions (not LLM-invented) |
| `get_saved_jobs()` | no | saved_jobs |
| `get_candidate_preferences()` | no | agent_memory |
| `get_application_status(job_id?)` | no | applications |
| `compare_jobs(job_ids[2-5])` | no | `ranking/compare.py`: same ranker; per pair, the factors that make up the score gap |
| `find_similar_to_saved(top_k)` | no | `search/similar.py`: centroid of saved jobs' embeddings → dense retrieval → normal ranking |
| `save_job(job_id)` | **yes** → confirm | interactions service |
| `update_candidate_preferences(changes)` | **yes** → confirm | memory service |

Tools take `candidate_id` from graph state, **never** from LLM arguments. This prevents
prompt-injected cross-user access.

## Example: "Find backend jobs in Bangalore with Python and distributed systems, preferably above 15 LPA"
1. `agent` emits `search_jobs(query="backend python distributed systems", filters={location: "Bangalore", salary_min: 1500000, currency: "INR"})`. "Preferably" is a soft constraint, so the agent may instead pass it as a ranking preference. This is a benchmark case.
2. `validate_tool_args` → `execute_tools` → `rank_jobs`, which personalizes and reranks.
3. `explain_job_match` for the top results, then the final answer cites real job IDs.
4. `grounding_check` passes → `persist`.

## Example: "Remember that I prefer backend roles over frontend roles"
`update_candidate_preferences({"role_category": {"prefer": ["backend"], "avoid": ["frontend"]}})`
→ `confirm` (interrupt) → user approves → upsert into `agent_memory` (`explicit_preference`, confidence 1.0) → the tool returns the persisted row → the agent confirms **from the returned row**.
