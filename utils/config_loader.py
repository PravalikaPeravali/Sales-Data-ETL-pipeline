"""
utils/config_loader.py
======================
Loads config/config.yaml and resolves ${ENV_VAR} placeholders.
"""

import os
import re
import yaml
from pathlib import Path
from functools import lru_cache

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "config.yaml"


def _resolve_env(value: str) -> str:
    """Substitute ${VAR:-default} or ${VAR} placeholders with env values."""
    pattern = re.compile(r"\$\{([^}^{]+)\}")

    def replacer(match):
        expr = match.group(1)
        if ":-" in expr:
            var, default = expr.split(":-", 1)
        else:
            var, default = expr, ""
        return os.environ.get(var.strip(), default.strip())

    if isinstance(value, str):
        return pattern.sub(replacer, value)
    return value


def _resolve_dict(d):
    """Recursively resolve env vars in a dict/list/scalar."""
    if isinstance(d, dict):
        return {k: _resolve_dict(v) for k, v in d.items()}
    if isinstance(d, list):
        return [_resolve_dict(v) for v in d]
    if isinstance(d, str):
        return _resolve_env(d)
    return d


@lru_cache(maxsize=1)
def load_config(config_path: str = None) -> dict:
    """Load and return the resolved configuration dictionary."""
    path = Path(config_path) if config_path else _CONFIG_PATH
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return _resolve_dict(raw)


def get_db_url(config: dict = None) -> str:
    """Build a SQLAlchemy-compatible PostgreSQL URL from config."""
    cfg = config or load_config()
    db  = cfg["database"]
    return (
        f"postgresql+psycopg2://{db['user']}:{db['password']}"
        f"@{db['host']}:{db['port']}/{db['name']}"
    )
