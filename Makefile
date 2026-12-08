# Used by `sam build` (template.yaml sets BuildMethod: makefile).
# Copies only the backend package and installs Linux wheels, so the
# frontend/ folder and macOS-built binaries never end up in the Lambda.

PY_VERSION ?= 3.12

build-AccessGraphFunction:
	cp -R app $(ARTIFACTS_DIR)/
	find $(ARTIFACTS_DIR) -name "__pycache__" -type d -prune -exec rm -rf {} +
	python3 -m pip install -r requirements-lambda.txt -t $(ARTIFACTS_DIR) \
		--platform manylinux2014_x86_64 --implementation cp \
		--python-version $(PY_VERSION) --only-binary=:all: --upgrade --quiet
