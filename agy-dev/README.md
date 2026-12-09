# agy-dev

Isolated mobile-accessible Antigravity CLI (`agy`) development environment running inside a Kata Containers VM on `ak1plus-1`, managed via `agent-sandbox` (`agents.x-k8s.io/v1beta1` `Sandbox`).

## Architecture & Security

- **VM Isolation**: `runtimeClassName: kata-clh-runtime-rs` (Cloud Hypervisor VMM) pinned to `ak1plus-1` (`amd64` with KVM).
- **No Kubernetes API Access**: `automountServiceAccountToken: false` and all cluster/LAN traffic blocked by Cilium. Deployments are intended to go through Git PRs / GitOps instead of `kubectl` from inside the sandbox.
- **Network Policy** ([networkpolicy.yaml](./networkpolicy.yaml)):
  - **Ingress**: Deny all (`ingress: []`). Accessed via outbound HTTPS reverse tunnel (`agy --remote-control`).
  - **Egress**: DNS (`169.254.25.10:53` and `kube-system/kube-dns:53`), `gh-token-broker:8080` (for short-lived GitHub App tokens), and public internet (`0.0.0.0/0` excluding RFC1918 & link-local CIDRs) only.
- **GitHub Authentication**: Private key is isolated in [./token-broker](./token-broker). `git` (`git-credential-gh-broker`) and `gh` (wrapper in `~/.local/bin/gh`) transparently fetch 1-hour installation tokens without storing long-lived credentials in the sandbox.
- **Persistence**: `15Gi` Longhorn PVC mounted at `/home/dev` storing `agy`, `~/.gemini` credentials/conversations, `mise` (Go, Python), `rustup`/`cargo`, and repositories.

## Deployment

1. Apply namespace, network policy, bootstrap ConfigMap, and sandbox via Kustomize:
   ```bash
   kubectl apply -k .
   ```

2. Wait for bootstrap (OS packages, `agy`, `mise`, Go, Python, and Rust toolchain) to finish:
   ```bash
   kubectl -n agy-dev wait --for=condition=Ready pod/agy-dev --timeout=10m
   kubectl -n agy-dev logs -f agy-dev
   ```

## First-Time Sign-In & Mobile Remote Control

1. Attach to the sandbox as the `dev` user:
   ```bash
   kubectl -n agy-dev exec -it agy-dev -- su - dev
   ```

2. Start a persistent `tmux` session and launch `agy` with Remote Control enabled (set `SSH_CONNECTION=1` on first run to use the manual OAuth URL/code flow):
   ```bash
   tmux new -s agy
   SSH_CONNECTION=1 agy --remote-control
   ```
   Follow the printed OAuth URL in your browser and paste the authorization code back into the terminal.

3. Open [https://antigravity.google.com](https://antigravity.google.com) on your phone browser (optionally install as a PWA for push notifications) and select the sandbox instance.

## Suspend / Resume (`agent-sandbox`)

Pause the Kata VM while keeping the `/home/dev` Longhorn PVC intact:

```bash
kubectl -n agy-dev patch sandbox agy-dev --type=merge -p '{"spec":{"operatingMode":"Suspended"}}'
```

Resume it:

```bash
kubectl -n agy-dev patch sandbox agy-dev --type=merge -p '{"spec":{"operatingMode":"Running"}}'
```

## Verification Checks

```bash
# Confirm Kata guest kernel (not host kernel)
kubectl -n agy-dev exec agy-dev -- uname -a

# Confirm tools on PVC
kubectl -n agy-dev exec agy-dev -- su - dev -c 'agy --version && mise --version && go version && python --version && rustc --version && cargo --version'

# Confirm ServiceAccount token is not mounted
kubectl -n agy-dev exec agy-dev -- ls /var/run/secrets/kubernetes.io/serviceaccount

# Confirm network policy: internet allowed, k8s API & LAN blocked
kubectl -n agy-dev exec agy-dev -- curl -sSI --max-time 5 https://antigravity.google | head -n 1
kubectl -n agy-dev exec agy-dev -- curl -sk --max-time 5 https://10.233.0.1:443/version
kubectl -n agy-dev exec agy-dev -- curl -sk --max-time 5 https://192.168.1.137:6443/version
kubectl -n agy-dev exec agy-dev -- curl -sS --max-time 5 http://zot.zot.svc.cluster.local:5000/v2/
```
