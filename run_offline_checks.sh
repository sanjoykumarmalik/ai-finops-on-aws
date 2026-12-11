#!/usr/bin/env bash
# Runs every offline check in the companion repository: unit tests, SQL tests on
# DuckDB, CloudFormation linting (YAML files that are templates; configuration YAML such as
# routing_assumptions.yaml is skipped) and JSON syntax. No AWS account needed.
set -euo pipefail
cd "$(dirname "$0")"
dirs=(ch*/); for d in appendices back-matter; do [ -d "$d" ] && dirs+=("$d/"); done
python3 -m pytest -q -p no:cacheprovider "${dirs[@]}"
grep -l -Z 'AWSTemplateFormatVersion' ch*/*.yaml | xargs -0 -n1 cfn-lint
for f in $(find ./ch* $( [ -d appendices ] && echo ./appendices) -name '*.json'); do python3 -m json.tool "$f" > /dev/null; done
for f in $(find . -name '*.sh'); do bash -n "$f"; done
python3 ch03-unit-economics/cpso_calculator.py > /dev/null
echo "all offline checks passed"
