#!/usr/bin/env bash
# Installs the Terraform of .terraform-version into a folder, after comparing the checksum.
# The checksum is the line linux_amd64 of terraform_1.17.0_SHA256SUMS on releases.hashicorp.com.
set -euo pipefail

target="${1:?usage: install_terraform.sh <folder>}"
version="1.17.0"
sha256="c168cab7c637a8769fdb90089ddd19de701bc6ff8aca64dc2e2185fe46f59f67"

root="$(cd "$(dirname "$0")/../.." && pwd)"
if [ "$(tr -d '[:space:]' < "$root/.terraform-version")" != "$version" ]; then
  echo "install_terraform.sh: .terraform-version changed, update the version and the checksum here" >&2
  exit 1
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
zip="terraform_${version}_linux_amd64.zip"
curl --fail --silent --show-error --location --proto '=https' --retry 3 \
  --output "$work/$zip" "https://releases.hashicorp.com/terraform/$version/$zip"
echo "$sha256  $work/$zip" | sha256sum --check --quiet
mkdir -p "$target"
unzip -q -o "$work/$zip" terraform -d "$target"
"$target/terraform" version
