"""
utils/logger.py
===============
Centralised logging factory for the Sales ETL Pipeline.

Features:
  - Coloured console output (via colorlog)
  - Rotating file handler (10 MB, 5 backups)
  - Single call: get_logger("module_name")
"""

import logging
import logging.handlers
import os
from pathlib import Path

try:
    import colorlog
    _HAS_COLOR = True
except ImportError:
    _HAS_COLOR = False

# ── Paths ─────────────────────────────────────────────────────────────────────
_ROOT     = Path(__file__).resolve().parent.parent
_LOG_DIR  = _ROOT / "logs"
_LOG_DIR.mkdir(parents=True, exist_ok=True)

_PIPELINE_LOG = _LOG_DIR / "pipeline.log"
_ERROR_LOG    = _LOG_DIR / "errors.log"

# ── Formats ───────────────────────────────────────────────────────────────────
_FMT      = "%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s"
_DATE_FMT = "%Y-%m-%d %H:%M:%S"

_COLOR_FMT = (
    "%(log_color)s%(asctime)s | %(levelname)-8s%(reset)s | "
    "%(cyan)s%(name)-20s%(reset)s | %(message)s"
)

_LOG_COLORS = {
    "DEBUG":    "white",
    "INFO":     "green",
    "WARNING":  "yellow",
    "ERROR":    "red",
    "CRITICAL": "bold_red",
}

# ── Internal registry so we don't add duplicate handlers ─────────────────────
_INITIALIZED: set = set()


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """
    Return a named logger with:
      - Coloured StreamHandler (INFO+)
      - RotatingFileHandler → logs/pipeline.log (INFO+)
      - RotatingFileHandler → logs/errors.log   (WARNING+)
    """
    logger = logging.getLogger(name)

    if name in _INITIALIZED:
        return logger

    logger.setLevel(level)

    # ── Console handler ───────────────────────────────────────────────────────
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)

    if _HAS_COLOR:
        ch.setFormatter(
            colorlog.ColoredFormatter(
                _COLOR_FMT, datefmt=_DATE_FMT, log_colors=_LOG_COLORS
            )
        )
    else:
        ch.setFormatter(logging.Formatter(_FMT, datefmt=_DATE_FMT))

    logger.addHandler(ch)

    # ── Rotating file handler — all levels ────────────────────────────────────
    fh = logging.handlers.RotatingFileHandler(
        _PIPELINE_LOG, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter(_FMT, datefmt=_DATE_FMT))
    logger.addHandler(fh)

    # ── Rotating file handler — errors only ───────────────────────────────────
    eh = logging.handlers.RotatingFileHandler(
        _ERROR_LOG, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    eh.setLevel(logging.WARNING)
    eh.setFormatter(logging.Formatter(_FMT, datefmt=_DATE_FMT))
    logger.addHandler(eh)

    logger.propagate = False
    _INITIALIZED.add(name)
    return logger
