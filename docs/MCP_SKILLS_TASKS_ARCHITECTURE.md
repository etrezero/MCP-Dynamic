# Covenant MCP Skills · Tasks architecture

## Outcome

The Universal Agent Console exposes service-specific operating procedures through Skills over MCP and delegates long-running tool calls to durable MCP Tasks. Direct calls remain available for short work. Both paths retain the existing validation, monitoring, and safe auto-repair pipeline.

## Requirements

- Discover skills with their exact frontmatter and a complete resource manifest.
- Address every resource by `skill://` URI and publish SHA-256 digest and byte size.
- Let MCP hosts negotiate Skills and Tasks independently through extension capabilities.
- Persist a task handle before returning it to the caller.
- Continue work across client disconnects and resume `working` tasks after server restart.
- Expose task get, update, and cancel without adding a protocol-level `tasks/list` method.
- Treat a completed tool error as a completed Task with `isError: true`; reserve `failed` for protocol/runtime failure.
- Keep an authenticated control-plane task dashboard for human operators.

## Runtime flow

```text
User request
  -> local candidate generation
  -> calibrated judgment gateway
       Jev: atomic semantic probabilities only (optional, shadow-first)
       code: permissions + thresholds + confirmation + Task policy
       fallback: local heuristic with no interruption
  -> tool discovery (+ related skill URI)
  -> skills/get + resources/read when procedure is needed
  -> choose direct call or durable Task
       direct: tools/call -> validation -> tool -> auto-repair/retry -> result
       task:   persist handle -> return taskId -> background execution
                                      -> auto-repair/retry -> persist result
  -> tasks/get polling / control-plane dashboard
  -> completed result, input request, cancellation, or protocol failure
```

## Components

### Skill registry

`MCPSkillRegistry` scans `mcp-dynamic-server/skills/**/SKILL.md`, validates that the directory and frontmatter names match, emits complete resource manifests, and serves text or base64 resources. Tool definitions are enriched with related Skill URIs so the console and MCP hosts can load only relevant procedures.

### Durable task store

`DurableMCPTaskStore` writes one atomic JSON record per Task under `jobs/tasks`. Creation persists the record before scheduling execution. A process restart scans records once and reschedules unfinished work that still contains its private request envelope. Public responses omit that envelope.

### Protocol adapter

`/mcp/protocol` provides JSON-RPC dispatch for discovery, Skills, resources, tools, and Tasks on the existing HTTP control plane. Task methods require the client capability in request metadata. The server may return a Task for a task-capable `tools/call` when tool metadata marks the operation as long-running.

### Operator experience

The console keeps the plain-language choice “바로 처리 / 서버에 맡기기.” A dedicated Skills · Tasks page shows procedure manifests, durable progress, cancellation, and terminal results. The task dashboard is an operator API and is intentionally separate from the extension contract.

### Calibrated Decisions gateway

`JevCalibratedDecisionGateway` sits between candidate generation and prewarming. It sends only a redacted request summary and minimal candidate descriptions to TypeSafe System One, asks independent route/completeness/freshness/document/background judgments, and applies deterministic Covenant policy afterward. Jev never receives execution credentials and never calls a tool.

External requests are disabled unless `JEV_ENABLED`, `JEV_ALLOW_EXTERNAL_DATA`, `TYPESAFE_API_KEY`, and—by default—`JEV_ZDR_CONFIRMED` are all present. `JEV_SHADOW_MODE` defaults to true, so Jev suggestions are recorded without changing the existing selected candidate. Timeout or provider failure immediately falls back to local ranking.

The local decision ledger stores digests, candidate IDs, probabilities, policy version, latency, and user correction. It deliberately does not store the raw conversation. Operator endpoints are `/mcp/judgments/status`, `/mcp/judgments/route`, `/mcp/judgments`, and `/mcp/judgments/{decisionId}/feedback`.

## Reliability and safety

- Atomic replace prevents partially written Task state.
- Task IDs are strict random identifiers and cannot traverse paths.
- Cancellation is cooperative: an in-flight thread may finish, but a cancelled record never accepts its result.
- Skill activation remains a host decision; remote Skill content is displayed as instructions, not executed as code.
- Jev API keys remain server-only. External processing is opt-in, identifiers are redacted, and mutation-capable work always requires confirmation.
- TTL is bounded to one minute through seven days. A retention sweeper should be added when volume exceeds a few thousand records.
- The filesystem store fits the current single control-plane process. Move to a database-backed queue when multiple workers need ownership, leases, retries, and distributed cancellation.

## Verification

- Compile the bridge and production component.
- Validate Skill manifests, resource digests, and resource reads.
- Verify capability discovery and rejection of Task methods without client capability.
- Verify durable-before-return, successful completion, logical tool error semantics, and dashboard counts.
- Build the frontend and run mobile visual regression on the automation page.
- Exercise deployed endpoints and confirm the existing health/auto-repair monitor remains healthy.
- Verify Jev-disabled fallback, redaction, raw-prompt non-retention, Shadow non-interference, Active re-ranking, mutation confirmation, timeout fallback, and feedback persistence.
