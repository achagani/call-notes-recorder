#!/usr/bin/env bash
# Test publisher: record the session path, never use the network.
set -u
printf '%s\n' "${1:-}" >>"${PUBLISH_STUB_LOG:?PUBLISH_STUB_LOG required}"
