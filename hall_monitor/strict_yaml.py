"""YAML for governance files: a mapping with a key twice is refused.

YAML keeps the last of two keys, so a second `allowed_tools:` or `stops: []` added below a
comment block would change what loads while a reviewer of the diff reads the first. The stop
list was read this way first (kill_switch); manifests, owners, approvals, budgets, adjusters and
the rollout files are too (review 67).
"""

from __future__ import annotations

import yaml


class UniqueKeyLoader(yaml.SafeLoader):
    """A SafeLoader that refuses a mapping with a key twice."""

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(k, deep=deep) for k, _ in node.value]
        duplicates = sorted({str(k) for k in keys if keys.count(k) > 1})
        if duplicates:
            raise yaml.constructor.ConstructorError(
                None, None, f"duplicate key: {', '.join(duplicates)}", node.start_mark
            )
        return super().construct_mapping(node, deep=deep)


def load(text: str | bytes):
    """Like yaml.safe_load, refusing a duplicate key (yaml.YAMLError)."""
    return yaml.load(text, Loader=UniqueKeyLoader)
