# token-broker

Minimal GitHub App installation access token broker that isolates the GitHub App private key outside the `agy-dev` sandbox.

## Architecture & Security

- Runs in a dedicated `gh-token-broker` namespace with `automountServiceAccountToken: false`, `runAsNonRoot`, `readOnlyRootFilesystem: true`, and all Linux capabilities dropped.
- [broker.py](./broker.py) uses only Python 3 standard library + `openssl` (no third-party pip dependencies) and is packaged via Kustomize `configMapGenerator` ([kustomization.yaml](./kustomization.yaml)).
- **Network Policy** ([networkpolicy.yaml](./networkpolicy.yaml)):
  - **Ingress**: Only `agy-dev` Pod (`namespace: agy-dev`, `app: agy-dev`) on `8080/TCP`.
  - **Egress**: Only DNS (`53/UDP`, `53/TCP`) and public internet HTTPS (`443/TCP`) for GitHub API.

## Deployment

1. Create the namespace and `gh-app-credentials` Secret directly from your downloaded `.pem` private key (do not commit credentials to Git):
   ```bash
   kubectl apply -f namespace.yaml
   kubectl -n gh-token-broker create secret generic gh-app-credentials \
     --from-literal=app_id="<APP_ID>" \
     --from-literal=installation_id="<INSTALLATION_ID>" \
     --from-file=private-key.pem="/path/to/your-app.private-key.pem"
   ```

2. Deploy via Kustomize:
   ```bash
   kubectl apply -k .
   kubectl -n gh-token-broker rollout status deployment/gh-token-broker
   ```

3. Apply the updated `agy-dev` manifests (`kubectl apply -k ..`) so `agy-dev` can fetch tokens from `gh-token-broker`.

## Key Rotation

Replace the Secret and restart the deployment (no changes needed inside `agy-dev`):

```bash
kubectl -n gh-token-broker create secret generic gh-app-credentials \
  --from-literal=app_id="<APP_ID>" \
  --from-literal=installation_id="<INSTALLATION_ID>" \
  --from-file=private-key.pem="/path/to/new.private-key.pem" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n gh-token-broker rollout restart deployment/gh-token-broker
```
