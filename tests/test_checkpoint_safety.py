"""Review 57: the checkpoint store and the logs can't be turned into code execution or read by
other accounts."""

from __future__ import annotations

import stat

import ormsgpack

from hall_monitor.claims import workflow

CALLS: list = []


def _canary(arg):
    CALLS.append(arg)
    return arg


def _hostile_payload() -> bytes:
    """What a tampered checkpoints file can hold: 'call tests.test_checkpoint_safety._canary'."""
    inner = ormsgpack.packb((__name__, "_canary", "ran"))
    return ormsgpack.packb(ormsgpack.Ext(0, inner))  # EXT_CONSTRUCTOR_SINGLE_ARG


def test_loading_a_tampered_checkpoint_runs_no_code(tmp_path):
    CALLS.clear()
    with workflow.open_workflow(tmp_path / "c.sqlite", tmp_path / "a.sqlite", **_graph()) as wf:
        try:
            wf.saver.serde.loads_typed(("msgpack", _hostile_payload()))
        except Exception:
            pass  # refusing outright is fine too; running the callable is not
    assert CALLS == []


def test_the_logs_and_checkpoints_are_created_owner_only(tmp_path):
    with workflow.open_workflow(tmp_path / "c.sqlite", tmp_path / "a.sqlite", **_graph()):
        pass
    for name in ("c.sqlite", "a.sqlite"):
        mode = stat.S_IMODE((tmp_path / name).stat().st_mode)
        assert mode & 0o077 == 0, f"{name} is {oct(mode)}"


def _graph() -> dict:
    from hall_monitor.claims.data import load_policy_wording
    from hall_monitor.claims.gateway import claims_gateway
    from hall_monitor.registry import Registry
    from tests.fakes import TEST_REGISTRY_DIR

    registry = Registry.from_dir(TEST_REGISTRY_DIR)
    return {
        "registry": registry,
        "gateway": claims_gateway(registry),
        "wording": load_policy_wording(),
    }
