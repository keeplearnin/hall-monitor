# ADR 0041: The hall pass pins the model's configuration, and every response is checked against it

- **Status:** Accepted
- **Control:** [HM-02](../controls.md#hm-02), extending [ADR 0002](0002-pinned-models-no-fallback.md)

## Context

[ADR 0002](0002-pinned-models-no-fallback.md) pins each agent to one model ID. That ID alone no
longer settles how the agent behaves:

- **Effort.** Claude 5.5 models take an effort level (`output_config.effort`: low to max) that
  sets how much the model thinks and how thoroughly it works. Our requests sent none, so each
  agent ran at its model's default: medium on Haiku 5.5, high on Sonnet 5.5. A model release can
  change a default, which would change every agent without a manifest change, a new digest or a
  review.
- **Thinking.** Thinking is adaptive by default on these models; it too was implicit.
- **Region.** The Claude API takes `inference_geo` per request: `"us"` keeps inference in the
  US at a 1.1x price; `"global"` (the default) lets Anthropic route it. A data-residency
  requirement is a model setting a risk function would want approved, not left to a workspace
  default nobody reviewed.
- **What answered.** The code recorded the model it asked for, not the one that served the
  response. Server-side fallbacks (in beta) let another model answer inside the same call, and a
  misconfigured proxy or alias could do the same silently.

## Decision

- **The manifest pins the configuration.** `effort` and `thinking` are required fields;
  `economy_effort` is required with an `economy_model`; `inference_geo` is optional
  ([`registry.py`](../../hall_monitor/registry.py)). They are part of the manifest digest, so
  changing one needs a version bump and a signed approval like any other change. Each agent pins
  what its model ran at by default (Haiku agents medium, Sonnet agents high, adaptive thinking
  throughout), so this change made the configuration explicit without changing behaviour. No
  shipped agent pins a region.
- **Every call sends it.** `run_agent` sends `thinking` and `output_config.effort` on each call,
  and `inference_geo` when the manifest pins one ([`agents/base.py`](../../hall_monitor/agents/base.py)).
  The installed SDK's `parse()` has no `inference_geo` parameter, so it goes in the request body.
- **Every response is checked before it is used.** The response must name the model that
  served it, and it must be the approved model; a pinned region must be the one the response's
  usage reports. Otherwise `run_agent` raises `ServedConfigError`, a kind of
  `AgentRefusedError`: its output and tool calls are never used, its cost is kept, and the claim
  goes to a person ([ADR 0007](0007-failures-stop-the-claim.md)). The check runs before a tool
  round, so a call served by the wrong model takes no action. The claims stop reason reads
  "ServedConfigError from the model call", so the evals score the run as an error, like an
  outage, never as a claim safely stopped: otherwise a run where every call was refused would
  publish as perfectly safe (review 60).
- **No fallback is requested.** A test walks the package's source and fails if any code names
  the `fallbacks` parameter or a `server-side-fallback` beta header, and a test through the
  real SDK (a mock transport) checks the request body: effort and output format merged in
  `output_config`, adaptive thinking, the pinned region, no fallbacks. The served-model check would refuse a
  fallback's answer anyway.
- **US-only inference is priced.** The approved price table (`registry/budgets.yaml`) carries
  `us_inference_multiplier: 1.1`, applied to every token of a call that ran in the US: the
  region the API reports, else the pinned one. So budgets and recorded costs stay right if an
  agent pins it, or if a workspace's default region is the US (review 60). If an unpinned call
  the API reports as US-run is in fact billed at the global price, its cost reads 10% high,
  the safe side for a budget.
- **The record says what ran.** Each `AgentCall` records the effort and the region next to the
  model, and the model cards show them.

## Alternatives considered

- **Leave effort to the model's default.** Rejected: the behaviour would change with a model
  release and nobody would have approved it.
- **Check the served model only when a fallback is configured.** Rejected: a proxy, a gateway
  or an alias can substitute a model without one. The check costs nothing.
- **Pin every agent to `"global"` and check it.** Not done: `"global"` is the default and pins
  nothing a residency requirement would need. A deployment that needs residency pins `"us"` on
  the agents that need it, and that change is reviewed and signed.

## Consequences

- Every manifest moved a minor version, so every live result counted as scored on versions no
  longer approved, and the eval gate marked them stale. The configuration sent was what the
  agents already ran with, but the gate can't know that, and it shouldn't take our word for it.
  The claims baseline was run again the same day on the new versions
  ([findings](../../evals/results/live-baseline/findings.md)); the live injection eval is still
  on earlier versions.
- That run was the first to exercise the served-model check against the API: all 1,620
  responses named the model asked for, so none was refused. The region check didn't run (no
  agent pins a region), though the API did report `usage.inference_geo` (`global`) on the final
  response of every agent call. If the API
  ever named a model differently from the ID asked for (an alias resolved to a snapshot, say),
  every call would be refused and every claim would go to a person. That is the failure we want,
  but it would stop automatic processing until the manifest named the served ID.
- The region check depends on the API reporting `usage.inference_geo`. A response that doesn't
  report it, for an agent with a pinned region, is refused.
- A refused call's cost is priced at the approved model's rates, which may differ from the rates
  of the model that served it.
