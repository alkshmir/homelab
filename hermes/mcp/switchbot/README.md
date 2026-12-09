## Deployment

Ref: [OpenWonderLabs/switchbot-openapi-cli (`@switchbot/openapi-cli` v3.11.0)](https://github.com/OpenWonderLabs/switchbot-openapi-cli)

This deploys the official SwitchBot MCP server in the isolated `hermes-mcp` namespace so `SWITCHBOT_TOKEN` and `SWITCHBOT_SECRET` never enter the Hermes Kata VM. No PVC is required (stateless token/secret auth).

### 1. Obtain SwitchBot API credentials

1. Open the SwitchBot app → **Profile → Preferences → About** (app v9.0+).
1. Tap **App Version** 10 times to unlock **Developer Options**.
1. Open **Developer Options → Get Token** and copy your **Token** and **Secret**.
1. Generate a random Bearer token for the HTTP MCP server:
   ```bash
   openssl rand -hex 24
   ```

### 2. Deploy manifests

1. Ensure the `hermes-mcp` namespace exists:
   ```bash
   kubectl apply --server-side -f ../namespace.yaml
   ```
1. Create `secret.yaml` from `secret-example.yaml` and apply:
   ```bash
   cp secret-example.yaml secret.yaml
   # edit secret.yaml (SWITCHBOT_TOKEN, SWITCHBOT_SECRET, SWITCHBOT_MCP_TOKEN)
   kubectl apply -f secret.yaml
   ```
1. Deploy NetworkPolicy and the MCP server:
   ```bash
   kubectl apply -f networkpolicy.yaml
   kubectl apply -f deployment.yaml
   kubectl -n hermes-mcp rollout status deployment/switchbot-mcp --timeout=300s
   ```
1. Re-apply Hermes's `CiliumNetworkPolicy` so Hermes can reach `switchbot-mcp` on port `8765`:
   ```bash
   kubectl apply -f ../../networkpolicy.yaml
   ```

### 3. Register in Hermes

```bash
kubectl -n hermes exec -it hermes -- hermes mcp add switchbot \
  --url http://switchbot-mcp.hermes-mcp.svc.cluster.local:8765/mcp \
  --auth header
# When prompted, confirm auth (Y) and enter <SWITCHBOT_MCP_TOKEN> as the Bearer token.

kubectl -n hermes exec hermes -- hermes mcp test switchbot
kubectl -n hermes delete pod hermes
```

## Security design

- **Credential isolation**: `SWITCHBOT_TOKEN` and `SWITCHBOT_SECRET` live only in `hermes-mcp`, never mounted into the `hermes` Kata VM.
- **Built-in destructive-command guard**: `--tools default` (18 tools) blocks destructive actions such as Smart Lock `unlock` / `deadbolt` and Garage Door `open`. Change `--tools` to `readonly` (15 tools) in `deployment.yaml` for sensors/status only.
- **Bearer auth required**: `switchbot mcp serve --bind 0.0.0.0` enforces `Authorization: Bearer <SWITCHBOT_MCP_TOKEN>` on every `/mcp` request (`/healthz` stays unauthenticated for kubelet probes).
- **Hardened container**: `pod-security.kubernetes.io/enforce: restricted`, non-root UID `1000`, `readOnlyRootFilesystem: true`, all capabilities dropped.
- **Network isolation**: Accepts TCP `8765` only from the `hermes` namespace; outbound traffic restricted to DNS + public HTTPS (`443`) and MQTT over TLS (`8883`).
