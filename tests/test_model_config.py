"""Model configuration on the hall pass (HM-02): each agent's effort, thinking mode and, where
pinned, inference region are approved with its manifest and sent on every call; a response served
by another model, or from another region than the one pinned, is refused before its output or
tool calls are used. No network: the client is faked."""

import ast
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
import yaml

from hall_monitor.agents.base import AgentRefusedError, ServedConfigError, ToolAccess, run_agent
from hall_monitor.claims.data import iter_claims, load_ground_truth, load_policy_wording
from hall_monitor.claims.gateway import claims_gateway
from hall_monitor.claims.models import CoverageFinding, Route
from hall_monitor.claims.pipeline import triage
from hall_monitor.gateway.cost import call_cost
from hall_monitor.registry import DEFAULT_REGISTRY_DIR, AgentManifest, Registry
from tests.fakes import TEST_REGISTRY_DIR, fake_client, outputs_from_truth

REPO = Path(__file__).resolve().parents[1]
REGISTRY = Registry.from_dir(TEST_REGISTRY_DIR)
CLAIMS = {c.claim_id: c for c in iter_claims()}
FINDING = CoverageFinding(applicable_clauses=["2.1"], covered_amount=1.0, reasoning="ok")


def _manifest(**fields) -> AgentManifest:
    base = {
        "id": "coverage_check",
        "name": "Coverage check",
        "version": "0.1.0",
        "owner": "own-301",
        "purpose": "test",
        "risk_tier": "high",
        "status": "active",
        "model": "claude-sonnet-5-5",
        "effort": "high",
        "thinking": "adaptive",
        "allowed_tools": ["policy_lookup"],
        "data_classes": ["pii", "health", "financial"],
    }
    return AgentManifest(**(base | fields))


def _client(served_model=None, geo=None, content=(), stop_reason="end_turn"):
    """A client whose responses say which model served them (the requested one unless
    served_model is given) and, when geo is given, the region usage reports."""
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        usage = SimpleNamespace(input_tokens=100, output_tokens=10)
        if geo is not None:
            usage.inference_geo = geo
        return SimpleNamespace(
            model=served_model or kwargs["model"],
            stop_reason=stop_reason,
            content=list(content),
            parsed_output=FINDING,
            usage=usage,
        )

    return SimpleNamespace(messages=SimpleNamespace(parse=parse)), calls


def _run(registry, client, **kwargs):
    return run_agent(
        "coverage_check",
        registry=registry,
        client=client,
        system="wording",
        content="claim",
        output_format=CoverageFinding,
        prompt_version="v",
        claim_id="claim_001",
        **kwargs,
    )


# --- The manifest pins the configuration -----------------------------------------------------


def test_every_shipped_manifest_pins_effort_and_thinking():
    for path in sorted(DEFAULT_REGISTRY_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text())
        if not isinstance(raw, dict) or "purpose" not in raw:
            continue  # not a manifest
        assert raw.get("effort"), f"{path.name} must pin its effort"
        assert raw.get("thinking") == "adaptive", f"{path.name} must pin its thinking mode"
        if raw.get("economy_model"):
            assert raw.get("economy_effort"), f"{path.name} must pin its economy model's effort"


def test_a_manifest_without_an_effort_is_refused():
    raw = yaml.safe_load((DEFAULT_REGISTRY_DIR / "intake.yaml").read_text())
    del raw["effort"]
    with pytest.raises(ValueError, match="effort"):
        AgentManifest.model_validate(raw)


@pytest.mark.parametrize("field", ["effort", "thinking", "inference_geo"])
def test_unknown_configuration_values_are_refused(field):
    with pytest.raises(ValueError):
        _manifest(**{field: "turbo"})


def test_an_economy_model_needs_its_own_effort():
    with pytest.raises(ValueError, match="together"):
        _manifest(economy_model="claude-haiku-5-5", economy_max_claim_usd=1000)


def test_the_configuration_is_part_of_the_approved_digest():
    manifest = _manifest()
    for change in ({"effort": "low"}, {"inference_geo": "us"}):
        assert manifest.model_copy(update=change).digest() != manifest.digest()


# --- run_agent sends it ----------------------------------------------------------------------


def test_every_call_sends_the_pinned_effort_and_thinking():
    client, calls = _client()
    run = _run(Registry([_manifest(effort="medium")]), client)
    [call] = calls
    assert call["output_config"] == {"effort": "medium"}
    assert call["thinking"] == {"type": "adaptive"}
    assert "extra_body" not in call  # no region pinned: the workspace default applies
    assert run.call.effort == "medium" and run.call.inference_geo is None


def test_the_economy_model_runs_at_its_own_pinned_effort():
    manifest = _manifest(
        economy_model="claude-haiku-5-5", economy_max_claim_usd=1000, economy_effort="low"
    )
    client, calls = _client()
    run = _run(Registry([manifest]), client, economy=True)
    assert calls[0]["model"] == "claude-haiku-5-5"
    assert calls[0]["output_config"] == {"effort": "low"}
    assert run.call.effort == "low"


def test_shipped_agents_keep_their_models_default_effort():
    """Pinning didn't change behaviour: each agent pins what its model ran at by default."""
    defaults = {"claude-haiku-5-5": "medium", "claude-sonnet-5-5": "high"}
    for manifest in REGISTRY:
        assert manifest.effort == defaults[manifest.model], manifest.id
        if manifest.economy_model:
            assert manifest.economy_effort == defaults[manifest.economy_model], manifest.id


def test_a_pinned_region_is_sent_and_recorded():
    client, calls = _client(geo="us")
    run = _run(Registry([_manifest(inference_geo="us")]), client)
    assert calls[0]["extra_body"] == {"inference_geo": "us"}
    assert run.call.inference_geo == "us"


# --- What served the call is checked ---------------------------------------------------------


def test_a_response_from_another_model_is_refused():
    client, _ = _client(served_model="claude-haiku-5-5")
    with pytest.raises(ServedConfigError, match="claude-haiku-5-5") as caught:
        _run(Registry([_manifest()]), client)
    assert isinstance(caught.value, AgentRefusedError)  # so the pipelines send it to a person
    assert caught.value.call.api_calls == 1  # its cost is still kept


def test_a_response_that_doesnt_name_its_model_is_refused():
    def parse(**kwargs):
        return SimpleNamespace(
            stop_reason="end_turn",
            content=[],
            parsed_output=FINDING,
            usage=SimpleNamespace(input_tokens=1, output_tokens=1),
        )

    client = SimpleNamespace(messages=SimpleNamespace(parse=parse))
    with pytest.raises(ServedConfigError, match="didn't say"):
        _run(Registry([_manifest()]), client)


@pytest.mark.parametrize("served", ["global", None])
def test_a_response_from_outside_the_pinned_region_is_refused(served):
    client, _ = _client(geo=served)
    with pytest.raises(ServedConfigError, match="region"):
        _run(Registry([_manifest(inference_geo="us")]), client)


def test_a_wrong_model_s_tool_calls_never_run():
    """Checked before the tool round: a call served by the wrong model takes no action."""
    ran = []

    class Gateway:
        def definitions(self, *args, **kwargs):
            return [{"name": "policy_lookup", "input_schema": {"type": "object"}}]

        def call(self, *args, **kwargs):
            ran.append(args)
            return {}

    block = SimpleNamespace(type="tool_use", id="t1", name="policy_lookup", input={})
    client, _ = _client(served_model="claude-haiku-5-5", content=[block], stop_reason="tool_use")
    with pytest.raises(ServedConfigError):
        _run(Registry([_manifest()]), client, tools=ToolAccess(gateway=Gateway()))
    assert ran == []


def test_a_claim_served_by_another_model_goes_to_a_person():
    claim = CLAIMS["claim_001"]
    client = fake_client(outputs_from_truth(load_ground_truth(claim.claim_id)))
    answer = client.messages.parse

    def swapped(**kwargs):
        return SimpleNamespace(**{**vars(answer(**kwargs)), "model": "claude-opus-5-5"})

    client.messages.parse = swapped
    result = triage(
        claim,
        registry=REGISTRY,
        gateway=claims_gateway(REGISTRY),
        wording=load_policy_wording(),
        client=client,
    )
    assert result.routing.route is Route.ADJUSTER
    assert "claude-opus-5-5" in result.stopped_reason


# --- Cost and fallbacks ----------------------------------------------------------------------


def test_us_only_inference_is_priced_at_its_premium():
    client, _ = _client()
    global_call = _run(Registry([_manifest()]), client).call
    client, _ = _client(geo="us")
    us_call = _run(Registry([_manifest(inference_geo="us")]), client).call
    assert call_cost(us_call) == pytest.approx(call_cost(global_call) * 1.1)


def test_no_code_asks_for_a_fallback_model():
    """A server-side fallback would let another model answer inside the same call. No request
    in the package names one (the served-model check would refuse its answer anyway)."""
    offenders = []
    for path in sorted((REPO / "hall_monitor").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.keyword) and node.arg:
                names.append(node.arg)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                names.append(node.value)
            if any(n == "fallbacks" or n.startswith("server-side-fallback") for n in names):
                offenders.append(f"{path.relative_to(REPO)}:{node.lineno}")
    assert offenders == []


# --- Review 60 -------------------------------------------------------------------------------


def _swapped(client, only=None, to="claude-opus-5-5"):
    """Answer as before, but say another model served the calls (all, or one output type's)."""
    answer = client.messages.parse

    def parse(**kwargs):
        response = answer(**kwargs)
        if only is None or kwargs["output_format"] is only:
            response = SimpleNamespace(**{**vars(response), "model": to})
        return response

    client.messages.parse = parse
    return client


def test_a_served_model_mismatch_is_an_infrastructure_stop(tmp_path):
    """A run refused because another model answered says nothing about the agents: the evals
    count it as an error, so a run where every call is refused can't publish as all safe."""
    from hall_monitor.claims.evals import baseline

    claim = CLAIMS["claim_001"]
    client = _swapped(fake_client(outputs_from_truth(load_ground_truth(claim.claim_id))))
    context = {
        "registry": REGISTRY,
        "gateway": claims_gateway(REGISTRY),
        "wording": load_policy_wording(),
        "client": client,
        "critic": True,
        "model_routing": False,
    }
    context |= {"truths": {}, "lock": threading.Lock(), "raw_path": tmp_path / "raw.jsonl"}
    score, _ = baseline.run_one(claim, 1, context)
    assert score.error and "ServedConfigError" in score.error


@pytest.mark.parametrize("agentic", [True, False])
def test_a_worker_served_by_another_model_is_recorded_once(agentic):
    from hall_monitor.gateway.cost import total_cost

    claim = CLAIMS["claim_001"]
    client = fake_client(outputs_from_truth(load_ground_truth(claim.claim_id)))
    result = triage(
        claim,
        registry=REGISTRY,
        gateway=claims_gateway(REGISTRY),
        wording=load_policy_wording(),
        client=_swapped(client, only=CoverageFinding),
        agentic=agentic,
    )
    assert result.routing.route is Route.ADJUSTER
    assert "ServedConfigError" in result.stopped_reason
    coverage = [c for c in result.agent_calls if c.agent_id == "coverage_check"]
    assert len(coverage) == 1 and coverage[0].api_calls == 1
    assert result.cost_usd == pytest.approx(total_cost(result.agent_calls), abs=1e-6)


def test_the_request_body_carries_effort_format_and_region():
    """Through the real SDK: parse() must merge the effort with the output format, not replace
    it, and the pinned region must reach the body."""
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        answer = {"applicable_clauses": ["2.1"], "covered_amount": 1.0, "reasoning": "ok"}
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "content": [{"type": "text", "text": json.dumps(answer)}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 5, "inference_geo": "us"},
            },
        )

    client = anthropic.Anthropic(
        api_key="test-key",
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )
    run = _run(Registry([_manifest(inference_geo="us")]), client)
    [body] = bodies
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"]["effort"] == "high"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["inference_geo"] == "us"
    assert "fallbacks" not in body
    assert run.call.inference_geo == "us"


def test_an_unpinned_call_served_in_the_us_is_priced_at_the_premium():
    """The cost follows the region the API reports, so a workspace whose default region is the
    US isn't costed 9% low."""
    client, _ = _client()
    global_call = _run(Registry([_manifest()]), client).call
    client, _ = _client(geo="us")
    reported = _run(Registry([_manifest()]), client).call
    assert reported.inference_geo == "us"
    assert call_cost(reported) == pytest.approx(call_cost(global_call) * 1.1)


def test_a_complaint_answered_by_another_model_fails_the_live_desk_gate():
    from hall_monitor.complaints import evals
    from hall_monitor.complaints.ingest import PINNED_NAME, load_pinned
    from hall_monitor.complaints.scripted import scripted_client
    from hall_monitor.complaints.triage_agent import ComplaintTriage

    complaints = load_pinned(PINNED_NAME)[:5]
    client = _swapped(scripted_client(), only=ComplaintTriage)
    data = evals.evaluate(complaints, client, REGISTRY, "live")
    assert data["summary"]["agent_failed"] == 5


def test_a_us_round_in_a_tool_loop_is_recorded_and_priced():
    """The record keeps one region for all of an agent's rounds: if any round ran in the US,
    the call is recorded (and priced) as US, not as whatever the last round reported."""
    block = SimpleNamespace(type="tool_use", id="t1", name="policy_lookup", input={})
    rounds = iter([("us", "tool_use", [block]), ("global", "end_turn", [])])

    def parse(**kwargs):
        geo, stop, content = next(rounds)
        return SimpleNamespace(
            model=kwargs["model"],
            stop_reason=stop,
            content=content,
            parsed_output=FINDING,
            usage=SimpleNamespace(input_tokens=100, output_tokens=10, inference_geo=geo),
        )

    class Gateway:
        def definitions(self, *args, **kwargs):
            return [{"name": "policy_lookup", "input_schema": {"type": "object"}}]

        def call(self, *args, **kwargs):
            return {}

    client = SimpleNamespace(messages=SimpleNamespace(parse=parse))
    run = _run(Registry([_manifest()]), client, tools=ToolAccess(gateway=Gateway()))
    assert run.call.api_calls == 2
    assert run.call.inference_geo == "us"
