#!/usr/bin/env python3
"""Launch the Strata monitor with the active Omarchy theme colours.

Strata's monitor has a fixed dark/light/terminal palette with hard-coded
accents. This wrapper runs a cached copy of the monitor's Python package with
its background, foreground and accents replaced by the active Omarchy palette,
and selects the matching dark or light variant. The background is painted
explicitly instead of left transparent, which some terminals render as black.
The installed Strata bundle is never modified, and a theme change builds a new
cache entry the next time the monitor is opened.

Usage:
    monitor_theme.py --url http://127.0.0.1:8080
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
from pathlib import Path

PATCH_VERSION = "4"

# Strict hex color format: only these values may be substituted into Python source.
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$|^#[0-9a-fA-F]{3}$")


def _safe_color(value: str, fallback: str) -> str:
    """Return value only if it is a strict hex color; otherwise use fallback."""
    return value if _HEX_COLOR.match(value) else fallback

# Hex colours used by strata_cli's monitor, mapped to Omarchy's palette keys.
# The primary accent follows Omarchy's accent (blue in Catppuccin), not the
# monitor's old green; the background is painted explicitly so it is never
# left black by a transparent Textual surface.
COLOR_KEYS = {
    "#34d399": "accent",      # primary accent (bars, titles, LIVE)
    "#0c8a60": "accent",      # light-theme accent
    "#5aa9ff": "cyan",        # Reading state, PCIe (kept distinct from accent)
    "#f5c56b": "yellow",      # Queued state
    "#f28b82": "red",         # Error state
    "#59636b": "muted",       # rules and secondary labels
    "#22d3ee": "cyan",        # detail dashboard series
    "#fbbf24": "yellow",      # dashboard series
    "#a78bfa": "magenta",     # dashboard series
    "#ff8a98": "red",         # danger
    "#ff5a6e": "bright_red",  # danger border
    "#8e979f": "light_foreground",  # message row: muted but readable
    "#0e1113": "background",  # screen: the theme's real background
    "#161a1d": "background",  # shell: same background, no black panel
    "#eef1f3": "foreground",
    "#f9fafb": "background",
    "#ffffff": "lighter_background",
    "#221e1f": "foreground",
    "#6f6f6f": "muted",
    "#1f2a27": "selection",
    "#3a4146": "muted",
    "#087b9a": "cyan",
    "#946000": "yellow",
    "#7842af": "magenta",
    "#b01a2e": "red",
    "#e0283f": "bright_red",
    "#cfeadf": "selection",
    "#c9ced3": "muted",
    "#0a6b4a": "accent",
}

# Catppuccin-ish fallbacks, only used if the theme file lacks a key.
DEFAULTS = {
    "accent": "#89b4fa",
    "green": "#a6e3a1",
    "blue": "#89b4fa",
    "yellow": "#f9e2af",
    "red": "#f38ba8",
    "bright_red": "#f38ba8",
    "cyan": "#94e2d5",
    "magenta": "#f5c2e7",
    "muted": "#585b70",
    "foreground": "#cdd6f4",
    "light_foreground": "#bac2de",
    "background": "#1e1e2e",
    "darker_background": "#101019",
    "lighter_background": "#313244",
    "selection": "#45475a",
}


def _xdg(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value) if value else default


def strata_root() -> Path | None:
    """The installed terminal root (the directory holding strata_cli/)."""
    candidates = [shutil.which("strata"), str(Path.home() / ".local/bin/strata")]
    python = Path(sys.executable).resolve()
    if len(python.parents) >= 3:
        candidates.append(str(python.parents[2] / "bin/strata"))
    for candidate in candidates:
        if not candidate:
            continue
        try:
            path = Path(candidate).resolve()
        except OSError:
            continue
        root = path.parent.parent
        if (root / "strata_cli").is_dir():
            return root
    return None


def ensure_runtime() -> None:
    """Run under Strata's bundled Python, which carries Textual and Rich."""
    root = strata_root()
    if root is None:
        return
    python = (root / "python/bin/python3").resolve()
    if not python.is_file() or not os.access(python, os.X_OK):
        return
    current = Path(sys.executable).resolve()
    if os.environ.get("STRATA_MONITOR_DEBUG"):
        print(f"monitor-theme: runtime current={current} bundled={python} root={root}",
              file=sys.stderr, flush=True)
    # python/bin/python3 is a small shell wrapper that execs python3.12, so
    # sys.executable is the real binary inside the same runtime tree.
    if current == python or current.is_relative_to(root / "python"):
        return
    os.execv(str(python), [str(python), str(Path(__file__).resolve()), *sys.argv[1:]])


def read_theme() -> tuple[Path | None, dict[str, str]]:
    state = _xdg("XDG_STATE_HOME", Path.home() / ".local/state")
    config = _xdg("XDG_CONFIG_HOME", Path.home() / ".config")
    candidates = [
        state / "omarchy/current/theme/colors.toml",
        config / "omarchy/current/theme/colors.toml",
        state / "omarchy/current/theme/colors.toml",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        colors: dict[str, str] = {}
        try:
            import tomllib

            colors = {str(k): str(v) for k, v in tomllib.loads(text).items() if isinstance(v, str)}
        except Exception:
            for line in text.splitlines():
                match = re.match(r'\s*([A-Za-z_][\w-]*)\s*=\s*"([^"]+)"', line)
                if match:
                    colors[match.group(1)] = match.group(2)
        return path, colors
    return None, {}


def build_cache(root: Path, theme_path: Path, colors: dict[str, str]) -> Path:
    version = "unknown"
    try:
        version = (root / "VERSION").read_text(encoding="utf-8").strip() or version
    except OSError:
        pass
    theme_bytes = theme_path.read_bytes()
    digest = hashlib.sha256(PATCH_VERSION.encode() + b"\0" + theme_bytes).hexdigest()[:12]
    cache_root = _xdg("XDG_CACHE_HOME", Path.home() / ".cache") / "omarchy/strata-monitor"
    cache = cache_root / f"{version}-{digest}"
    if (cache / "ready").is_file():
        return cache

    cache_root.mkdir(parents=True, exist_ok=True)
    temporary = cache_root / f".tmp-{os.getpid()}"
    shutil.rmtree(temporary, ignore_errors=True)
    temporary.mkdir()
    try:
        shutil.copytree(
            root / "strata_cli",
            temporary / "strata_cli",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        if (root / "VERSION").is_file():
            shutil.copy2(root / "VERSION", temporary / "VERSION")

        mapping = {
            old: _safe_color(colors.get(key, ""), DEFAULTS.get(key, old))
            for old, key in COLOR_KEYS.items()
        }
        for source in (temporary / "strata_cli").rglob("*.py"):
            text = source.read_text(encoding="utf-8")
            patched = text
            for old, new in mapping.items():
                patched = re.sub(re.escape(old), new, patched, flags=re.IGNORECASE)
            if patched != text:
                source.write_text(patched, encoding="utf-8")

        (temporary / "ready").write_text("ok\n", encoding="utf-8")
        shutil.rmtree(cache, ignore_errors=True)
        os.replace(temporary, cache)
    finally:
        shutil.rmtree(temporary, ignore_errors=True)

    # Keep only the cache for the current theme/version.
    for entry in cache_root.iterdir():
        if entry.is_dir() and entry != cache and not entry.name.startswith(".tmp-"):
            shutil.rmtree(entry, ignore_errors=True)
    return cache


def main() -> int:
    debug = bool(os.environ.get("STRATA_MONITOR_DEBUG"))
    if debug:
        print(f"monitor-theme: start {sys.executable}", file=sys.stderr, flush=True)
    ensure_runtime()
    args = list(sys.argv[1:])

    root = strata_root()
    theme_path, colors = read_theme()
    if debug:
        print(f"monitor-theme: root={root} theme={theme_path} keys={len(colors)}", file=sys.stderr, flush=True)
    if root is not None and theme_path is not None and colors:
        try:
            sys.path.insert(0, str(build_cache(root, theme_path, colors)))
            # The patched package is first; the installed tree still supplies
            # the sibling modules the CLI imports (strata_control, serve, ...).
            sys.path.insert(1, str(root))
        except Exception as error:  # noqa: BLE001 - never block the monitor
            sys.stderr.write(f"strata-monitor-theme: {error}\n")

    if not any(arg == "--theme" or arg.startswith("--theme=") for arg in args):
        # Paint the patched theme background explicitly. "terminal" leaves
        # Textual transparent, which some terminals render as black.
        args += ["--theme", "light" if colors.get("mode") == "light" else "dark"]

    sys.argv = ["strata", "monitor", *args]
    try:
        from strata_cli.cli import main as strata_main
    except Exception:
        if os.environ.get("STRATA_MONITOR_DEBUG"):
            import traceback

            traceback.print_exc()
        os.execvp("strata", ["strata", "monitor", *args])
        raise
    return strata_main()


if __name__ == "__main__":
    raise SystemExit(main())
