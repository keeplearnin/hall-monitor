# ADR 0044: Telemetry is a named outbound path, off unless turned on, to a pinned host

- **Status:** Accepted
- **Control:** [HM-11](../controls.md#hm-11), alongside the egress guard ([ADR 0021](0021-no-reply-no-send.md), HM-25)

## Context

Model traffic and CFPB ingestion go through the egress guard (`egress.py`): a client can reach
only the hosts a shipped policy names. The no-send check (`no_send.py`) scans this repository's
code. Neither covers Langfuse, which sends spans through its own OpenTelemetry exporter whenever
its keys are set, to whatever host the environment names. That is a second way out of a process
that has read a claim. Separately, the Anthropic SDK can put request and response content in its
own spans if `ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE=content` is set; the docs warned
against it, and the code left it to the environment. An architect's review flagged both.

## Decision

- **Off unless turned on.** Tracing runs only when `HALL_MONITOR_TRACING=1` is set as well as
  the Langfuse keys. Keys found in a `.env` file are not enough.
- **A pinned host.** If `LANGFUSE_HOST` or `LANGFUSE_BASE_URL` is set, it must be one of
  `tracing.TRACING_HOSTS` (Langfuse's cloud, its default). A self-hosted collector is a code
  change, reviewed like a new egress rule.
- **SDK spans pinned to metadata.** `egress.model_client` passes the SDK's `open_telemetry`
  option with `content_mode: metadata_only`. A client given that option reads no
  `ANTHROPIC_OPEN_TELEMETRY_*` variable, and copies of it keep the pin.

## Alternatives considered

- **Route Langfuse through the egress guard.** Its spans go through an OpenTelemetry HTTP
  exporter, not an httpx client the guard can wrap. A custom exporter would work but is more code
  to keep in step with Langfuse.
- **Remove tracing.** It is useful for operating the pipelines, and what it carries (IDs,
  versions, hashes, token counts) is already limited by HM-11.

## Consequences

- Tracing is off in every environment that hasn't set the flag, the demo included.
- The host is checked when tracing starts, not on every request, and the exporter isn't behind
  the guard. Any other OpenTelemetry exporter a deployment configures isn't checked.
