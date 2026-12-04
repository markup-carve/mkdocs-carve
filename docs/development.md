# Development

## Setup and maintenance

```bash
pip install -e .[test]
pytest
```

`pyproject.toml` supports the published Carve 0.2 line, while
`constraints-ci.txt` pins the exact registry release used by CI. To
reproduce what CI measured, install under that constraints file:

```bash
pip install -e .[test] -c constraints-ci.txt
```

The two are deliberately different. `constraints-ci.txt` pins the engine so a
per-PR run states which engine produced its result and a green run stays green;
the daily `Scheduled suite` workflow installs unconstrained, so a new engine
release is noticed there rather than landing unannounced in a pull request. See
the comments in `constraints-ci.txt` for how the pin and the floor in
`pyproject.toml` are raised - they move for different reasons and not together.

The bundled `example/` directory is a complete MkDocs site (Carve homepage,
nested Carve page, a Markdown page, and nav entries) used by the end-to-end
build test. Build it directly with:

```bash
cd example
mkdocs build --strict
```
