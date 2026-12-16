"""Record what is approved, and sign it (HM-01).

    uv run python -m hall_monitor.approvals                        # record: write the content
    uv run python -m hall_monitor.approvals sign --as own-301 --demo     # sign as one person
    uv run python -m hall_monitor.approvals sign --as risk-101 --key PEM # (a real key: a PEM file)
    uv run python -m hall_monitor.approvals resume STOP_ID --as own-301 --demo  # restart an agent
    uv run python -m hall_monitor.approvals sign-owners --demo     # the root signs owners.yaml
    uv run python -m hall_monitor.approvals verify                 # what isn't signed well enough

Writes registry/approvals.yaml. Recording writes what the current manifests, prompts, budgets,
adjusters and rollout setting are, and keeps the signatures of anything unchanged; a changed
item loses its signatures and counts as not approved until the right people sign it
(governance/approval_signing.py says who: the owner and a risk approver, wherever a change could
loosen a control, except a restart, which the owner signs alone). `sign` refuses unless
approvals.yaml records the files as they are; it adds one person's signature to everything
theirs is still needed on. The registry refuses an agent whose approval isn't signed, and a test
fails if a manifest or prompt changes and this file isn't regenerated. A prompt change also
needs a new PROMPT_VERSION (and a manifest change a new version): a review rule, not checked by
a test. Stops already cleared are kept; `resume` clears one more with the agent owner's
signature.

--demo signs with a fictional person's demo key, derived from a public seed: allowed only for
people owners.yaml marks demo_key: true.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from types import ModuleType

import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from hall_monitor import strict_yaml
from hall_monitor.agents.base import (
    RENDERING_UNAVAILABLE,
    output_schema_sha256,
    tool_definition_sha256,
)
from hall_monitor.budgets import load_budgets
from hall_monitor.claims.agents import (
    coverage_check,
    critic,
    intake,
    recommendation,
    risk_fraud,
    supervisor,
)
from hall_monitor.claims.approval import adjusters_digest, load_adjusters
from hall_monitor.claims.rollout import (
    SHADOW_AGREEMENT_FILENAME,
    load_rollout,
    load_shadow_agreement,
)
from hall_monitor.claims.tool_server import build_server as build_claims_server
from hall_monitor.complaints import supervisor as complaint_supervisor
from hall_monitor.complaints import triage_agent
from hall_monitor.governance.approval_signing import (
    KINDS,
    ROOT_ID,
    ROOT_PUBLIC_KEY,
    canonical,
    content,
    demo_key,
    generation_floor,
    generation_of,
    owners_digest,
    problems,
    read_yaml,
    record_generation,
    recorded_mark,
    root_public_key,
    sign_item,
    sign_owners,
    sign_stop,
    today,
    unsigned_by,
)
from hall_monitor.governance.signing import load_private_key, public_key_b64
from hall_monitor.kill_switch import STOPS_FILENAME, load_stops
from hall_monitor.registry import (
    ADJUSTERS_FILENAME,
    APPROVALS_FILENAME,
    BUDGETS_FILENAME,
    DEFAULT_REGISTRY_DIR,
    NON_MANIFEST_FILES,
    OWNERS_FILENAME,
    ROLLOUT_FILENAME,
    AgentManifest,
    SendCapabilityError,
    check_no_send,
)
from hall_monitor.tools.gateway import tool_definitions

CLAIMS_MODULES = (intake, coverage_check, risk_fraud, critic, recommendation, supervisor)
COMPLAINT_MODULES = (triage_agent, complaint_supervisor)
CLAIMS_AGENTS = tuple(m.AGENT_ID for m in CLAIMS_MODULES)
AGENT_MODULES: dict[str, ModuleType] = {m.AGENT_ID: m for m in CLAIMS_MODULES + COMPLAINT_MODULES}


def prompt_sha256(module: ModuleType) -> str:
    """Hash of the system text the agent sends. For an agent that fills the policy wording into
    its template (coverage_check, critic: their system_prompt()), that is the filled text, so
    the approval covers the wording too; for the others it is the template itself. How the
    claim and earlier answers are rendered into the request is pinned separately, as
    rendering_sha256, for the agents that declare REQUEST_RENDERING_SHA256."""
    fill = getattr(module, "system_prompt", None)
    text = fill() if fill is not None else module.SYSTEM_PROMPT
    return hashlib.sha256(text.encode()).hexdigest()


def _tool_definitions() -> dict[str, dict]:
    """The tool definitions agents can be offered: the claims records server's, built from the
    synthetic data (no agent is offered the complaint desk's CFPB tool, which only its pipeline
    calls; an agent offered a tool not recorded here is refused)."""
    return tool_definitions(build_claims_server())


def current_approvals(
    previous: dict[str, dict] | None = None,
    resume: dict[str, dict] | None = None,
    manifests: list[AgentManifest] | None = None,
) -> dict[str, dict]:
    """What each agent's approval should say now: manifest digest, version and prompt hash.

    previous (default: the approvals file as written) supplies stops already cleared, which are
    kept; resume maps an agent ID to one more signed cleared-stop record. manifests defaults to
    those in the registry directory. A manifest granting any tool that could send is never
    approved (HM-25). Signatures aren't included: write() keeps those still valid.
    """
    if previous is None:
        previous = read_yaml(DEFAULT_REGISTRY_DIR / APPROVALS_FILENAME).get("agents") or {}
    resume = resume or {}
    definitions = _tool_definitions()
    agents = {}
    for manifest in manifests if manifests is not None else _manifests():
        check_no_send(manifest)
        if manifest.declared_tools:
            # Only an adopted agent's hall pass declares its own tools (hall_monitor.adopt).
            raise SendCapabilityError(
                f"agent {manifest.id!r}: a worked example's tools come from the read-only "
                "catalogue only, never declared in its manifest"
            )
        entry: dict = {"manifest_digest": manifest.digest(), "version": manifest.version}
        module = AGENT_MODULES.get(manifest.id)
        if module is not None:
            entry["prompt_version"] = module.PROMPT_VERSION
            entry["prompt_sha256"] = prompt_sha256(module)
            # What the model is offered besides its prompt (P1-6): the schema it fills and
            # each tool definition on its allow-list.
            entry["output_schema_sha256"] = output_schema_sha256(module.OUTPUT_FORMAT)
            # How the claim and earlier answers are rendered into its request, for the agents
            # that declare their renderers (the claim readers).
            rendering = getattr(module, "REQUEST_RENDERING_SHA256", None)
            if rendering == RENDERING_UNAVAILABLE:
                raise SystemExit(f"{manifest.id}: its source can't be read, so can't be approved")
            if rendering is not None:
                entry["rendering_sha256"] = rendering
            entry["tool_definitions"] = {
                name: tool_definition_sha256(definitions[name])
                for name in manifest.allowed_tools
                if name in definitions
            }
        cleared = list((previous.get(manifest.id) or {}).get("cleared_stops") or [])
        record = resume.get(manifest.id)
        if record is not None and record not in cleared:
            cleared.append(record)
        if cleared:
            entry["cleared_stops"] = cleared
        agents[manifest.id] = entry
    return agents


def current_items() -> dict[str, dict]:
    """The budgets, adjusters and rollout setting as they are now, by digest."""
    return {
        # The spending limits and prices (HM-34).
        "budgets": {"digest": load_budgets(DEFAULT_REGISTRY_DIR / BUDGETS_FILENAME).digest()},
        # Who may decide claims and their authority limits.
        "adjusters": {
            "digest": adjusters_digest(load_adjusters(DEFAULT_REGISTRY_DIR / ADJUSTERS_FILENAME))
        },
        # How far claims routing is trusted (shadow, assist, auto; HM-39).
        "rollout": {"digest": load_rollout(DEFAULT_REGISTRY_DIR / ROLLOUT_FILENAME).digest()},
        # The shadow run's agreement that lets claims run automatically in a deployment, once
        # one has been measured (HM-39).
        **(
            {"shadow_agreement": {"digest": load_shadow_agreement(agreement).digest()}}
            if (agreement := DEFAULT_REGISTRY_DIR / SHADOW_AGREEMENT_FILENAME).exists()
            else {}
        ),
    }


def _keep_signatures(new: dict, old: object) -> dict:
    """The new entry, with the old one's signatures if what they approve hasn't changed."""
    if isinstance(old, dict) and content(old) == content(new) and old.get("signatures"):
        return {**new, "signatures": old["signatures"]}
    return new


HEADER = (
    "# What is approved, and who signed it. Written by `uv run python -m hall_monitor.approvals`\n"
    "# and signed with its `sign` command (governance/approval_signing.py says who must sign\n"
    "# what). A change to this file is an approval and should be reviewed as one.\n"
)


def write(approvals: dict, path: Path | None = None) -> None:
    path = path or DEFAULT_REGISTRY_DIR / APPROVALS_FILENAME
    path.write_text(HEADER + yaml.safe_dump(approvals, sort_keys=True, width=100))


def record(resume: dict[str, dict] | None = None) -> dict:
    """The approvals file for the current content, keeping signatures still valid."""
    old = read_yaml(DEFAULT_REGISTRY_DIR / APPROVALS_FILENAME)
    agents = {
        agent: _keep_signatures(entry, (old.get("agents") or {}).get(agent))
        for agent, entry in current_approvals(resume=resume).items()
    }
    out: dict = {"agents": agents}
    for kind, entry in current_items().items():
        out[kind] = _keep_signatures(entry, old.get(kind))
    if isinstance(old.get("owners"), dict):
        out["owners"] = old["owners"]
    return out


def _key(person: str, key_path: Path | None, demo: bool) -> Ed25519PrivateKey:
    """The person's signing key, checked against their public key in owners.yaml."""
    listed = read_yaml(DEFAULT_REGISTRY_DIR / OWNERS_FILENAME).get("owners")
    people = {
        p["id"]: p
        for p in (listed if isinstance(listed, list) else [])
        if isinstance(p, dict) and isinstance(p.get("id"), str)
    }
    if person == ROOT_ID:
        # The root the verifier uses: the configured one, else the pinned demo root (re-review
        # 57). In a deployment that left the demo root in place there is none to sign with.
        expected = root_public_key()
        if expected is None:
            raise SystemExit("this is a deployment: set HALL_MONITOR_ROOT_PUBLIC_KEY to your root")
        demo_ok = expected == ROOT_PUBLIC_KEY
    elif person in people:
        expected = str(people[person].get("public_key", ""))
        demo_ok = people[person].get("demo_key") is True
    else:
        raise SystemExit(f"{person!r} is not in {OWNERS_FILENAME}")
    if demo == (key_path is not None):
        raise SystemExit("give exactly one of --key PEM or --demo")
    if demo and not demo_ok:
        raise SystemExit(f"{person} has no demo key: sign with --key")
    key = demo_key(person) if demo else load_private_key(key_path)
    if public_key_b64(key) != expected:
        raise SystemExit(f"that key isn't {person}'s (its public key doesn't match)")
    return key


def comparable(agents: dict) -> dict:
    """Agents' approvals without signatures or cleared stops, which are written as signed
    records and read back, once verified, as stop IDs (review 56)."""
    return {a: content(e) for a, e in agents.items() if isinstance(e, dict)}


def _recorded_is_current(approvals: dict) -> list[str]:
    """What approvals.yaml records that isn't what the files in the tree are."""
    try:
        now = record()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError) as exc:
        # A manifest that could send (HM-25) or a file that doesn't validate: nothing to sign.
        raise SystemExit(
            f"can't record the files as they are ({type(exc).__name__}: {exc})"
        ) from None
    recorded = comparable(_mapping(approvals.get("agents")))
    current = comparable(now["agents"])
    differ = [
        f"agent {a}"
        for a in sorted(set(recorded) | set(current))
        if recorded.get(a) != current.get(a)
    ]
    for kind in KINDS:
        if content(_mapping(now.get(kind))) != content(_mapping(approvals.get(kind))):
            differ.append(kind)
    return differ


def _mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def sign(person: str, key: Ed25519PrivateKey, at: str) -> list[str]:
    """Add the person's signature to every approval it is still needed on. Refused unless
    approvals.yaml records exactly what the files in the tree are, so nobody signs a digest of
    something they can't see (review 56)."""
    approvals = read_yaml(DEFAULT_REGISTRY_DIR / APPROVALS_FILENAME)
    differ = _recorded_is_current(approvals)
    if differ:
        raise SystemExit(
            f"approvals.yaml doesn't record the files as they are ({', '.join(differ)}): "
            "run `python -m hall_monitor.approvals` to record them, review the diff, then sign"
        )
    signed = []
    # Budgets first: the claims owner who signs the adjusters is the one they name.
    for kind, item in sorted(
        unsigned_by(DEFAULT_REGISTRY_DIR, person), key=lambda t: (t[0] != "budgets", t)
    ):
        entry = (
            (approvals.get("agents") or {}).get(item) if kind == "agent" else approvals.get(kind)
        )
        if not isinstance(entry, dict):
            raise SystemExit("approvals.yaml changed while signing: run sign again")
        kept = entry.get("signatures") if isinstance(entry.get("signatures"), list) else []
        entry["signatures"] = [s for s in kept if isinstance(s, dict) and s.get("by") != person] + [
            sign_item(kind, item, entry, person, key, at)
        ]
        signed.append(f"{kind} {item}" if kind == "agent" else kind)
    write(approvals)
    return signed


def _resume(stop_id: str, person: str, key: Ed25519PrivateKey, at: str) -> dict[str, dict]:
    for stop in load_stops(DEFAULT_REGISTRY_DIR / STOPS_FILENAME).stops:
        if stop.id == stop_id:
            return {stop.agent: sign_stop(stop.agent, stop.id, person, key, at)}
    raise SystemExit(f"no stop {stop_id} in {STOPS_FILENAME}")


def _manifests():
    for file in sorted(DEFAULT_REGISTRY_DIR.glob("*.yaml")):
        if file.name not in NON_MANIFEST_FILES:
            yield AgentManifest.model_validate(strict_yaml.load(file.read_text()))


def _check_generation_raised(owners_doc: dict, approvals: dict) -> None:
    """Refuse to sign an owners file that changed without a higher generation, or one older than
    the floor (review 64): otherwise rollback protection quietly lapses."""
    generation, floor, mark = generation_of(owners_doc), generation_floor(), recorded_mark()
    if generation is None:
        raise SystemExit("owners.yaml has no whole-number generation: add one")
    if floor is not None and generation < floor:
        raise SystemExit(f"owners.yaml generation {generation} is below the floor {floor}")
    signed = _mapping(approvals.get("owners")).get("digest")
    if signed and signed != owners_digest(owners_doc) and mark and generation <= mark:
        raise SystemExit(
            f"owners.yaml changed but its generation is still {generation}: raise it above {mark}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m hall_monitor.approvals")
    commands = parser.add_subparsers(dest="command")

    def signer(sub: argparse.ArgumentParser, who: str = "--as") -> None:
        sub.add_argument(who, dest="person", required=who == "--as", metavar="ID")
        sub.add_argument("--key", type=Path, help="your Ed25519 private key (PEM)")
        sub.add_argument("--demo", action="store_true", help="a fictional person's demo key")
        sub.add_argument("--date", default=today().isoformat(), help=argparse.SUPPRESS)

    signer(commands.add_parser("sign", help="sign everything your signature is needed on"))
    resume = commands.add_parser("resume", help="clear a stop, restarting its agent")
    resume.add_argument("stop_id")
    signer(resume)
    owners = commands.add_parser("sign-owners", help="the governance root signs owners.yaml")
    owners.add_argument("--key", type=Path)
    owners.add_argument("--demo", action="store_true")
    commands.add_parser("verify", help="list approvals not signed well enough; 1 if any")
    generation = commands.add_parser(
        "check-generation", help="fail if owners.yaml changed without a higher generation"
    )
    generation.add_argument("base", type=Path)
    generation.add_argument("head", type=Path)
    args = parser.parse_args(argv)

    if args.command == "check-generation":
        # CI (review 64): rollback protection rests on the generation rising with every change.
        base, head = read_yaml(args.base), read_yaml(args.head)
        if canonical(base) == canonical(head):
            return 0
        before, after = generation_of(base) or 0, generation_of(head)
        if after is None or after <= before:
            print(f"owners.yaml changed but its generation went from {before} to {after}: raise it")
            return 1
        return 0

    if args.command == "verify":
        found = problems(DEFAULT_REGISTRY_DIR)
        for line in found:
            print(line)
        print("approvals: all signed" if not found else f"{len(found)} not signed well enough")
        if not found:
            # Rollback protection: from now on an older owners file approves nothing where this
            # mark is read (review 64: report it if it can't be written).
            try:
                mark = record_generation(DEFAULT_REGISTRY_DIR)
            except OSError as exc:
                kind = type(exc).__name__
                print(f"owners.yaml generation not recorded ({kind}): fix the mark's path")
                return 1
            print(f"owners.yaml generation {mark} is the lowest trusted where the mark is read")
        return 1 if found else 0
    if args.command == "sign-owners":
        key = _key(ROOT_ID, args.key, args.demo)
        approvals = read_yaml(DEFAULT_REGISTRY_DIR / APPROVALS_FILENAME)
        owners_doc = read_yaml(DEFAULT_REGISTRY_DIR / OWNERS_FILENAME)
        _check_generation_raised(owners_doc, approvals)
        approvals["owners"] = sign_owners(owners_doc, key)
        write(approvals)
        print("owners.yaml signed by the governance root")
        return 0
    if args.command == "sign":
        key = _key(args.person, args.key, args.demo)
        signed = sign(args.person, key, args.date)
        print(f"{args.person} signed: {', '.join(signed) if signed else 'nothing needed'}")
        return 0
    resume_record = None
    if args.command == "resume":
        key = _key(args.person, args.key, args.demo)
        resume_record = _resume(args.stop_id, args.person, key, args.date)
    write(record(resume_record))
    found = problems(DEFAULT_REGISTRY_DIR)
    if found:
        print("recorded; still to sign:\n  " + "\n  ".join(found))
    else:
        print("recorded; everything is signed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
