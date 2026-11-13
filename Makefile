# Copyright (c) 2026 SAFEHR Data

.DEFAULT_GOAL := help

UV ?= uv
RUN = $(UV) run --locked --group test
ARGS ?=
HOOK ?=

.PHONY: help sync app test typecheck pre-commit examples example-metadata example-sample example-series download-samples

help:
	@printf '%s\n' \
	  'make sync              Install locked development and test dependencies' \
	  'make app               Start the Streamlit review app' \
	  'make download-samples  Fetch five DICOM samples for the dashboard' \
	  'make test              Run pytest with a coverage report (optional ARGS="-q")' \
	  'make typecheck         Run ty across the project' \
	  'make pre-commit        Run all hooks (optional HOOK=ty)' \
	  'make examples          Run all three examples with their defaults' \
	  'make example-metadata  Print the default sample metadata dictionary' \
	  'make example-sample    Export the default pydicom sample' \
	  'make example-series    Export a series preview' \
	  'Pass script options with ARGS="..." to an individual example target.'

sync:
	$(UV) sync --locked --group test

app:
	$(RUN) python -m pixl_validate.create_user --ensure-admin
	$(RUN) streamlit run app.py $(ARGS)

download-samples:
	$(RUN) python -m examples.download_samples $(ARGS)

test:
	$(RUN) pytest --cov --cov-report=term-missing $(ARGS)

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
