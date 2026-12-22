# wg-easy

wg-easy for baremetal kubernetes

## Preparation

- [MetalLB is set up](../../metallb)
- [Longhorn is set up](../../longhorn)

### Host kernel modules (`amd64` worker nodes)

`wg-easy` is scheduled onto `amd64` nodes (`nucboxg3-1`, `ak1plus-1`) and runs legacy `iptables` / `ip6tables` rules in `wg-quick`. Because this cluster runs `kube-proxy` in `nftables` mode and the `wg-easy` pod does not mount `/lib/modules`, the legacy netfilter modules are not automatically loaded after a node reboot (resulting in `modprobe: FATAL: Module ip6_tables not found` / `can't initialize ip6tables table 'nat'`).

On every `amd64` node that can run `wg-easy`, persist and load the required kernel modules on the host:

```bash
printf '%s\n' \
  ip_tables \
  iptable_filter \
  iptable_nat \
  ip6_tables \
  ip6table_filter \
  ip6table_nat \
  | sudo tee /etc/modules-load.d/wg-easy.conf

sudo modprobe -a ip_tables iptable_filter iptable_nat ip6_tables ip6table_filter ip6table_nat
```

Verify they are loaded:

```bash
lsmod | grep -E '^(ip6?_tables|ip6?table_(filter|nat)) '
```

## Deployment

```
k apply -f wg-easy.yaml
```

## Client Registration

access `wg-easy-frontend` external IP by browser

## Router

Configure your router to forward 51820/udp to `wg-svc`'s external IP

## Reference
https://github.com/wg-easy/wg-easy/wiki/Using-WireGuard-Easy-with-Kubernetes

