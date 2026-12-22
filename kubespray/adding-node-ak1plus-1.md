# Adding Worker Node `ak1plus-1` (Kubernetes v1.36.4 / Kubespray v2.32.0)

Performed on 2026-12-10. Added `ak1plus-1` (`192.168.1.98`) as a Kubernetes worker node, enabled Longhorn storage, and installed Kata Containers.

- Previous node addition log: [adding-node.md](./adding-node.md)
- Latest cluster upgrade log: [upgrading-cluster-1.36.md](./upgrading-cluster-1.36.md)

---

## 1. Environment

| Node | IP | Hardware / OS | Role |
| :--- | :--- | :--- | :--- |
| `node1-master` | `192.168.1.137` | Raspberry Pi 4 / Debian 12 (`arm64`) | `kube_control_plane`, `etcd`, `kube_node` |
| `node2-worker` | `192.168.1.118` | Raspberry Pi 5 / Debian 12 (`arm64`) | `kube_node` |
| `nucboxg3-1` | `192.168.1.99` | NucBox G3 / Debian 13 Trixie (`amd64`) | `kube_node` |
| **`ak1plus-1`** | **`192.168.1.98`** | **AK1Plus (Intel N95 4C / 15GiB RAM / 452GiB SSD) / Debian 13.8 Trixie (`amd64`)** | **`kube_node`** |

- Kubespray: `v2.32.0` (`9751ea6f6`, `ansible-core 2.19.15`, `Python 3.12.1`)
- Kubernetes: `v1.36.4` / `containerd://2.3.5` / `runc 1.4.3`
- CNI: Cilium `1.20.2` (`identityAllocationMode: crd`)
- `kube-proxy`: `nftables` mode
- Longhorn: `v1.12.2`
- Kata Containers: `kata-deploy` `4.4.0`

---

## 2. Preparation

1. **Static IP configuration (`ak1plus-1`)**
   - Verified `192.168.1.98/24` (gateway `192.168.1.254`) is statically configured in `/etc/network/interfaces`.
2. **etcd snapshot backup (`node1-master`)**
   ```bash
   sudo ETCDCTL_API=3 /usr/local/bin/etcdctl \
     --endpoints=https://127.0.0.1:2379 \
     --cacert=/etc/ssl/etcd/ssl/ca.pem \
     --cert=/etc/ssl/etcd/ssl/member-node1-master.pem \
     --key=/etc/ssl/etcd/ssl/member-node1-master-key.pem \
     snapshot save /tmp/etcd-snapshot-pre-ak1plus-1.db

   sudo /usr/local/bin/etcdutl snapshot status /tmp/etcd-snapshot-pre-ak1plus-1.db -w table
   ```
   - Snapshot saved (`HASH: 1fc68e30`, `REVISION: 1131420777`, `TOTAL KEYS: 1227`, `118 MB`, `VERSION: 3.6.0`).
3. **Longhorn prerequisites (`ak1plus-1`)**
   ```bash
   sudo apt-get update && sudo apt-get install -y open-iscsi cryptsetup
   sudo modprobe iscsi_tcp
   echo iscsi_tcp | sudo tee /etc/modules-load.d/iscsi.conf
   sudo systemctl enable --now iscsid
   ```
4. **Inventory update and sync**
   - Added `ak1plus-1` (`192.168.1.98`) under `all.hosts` and `kube_node.hosts` in [hosts.yaml](./inventory/hosts.yaml).
   - Synced inventory to `kubespray/kubespray/inventory/mycluster/` using `rsync -av --delete --exclude='credentials/'` and verified with `ansible-inventory --graph` and `scale.yml --syntax-check`.

---

## 3. Running Kubespray

### 3.1 Refresh facts (`playbooks/facts.yml`)

```bash
cd kubespray/kubespray
./venv/bin/ansible-playbook -i inventory/mycluster/hosts.yaml \
  -u shira -b -v playbooks/facts.yml | tee ../facts-ak1plus-1.log
```

```text
PLAY RECAP *********************************************************************
ak1plus-1                  : ok=21   changed=2    unreachable=0    failed=0    skipped=16   rescued=0    ignored=0
node1-master               : ok=34   changed=1    unreachable=0    failed=0    skipped=21   rescued=0    ignored=0
node2-worker               : ok=21   changed=1    unreachable=0    failed=0    skipped=16   rescued=0    ignored=0
nucboxg3-1                 : ok=21   changed=1    unreachable=0    failed=0    skipped=16   rescued=0    ignored=0
```

### 3.2 Issue during first `scale.yml` run

- **Symptom**: `TASK [kubernetes/preinstall : Remove search/domain/nameserver options before block]` (`roles/kubernetes/preinstall/tasks/0060-resolvconf.yml:24`) failed with:
  ```text
  failed: [ak1plus-1] (item=[None, 'search\\s']) => {"msg": "Path  does not exist !", "rc": 257}
  ```
- **Cause**: On hosts without `/etc/resolvconf` (`resolvconf: false`), Ansible 2.19 evaluates the empty Jinja2 expressions for `base` and `head` in `0020-set_facts.yml` as `null` (`None`), which is not filtered out by `difference([''])` in `0060-resolvconf.yml`.
- **Workaround**: Passed `-e '{"base": "", "head": ""}'` via extra-vars without modifying the Kubespray submodule.

### 3.3 Second `scale.yml` run (succeeded)

```bash
./venv/bin/ansible-playbook -i inventory/mycluster/hosts.yaml \
  -u shira -b -v scale.yml \
  --limit=ak1plus-1 \
  -e '{"base": "", "head": ""}' | tee ../scale-ak1plus-1-2.log
```

```text
PLAY RECAP *********************************************************************
ak1plus-1                  : ok=459  changed=79   unreachable=0    failed=0    skipped=537  rescued=0    ignored=0
```

- Completed in **5m 9s** with `failed=0` (swap disabled automatically, `containerd 2.3.5` / `runc 1.4.3` / `kubelet v1.36.4` installed, and node joined via `kubeadm`).
- Because Cilium now runs with `identityAllocationMode: crd`, the `/etc/cilium/certs/cert.crt` issue previously seen in [adding-node.md](./adding-node.md) did not occur and `cilium` started cleanly.

---

## 4. Longhorn & Kata Containers Setup

1. **Enable Longhorn default disk**
   - Verified `longhorn-manager`, `longhorn-csi-plugin`, `engine-image`, and `instance-manager` pods were `Running` on `ak1plus-1`.
   - Since `create-default-disk-labeled-nodes` is `true`, labeled the node:
     ```bash
     kubectl label node ak1plus-1 node.longhorn.io/create-default-disk=true
     ```
   - Confirmed `nodes.longhorn.io/ak1plus-1` became `READY: True` / `SCHEDULABLE: True` with `/var/lib/longhorn/` recognized (~440.2 GiB available, SMART status `PASSED`).
2. **Install Kata Containers**
   - Re-ran `kata-deploy` `v4.4.0` per [kata/README.md](../kata/README.md):
     ```bash
     helm upgrade --install kata-deploy oci://ghcr.io/kata-containers/kata-deploy-charts/kata-deploy \
       --namespace kata-system --create-namespace \
       --version 4.4.0 \
       --values ../kata/values.yaml \
       --timeout 10m
     ```
   - Verified both `ak1plus-1` and `nucboxg3-1` carry `katacontainers.io/kata-runtime=true`.
   - Ran a smoke test pod pinned to `ak1plus-1` with `runtimeClassName: kata` and confirmed it booted on the Kata guest kernel (`Linux 6.18.62`).

---

## 5. Final Verification

```text
NAME           STATUS   ROLES           AGE    VERSION   INTERNAL-IP     EXTERNAL-IP   OS-IMAGE                         KERNEL-VERSION                  CONTAINER-RUNTIME
ak1plus-1      Ready    <none>          8m     v1.36.4   192.168.1.98    <none>        Debian GNU/Linux 13 (trixie)     6.12.43+deb13-amd64 (amd64)     containerd://2.3.5
node1-master   Ready    control-plane   689d   v1.36.4   192.168.1.137   <none>        Debian GNU/Linux 12 (bookworm)   6.6.62+rpt-rpi-v8 (arm64)       containerd://2.3.5
node2-worker   Ready    <none>          689d   v1.36.4   192.168.1.118   <none>        Debian GNU/Linux 12 (bookworm)   6.12.115+rpt-rpi-2712 (arm64)   containerd://2.3.5
nucboxg3-1     Ready    <none>          479d   v1.36.4   192.168.1.99    <none>        Debian GNU/Linux 13 (trixie)     6.12.90+deb13.1-amd64 (amd64)   containerd://2.3.5
```

- **System pods on `ak1plus-1`**: `cilium` (1/1), `kube-proxy` (`Using nftables Proxier`, 1/1), `nodelocaldns` (1/1), and `metallb-speaker` (4/4) all `Running`.
- **Network smoke test from `ak1plus-1`**: DNS resolution via `nodelocaldns` (`169.254.25.10`), Kubernetes API ClusterIP (`https://10.233.0.1:443/version` -> `v1.36.4`), and cross-node Service connectivity (`http://zot.zot.svc.cluster.local:5000/v2/` -> HTTP `200`) all succeeded.
- **Longhorn**: All 7 volumes `attached / healthy`; `ak1plus-1` default disk `Ready / Schedulable`.
- **Kata Containers**: Both `ak1plus-1` and `nucboxg3-1` labeled `katacontainers.io/kata-runtime=true`; smoke test passed.
- **Cluster-wide pods**: 0 pods in non-`Running` / non-`Succeeded` state.

---

## 6. Post-Setup Note: `wg-easy` Kernel Modules (2026-12-22)

After a power outage reboot, `wg-easy` was rescheduled onto `ak1plus-1` and entered `CrashLoopBackOff` during `wg-quick up wg0` (`modprobe: FATAL: Module ip6_tables not found` / `ip6tables (legacy): can't initialize ip6tables table 'nat'`).

- **Cause**: Both `ak1plus-1` and `nucboxg3-1` have the `ip_tables`/`ip6_tables` modules installed on the host, but because `kube-proxy` runs in `nftables` mode they are not loaded automatically on boot, and the `wg-easy` pod does not mount `/lib/modules`.
- **Fix**: Persisted and loaded `ip_tables`, `iptable_filter`, `iptable_nat`, `ip6_tables`, `ip6table_filter`, and `ip6table_nat` via `/etc/modules-load.d/wg-easy.conf` on both `ak1plus-1` and `nucboxg3-1`. See [wireguard/kube/README.md](../wireguard/kube/README.md) for the exact commands when adding future `amd64` nodes.
