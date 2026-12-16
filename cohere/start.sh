#!/bin/sh
set -eu
"$COHERE_PYTHON" -m cohere.inference download
unset HF_TOKEN
"$COHERE_PYTHON" -m cohere.inference check
exec .venv/bin/python -m worker.temporal_worker
