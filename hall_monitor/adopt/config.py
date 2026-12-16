"""The one configuration file an adopter writes: who is accountable, and each agent's hall pass.

Read by ``load_config``. Paths in it are relative to the file. Unknown keys are refused, so a
typo can't silently drop a setting.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from hall_monitor import strict_yaml
from hall_monitor.registry import DataClass, Effort, InferenceGeo, RiskTier, Thinking

PERSON_ID = r"^[a-z][a-z0-9-]*$"


class Person(BaseModel):
    """Someone who owns an agent or approves it. A person, never a team."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=PERSON_ID)
    name: str = Field(min_length=1)
    role: str = Field(min_length=1)
    risk_approver: bool = Field(
        default=False, description="The second line: must co-sign every agent approval."
    )
    public_key: str | None = Field(
        default=None,
        description="Base64 Ed25519 public key. Unset: a demo key derived from a public seed, "
        "which anyone can sign with (fine for trying it out; refused in a deployment).",
    )


class ToolConfig(BaseModel):
    """A tool the agent's code provides, as its hall pass lists it: reviewed and approved."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="The tool function's name.")
    reads: str = Field(min_length=1, description="What it reads, in a sentence, for reviewers.")
    returns: tuple[DataClass, ...] = Field(
        description="Required: the data classes its results may carry ([] for none). The "
        "agent's data_classes must include them, or the tool is neither offered nor callable.",
    )


class AgentConfig(BaseModel):
    """One agent's hall pass, and where its code declares the agent (module:attribute)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    agent: str = Field(
        pattern=r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$",
        description="Where the hall_monitor.adopt.Agent is defined, as module:attribute.",
    )
    name: str = Field(min_length=1)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    owner: str = Field(pattern=PERSON_ID)
    purpose: str = Field(min_length=1)
    risk_tier: RiskTier
    model: str = Field(min_length=1)
    effort: Effort
    thinking: Thinking = "adaptive"
    inference_geo: InferenceGeo | None = None
    data_classes: tuple[DataClass, ...] = ()
    tools: tuple[ToolConfig, ...] = ()


class AdoptConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    governance_dir: Path = Field(
        default=Path("governance"),
        description="Where the generated registry lives: manifests, owners, approvals, stops.",
    )
    audit_log: Path = Field(default=Path("var/audit.sqlite"))
    provider: Literal["anthropic"] = Field(
        default="anthropic",
        description="The model provider for live runs. Offline runs pass a ScriptedProvider.",
    )
    people_generation: int = Field(
        default=1, ge=1, description="Raise it whenever the people or their keys change."
    )
    people: tuple[Person, ...] = Field(min_length=2)
    agents: tuple[AgentConfig, ...] = Field(min_length=1)
    # Set by load_config: the file's directory, which relative paths are resolved against.
    base_dir: Path = Field(default=Path("."), exclude=True)

    @model_validator(mode="after")
    def _consistent(self) -> AdoptConfig:
        ids = [p.id for p in self.people]
        if len(set(ids)) != len(ids):
            raise ValueError("people: an id is listed twice")
        if not any(p.risk_approver for p in self.people):
            raise ValueError("people: name at least one risk_approver (the second line)")
        for agent in self.agents:
            if agent.owner not in ids:
                raise ValueError(f"agent {agent.agent}: owner {agent.owner!r} isn't in people")
            if not any(p.risk_approver and p.id != agent.owner for p in self.people):
                raise ValueError(f"agent {agent.agent}: needs a risk_approver who isn't its owner")
        return self

    @property
    def registry_dir(self) -> Path:
        return (self.base_dir / self.governance_dir).resolve()

    @property
    def audit_path(self) -> Path:
        return (self.base_dir / self.audit_log).resolve()

    def person(self, person_id: str) -> Person:
        for person in self.people:
            if person.id == person_id:
                return person
        raise KeyError(person_id)


def load_config(path: str | Path) -> AdoptConfig:
    """Read and check the configuration file. Raises ValueError on anything malformed."""
    path = Path(path).resolve()
    try:
        raw = strict_yaml.load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:  # a key twice, or not YAML
        raise ValueError(f"{path.name}: not valid YAML ({exc})") from None
    if not isinstance(raw, dict):
        raise ValueError(f"{path.name}: expected a mapping")
    return AdoptConfig.model_validate({**raw, "base_dir": path.parent})


def import_agent(config: AdoptConfig, reference: str):
    """The Agent object a config entry names (module:attribute). The config's directory is
    searched first, so an agent beside the config file imports without packaging it."""
    from hall_monitor.adopt.core import Agent

    module_name, _, attribute = reference.partition(":")
    base = str(config.base_dir)
    added = base not in sys.path
    if added:
        sys.path.insert(0, base)
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise ValueError(f"{reference}: can't import {module_name} ({exc})") from None
    finally:
        if added:
            sys.path.remove(base)
    agent = getattr(module, attribute, None)
    if not isinstance(agent, Agent):
        raise ValueError(f"{reference} isn't a hall_monitor.adopt.Agent")
    return agent
