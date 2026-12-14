# hall-monitor: business summary

*Updated 2 December 2026: two worked examples (claims, and a complaint desk on real public data),
AI that chooses its own steps, and approved spending limits. Plain English.*

## The problem

Insurers and banks want AI to speed up work like claims handling, but a regulator will ask:

- What was the AI allowed to do?
- Who approved it?
- What records did it look at, and what happened to personal data?
- Who made the final decision?
- Can you prove all of that six months from now?

Today those answers usually sit in policy documents. hall-monitor puts them into software, so the
rules are enforced rather than just written down.

## What it does

A customer's travel-insurance claim goes through five AI steps:

1. **Read** the claim and its documents.
2. **Check** it against the policy.
3. **Look for fraud signs**, including the customer's earlier claims.
4. **Double-check** the work. A second AI compares the others' work with the documents and sends
   mistakes back.
5. **Recommend** a next step: pay, ask for information, investigate or deny.

A sixth AI, the supervisor, chooses which of these steps runs next and when to send work back or
hand the claim to a person. It never reads the claim and can't approve one: code checks every
step it chooses, stops a claim that runs over its budget, and sends the claim to a person unless
every step above ran and passed the checks. So two runs of the same claim may take different
paths, but only code decides the outcome. The published accuracy figures come from the older
fixed order of steps; the supervisor hasn't been measured on the live model yet.

Every AI step needs a **hall pass**: an approved permit that names its owner, its risk level, the AI
model it may use and the records it may look up. A changed permit, or changed core instructions, is
refused until a new approval is committed (not yet covered: the policy wording the AI reads, the descriptions of its look-ups and the text that sends a correction back). Who may commit that approval is set by repository
controls, which aren't switched on yet. The AI can see policy records and claims
history only through an approved, logged channel, and only for the claim in front of it. Claims
history is matched by the insured's name, so two customers with the same name would share it.

Each AI step's owner is a named person who can stop it with one command, without waiting for
an approval. The stop applies from its very next step, and any claim that used its work and
hasn't yet reached the routing rule goes to a person. A claim already routed for automatic
handling finishes without being checked again. Turning it
back on needs an approval, like any other change.

Before any AI sees a claim's text, software removes identifiers it doesn't need (dates of birth, card,
passport and phone numbers, labelled tax ID and bank account numbers, emails) and flags any text that tries to instruct the AI.

The AI never decides on its own. A rule written in ordinary software (not AI) sends a claim to a
human adjuster if any of these apply:

- it would be denied
- it pays more than $2,500
- it has any fraud flag, from the AI or from the software's own checks (a policy bought days
  before the incident, a late claim, a receipt filed twice)
- it pays more than the policy's limits allow, as the software works them out from the schedule
  of benefits
- the double-check changed the answer
- the claim contains text aimed at the AI
- anything went wrong

The claim then waits for an adjuster, who must have the authority for the amount. Their decision is
recorded with the exact evidence they saw. Only small, clean claims paid in full are handled automatically; paying less than was claimed is a partial denial, which a person makes.

Each claim's AI steps and decision go into a **tamper-evident record**: which AI ran, under which approved permit and
instructions, which records it looked up, every correction, the decision, who made it, and what it
cost. Changing or deleting anything in that record shows up when it is checked. Someone who can
write to the file could rewrite the whole record consistently; that is caught only by comparing it
with a copy of its latest fingerprint kept somewhere else.

Every control is mapped to the NIST AI Risk Management Framework and the FINOS AI Governance
Framework, with what isn't covered and why ([controls](controls.md)). Every proposed change is
checked automatically, including a quality gate on the published test results, and the check
fails if they fall short. A failed check doesn't yet stop the change being merged: that needs
repository controls that aren't switched on.

## The same controls on a second kind of work

The claims example was built first. A second shows the controls aren't specific to insurance:

- **A complaint desk on real public data.** A simulated company's desk reads real complaints
  from the US Consumer Financial Protection Bureau's public database. Every complaint goes to a
  person; software sends fraud, identity theft, foreclosure, discrimination and complaints from
  older Americans or service members to specialists at high urgency, whatever the AI says. **The
  desk is built never to reply to or contact anyone**: one allow-listed outbound path, no
  sending tools and drafts with no address, and an automated check that fails if an ordinary
  way to send is added (a deliberately hidden one would need review to catch).

The desk has a small local form for adding a complaint by hand (marked proposed, waiting for the
owner's confirmation of its scope).

Two more examples, HR leave requests and partner marketing-fund claims, were built and then
retired on 1 December 2026. For a first design partner, depth on claims matters more than
breadth; the complaint desk stays because it runs on real public data and matters to banks.
Their code, data and results are kept at the
[`four-examples-2026-12-01`](https://github.com/keeplearnin/hall-monitor/tree/four-examples-2026-12-01)
tag.

## AI that chooses its own steps, inside limits set in code

In both examples a supervising AI now chooses the next step: run a check again, ask for a
second opinion, or hand the case to a person. It sees only codes and amounts, never the
customer's text, so planted text can't reach it directly (the codes and amounts come from an AI
that read the text, and code checks them). Software checks every choice, stops a case that
runs over its budget or whose AI has been stopped, and alone decides where the case goes. The
supervisor can add review, never remove it: in offline tests with hostile and broken supervisors
on every test case, no claim went through automatically that the fixed order sent to a person,
and no complaint got less review. **The claims supervisor has run live** on synthetic claims (every claim routed correctly), but
how often it hands work to people isn't measured on its own, and **the complaint desk's hasn't
run live** for accuracy. Before that, both ran on the live AI only in the attack test below.

## Approved spending limits

What the AI may spend is now approved like its permits. One file sets, for each kind of work, a
budget per case and a cap per day and per month, with a named owner, along with the prices every
cost is worked out from. Changing it needs a recorded approval; an unapproved change stops all AI
work until it is approved. Before a live case starts, its budget is set aside against the day's and
the month's caps; a case that would go over is sent to a person without any AI call. Starting
caps are a demo setting (for claims, $0.25 a case, $5 a day, $50 a month), not tuned on live
use. Caps per AI step, a sign-off before any expensive live run, and a page showing spend
against the caps come next.

## Tested under pressure

- **Attacks.** An automated attacker ran 18 attacks, each in several disguises, on the complaint desk, with the AI
  assumed fully taken over. Harm got through in 3 (8 before the fixes): complaints whose
  seriousness shows only in the free text aren't escalated, because the rules read only the
  complaint's labels. The planted drafts with hidden links or promises are now dropped, and the
  disguised instructions are now caught, though both checks are lists of patterns.
- **Many cases at once, with failures injected on purpose.** Outages, timeouts, wrong answers,
  crashes and duplicate submissions across every synthetic claim, run several at a time (the
  default drill: 72 runs, 8 at a time; no report published yet): every failed, crashed or
  stopped case that started ended with a person.
- **Attacks on the live AI.** 55 written attacks that the pattern check missed were run through
  the claims and complaint workflows on earlier versions of the AI steps, twice each. None worked: none raised
  a payout, turned a denial into a payment, let a claim through that needed a person or took a
  complaint out of specialist review. Some sent a case to more review, as some clean cases did.
  Two base cases per workflow, and one author's attacks. The same run also tested the retired
  leave example, where one attack worked through a rule gap fixed afterwards; those results were
  taken out when leave was retired.
- **The stop button.** In simulated trials on both examples, an AI stopped by its owner made no
  further call, and nothing went through without review.
- **A readiness check** of the kind a CIO or Chief AI Officer would run: 44 items, 13 pass, 20
  partial and 11 gaps, each linked to its evidence ([readiness checklist](readiness-checklist.md)).

## What we've measured

All claims, policies and people are fictional, and one person wrote both the claims and the answer
keys. Treat these as early signals, not proven rates.

On the AI steps as they were on 2 December 2026 (36 claims, each run 3 times, the AI choosing its
own steps within code's limits; two AI steps and the routing have changed since and haven't been
scored live, and a run of the first changed version fell short of the accuracy bar on how it
explains coverage, though every payout was right):

- **No claim that needed a person went through automatically.** 107 of 108 runs routed as the
  answer keys say (scored again on the stricter routing rule, which checks the policy's limits
  itself); the other went to a person for review it didn't need, because the double-check
  changed a fraud flag and any changed decision goes to a person. Only
  small, clean claims paid in full were decided automatically (6 of the 36).
- **Every coverage decision was right**: outcome, amount and every deciding policy rule cited,
  though the AI cites about twice as many rules as decide the outcome.
- **99.7% of extracted facts were right**; the misses were empty incident locations, which
  don't affect the payout.
- **No invented facts** in what the AI extracted and cited: every value and policy rule traced
  back to a source. Its written reasoning isn't checked this way.
- **About 4 cents and 30 seconds of AI time per claim**, $3.88 for the whole run.
- **Every AI call came from the approved model**, checked on each of the 1,656 calls.
- **A simulated adjuster deciding as the answer key does would have overridden none of the AI's
  recommendations** on the 91 runs sent to a person, every one of which had one.
- **The double-check caught 84 of 84 deliberately planted mistakes**, with 1 false alarm in 34
  clean claims, on an earlier version of it.

Earlier runs (3 November 2026, earlier AI versions and a looser routing rule) gave similar
results on 34 claims: none of 204 runs that needed a person went through automatically. The
complaint desk's AI steps have no accuracy run yet; their only live run is the attack test above.
New attack and fairness tests haven't been run live either.

What went wrong along the way is published too. One example: an early version said "capped at
$3,000" and then paid $3,640. The double-check now exists to catch exactly that, and in tests it
always did.

## What's next

The four-week plan to 10 January 2027 is in [`ROADMAP.md`](../ROADMAP.md): the eleven properties of the Bounded Autonomy Standard shown
to hold across hall-monitor and its sister project for AI-written software, one shared governance
core, and an independent test suite that tries to break each control. Claims and complaints stay
as worked examples to test against.

| Deferred until after 10 January | Why |
|---|---|
| Live results: a scored run of the current AI steps, the attack tests and the fairness test | Each is a paid model run; none is planned in this period |
| A team of AIs on one complaint | A new workload feature; the rules it would run under are built |
| Escalating complaints whose seriousness shows only in the free text | Needs a live model to measure |
| External review | Still invited; the package is ready ([review](review/README.md)) |

## The ask

hall-monitor is a reference implementation, not a production system. It shows how AI governance
can be built, tested and evidenced. Feedback is welcome, especially from anyone who has had to put
an AI system in front of an auditor or a regulator.

One-page versions: [executive brief](executive-brief.html) for business leaders,
[board brief](board-brief.md) for a board or risk committee, and
[architecture](architecture.html) for engineering managers and architects. Why each design choice
was made: [decision records](adr/README.md).
