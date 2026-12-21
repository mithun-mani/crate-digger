"""Settings from config.toml and the environment."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

from . import __version__


@dataclass(frozen=True)
class Config:
    contact: str = ""
    discogs_token: str = ""
    lastfm_api_key: str = ""
    currency: str = "USD"
    db_path: str = "data/crate.db"

    @property
    def user_agent(self) -> str:
        contact = f" ( {self.contact} )" if self.contact else ""
        return f"crate-digger/{__version__}{contact}"


def load_config(path: str | Path = "config.toml") -> Config:
    values: dict[str, str] = {}
    path = Path(path)
    if path.is_file():
        with path.open("rb") as handle:
            values.update(tomllib.load(handle))
    for field in fields(Config):
        env = os.environ.get(field.name.upper() if field.name != "db_path" else "CRATE_DB")
        if env:
            values[field.name] = env
    known = {field.name for field in fields(Config)}
    return Config(**{key: str(value) for key, value in values.items() if key in known})
