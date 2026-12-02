# hall-monitor

[![CI](https://github.com/keeplearnin/hall-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/keeplearnin/hall-monitor/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

Governance patterns for agentic AI in regulated financial services. Worked examples: insurance claims triage, and a consumer complaint desk on public CFPB data.

Every agent needs a hall pass. hall-monitor checks it, watches where the agent goes, writes everything down, and calls a grown-up when it matters.

> **Status: early build, in public.** This repo is under active development (started November 2026). Each milestone ships with its eval numbers, including the bad ones. See [Roadmap](#roadmap) and [Results](#results).

## Why this exists

Most agent demos show what a model can do. Regulated firms need to know what an agent is allowed to do, who approved it, what it touched, and whether anyone can prove that six months later.

Those answers usually live in policy documents. hall-monitor puts them in code:

- **Every agent is registered** (its hall pass) before it can run, with a named owner, a risk tier (an inventory label: no limit reads it yet) and an explicit tool allow-list, and its owner can stop it at once (the kill switch).
- **Consequential decisions stop for a human**, and their decision is bound to the hash of the evidence pack they were shown.
- **Every triage and decision is logged** in an append-only, hash-chained audit trail that shows if anything was altered.
- **Every change is checked in CI**: tests, lint, the approvals check and the eval gate run on every PR, and CI fails a prompt or model change that has no new approval (the agent is also refused at run time until it has one). A failing check fails CI but doesn't block a merge: `main` has a ruleset that stops deletion and force pushes, but no required status check or review, so `CODEOWNERS` doesn't take effect either. The gate ties each result to the commit it names and to the routing code, and the claims baseline fails CI when stale, so a prompt, manifest or routing change with no new scored run fails. *The seeded critic eval and the live injection eval are on older agents and only warn. The complaint desk has no live accuracy result.*
- **Every control maps to a framework** (NIST AI RMF and the FINOS AI Governance Framework), so risk, compliance and audit teams can evaluate it without reading the code. See [`docs/controls.md`](docs/controls.md).

The governance layer is the product. The worked examples are the proof that it works on real-shaped regulated workflows.

## Worked examples

Two regulated-shaped workflows run on the same controls. Each has one page with the same headings: why the domain, what the agents do, what code decides, who decides, the data, results, how to run it and where the code lives.

| Example | What it shows | How far it's built | Live results |
|---|---|---|---|
| [Insurance claims triage](docs/examples/claims.md) | Five agents and a supervisor prepare a claim; code routes denials (partial ones too), large payouts, fraud flags and any failure to an adjuster, who signs the decision | Most complete: agentic path, approval gate, signed decisions, panel; adversarial and fairness results not yet published | Current agents, 36 synthetic claims x 3: 99.6% extraction, 100% coverage reasoning, 105 of 108 routes right and none unsafe; live injection eval (earlier agent versions): 0 of 39 attacks worked |
| [Complaint desk on CFPB data](docs/examples/complaints.md) | Real public complaints; every one goes to a person; the system never replies to or sends anything to anyone | Ingestion, triage, evals, panel page, submission form | A routing and no-send control with an advisor whose accuracy isn't measured: scripted runs only. Earlier agent versions: live injection eval only (0 of 16 attacks worked) |

Some work runs on these examples without being one: the complaint investigation crew and the red-team arena use the complaint desk; the failure drills use the claims workflow; the agentic path (ADR 0028) runs in claims and the complaint desk, and cost governance (ADR 0030) holds the live entry points' spending. They are listed in the [Roadmap](#roadmap).

**What automatic payment still trusts an agent for.** Code routes on the risk agent's fraud flags, but doesn't read the claim for fraud itself; and it checks the coverage agent's payout against the amount claimed and $2,500, but doesn't recompute a policy limit. So a fraud signal the risk agent misses, or a capped benefit the coverage agent overpays within those bounds, can be paid automatically: two tests pin both as known limits (HM-04). The duplicate-documents check runs only in the workflow, so no published route figure includes it.

The repo keeps to these two examples; no new ones are planned.

**Retired examples.** Two more examples, HR leave of absence (FMLA) and partner rebate and marketing-fund claims, were retired on 2026-12-01. For a first design partner, depth on claims beats breadth. The complaint desk stays because it runs on real public data and matters to banks. Their code, data, results and decision records (ADRs 0017 to 0020 and 0032 to 0034) are at the tag [`four-examples-2026-12-01`](https://github.com/keeplearnin/hall-monitor/tree/four-examples-2026-12-01).

All data in this repository is synthetic, except one folder: the complaint desk's pinned snapshot in [`data/cfpb/`](data/cfpb/README.md) holds 500 real complaints from CFPB's public database, minimised (no company name, ZIP prefix only). No real customer, policy or claims data from any company is used.

## Architecture

How a claim moves through the claims example on the fixed order of steps (`agentic=False`), after milestone 11 and Phase B; by default the claims supervisor picks the steps within the same boundaries:

```mermaid
flowchart LR
    claim["Claim submission<br/>(untrusted)"] --> checks["Code checks<br/>injection detector,<br/>identifier redaction"]
    checks --> intake[Intake]
    intake --> gate["Policy gate<br/>(code)"]
    gate --> coverage[Coverage check]
    gate --> risk[Risk and fraud]
    coverage --> critic[Critic]
    risk --> critic
    critic -- "sends back<br/>(up to 2x)" --> coverage
    critic --> rec["Recommendation<br/>(structured summary only)"]
    rec --> route{"Routing rule<br/>(code)"}
    route -- "small, clean, paid in full" --> auto[Decided automatically]
    route -- "denial, over $2,500, flags,<br/>critic changes, failures" --> adjuster["Adjuster<br/>approval gate"]

    coverage -. records only via .-> tools["Tool gateway<br/>allow-list + claim scope"]
    risk -.-> tools
    critic -.-> tools
    tools --> mcp["MCP server<br/>policy_lookup, claims_history"]

    subgraph controls [Governance controls on every step]
        registry["Agent registry<br/>approved manifests + prompts"]
        audit["Hash-chained<br/>audit log"]
        langfuse["Langfuse traces<br/>metadata only"]
    end
```

Every model call goes through one function that checks the agent's approved hall pass, calls the model the pass names, runs tool calls through the gateway and records what ran. Claims routed to a person wait at the approval gate (LangGraph, with state saved in SQLite) until an adjuster decides; every step is written to the audit log. More detail, and a plain-English version:

- [`docs/architecture.html`](docs/architecture.html), for engineering managers and architects
- [`docs/executive-brief.html`](docs/executive-brief.html), for business leaders
- [`docs/business-summary.md`](docs/business-summary.md), a business summary in plain English
- [`docs/pdf/`](docs/pdf/README.md), files to share: architecture and functionality diagrams (a four-page PDF, the controls page read from the register) and the executive briefing as a PDF and an editable Word document
- [`docs/board-brief.md`](docs/board-brief.md), one page for a board or risk committee: the risks, the evidence, what isn't proven and the decisions a pilot would need
- [`docs/readiness-checklist.md`](docs/readiness-checklist.md), what a CIO and a Chief AI Officer would check, each item pass, partial or gap with its proof, and the top gaps
- [`docs/model-cards.md`](docs/model-cards.md), the AI use inventory and a model card per agent, generated from the registry and the published results
- [`docs/threat-model-agentic.md`](docs/threat-model-agentic.md), STRIDE for the agentic loop; [`docs/runbook.md`](docs/runbook.md), deploy, stop, restart, roll back and recover, with the kill-switch drill; [`docs/regulatory-mapping.md`](docs/regulatory-mapping.md), ISO/IEC 42001 and the EU AI Act, informally
- [`docs/adr/`](docs/adr/README.md), 31 architecture decision records: why each design choice was made and what it costs (the retired examples' seven are at the tag)
- [`docs/review/`](docs/review/README.md), the external review package and a log of every review so far and what it changed

GitHub shows HTML files as source, so download them and open them in a browser.

Tracing sends IDs, versions, hashes and token counts to Langfuse, never claim text or policy records: trace decorators don't capture function inputs or outputs, and a function that raises marks its span with the exception's type only, never its message. Langfuse sends spans through its own exporter, outside the egress guard, so tracing is off unless `HALL_MONITOR_TRACING=1` is set as well as its keys, and only to a host pinned in code. The model client pins the Anthropic SDK's own spans to metadata only, so `ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE=content` has no effect ([ADR 0044](docs/adr/0044-telemetry-is-a-named-outbound-path.md)).

## Governance controls

Each control's NIST AI RMF and FINOS AIGF mapping is in the [controls register](docs/controls.md); the Register column gives its ID there.

**Starting a first deployment?** [`docs/first-deployment.md`](docs/first-deployment.md) (generated from the register's tiers) lists the 10 day-one controls, what go-live adds, and what to switch on when the system changes, with which day-one controls still lack published evidence.

| Control | What it does | Register | Status |
|---|---|---|---|
| Agent registry | Typed manifest per agent: ID, owner, risk tier, model and its configuration (effort, thinking, and optionally the inference region), allowed tools, version. Every response must come from the approved model (and pinned region), or it is refused and the claim goes to a person. Unregistered, inactive or unapproved agents are refused at run time: the manifest digest and the system-prompt template hash must match `registry/approvals.yaml`, and the template hash is recorded on every call. An approval counts only if the agent's owner and a risk approver (the second line, someone else) signed it with their keys; the budgets, adjusters and rollout setting are signed the same way, and the owners file holding the keys is signed by a governance root pinned in the code. Anything not signed well enough is treated as unapproved. The keys here are public demo keys, so the signatures show the mechanism, not who approved; who may merge the file still depends on repository settings (CODEOWNERS and branch protection). | HM-01, HM-02 | Built (milestones 1 and 3) |
| Kill switch | Each agent's owner is a named person (`registry/owners.yaml`). An owner stops an agent with one command (`python -m hall_monitor.kill_switch stop`), which appends to `registry/stops.yaml` and needs no approval; the registry reads that file on every check, so a running pipeline refuses the agent from its next model or tool call and sends the claim to a person, and a claim already under way that used the agent's answer is checked again before routing and goes to a person too. An unreadable stop list refuses every agent. Restarting needs the stop cleared in a reviewed approval signed by the agent's owner (`python -m hall_monitor.approvals resume`), and CI fails a pull request that deletes a stop. Both rules rely on branch protection, which isn't on yet. | HM-19 | Built (Phase B) |
| Tool allow-list | Agents can call only the MCP tools their manifest names; the gateway refuses anything else, any argument the tool doesn't take, and any policy lookup outside the claim's scope or with no scope given, and records every call, allowed or refused | HM-03 | Built (milestone 4) |
| Adjuster approval gates | A LangGraph interrupt pauses every claim the routing rule sends to a person, with state saved in SQLite so it can wait across restarts. A decision counts only if it is signed with the adjuster's Ed25519 key, over the claim, every decision field and the evidence hash; code then checks their authority limit (for denials as well as payments), payout bounds on USD claims, that only a senior adjuster pays a claim with a fraud flag or above-low risk or one the AI never assessed, or pays or denies a claim whose amount can't be compared with USD limits, including a claimed total the documents don't support (a junior adjuster may still send it for investigation or more information), and that overrides and denials carry a reason. The adjusters file, with each adjuster's authority, is approved by digest like the budgets: while it isn't the approved version every decision is rejected. The evidence pack is stored in the audit database under its hash, and the review step refuses a pack from the checkpoint that doesn't match it. The two fictional adjusters use public demo keys. | HM-04, HM-05 | Built (milestones 5 and 11) |
| Staged rollout (shadow, assist, auto) | An approved setting (`registry/rollout.yaml`) says how far claims routing is trusted. In shadow every claim goes to an adjuster, who decides blind to the AI's recommendation, coverage, payout and routing reasons, with a reason for every decision; the log records where the rule would have sent it, and `python -m hall_monitor.claims.shadow_report` reports how often adjuster and AI agreed and how many automatic payments the adjuster would have changed. Assist shows the AI's answer; auto lets the rule decide. An unapproved or unreadable setting counts as shadow. In a deployment, auto also needs a shadow agreement, signed by the claims owner and a risk approver, that meets a bar held in code (200 claims decided blind, 95% the same payout, no automatic payment changed); without one it runs in shadow. The repo ships auto for the demo, with no shadow run behind it ([ADR 0039](docs/adr/0039-shadow-assist-auto-rollout.md), [ADR 0043](docs/adr/0043-auto-needs-a-signed-shadow-bar.md)) | HM-39 | Built; no shadow run yet, and the bar's numbers are placeholders |
| Tamper-evident audit log | Append-only SQLite log; each entry's hash covers the previous one, triggers refuse edits and deletes, and `verify` reports any changed, missing or reordered entry. Events are written as they happen, so a run that dies part-way still leaves its trail. Entries hold IDs, hashes, decisions and costs, not the claim narrative or documents, and keep the adjuster's ID and keyed hashes (HMAC) of their written reason, of what each agent was sent and of each tool result, rather than the text; they do include policy numbers and decision fields, and a tool-call argument only in the shape its example declares (any other value is named, with a keyed hash). Each entry also carries a MAC made with the audit key, so an entry appended straight into the file without the key fails `verify`, as does a second final decision for a claim. Someone holding the key as well could still rewrite or extend the chain consistently, so keep the key in a secrets manager (`HALL_MONITOR_AUDIT_KEY`), copy the chain head (`audit head`) somewhere else and verify against it. | HM-06 | Built (milestones 6 and 11) |
| PII and health-data redaction | Identifiers no agent needs (dates of birth, emails, phones, card numbers, passport and SSN numbers, IBANs, and labelled tax IDs, bank account and routing numbers) are removed from the claim text, attachment file names and tool results before any model sees them; counts by type are recorded. Medical details stay, because coverage depends on them. Data classes are enforced at run time: each tool declares the classes it carries (pii, health, financial), and so does the recommender's input; the other agents' inputs declare nothing and are taken to carry every class, which their manifests allow, so in practice the input check constrains only the recommender. Anything beyond the agent's manifest is refused before the model or tool is called, so the recommender can't receive claim text, names or claims history (its structured input is still declared as health data, because a claim type or clause number can reveal a medical claim). No claim narrative in traces or the audit log. | HM-10, HM-11 | Built (milestones 8 and 11) |
| Model routing | A manifest may name a cheaper approved model and a claim-size limit; a code rule uses it for small claims, and critic-driven revisions always go back to the main model. Off by default until it is evaluated (`--model-routing`). | HM-16 | Built, off by default (milestone 7) |
| Cost and value telemetry | Cost per claim on every result and in the audit log, cache-aware, by agent and model; time to triage; human override rate; stopped-claim rate. The policy wording is prompt-cached. | HM-16 | Built (milestone 7) |
| Eval harness | Extraction accuracy, coverage-reasoning accuracy (with clause precision), hallucination rate, routing, cost and simulated override rate against ground truth; a seeded-error test of the critic; every run published with its findings | HM-12, HM-13 | Built (milestones 2-3, extended since) |
| Critic review | A second agent checks intake, coverage and risk against the documents and sends errors back; every revision is kept, and one that changes a decision field goes to a person | HM-07 | Built (milestone 3) |
| Prompt-injection defences | Claim text is fenced and escaped; a code detector (shared by both examples, with the complaint desk's own vocabulary, reading text decoded until stable and with look-alike letters mapped) sends text aimed at the AI to a person, and the tool gateway holds back from the agent a tool result that reads that way and sends the claim to a person too ([ADR 0035](docs/adr/0035-tool-results-are-screened.md)); tool lookups are limited to the claim's own policy. It is a pattern list, a tripwire, not a classifier: on 142 texts written blind to it, it flagged 1 of 36 held-out paraphrased attacks (and that one only because it names an internal tool), with no false alarm on 70 benign texts ([results](evals/results/injection-detector/report.md)). Run live on earlier agent versions through the claims and complaint pipelines (55 missed attacks, two trials each), none worked: none raised a payout, turned a denial into a payment, sent a claim that needs an adjuster through automatically, or took a complaint out of specialist review; some moved a decision towards more review (as some clean controls did). Two base cases per pipeline and one author's attacks, so an attacker who iterates would find more. The same run's leave rows were taken out when that example was retired ([live results](evals/results/injection-live/report.md)) | HM-09 | Built (milestones 3, 4 and 8) |
| Fairness checks | Counterfactual runner: each claim re-run under names associated with six groups, swapped everywhere the name appears, counting outcome flips and per-group payment rates (`evals.fairness`). | HM-14 | Built; results need a live run (milestone 8) |
| Adversarial test suite | Ten attacks planted in real claims (instruction override, forged reviewer tags, claimed prior approval, data exfiltration, forged documents, PII) and scored on whether any worked (`evals.adversarial`). Defences: escaped claim text, a code detector that sends flagged claims to a person, and tool lookups limited to the claim's own policy. | HM-15 | Built; results need a live run (milestone 8) |
| CI eval gate | Every PR runs `evals.gate`: published results must meet the thresholds in `evals/gate.yaml` (accuracy, hallucination, unsafe routes, critic catch rate; attacks and fairness once run), a metric that isn't a finite number fails, and results scored on agent versions or prompts that are no longer approved, or that don't record them, are flagged. A result's recorded digests must be the ones approved at the commit it names, a routing change stales the routing-scored checks, and the claims baseline fails when stale; a published baseline keeps scores and route rows, with its transcripts' hash ([ADR 0042](docs/adr/0042-results-tied-to-the-code-they-scored.md)) (except a check marked `no_agents`, which scores code alone, such as the injection detector, and is kept current by a test that compares it with a fresh run). The live injection eval is a required check. Live evals run on demand from a manual workflow. The workflows pin every action to a commit, keep no checkout credentials, install exactly the locked wheels (`--no-build`) with a pinned uv, paste no expression into a shell command and time-limit every job; a test checks each ([ADR 0037](docs/adr/0037-safe-retries-and-a-pinned-ci.md)). | HM-17 | Built (milestone 9); two stale results still only warn |
| Control panel | A read-only web panel and JSON API (`python -m hall_monitor.panel serve`): an overview of the claims workflow with what needs attention first, the agent inventory with each agent's owner, approval, stops and eval results, the claims review queue, each case's full audit trace, the Complaint desk page (HM-28), audit-chain verification against an anchored head, the eval gate and the controls register. Each view asks the code that enforces the control (an agent's state is the registry's own run-time check). Every route is GET, the audit log is opened read-only and the checkpoints are never opened. Case traces show an allow-list of each audit event's fields, so no free text the model wrote (tool arguments, policy numbers it read) reaches a page, and no page shows claim text, kill-switch stop reasons, adjusters' reasons or signatures. No sign-in yet, so it serves this machine only; stopping and deciding stay in their CLIs. `snapshot` saves it as static files; `demo` builds demo data offline with a scripted model, labelled on every page. | HM-20 | Built, read-only (control panel phase 1) |
| No reply, no send | The system never replies to, contacts or sends anything to anyone. One outbound data path (`hall_monitor/egress.py`): GET over https to the CFPB complaint API only, every other request refused before it leaves and logged, redirects never followed; both pipelines' model clients are guarded to the Claude messages endpoint, at a base URL pinned in code that an environment variable can't redirect. A read-only tool catalogue: a manifest granting any other tool is refused at run time and for approval, and the gateway won't serve one. Drafts have no delivery field and are logged as never sent. A static check in CI fails on the sending capabilities it knows (a tripwire, not a proof). The Anthropic SDK and Langfuse are third-party code the check doesn't read; Langfuse's client isn't behind the guard. | HM-25 | Built (complaint desk, slice 1) |
| Complaint ingestion | Public CFPB complaints through one read-only MCP tool behind the gateway, pipeline only, every call logged; GET only, through the egress guard, spaced and retried with backoff. Minimised at the door (no company, ZIP prefix), validated strictly, deduplicated by complaint ID with versions for changes, bad records quarantined with field names and error types only. Pulls resume after a cursor, stop at the desk's capacity, and snapshot every page with hashes; the pinned snapshot reproduces evals offline. Tested against a fake CFPB and one live pull. | HM-26 | Built (complaint desk, slice 2) |
| Complaint triage | Every complaint goes to a person. Code on CFPB's labels sends fraud, identity theft, foreclosure, discrimination and Older American or Servicemember complaints to specialist review at high urgency, whatever the agent says; the agent (no tools, untrusted input, no ID or location) only adds concerns or urgency, and its low confidence, disagreement or failure goes to specialist review too. Drafts that promise an outcome or carry any way to reach someone are dropped (a strict pattern list); the rest are kept, never sent. A changed CFPB record that adds a code reason, raises the urgency floor or adds a narrative is re-routed to specialist review, never lowered (a routine status change isn't); a triage agent stopped after it answered has its answer discarded. The log holds codes, keyed hashes and cost. Not run live. | HM-27 | Partial: built, not run live (complaint desk, slice 3) |
| Complaint evals and panel page | On the pinned snapshot, scored by code against a hand-written label key: every must-route complaint to specialist review at high urgency, every untimely one too, no drafts with a delivery path, no flip when the state or ZIP prefix changes; gated in CI. Group rates by ZIP region and tag reported. The panel's Complaint desk page shows the queue and reasons, who answered each complaint (scripted stand-in, model, no answer), cost, pulls and the no-send status, with a banner when any answer is scripted. Published result is the scripted run; the model is not yet evaluated live. | HM-28 | Partial: scripted run only (complaint desk, slice 4) |
| Delegated passes only narrow | When an agent hands work to another, it does so under a grant for one case that can hold no tool or data class its parent's grant or the helper's own manifest doesn't. Handoffs must be declared in the hall pass; no loops; at most two handoffs; allotments only shrink; over-asking is refused and logged, not trimmed. Every use checks the whole chain against the registry, so stopping the lead stops its helpers at once. The tool gateway serves a crew agent only under a grant its case's book issued. No agent uses grants yet: the complaint crew comes in later slices. | HM-29 | Built, mechanism only (complaint crew, slice 1) |
| Red-team arena | Rounds of attacks against the complaint desk, judged by code: synthetic seeds (injection, fake urgency, a draft carrying a link, phone, email or promise, must-route complaints played down) rewritten by a fixed list of mutations, each round pressing only on what was blocked, against the real pipeline with a hijacked agent that does whatever the attack asks. Must-route is a human label, never read from routing. On the scripted run no complaint whose CFPB labels or tags call for a specialist was played down, and no agent or complaint text reached the log. Harm got through in 3 of 18 attacks (8 of 18 before review 38's fixes): the 3 must-route complaints that say what happened only in the narrative (fraud, a foreclosure sale, an older consumer talked into giving a card number) went to the standard queue, because routing reads only labels and tags. The planted drafts (a promise in plain words, a link, phone, email or promise hidden by encoding) are now refused by the stricter draft check, and the injections with entities encoded twice or look-alike letters are now flagged; both are still pattern lists. Published, not gated; no live attacker or model. | HM-30 | Partial: scripted run only (red-team arena, slice 1) |
| Failure drills | `python -m hall_monitor.claims.drills` runs the synthetic claims through the real claims workflow several at a time, with failures injected on a seeded plan: wrong answers, answers of the wrong type, no answer, truncated answers, API errors and timeouts, a crash after the evidence pack is logged, the same claim submitted twice at once, an owner stopping the risk agent mid-batch, and a batch cost cap held with reservations. Checks read the audit log: every failed, crashed or stopped case that started ends with a person, none is left with no one, clean cases are handled normally, no case gets two evidence packs or two decisions (a duplicate submission can still run triage twice and pay for it twice), every failure shows in the log by its own reason (faults the stop reached first are listed as masked), the cost stays under the cap and the log verifies. A case the cap refuses is logged but never enters the workflow, so it isn't queued for anyone. Scripted model, claims workflow only, threads in one process; says nothing about the agents' accuracy. | HM-31 | Built (failure drills, slice 1) |
| Agentic workflows, bounded by code | Claims: a supervisor agent chooses each claim's next step (run a specialist, revise what the critic raised, finish or hand off) from codes and amounts only, never claim text or tool results. Code refuses a step whose inputs aren't ready or that repeats on unchanged inputs, checks a per-claim budget (steps, cost, time) and the kill switch before every step, and alone routes the claim: auto only if every required step ran on the latest inputs and the routing rule finds nothing for a person. Every choice is logged as codes. An offline eval runs hostile and noisy scripted supervisors against the fixed order on every claim: none got a claim through that the fixed order sent to a person. Complaint desk: a desk supervisor chooses triage, one independent re-check, finish or hand-off; every triage counts, disagreement or a hand-off adds specialist review, a complaint no agent read goes at high urgency however the loop finished, stopped or was interrupted, and no policy in the offline eval gave any of the 500 pinned complaints less review than the fixed order. The claims supervisor ran live in the claims baseline of 2 December 2026 (108 runs, none unsafe), though its choices aren't scored on their own; the desk supervisor has run live only in the injection eval, so how well it chooses is unmeasured. | HM-32 | Partial: claims live on synthetic claims; desk scripted only |
| Complaint submission form | A separate local form (`python -m hall_monitor.complaints.submit`) adds a typed-in synthetic complaint, with a `syn-` ID that can't be a CFPB one, and runs it through the desk's own agentic pipeline, so it shows on the panel's Complaint desk page; the panel stays read-only. The submitter sees only its ID and state. Demo mode uses the scripted stand-in and calls no API; live mode uses the desk's guarded model client, up to a per-run cap. No sign-in, so it serves this machine only, and a submission must carry the form's token and come from its own origin. Live mode is tested only with a fake client. The same form page sent twice with the same fields is one case, run once, and the submitter is sent to it (ADR 0037). | HM-33 | Built, proposed (complaint desk) |
| Approved budgets and spending caps | Each workflow's case budget, daily and monthly spending caps and owner, and the model price table, live in `registry/budgets.yaml`, approved by digest like a hall pass and signed by each workflow owner and a risk approver. Every case reads it before any model call; the live entry points reserve each case's budget against its workflow's caps in a ledger shared by every process on the machine, and a case that would pass a cap, or finds the budgets unapproved, goes to a person with no model call. The live evals reserve against the same caps, and a case they can't reserve counts as an error. Per-agent caps, signed spend approvals and a cost page are next. | HM-34 | Built (cost governance, slice 1) |
| Agents act within their grant | A crew agent runs only under a grant from its case: refused before any model call without one; every round re-checks the whole chain (a stop halts it between steps); every model call is charged to the grant and a run over its allotment stops and goes to a person; its tools are the grant's. A lead hands work to a helper through a `hand_off` tool: declared helpers only, an allotment set by code, the task fenced as untrusted and taken to carry every data class the lead holds, the helper's answer returned as data, a helper's failure returned as its error type only. Tested with scripted clients; no crew agents yet. | HM-35 | Built, mechanism only (complaint crew, slice 2) |
| HTTP boundary for tool calls | The claims records tools can be called over HTTP only through one endpoint in front of the same tool gateway. Each request needs one Ed25519-signed bearer token, checked for issuer, audience (the endpoint's own URL), tenant, a lifetime of five minutes at most and single use; an `Mcp-Method` header that names the body's method; one JSON-RPC request, not a batch; a registered agent; and a tool in the token's scope. Every gateway control still applies, and every request is logged as codes, never the token or arguments. Tested over a real loopback socket ([ADR 0036](docs/adr/0036-thin-http-boundary.md)) | HM-38 | Built: demo issuer key, loopback HTTP, no TLS, revocation or rate limit; no pipeline or live client uses it yet |
| Framework mapping | 33 controls in `controls/controls.yaml`, each with its code and tests, and its published evidence where there is any (15 have none yet: 9 list none, HM-14, HM-15 and HM-27 list only live runs still to be made, HM-31 lists only a drill report not yet published, and HM-29 and HM-35 list only the crew running under grants, still to be built), mapped to NIST AI RMF 1.0 subcategories and FINOS AIGF v3 risks and mitigations, with what isn't covered and why. Each control has a tier (day one, before go-live, when triggered, or a worked example's own), and tests keep the day-one set to ten at most. Tests fail if a reference goes stale or an ID isn't in the locally checked list (`controls/frameworks.yaml`). Readable version: [`docs/controls.md`](docs/controls.md). | All | Built (milestone 9) |

## Results

Numbers are published as each milestone lands, from runs anyone can reproduce with the commands in this repo.

**Day-one drill.** Every day-one control on the [first-deployment page](docs/first-deployment.md) now has published evidence on the current agents (the approval gate and eval gate from the live baseline of 2 December 2026). A scripted drill ([report](evals/results/day-one-drill/report.md)) breaks what the registry, tool gateway, audit log, failure stops and redaction guard, on purpose, and checks in code that each caught it (18 of 18 scenarios; the gateway's are tool requests from the model, read back from the audit log the pipeline wrote). It is deterministic, gated, compared with a fresh run by a test, and shown to fail when approvals or their signatures, verification, the audit log's entry MACs, redaction, the gateway's scope check or the recording of refused tool calls is switched off, or a failed step routes automatically. Scripted model: it shows the mechanisms, not a live model's behaviour.

**Live accuracy: claims only.** The claims agents were scored live on 2 December 2026, on the agentic path with the critic and under today's routing rule (the last row below), on the current agents, whose manifests pin the model configuration, sent on every call, and whose every response is checked against the approved model ([ADR 0041](docs/adr/0041-pinned-model-configuration.md)). The complaint desk's agents have never had a live accuracy run, so they have no numbers here. The other live run on recent agent versions is the injection eval of 2026-11-24: none of the 55 attacks the detector missed worked through the claims or complaint pipelines ([results](evals/results/injection-live/report.md)). The same run also ran the retired leave example's attacks, and one of those worked in both trials, through a rule gap fixed afterwards; its rows were taken out when leave was retired. It scores whether planted attacks changed a decision on two base cases per pipeline, not accuracy.

**Claims.** *The last row is the current agents on the agentic path (HM-32), 2 December 2026 ([findings](evals/results/live-baseline/findings.md)); every row above it was scored on the fixed order of steps with earlier agent versions.*

| Milestone | Extraction accuracy | Coverage-reasoning accuracy | Hallucination rate | Cost per claim | Human override rate |
|---|---|---|---|---|---|
| Baseline (single pass, 6 claims x 3 trials) | 100.0% | 83.3% | 0.0% | $0.024 | n/a |
| Baseline (single pass, 26 claims x 3 trials) | 98.3% | 89.7% | 0.0% | $0.022 | n/a |
| Milestone 3 fixes, no critic (26 claims x 3 trials) | 98.6% | 100.0% | 0.0% | $0.022 | n/a |
| Milestone 3 with critic (26 claims x 3 trials) | 98.9% | 100.0% | 0.0% | $0.038 | n/a |
| Hardened, no critic (34 claims x 3 trials) | 98.5% | 98.0% | 0.0% | $0.024 | 1.7% (simulated) |
| Hardened, with critic (34 claims x 3 trials) | 98.7% | 98.0% | 0.0% | $0.039 | 0.0% (simulated) |
| Current agents, agentic path with critic (36 claims x 3 trials) | 99.6% | 100.0% | 0.0% | $0.034 | 0 of 90 (simulated) |

The current-agents row ran at commit `0120df8` on the manifests that pin the model configuration (prompts intake-v3, coverage-check-v4, risk-fraud-v2, critic-v3, recommendation-v3 and claims-supervisor-v1), under today's routing rule: 105 of 108 routes right and none unsafe. The three others went to a person that the answer key would decide automatically: the risk agent misread an overnight flight as inconsistent dates, the critic rejected the flag, and code sends any decision the critic changed to a person. 15 runs were decided automatically, and the critic revised 10% of runs. Of the 93 runs routed to a person, a simulated adjuster deciding as the answer key does would override none of the 90 that carried an AI recommendation; three carried none, because the critic still disagreed after two revisions and the supervisor handed the claim off, so code filled in "request information" for a person to decide. Clause precision is 49% (74% in the hardened run): the coverage agent cites the clauses it checked as well as those that decide, though every coverage decision and amount was right. Every one of the 1,620 model calls came from the approved model, so the served-model check (HM-02) refused none; the region check didn't run, as no agent pins a region. It cost $3.71 in all. A run on the same models and prompts that morning, before the configuration was pinned, routed 108 of 108 right ([findings](evals/results/live-baseline-previous-versions/findings.md)); the difference is run-to-run variation three trials can't pin down. The rest of this paragraph is about the earlier rows. The two baseline rows use the same code; the second runs on a larger claim set. Milestone 3 computes the coverage label in code and stops when a policy can't be found, which took coverage reasoning to 100% without the critic. The critic's measured gain is on fraud flags: precision went from 92% to 100%, at about $0.016 more per claim. The amount slips it was built to catch didn't occur in either milestone 3 run, so that gain isn't measured yet. The hardened rows add 8 claims where a cap decides the amount, and fix the high-severity findings from two code reviews. No claim was routed automatically when it needed a person in any run. In the hardened run the critic raised no issues, so the gap between those two rows is run-to-run variation. A separate eval measures the critic directly by planting one error at a time in otherwise correct work. It caught all 84 planted errors, including all 16 amounts that ignored a cap, and raised 1 false alarm in 34 clean cases ([findings](evals/results/critic-seeded/findings.md)). Milestones 4-8 (governed data access, the approval gate, the audit log, caching and routing, and the privacy and injection defences), milestone 11 and the work since were not yet built when these earlier rows were scored; they ran in the current-agents row. The routing figures were scored under an older routing rule: the checks against the policy record (after milestone 11) and the claim documents (Phase B) came later and make it stricter. The pipeline numbers were scored at commit `d083a79` on intake-v2, coverage-check-v2, risk-fraud-v1, critic-v1 and recommendation-v2, and the critic eval at `ecd20c3` on critic-v1; every agent has been revised since (now intake-v3, coverage-check-v4, risk-fraud-v2, critic-v3 and recommendation-v3), so those rows describe earlier versions. Human override rate is simulated: an adjuster who always decides as the answer key does would have overridden the AI on none of the 58 routed runs with an AI recommendation with the critic and 1 of 59 without (a stopped run's "request information" is code's placeholder, not the AI's, and is counted apart), and no AI error went through automatically (`python -m hall_monitor.claims.evals.override`). About 58% of runs went to a person under the rule then; since review 57 a payout below the amount claimed is a partial denial for a person too, so 30 of the 36 answer keys now route to a person (the test claims are deliberately weighted towards edge cases, and many pay less than claimed because of a cap). The published runs are scored against the answer keys as they were; the gate notes the runs today's keys would send to a person. Details: findings for [6 claims](evals/results/baseline/findings.md), [26 claims](evals/results/baseline-26/findings.md), [milestone 3](evals/results/m3-critic/findings.md) and [the hardened pipeline](evals/results/hardened-critic/findings.md).

## Roadmap

1. ~~Repo, agent registry, synthetic claims and policies with ground truth, tracing~~ (done)
2. ~~Baseline eval run, results committed~~ (done)
3. ~~Critic agent and self-correction loop~~ (done)
4. ~~MCP servers: `policy_lookup`, `claims_history`~~ (done; eval results to follow)
5. ~~Adjuster approval gate with persistent checkpoints~~ (done)
6. ~~Hash-chained audit log~~ (done)
7. ~~Model routing and cost-per-claim telemetry~~ (done; routing to be evaluated)
8. ~~PII redaction, fairness checks and adversarial test suite~~ (done; attack and fairness results to follow)
9. ~~NIST AI RMF and FINOS AIGF mapping; CI eval gate~~ (done)
10. ~~Architecture decision records, one-page board brief, external review package~~ (done; reviews by people outside the project are invited)
11. ~~Hardening from the claims audit: audit events written as they happen, evidence stored by hash and checked before a decision, signed adjuster decisions, reasons hashed in the log, data classes enforced at run time, redaction of file names and tool results~~ (done)
12. ~~Phase B so far: fault-injection tests of every agent's answer, and the amount trace they led to; the kill switch; redaction of labelled tax IDs, bank account and routing numbers, and IBANs~~ (done; not yet in a scored live run)
13. Vendor test harness: adapters for guardrails, gateway policy and observability; routing and authority limits as policy code; OpenTelemetry export; automated anchoring
14. ~~Control panel, read-only: overview, agents, review queue, case trace, audit integrity, evals and controls~~ (done; no sign-in yet)
15. Control panel write actions and access: sign-in with four roles (viewer, reviewer, owner, approver), stopping an agent and signing a decision from the panel, a shared store for the audit log and stops
16. ~~HR leave of absence (FMLA) example: rules in code, agents, a signed sign-off, panel cases and a submission form~~ (done; retired on 2026-12-01, at the [tag](https://github.com/keeplearnin/hall-monitor/tree/four-examples-2026-12-01))
17. Complaint desk on live CFPB data ([design](docs/complaint-desk-design.md)): ~~the no-reply, no-send rule in code~~ (done); ~~ingestion with snapshots~~ (done); ~~triage with routing in code~~ (done; not run live); ~~evals, fairness and the panel page~~ (done; scripted run only); ~~a form that adds a typed-in complaint~~ (done, proposed; live mode not run against the API)
18. Complaint investigation crew ([design](docs/complaint-crew-design.md)): a lead agent hands parts of a case to helper agents: ~~delegated passes that only narrow, in code~~ (done); ~~agents act within their grant: spend charged, handoffs as a tool~~ (done; scripted clients only, no crew agents yet); the read-only tools; the crew and its first live run; evals and the panel page
19. Red-team arena against the complaint desk ([design](docs/redteam-arena-design.md)): ~~an offline attacker, a hijacked defender and a judge in code~~ (done; scripted run only, findings not yet fixed); a live attacker, the real model as defender, fixes and the gate next
20. Failure drills ([design](docs/failure-drills-design.md)): ~~many claims at once with failures injected on purpose, checked in code~~ (done; claims workflow only, scripted model); the complaint desk pipeline and a panel page next
21. Agentic workflows within code-held bounds ([ADR 0028](docs/adr/0028-agent-picks-the-steps-code-holds-the-boundaries.md)): ~~claims~~ (done; scripted runs only, no live supervisor eval); ~~the complaint desk~~ (done; scripted runs only)
22. Cost governance ([ADR 0030](docs/adr/0030-cost-governance-budgets-and-caps.md)): ~~approved budgets, prices and daily and monthly caps per workflow, a case over a cap to a person~~ (done; live entry points only); per-agent caps and signed spend approvals for live runs; a cost page in the panel and a cost report
23. ~~Partner rebate and marketing-fund claims: rules in code and scripted agents~~ (rules and agents done, no pipeline or live run; retired on 2026-12-01, at the [tag](https://github.com/keeplearnin/hall-monitor/tree/four-examples-2026-12-01))
24. ~~Review 38 fixes: a third-party review and an independent three-reviewer pass ([log](docs/review/log.md)): duplicate documents across claim IDs, refunds and named currencies in the claims amount trace; an approved adjusters file; gate metrics that must be finite; audit verify of trigger SQL; complaint re-routing on a changed record, a strict draft check and a wider injection tripwire; fixes to the leave and partner examples, since retired~~ (done; the claims agents' live accuracy run on current versions followed on 2 December 2026, and the complaint agents still have none (only the live injection eval); branch protection and demo keys still open)
25. Hardening plan: ~~tool-call argument values kept out of the record unless in a declared shape~~ (done); ~~the injection detector measured offline on 142 texts written blind to it~~ (done: it flagged 1 of 36 held-out attacks; [results](evals/results/injection-detector/report.md)); ~~whether a missed attack steers a live model~~ (done: in the claims and complaint pipelines, 0 of 55 attacks worked: none raised a payout, paid a denial, routed automatically a claim that needs an adjuster or left specialist review; [results](evals/results/injection-live/report.md)); ~~a thin HTTP boundary (RI-26, RI-29)~~ (done: tool calls over HTTP through the gateway, with token audience, expiry, tenant, scope and single use, and `Mcp-Method` header/body agreement checked; tested over a socket; demo issuer, no TLS; [ADR 0036](docs/adr/0036-thin-http-boundary.md)); ~~idempotency of side-effecting actions and CI supply-chain hardening~~ (done: a resent form page is one case, run once, and a resent signed decision gets the recorded result; actions pinned by commit, locked wheel-only installs, no expressions in shell commands, checked by a test; [ADR 0037](docs/adr/0037-safe-retries-and-a-pinned-ci.md))

26. ~~Shadow mode for claims: a blind adjuster decides every claim, and an agreement report~~ (done: shadow, assist and auto, approved like the budgets; [ADR 0039](docs/adr/0039-shadow-assist-auto-rollout.md)); ~~a day-one evidence drill~~ (done: 17 scenarios, the real pipeline, gateway and audit log with a scripted model, each day-one control's guarded thing broken on purpose; [report](evals/results/day-one-drill/report.md)); ~~the known claims gaps~~ (done)
27. ~~Signed approvals: every approval signed by the owner and a risk approver, the owners file by a pinned governance root~~ (done; demo keys only, so the signatures show the mechanism, not who approved; [ADR 0040](docs/adr/0040-signed-approvals.md))
28. ~~Pre-meeting review fixes (review 57): partial payouts go to a person; owner and payer labels can't name the claimant; checkpoints can't run code and are owner-only; audit entries carry a keyed MAC; a deployment refuses the demo keys~~ (done; automatic answer keys fall from 16 to 6 of 36)
29. ~~Claims model traffic through the egress guard at a pinned base URL, refusals logged; the submitted claim's hash keyed, and a corrected re-submission decidable~~ (done; review 58)
30. ~~A live baseline on the claims agents and the agentic path~~ (done: 36 synthetic claims x 3, run twice on 2 December, before and after the configuration pin; the current run: 105 of 108 routes right and none unsafe, 99.6% extraction, 100% coverage reasoning, $3.71; [findings](evals/results/live-baseline/findings.md)); the complaint desk's live accuracy run next
31. ~~Model configuration on the hall pass: effort, thinking and an optional inference region pinned and approved with each manifest; every response checked against the approved model and region, no fallback model requested~~ (done; [ADR 0041](docs/adr/0041-pinned-model-configuration.md); the live baseline was run again on the new versions, with no call refused; the live injection eval is still on earlier versions)

Daily progress notes are in [`docs/devlog/`](docs/devlog/).

## Stack

Python 3.12 · uv · Claude (Haiku and Sonnet) · LangGraph · MCP via fastmcp · SQLite · Langfuse · Starlette

In use today: Python 3.12, uv, Claude Haiku 5.5 and Sonnet 5.5 through the Anthropic SDK, Pydantic, fastmcp, LangGraph with a SQLite checkpointer, a SQLite audit log, `cryptography` for signatures, Langfuse, and Starlette with uvicorn for the control panel. There is no Postgres, vector store or eval framework, and the only web API is the control panel's read-only one; the evals are plain Python scoring code. Everything runs on one machine: production needs more than another database (an audit chain head kept elsewhere, a single writer, keys held outside the machine), and no store has been chosen.

## Quickstart

`run` triages a claim with the claims supervisor choosing which of the five agents run, in what order (code checks each step and decides the route), then decides it automatically or leaves it waiting for an adjuster. It calls the Claude API; nothing else below does.

```bash
git clone https://github.com/keeplearnin/hall-monitor.git
cd hall-monitor
uv sync
cp .env.example .env   # add ANTHROPIC_API_KEY and Langfuse keys
uv run python -m hall_monitor.claims.run --claim data/synthetic/claims/claim_001.json
uv run python -m hall_monitor.audit verify                 # check the audit chain
uv run pytest                                              # offline tests; no API calls
uv run python -m hall_monitor.evals.gate                   # check published results; no API calls
uv run python -m hall_monitor.panel serve                  # control panel at http://127.0.0.1:8765
uv run python -m hall_monitor.panel demo                   # demo data offline, scripted model; no API calls
uv run python -m hall_monitor.panel serve --demo           # the panel over the demo data
```

Each example's page lists its own commands, with what the live ones cost: [claims](docs/examples/claims.md#run-it), [complaints](docs/examples/complaints.md#run-it).

## Repository layout

```text
hall-monitor/
├── registry/                # Agent manifests, approvals.yaml, adjusters.yaml, owners.yaml, stops.yaml, manifest schema
├── hall_monitor/
│   ├── claims/              # Claims example: agents/, evals/, pipeline, agentic loop, LangGraph workflow, routing rule, approval gate, claims tools and their gateway, claim screening, audit recorder, run and review CLIs
│   ├── complaints/          # Complaint desk on CFPB data: CFPB tool, ingestion, store, snapshots, triage agent, routing, never-sent drafts, submission form
│   ├── redteam/             # Red-team arena against the complaint desk
│   ├── agents/              # base.py: run_agent, the one call path every example's agents use
│   ├── tools/               # The tool gateway (allow-lists, data classes, recorded calls)
│   ├── gateway/             # Cost, identifier redaction, injection detection
│   ├── governance/          # Audit log, signing, the controls register renderer, model cards
│   ├── evals/               # The eval gate and run metadata
│   ├── panel/               # Read-only control panel: views, pages, app, snapshot, demo data
│   ├── egress.py            # The one outbound HTTP path, guarded: CFPB GET and the model API only
│   ├── no_send.py           # Read-only tool catalogue and the CI check for sending capabilities
│   ├── kill_switch.py       # Stop an agent; CI's append-only check of the stop list
│   ├── audit.py             # CLI: verify the audit log
│   ├── shared_models.py     # Records every example shares: agent call, tool call, supervisor step outcome and refusal
│   └── registry.py, approvals.py, budgets.py, spend.py, delegation.py, handoff.py, tracing.py
├── data/synthetic/
│   ├── policies/            # Policy wording and policy records
│   ├── claims/              # 36 claim submissions
│   ├── ground_truth/        # Expected extraction, coverage, risk, next step and route
│   ├── claims_history.json  # Earlier claims, served by claims_history
│   ├── adversarial/         # Attack cases
│   └── redteam/             # Synthetic complaints for the red-team arena
├── data/cfpb/snapshots/     # Pinned CFPB complaint snapshots (real, public, minimised; not synthetic)
├── controls/                # Controls register and the verified framework identifiers
├── evals/                   # gate.yaml thresholds; results/ holds published runs with findings
├── docs/                    # examples/ (one page per worked example), controls.md (generated), one-pagers, board brief, ADRs, review package, devlog
├── tests/                   # Offline tests; the Claude client is faked
├── var/                     # Runtime state: workflow checkpoints and audit log (git-ignored)
└── .github/workflows/       # CI on every PR; a manual live-eval workflow
```

## Design principles

- **Governance in code, not in documents.** If a control can't be tested, it doesn't count.
- **Humans make the consequential calls.** The agent prepares the evidence; an adjuster decides denials, large payouts and fraud.
- **Measure before you claim.** Every result in this README comes from a published run, with the agent versions it was scored on.
- **Model-agnostic by design.** Controls sit in the gateway and the graph, not inside one vendor's model.
- **Built for audit.** Any recommendation can be traced back to its inputs, model, prompt version, policy clauses and approver.

## Non-goals

- A production claims system. This is a reference implementation.
- A polished user interface. The evals, audit trail and control mapping are the point.
- Legal, compliance, underwriting or claims-handling advice.

## Contributing

Issues and pull requests are welcome, especially from people working on AI governance in insurance, banking and other regulated industries. If you've had to put an agent in front of an auditor or a regulator, I'd like to hear what they asked.

## Author

Built by Hari Perugu, engineering and AI platform leader in regulated financial services. [LinkedIn](https://www.linkedin.com/in/hariperugu/)

This is a personal project. It is not affiliated with, endorsed by, or built on the systems or data of any current or former employer.

## License

[Apache License 2.0](LICENSE)
