# sciregress

Sciregress is a regression tool for scientific executables. It compares a reference
and candidate build by runtime and numerical output inside the same allocation.

Development is at the repository bootstrap stage. The installed CLI currently
provides help and version information.

## Development

On Linux, with Python 3.11–3.14 and uv installed, run:

```sh
uv sync --locked
uv run --no-sync sciregress --version
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv build --no-sources
```

## License

[Apache License 2.0](LICENSE).
