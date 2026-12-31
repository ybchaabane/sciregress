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
uv run --no-sync sciregress validate --strict examples/stencil/experiment.toml
uv run --no-sync sciregress run --strict examples/stencil/experiment.toml
```

Keep commits independently reviewable and write imperative Conventional
Commit subjects. Describe what you verified when opening a pull request.
Create a development branch from `main`, sign your commits, and open a pull
request back to `main`. GitHub checks all four supported Python versions before
merging. Use a merge commit to preserve the signatures on your commits.

Dependabot checks Python dependencies and GitHub Actions weekly. Review its
pull requests against the CI matrix before merging. When bumping the uv
binary in CI, update its version and checksum together.

The regular CI matrix tests the committed lockfile. The weekly CI run tests
a fresh dependency resolution across the same Python versions. To reproduce
that check, use `uv sync --upgrade --all-extras` in a disposable checkout, or
select **Test a fresh dependency resolution** when dispatching CI on GitHub.
