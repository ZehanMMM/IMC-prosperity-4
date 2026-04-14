# btv2

Replay backtester for IMC Prosperity 4 tutorial strategies.

## Installation

This documentation assumes the package is installed in your Prosperity replay Conda environment.

```bash
conda activate imc_prosperity_4
cd /Users/chxie/Desktop/imc_prosperity/btv2
python -m pip install -e .
```

## Basic Usage

```bash
btv2 example/template.py 0 --print-output false
```

Run the command from the directory where the strategy script is managed, because output files are written under a local `backtests/` directory by default.

When `--vis true` is enabled, `btv2` opens a local dashboard on `http://127.0.0.1:8765/` and reuses the same local server across runs instead of starting a new random-port dashboard every time.

Day expressions accepted by the positional `days` arguments:

- `R`: all available days in round `R` (example: `1`)
- `R-D`: round `R`, day `D` (example: `1-0`)
- `R--D`: round `R`, day `-D` (example: `1--1`)

If no day expression is provided, the CLI defaults to round `0`.

## CLI Reference

Boolean options accept: `true`, `false`, `1`, `0`, `yes`, `no`, `on`, `off`, `t`, `f`, `y`, `n` (case-insensitive).

| Argument | Type | Allowed Values | Default | Description |
|---|---|---|---|---|
| `algorithm` | positional `Path` | Any readable Python file path | Required | Strategy module path. The module must expose a `Trader` class. |
| `days` | positional `list[str]` | `R`, `R-D`, `R--D` | `0` | Round/day selection expressions. Multiple values are allowed. |
| `--data-root` | `Path` | Any existing directory path | Package resources | Overrides packaged data location with a custom data directory. |
| `--match-mode` | `enum` | `none`, `worse`, `all` | `worse` | Market-trade matching rule for passive fills. `none`: disabled. `worse`: only strictly price-improving fills. `all`: inclusive price matching. |
| `--continue-multi-order` | `bool` | Boolean | `true` | If `true`, continue matching additional orders after a market-trade match. If `false`, stop at first matched order per side. |
| `--clip-to-limit` | `bool` | Boolean | `true` | Position-limit handling. If `true`, order quantities are clipped to limits. If `false`, all orders for the breached product are dropped. |
| `--strict-type-check` | `bool` | Boolean | `true` | Validates output order types (`symbol: str`, `price: int`, `quantity: int`) and raises on violations. |
| `--print-output` | `bool` | Boolean | `true` | If `true`, prints strategy stdout during replay while still capturing it for logs. |
| `--show-progress` | `bool` | Boolean | `true` | Enables progress display during replay. |
| `--write-output` | `bool` | Boolean | `true` | Writes output files to disk. If `false`, no `.log` or `.json` file is created. |
| `--out-file` | `Path` | Any path | Auto-generated under `backtests/` | Output target path. If omitted, a timestamped filename is generated. |
| `--output-format` | `enum` | `official_text`, `json`, `both` | `both` | Controls output artifact format. |
| `--merge-pnl` | `bool` | Boolean | `true` | When multiple day specs are provided, carries forward end-of-day PnL offsets into merged output. |
| `--merge-timestamps` | `bool` | Boolean | `true` | When merging multiple runs, offsets later timestamps to produce a continuous timeline. |
| `--vis` | `bool` | Boolean | `true` | Opens the visualizer after output generation. Ignored automatically when `--write-output false`. |
| `--version` | flag | N/A | `false` | Prints installed package version and exits. |

## Output Path Behavior

- With default settings, outputs are written under `./backtests/<timestamp>.log` and `./backtests/<timestamp>.json`.
- If `--output-format official_text` is selected, only a text file is written.
- If `--output-format json` is selected, only a JSON file is written.
- If `--out-file` is provided, that path is used as the base target according to the selected output format.
