# Start here: version 0.1 in an afternoon

This is the packet for a team that wants to know whether hall-monitor can govern one of its
agents. Three pages, read in this order, cover what version 0.1 does, what it doesn't, and what
the independent verifier does and doesn't check. The rest of this repository is the project's
working record (the worked examples, every control and decision, every review) and you don't
need it to adopt 0.1.

| Read | What you learn | Time |
|---|---|---|
| 1. [Quickstart](quickstart.md) | Put one agent of yours under governance: a signed approval before it runs, a stop that blocks its next run, an audit log you can verify. Offline, no API key. | Its commands ran in under a minute on a fresh machine; your reading and writing time isn't measured yet ([timing record](timing.md)) |
| 2. [Not covered in 0.1](api.md#not-covered-in-01) | The gaps, stated plainly: model calls only (no tools), one live provider, `carries` declared by your code, demo keys, and the rest | 10 minutes |
| 3. [The verifier's limits](https://github.com/keeplearnin/bounded-autonomy-verifier/blob/main/README.md#limits), and [what it checks today](#what-the-verifier-checks-today) below | What the separate verifier repository can show, and what it can't: it doesn't drive your agent yet | 5 minutes |

The reading times for pages 2 and 3 are estimates, not measurements.

## What the verifier checks today

The [verifier](https://github.com/keeplearnin/bounded-autonomy-verifier) attacks the project's
own examples (hall-monitor's claims triage, and vigilant-engine), each with its own
configuration, from outside, and reports each control as
PASS, FAIL, ERROR or NOT_COVERED. It does not yet drive an agent you registered with the
quickstart: there is no command that points it at your `hall-monitor.yaml`. Until that exists,
the quickstart's own `status`, `stop` and `verify-audit` commands are how you check your agent.

## If you want more

- [The full API page](api.md): every public name, what `run` guarantees, what is recorded.
- [The demo, scene by scene](demo.md).
- [ADR 0048](../adr/0048-adoption-interface-is-the-core-contract.md): why this interface is the
  contract a later shared core has to keep.
