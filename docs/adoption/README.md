# Start here: version 0.1 in an afternoon

This is the packet for a team that wants to know whether hall-monitor can govern one of its
agents. Three pages, read in this order, cover what version 0.1 does, what it doesn't, and what
the independent verifier shows about your agent. The rest of this repository is the project's
working record (the worked examples, every control and decision, every review) and you don't
need it to adopt 0.1.

| Read | What you learn | Time |
|---|---|---|
| 1. [Quickstart](quickstart.md) | Put one agent of yours under governance: a signed approval before it runs, a stop that blocks its next run, an audit log you can verify. Offline, no API key. | Its commands ran in under a minute on a fresh machine; your reading and writing time isn't measured yet ([timing record](timing.md)) |
| 2. [Not covered in 0.1](api.md#not-covered-in-01) | The gaps, stated plainly: tools are your code (hall-monitor checks their names and definitions, not what they do), no spending caps or tracing, one live provider, `carries` declared by your code, demo keys, and the rest | 10 minutes |
| 3. [The verifier's limits](https://github.com/keeplearnin/bounded-autonomy-verifier/blob/main/README.md#limits) | What a PASS from the separate verifier shows about your agent, and what it doesn't: it checks a copy with demo keys, not your deployment, and can't see whether every model call goes through `run` | 5 minutes |

The reading times for pages 2 and 3 are estimates, not measurements.

## Checking your agent from outside

The [verifier](https://github.com/keeplearnin/bounded-autonomy-verifier) is kept apart from
hall-monitor and imports nothing from it. Step 8 of the quickstart points it at your
`hall-monitor.yaml`: `python -m verifier.adopt` attacks your agent's controls on a throwaway copy
(changed instructions, an owner-only approval, a stop, a deleted stop, an edited audit entry) and
reports PASS, FAIL, ERROR or NOT_COVERED for each. Against the quickstart's agent it took 52
seconds in the first timed run and 86 in the second, and passed all five both times
([timing record](timing.md)). Every change to the verifier's `main`
asks the same questions of hall-monitor's own example agent, and attacks the claims worked example
and vigilant-engine, and so does its scheduled daily run.

## If you want more

- [The full API page](api.md): every public name, what `run` guarantees, what is recorded.
- [The demo, scene by scene](demo.md).
- [ADR 0048](../adr/0048-adoption-interface-is-the-core-contract.md): why this interface is the
  contract a later shared core has to keep.
