# OmaStrata

Omarchy bar widget for [Strata](https://github.com/Niko1221/Strata) local AI models.
Load, switch, stop, and monitor your models without leaving the bar.

![preview](preview.png)

## Features

- **One-click model control** — load Qwen3.6 35B Q4 (64K context, FP16 KV, CPU vision) or Inkling-2-Mini SQ-15 (8K, text-only).
- **Live GPU/RAM stats** — memory usage at a glance, refreshed every 15 s in the background.
- **Themed terminal monitor** — Strata's TUI monitor recolored to match your active Omarchy theme.
- **Web UI access** — open the Strata chat interface in your browser.
- **Safe operations** — switching/stopping requires confirmation; each action runs in its own transient systemd user unit so closing the popup never kills a model startup.
- **Loopback only** — the server is never exposed beyond `127.0.0.1`.
- **i18n** — English and Spanish included; other languages fall back to English.

## Requirements

| Dependency | Notes |
|---|---|
| [Strata Terminal](https://github.com/Niko1221/Strata) ≥ 0.1.78 | Installed at `~/.local/bin/strata` or on `$PATH` |
| Two saved presets | `qwen36-local` and `prueba-local` (created via `strata launch`) |
| NVIDIA GPU + `nvidia-smi` | For GPU memory stats (optional; panel works without it) |
| Omarchy 4.5 / 4.6+ | Bar widget facade |
| Python 3.10+ | System Python for the backend helper |
| systemd user session | Transient units for model operations |

No root access, no downloads, no automatic model start at login. Model files are never deleted.

## Install

```bash
omarchy plugin add https://github.com/parraletz/omastrata --enable
```

Or manually:

```bash
git clone https://github.com/parraletz/omastrata.git ~/.config/omarchy/plugins/io.github.parraletz.omastrata
omarchy plugin enable io.github.parraletz.omastrata
```

## Usage

- Click the layers icon on the bar (right section, next to Agents).
- Or from a terminal: `omarchy-shell io.github.parraletz.omastrata toggle`
- **Load** a model → confirmation if another is running → transient unit starts it.
- **Monitor** opens Strata's TUI in your terminal, themed to your Omarchy palette.
- **Open web UI** launches the Strata chat at `http://127.0.0.1:8080`.
- **Stop model** asks for confirmation, then shuts down the server.

## Configuration

The plugin reads your active Omarchy theme from:
```
~/.local/state/omarchy/current/theme/colors.toml
```

The themed monitor caches a patched copy of Strata's CLI at:
```
~/.cache/omarchy/strata-monitor/<version>-<hash>/
```

The installed Strata bundle is **never modified**. A theme change regenerates the cache on next monitor launch.

Operation state and logs live at:
```
~/.local/state/omarchy/strata/
```

## Removal

```bash
omarchy plugin disable io.github.parraletz.omastrata
omarchy plugin remove io.github.parraletz.omastrata
```

This removes the widget only. Your Strata installation, models, and presets are untouched.

## Development

```bash
python3 test_backend.py          # 7 unit tests
omarchy plugin validate .        # manifest + structure check
omarchy agent look plugin .      # screenshot + QML error report
```

After editing QML: `omarchy restart shell`.

## License

MIT — see [LICENSE](LICENSE).
