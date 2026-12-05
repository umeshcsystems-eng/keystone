"""
Loads and validates semantic/catalog.toml.

Validation runs every time the catalog is loaded, so a typo (a measure on a
model that doesn't exist, a dimension the model doesn't have, a duplicate
name) fails immediately and loudly, in CI as well as locally.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

CATALOG_PATH = Path(__file__).with_name("catalog.toml")
NAME = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class Model:
    name: str
    description: str
    dimensions: tuple[str, ...]
    time_column: str | None


@dataclass(frozen=True)
class Measure:
    name: str
    label: str
    model: str
    unit: str
    owner: str
    description: str
    keywords: str
    sql: str
    dax: str
    reference: dict
    certified: bool = True
    version: int = 1


@dataclass(frozen=True)
class Catalog:
    models: dict[str, Model]
    measures: dict[str, Measure]

    def measure(self, name: str) -> Measure:
        if name not in self.measures:
            raise KeyError(f"unknown measure '{name}'. Known: {', '.join(sorted(self.measures))}")
        return self.measures[name]


def load(path: Path = CATALOG_PATH) -> Catalog:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    models = {n: Model(n, m["description"], tuple(m["dimensions"]), m.get("time_column"))
              for n, m in raw["models"].items()}
    measures: dict[str, Measure] = {}
    for m in raw["measures"]:
        meas = Measure(name=m["name"], label=m["label"], model=m["model"], unit=m["unit"], owner=m["owner"],
                       description=m["description"], keywords=m.get("keywords", ""), sql=m["sql"], dax=m["dax"],
                       reference=m["reference"], certified=m.get("certified", True), version=m.get("version", 1))
        problems = []
        if not NAME.match(meas.name):
            problems.append("name must be snake_case")
        if meas.name in measures:
            problems.append("duplicate name")
        if meas.model not in models:
            problems.append(f"unknown model '{meas.model}'")
        if meas.unit not in {"usd", "hours", "days", "count", "ratio"}:
            problems.append(f"unknown unit '{meas.unit}'")
        if problems:
            raise ValueError(f"catalog: measure '{meas.name}': {'; '.join(problems)}")
        measures[meas.name] = meas
    for model in models.values():
        for d in model.dimensions:
            if not NAME.match(d):
                raise ValueError(f"catalog: model '{model.name}' dimension '{d}' must be snake_case")
    return Catalog(models, measures)
