# Copyright (c) 2026 SAFEHR Data

.DEFAULT_GOAL := help

UV ?= uv
RUN = $(UV) run --locked --group test
ARGS ?=
HOOK ?=

.PHONY: help sync test typecheck pre-commit examples example-metadata example-sample example-series

help:
	@printf '%s\n' \
	  'make sync              Install locked development and test dependencies' \
	  'make test              Run pytest (optional ARGS="-q")' \
	  'make typecheck         Run ty across the project' \
	  'make pre-commit        Run all hooks (optional HOOK=ty)' \
	  'make examples          Run all three examples with their defaults' \
	  'make example-metadata  Print the default sample metadata dictionary' \
	  'make example-sample    Export the default pydicom sample' \
	  'make example-series    Export a series preview' \
	  'Pass script options with ARGS="..." to an individual example target.'

sync:
	$(UV) sync --locked --group test

test:
	$(RUN) pytest $(ARGS)

typecheck:
	$(RUN) ty check $(ARGS)

pre-commit:
	$(RUN) pre-commit run $(HOOK) --all-files $(ARGS)

examples:
	$(MAKE) example-metadata
	$(MAKE) example-sample
	$(MAKE) example-series

example-metadata:
	$(RUN) python -m examples.inspect_metadata $(ARGS)

example-sample:
	$(RUN) python -m examples.pydicom_samples $(ARGS)

example-series:
	$(RUN) python -m examples.preview_series $(ARGS)
