# Contributing

Thanks for considering a contribution. This project is a personal
decision-support tool, but the code is written to be reproducible and testable.

## Development setup

```powershell
uv sync
uv run sm init
uv run pytest -q
uv run ruff check src tests
uv run ruff format --check src tests
```

Python 3.12 or newer is required. `uv` is the recommended package manager. A
plain virtual environment also works:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
pip install "pytest>=8" "ruff==0.17.6"
```

## Ground rules

- **Never commit real portfolio data, broker exports, API keys, or `.env`.**
  Use files in `samples/` and the synthetic fixtures in `tests/` instead.
- Keep deterministic logic in `src/sm/` and keep generated reports out of Git.
  `data/` and `reports/` are ignored on purpose.
- Add or update a test for behaviour you change. The project favours small,
  explicit functions over clever abstractions.
- Run `ruff check` and `ruff format` before opening a pull request.
- Keep public data sources rate-limited and cached. Do not add code that
  redistributes vendor data.

## Pull request checklist

- [ ] `uv run pytest -q` passes.
- [ ] `uv run ruff check src tests` passes.
- [ ] `uv run ruff format --check src tests` passes.
- [ ] No new secrets, credentials, account numbers, or personal exports.
- [ ] New files are in the correct package or script folder.
