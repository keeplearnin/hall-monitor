# ADR 0003: Approvals pin the manifest digest and the prompt hash

- **Status:** Accepted (milestone 1; prompt hash added after the first code review)
- **Control:** [HM-01](../controls.md#hm-01)

## Context

A registry of agents is only a control if what runs is what was approved. A model swap, a new
tool or a reworded prompt can change behaviour as much as new code.

## Decision

Every agent has a typed manifest in [`registry/`](../../registry/) naming its owner, risk tier,
model, tools and the data classes it may see. [`registry/approvals.yaml`](../../registry/approvals.yaml)
records, per agent, the SHA-256 of its manifest and of its system prompt (until 2026-12-14 the
template only, everything but the policy wording filled into it at run time; see Consequences). A change to that
file is the approval, so it is reviewed as one; who approved it is the pull request's reviewer.
`Registry.require` in [`registry.py`](../../hall_monitor/registry.py) refuses to run an agent
that is unregistered, inactive, or whose manifest digest doesn't match its approval, and
`run_agent` passes the hash of the system-prompt template it is about to send, which must match
too. That hash is recorded on every call, so an audit entry ties back to an approval. The first
version checked only the manifest; a review pointed out that a prompt edit slipped past, so the
prompt hash was added to the approvals and checked in CI, and a later claims audit found it was
still not checked at run time, which is now fixed.

## Alternatives considered

- **A registry without approvals.** Rejected: it documents but doesn't enforce.
- **An external model-risk inventory.** Right for production, but out of scope for a reference
  implementation; the file format is simple to export to one.

## Consequences

- Any change to an agent's model, tools, data classes or prompt template fails until the
  approval is updated in a reviewed pull request. That is deliberate friction. The policy
  wording the coverage and critic agents are given wasn't covered until 2026-12-14 (below).
- Since 2026-12-14 the approval also pins, per agent, the hash of the output schema the model
  fills and of each tool definition on its allow-list, and `run_agent` refuses an agent offered
  anything else before the model is called: a reworded tool description or a new output field
  changes what the model reads or may return as much as a prompt edit does. These don't affect
  whether published results are stale; the gate still compares the manifest and prompt hashes.
- Since 2026-12-14 (architect review item 4) the prompt hash is of the system text the agent
  actually sends: for the coverage and critic agents, the template with the policy wording
  filled in (`system_prompt()` in each module). `run_agent` hashes what it sends and no longer
  accepts a separate template, so an edit to the wording file refuses both agents until a new
  approval, as an edited template does. The gap above is closed for the system prompt; how the
  claim and earlier answers are rendered into the request (`render_claim`, `render_feedback`)
  was still not pinned (HM-01 gaps).
- Since 2026-12-15 (review 88) it is, for the four agents that read the claim (intake,
  coverage, risk, critic). Each computes, when it is imported, a hash of the code that builds
  its request (`REQUEST_RENDERING_SHA256`): its own module (the `run_*` function, the tags and
  their order, the feedback it accepts), `claims/agents/rendering.py` (`render_claim`) and the
  shared renderers (`escape`, `render_json`, `join_content`, `render_feedback`, `Feedback`).
  The approval pins it (`rendering_sha256`), and `run_agent` refuses the agent before the
  model is called when it differs, or when a call gives none and the approval pins one; source
  that can't be read refuses too. Revision feedback reaches these agents only as a `Feedback`
  (the previous answer and the problems), which the agent renders itself, so a caller can't
  hand the model text of its own; the policy-number problem intake is asked about is written in
  intake's module. A change such as review 6's ampersand escaping now needs a new approval.
  Their `PROMPT_VERSION`s were raised; the bytes the model receives are unchanged, so results
  scored before recorded no rendering hash and are judged on the manifest and prompt, as before.
  From now on results record it, and a different rendering makes them stale. The hash is of the
  code as imported: code changed in memory by the running process isn't covered. The
  recommendation agent, the two supervisors and the complaint triage agent pin no rendering yet
  (HM-01 gaps).
- Eval results record the digests they were scored on, so the gate can tell when published
  results no longer describe the approved agents ([ADR 0013](0013-published-results-and-gate.md)).
- Approvals are a file in Git, so who may approve is enforced by repository settings, not by
  this code. `.github/CODEOWNERS` names an owner for the registry, but it takes effect only with
  branch protection that requires code-owner review, which isn't switched on yet.
