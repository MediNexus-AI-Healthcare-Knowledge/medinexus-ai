#!/usr/bin/env bash
# Installs the checking tools for GitHub Actions on Linux, each at a fixed version with a known checksum.
# Usage: scripts/install_tools.sh <folder> <tool> [<tool> ...]
set -euo pipefail
folder="$1"
shift
mkdir -p "$folder"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
github=https://github.com

install_tool() { # name, address, checksum
  curl --fail --silent --show-error --location --retry 3 --output "$work/download" "$2"
  echo "$3  $work/download" | sha256sum --check --quiet
  if [[ "$2" == *.tar.gz ]]; then
    tar --extract --gzip --file "$work/download" --directory "$folder" "$1"
  else
    mv "$work/download" "$folder/$1"
  fi
  chmod +x "$folder/$1"
}

for tool in "$@"; do
  case "$tool" in
    actionlint) install_tool actionlint "$github/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz" 8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8 ;;
    bicep) install_tool bicep "$github/Azure/bicep/releases/download/v0.50.24/bicep-linux-x64" 34ed5bae619f0f3ed2a131ea8b297a4a7236ca848ff31118a36732b52885a01f ;;
    gitleaks) install_tool gitleaks "$github/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz" 551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb ;;
    kubeconform) install_tool kubeconform "$github/yannh/kubeconform/releases/download/v0.8.0/kubeconform-linux-amd64.tar.gz" 9bc2bffbf71f261128533edaf912153948b7ff238f9a531ae6d34466ec287883 ;;
    kubectl) install_tool kubectl "https://dl.k8s.io/release/v1.34.2/bin/linux/amd64/kubectl" 9591f3d75e1581f3f7392e6ad119aab2f28ae7d6c6e083dc5d22469667f27253 ;;
    trivy) install_tool trivy "$github/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz" c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6 ;;
    *) echo "unknown tool: $tool" >&2 && exit 1 ;;
  esac
done
