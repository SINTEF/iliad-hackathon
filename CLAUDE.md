# CLAUDE.md

## Coding Conventions, General

- KISS. Keep it simple stupid.
- Atomic commits.
- Prefer Bash/Zsh scripts or Python
- Use conventional commits

## Coding Conventions, Python

- Always use the logging module.
- For scripts, 
  - Avoid progress bars (tqdm, rich, etc) They don't log well.
  - Ops taking longer than 60 seconds (downloads, etc) should have regular updates logged.
    - Include time used  / remaining / (estimated) total.
- For Jupyter notebooks,
  - Progress bars (tqdm, rich, etc) are encouraged.
- Format code with ruff (follows black/pep8).
- Use `uv` for package and environment management.
- Follow docstrings style from Scipy/Numpy
- Do not use positional command line arguments. Always be explicit.
- Follow PEP 484 for (static) typing. Use MyPy for checking.

## Other Fun Rules

### Mac

- I use MacOS which has a 256 open file limit in the terminal. We may need to raise this (when doing parallel downloads and other fun GDAL stuff).

### Microsoft Planetary Computer

- Tokens expire quickly. Make sure to always have a fresh token before starting downloads.

## Working Rules

- Do not do large runs yourself. Always give me the command to run and I will run it in my own terminal shell.
- You are allowed to run small tests scripts. They should have good logging so I can inspect what's going on myself.

