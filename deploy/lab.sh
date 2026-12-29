#!/bin/sh
set -eu
umask 077
mkdir -p state
export KUBECONFIG="$PWD/state/lab.yaml"
if [ -f "$KUBECONFIG" ] || kind get clusters | grep -qx sentinel-lab; then
  echo "Refusing to reuse a cluster or kubeconfig" >&2
  exit 1
fi
kind create cluster --name sentinel-lab --image kindest/node:v1.35.0 --kubeconfig "$KUBECONFIG" --wait 150s
kind get kubeconfig --name sentinel-lab --internal > state/internal.yaml
chmod 600 state/internal.yaml
kubectl --context kind-sentinel-lab create namespace sentinel-faults
