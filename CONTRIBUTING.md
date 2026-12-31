# Contributing

Use Linux with a Python version from 3.11 through 3.14. From a checkout,
install the locked development dependencies and scientific extras with uv:

```sh
uv sync --locked --all-extras
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pytest
```

The GitHub Actions matrix covers Python 3.11–3.14 and exercises the scientific
extras. Use `uv sync --locked --extra hdf5`, for example, to work with one
optional reader. Reader tests skip when their optional dependencies are
absent. Install all extras for changes that affect shared readers.

With a C compiler, build and run the [stencil example](examples/stencil/README.md):

```sh
sh examples/stencil/build.sh
uv run --no-sync sciregress run examples/stencil/experiment.toml
```

Keep commits independently reviewable and write imperative Conventional
Commit subjects. Describe what you verified when opening a pull request.
