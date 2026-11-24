"""yaml_io.py — PyYAML-based YAML I/O with lightweight line tracking.

This environment has PyYAML 6.x but not ruamel.yaml, so we use a custom
SafeLoader that attaches `__line__` and `__col__` attributes to every
parsed mapping / sequence (via dict / list subclasses). Saving uses
yaml.safe_dump with sort_keys=False to preserve insertion order;
comments and blank lines are NOT preserved. That's acceptable because
the per-task plan / self-review files under
`execution/<feature-id>/<loop>_plan/<category>/task_T<NN>.yaml` and
`execution/<feature-id>/<loop>_self_review/<category>/task_T<NN>.yaml`
(plus the per-category `category.yaml`) are machine-managed:
subagents emit them; the CLI tools in this folder update them.
Schema reference docs in `harness/common/schema/` are never
round-tripped through these tools.

Public API
----------
- load(path): parse YAML and return the data tree (dict-of-LineDict and
  list-of-LineList). Each LineDict and LineList carries `__line__` (1-
  indexed) and `__col__` attributes pointing at where it began in the
  source file.
- save(path, data): write back via yaml.safe_dump.
- line_of(obj): convenience accessor for `obj.__line__` (or None).
- format_node(obj): render a single mapping / list node as a YAML
  snippet (no document marker).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml


class LineDict(dict):
    """dict subclass that may carry __line__ / __col__ attributes."""


class LineList(list):
    """list subclass that may carry __line__ / __col__ attributes."""


class _LineLoader(yaml.SafeLoader):
    """SafeLoader that attaches source-line info to every dict / list."""


def _construct_mapping(loader, node):
    d = LineDict()
    for k_node, v_node in node.value:
        k = loader.construct_object(k_node, deep=True)
        v = loader.construct_object(v_node, deep=True)
        d[k] = v
    d.__line__ = node.start_mark.line + 1
    d.__col__ = node.start_mark.column
    return d


def _construct_sequence(loader, node):
    s = LineList()
    for child in node.value:
        s.append(loader.construct_object(child, deep=True))
    s.__line__ = node.start_mark.line + 1
    s.__col__ = node.start_mark.column
    return s


_LineLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)
_LineLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_SEQUENCE_TAG, _construct_sequence
)


# Tell SafeDumper how to dump our subclasses (it uses exact-type lookup).
yaml.SafeDumper.add_representer(
    LineDict, yaml.representer.SafeRepresenter.represent_dict
)
yaml.SafeDumper.add_representer(
    LineList, yaml.representer.SafeRepresenter.represent_list
)


def _represent_str(dumper, data):
    """Use `|` block-scalar style for any string containing a newline.

    Without this override, PyYAML chooses single-quoted style for
    multiline strings, which is legal YAML but visually noisy.
    """
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


yaml.SafeDumper.add_representer(str, _represent_str)


def load(path):
    """Load YAML from `path`. Returns LineDict / LineList tree."""
    with open(path, "r", encoding="utf-8") as f:
        return yaml.load(f, _LineLoader)


def save(path, data) -> None:
    """Write `data` to `path` via safe_dump (insertion-order preserved)."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            data,
            f,
            default_flow_style=False,
            sort_keys=False,
            allow_unicode=True,
            width=4096,
        )


def line_of(obj) -> Optional[int]:
    """Return the 1-indexed source line where `obj` began, or None."""
    return getattr(obj, "__line__", None)


def format_node(obj) -> str:
    """Render a single dict / list node as a YAML snippet."""
    return yaml.safe_dump(
        obj,
        default_flow_style=False,
        sort_keys=False,
        allow_unicode=True,
        width=4096,
    )
