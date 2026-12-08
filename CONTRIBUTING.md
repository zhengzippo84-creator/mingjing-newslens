# Contributing

Thanks for considering a contribution to 明镜 NewsLens.

## Local development

```bash
git clone <your-repo-url>
cd 明镜-news-lens

python -m pip install -r requirements.txt
python server.py
```

Default address:

```text
http://127.0.0.1:8899/
```

Source mode opens a console window.  The packaged Windows build uses a system
tray icon instead.

## Run tests

```bash
python -m unittest discover -s tests
```

The offline test suite covers text normalisation, classification, credibility,
clustering, comment analysis and SQLite behaviour.  It does not require network
access.

## Coding style

- Python: keep modules small, use type hints, prefer stdlib unless a dependency
  is justified.
- Avoid adding heavyweight dependencies; the local app should stay runnable on
  ordinary Windows machines.
- UI should remain local-first, Chinese-friendly and readable in both themes.
- Any credibility signal, classifier keyword or comment theme should stay
  explainable.  Avoid turning the scoring layer into a black box.

## Build a portable Windows exe

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
```

The output is `明镜.exe` in the repository root.

## Commit style

Short, imperative subjects are preferred:

```text
fix: retry translation on 429
feat: add light theme toggle
docs: explain release build
```

## Pull requests

1. Fork and create a branch.
2. Keep changes focused.
3. Add tests for deterministic logic when possible.
4. Run the offline test suite.
5. Describe what changed and why.
