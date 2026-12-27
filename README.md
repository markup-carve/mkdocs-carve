# mkdocs-carve

[![CI](https://img.shields.io/github/actions/workflow/status/markup-carve/mkdocs-carve/ci.yml?branch=main&label=CI)](https://github.com/markup-carve/mkdocs-carve/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/mkdocs-carve)](https://pypi.org/project/mkdocs-carve/)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

MkDocs plugin for `.crv` documentation pages, using the released Carve 0.2 engine. Carve and Markdown pages can share a site. Read the [Carve documentation](https://markup-carve.github.io/carve/) for the language syntax.

## Install

```sh
pip install mkdocs-carve
```

Requires MkDocs 1.6 or later.

## Usage

```yaml
plugins: [carve]
```

Report lint findings as build warnings, with style rules turned on one by one:

```yaml
plugins:
  - carve:
      lint: true
      lint_rules:
        heading-marker-mixed: on
```

Every option is described in the [guide](docs/guide.md#configuration).

## Documentation

- [Carve documentation](https://markup-carve.github.io/carve/)
- [Documentation index](docs/README.md)
- [Development](docs/development.md)
