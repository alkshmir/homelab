## Deployment

Ref: [nspady/google-calendar-mcp (`@cocal/google-calendar-mcp` v2.8.1)](https://github.com/nspady/google-calendar-mcp)

This deploys `google-calendar-mcp` in a dedicated `hermes-mcp` namespace using **Service Account authentication** (no OAuth consent screen, no 7-day token expiration, no PVC required). Only read/write tools are exposed via `ENABLED_TOOLS` (`delete-event` is excluded).

### 1. Prepare Google Cloud Service Account

1. Open Google Cloud Console and enable the **Google Calendar API**.
1. Go to **IAM & Admin → Service Accounts** and create a Service Account (e.g. `calendar-mcp`).
1. Open the Service Account → **Keys → Add Key → Create new key (JSON)** and download the JSON file.
1. Open Google Calendar in your browser → **Settings and sharing** on your target calendar → **Share with specific people or groups** → add the Service Account email (`<name>@<project>.iam.gserviceaccount.com`) with permission **"Make changes to events"**.

### 2. Deploy manifests

1. Create the `hermes-mcp` namespace:
   ```bash
   kubectl apply --server-side -f ../namespace.yaml
   ```
1. Create `secret.yaml` from `secret-example.yaml` with your Service Account JSON and apply:
   ```bash
   cp secret-example.yaml secret.yaml
   # edit secret.yaml
   kubectl apply -f secret.yaml
   ```
   *(Or directly from the downloaded JSON file: `kubectl -n hermes-mcp create secret generic google-calendar-sa --from-file=service-account.json=/path/to/key.json`)*
1. Deploy NetworkPolicy and the MCP server:
   ```bash
   kubectl apply -f networkpolicy.yaml
   kubectl apply -f deployment.yaml
   kubectl -n hermes-mcp rollout status deployment/google-calendar-mcp --timeout=300s
   ```
1. Re-apply Hermes's `CiliumNetworkPolicy` so Hermes can reach `google-calendar-mcp` on port `3000`:
   ```bash
   kubectl apply -f ../../networkpolicy.yaml
   ```

### 3. Register in Hermes

```bash
kubectl -n hermes exec -it hermes -- hermes mcp add google-calendar \
  --url http://google-calendar-mcp.hermes-mcp.svc.cluster.local:3000
kubectl -n hermes exec hermes -- hermes mcp test google-calendar
kubectl -n hermes delete pod hermes
```

### Usage notes (Service Account)

- **`calendarId`**: `primary` refers to the Service Account's own empty calendar, and shared calendars do not appear in `list-calendars`. Tell Hermes your calendar ID (your Gmail address, e.g. `you@gmail.com`) once so it remembers to pass it as `calendarId`.
- **Attendees**: Google blocks inviting external attendees via a Service Account without Domain-Wide Delegation. Reading, searching, free/busy, creating, and updating your own events all work normally.

## Security design

- **Credential isolation**: Service Account key lives only in `hermes-mcp`, never mounted into the `hermes` Kata VM.
- **Delete disabled server-side**: `ENABLED_TOOLS` exposes only:
  - Read: `list-calendars`, `list-events`, `get-event`, `search-events`, `get-freebusy`, `get-current-time`, `list-colors`
  - Write (no delete): `create-event`, `create-events`, `update-event`, `respond-to-event`
  - Excluded: `delete-event` (`manage-accounts` is always registered by the server; disable it in Hermes with `hermes mcp configure google-calendar` if desired)
- **Hardened container**: `pod-security.kubernetes.io/enforce: restricted`, non-root UID `1000`, `readOnlyRootFilesystem: true`, all capabilities dropped, stateless (no PVC).
- **Network isolation**: `google-calendar-mcp` accepts TCP `3000` only from the `hermes` namespace and can only make outbound DNS + HTTPS (`443`) calls to the public internet.
