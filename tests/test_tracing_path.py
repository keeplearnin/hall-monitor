"""The tracing path (architect review point 6). Langfuse posts spans through its own exporter,
not the egress guard, so it is a second outbound path: it stays off unless a deployment turns it
on explicitly, and only to a host pinned in code. The Anthropic SDK's own spans are pinned to
metadata only in the client, so no environment variable can make them carry content."""

import pytest

from hall_monitor import tracing
from hall_monitor.egress import model_client

KEYS = {"LANGFUSE_PUBLIC_KEY": "pk-test", "LANGFUSE_SECRET_KEY": "sk-test"}


@pytest.fixture
def clean_env(monkeypatch):
    for name in (*KEYS, tracing.FLAG, "LANGFUSE_HOST", "LANGFUSE_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_keys_alone_dont_turn_tracing_on(clean_env):
    for name, value in KEYS.items():
        clean_env.setenv(name, value)
    assert tracing.enabled() is False
    assert "HALL_MONITOR_TRACING" in tracing.why_off()


def test_the_flag_and_keys_turn_it_on_to_the_pinned_host(clean_env):
    for name, value in KEYS.items():
        clean_env.setenv(name, value)
    clean_env.setenv(tracing.FLAG, "1")
    assert tracing.enabled() is True


@pytest.mark.parametrize("variable", ["LANGFUSE_HOST", "LANGFUSE_BASE_URL"])
def test_any_other_host_keeps_tracing_off(clean_env, variable):
    for name, value in KEYS.items():
        clean_env.setenv(name, value)
    clean_env.setenv(tracing.FLAG, "1")
    clean_env.setenv(variable, "https://collector.example")
    assert tracing.enabled() is False
    assert "host" in tracing.why_off()


def test_the_pinned_host_may_be_named_explicitly(clean_env):
    for name, value in KEYS.items():
        clean_env.setenv(name, value)
    clean_env.setenv(tracing.FLAG, "1")
    clean_env.setenv("LANGFUSE_HOST", tracing.TRACING_HOSTS[0] + "/")
    assert tracing.enabled() is True


def test_the_model_client_s_spans_are_metadata_only_whatever_the_environment_says(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE", "content")
    client = model_client(api_key="test-key")
    assert client.open_telemetry["traces"]["content_mode"] == "metadata_only"
    # A copy made with other settings keeps the pin.
    copy = client.with_options(timeout=5)
    assert copy.open_telemetry["traces"]["content_mode"] == "metadata_only"
