# moneyfarm

[![Actions Status][actions-badge]][actions-link]
[![Documentation Status][rtd-badge]][rtd-link]

[![PyPI version][pypi-version]][pypi-link]
[![Conda-Forge][conda-badge]][conda-link]
[![PyPI platforms][pypi-platforms]][pypi-link]

[![GitHub Discussion][github-discussions-badge]][github-discussions-link]

<!-- SPHINX-START -->

<!-- prettier-ignore-start -->
[actions-badge]:            https://github.com/org/moneyfarm/workflows/CI/badge.svg
[actions-link]:             https://github.com/org/moneyfarm/actions
[conda-badge]:              https://img.shields.io/conda/vn/conda-forge/moneyfarm
[conda-link]:               https://github.com/conda-forge/moneyfarm-feedstock
[github-discussions-badge]: https://img.shields.io/static/v1?label=Discussions&message=Ask&color=blue&logo=github
[github-discussions-link]:  https://github.com/org/moneyfarm/discussions
[pypi-link]:                https://pypi.org/project/moneyfarm/
[pypi-platforms]:           https://img.shields.io/pypi/pyversions/moneyfarm
[pypi-version]:             https://img.shields.io/pypi/v/moneyfarm
[rtd-badge]:                https://readthedocs.org/projects/moneyfarm/badge/?version=latest
[rtd-link]:                 https://moneyfarm.readthedocs.io/en/latest/?badge=latest

<!-- prettier-ignore-end -->

## Textual TUI

This project includes a minimal Bloomberg-like TUI built with [Textual](https://textual.textualize.io/).

### Run

1. Set your Alpha Vantage API key:

```bash
export ALPHAVANTAGE_API_KEY=your_key_here
```

2. Launch the TUI:

```bash
uv run moneyfarm-tui
```

or

```bash
python -m moneyfarm.tui.main
```

### Features

- Search by ticker or ISIN (ISIN via symbol search) and fetch equities.
- Fetch FX series with pairs like `EUR/USD`.
- Choose frequency: Intraday, Daily, Weekly, Monthly.
- Optional date range filtering.

### Tests

Activate your environment and run tests:

```bash
source .venv/bin/activate
pytest -q
```
