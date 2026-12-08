#!/usr/bin/env bash
# Build and deploy the API with AWS SAM.
# Prereqs: AWS SAM CLI + AWS credentials configured (`aws configure`).
#   ./deploy.sh                    # first run asks a few questions and saves samconfig.toml
#   ./deploy.sh https://my-ui.com  # also set the CORS origin for your deployed frontend
set -euo pipefail
cd "$(dirname "$0")"

# --build-in-source: run the Makefile here instead of copying the whole
# folder (including frontend/node_modules) to a scratch dir first.
sam build --build-in-source

if [[ -f samconfig.toml ]]; then
  if [[ $# -ge 1 ]]; then
    sam deploy --parameter-overrides "FrontendOrigin=$1"
  else
    sam deploy
  fi
else
  sam deploy --guided --capabilities CAPABILITY_IAM
fi
