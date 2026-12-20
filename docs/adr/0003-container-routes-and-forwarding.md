# ADR 0003: The container's routes and IP forwarding

Status: accepted

## Context

Docker and Podman give each container an address, a subnet route and usually a default route, on each of its interfaces. `runcvm-ctr-entrypoint` moves each interface's address to the VM. It then joins the interface to a bridge (`br-<interface>`) with the VM's tap device. The container keeps no address of its own on the network.

After it moves the addresses, `runcvm-ctr-entrypoint` adds these routes and addresses in the container's network namespace:

- on each bridge, the interface's subnet route;
- on the bridge of the interface that holds the default route, the default route;
- on that bridge, RunCVM's bridge address (`RUNCVM_BRIDGE_IP`, `169.254.53.1` by default), as the bridge's only address;
- where the VM reaches RunCVM's DNS address on its link, that address (`RUNCVM_DNS_IP`, `169.254.53.53` by default) on the bridge.

The container adds no IPv6 routes. The VM holds the container's IPv6 address and its IPv6 routes.

Each subnet route and the default route has the same destination and gateway as the route that Docker or Podman gave the interface. These routes have costs:

- With IPv4 forwarding on, the subnet route and the default route let the container route packets to the VM. A peer that sends a frame to the bridge's MAC address reaches the VM through the container's IP stack, not through the bridge. Bridge-family firewall rules do not see this path.
- Traffic that the container sends through the default route leaves with the source address `169.254.53.1`. The network does not route that address, so no reply comes back.

This ADR records which traffic needs which route, and the forwarding setting.

### IP forwarding in the container's network namespace

With `net.core.devconf_inherit_init_net=0`, the default, a new network namespace:

- copies the host's IPv4 settings, so `net.ipv4.ip_forward` is `1` on a Docker or Podman host;
- does not copy the host's IPv6 forwarding setting, so `net.ipv6.conf.all.forwarding` is `0`.

RunCVM cannot change these settings. Docker and Podman mount `/proc/sys` read-only in the container, even when the container has `CAP_NET_ADMIN`. A user can set them with `--sysctl`, for example `--sysctl net.ipv4.ip_forward=0`.

## Which traffic needs which route

The VM's own traffic crosses the bridge. It uses the VM's routes, not the container's. The table lists the traffic that the container's own processes send, and the traffic that the container's IP stack routes.

| Traffic | Sender | Destination | Route in the container | Source address | Works |
|---|---|---|---|---|---|
| `docker exec` | `dbclient` | the VM's address, port 22222 | subnet route | `169.254.53.1`, source-NATed to `RUNCVM_DNS_IP` | yes |
| DNS forwarding, VM to Docker's DNS | `dnsmasq` | `127.0.0.11` | loopback | `127.0.0.1` | yes |
| Docker's DNS to the host's servers, Docker 28 and later | `dockerd` | the host's DNS servers | none: `dockerd` sends from the host's network namespace | the host's | yes |
| Docker's DNS to the host's servers, before Docker 28 | `dockerd` | the host's DNS servers | default route, or the subnet route of a server on an attached network | `169.254.53.1` | **no**: no reply comes back without the source NAT in Decision |
| Docker's DNS to the `--dns` servers, or dockerd's own `--dns` servers | `dockerd` | those servers | default route, or the subnet route of a server on an attached network | `169.254.53.1` | **no**: no reply comes back without the source NAT in Decision |
| VNC replies, to a client on an attached network | QEMU | the client | subnet route | the VM's address, from the reversed redirect | yes |
| VNC replies, to a client off the attached networks | QEMU | the client | default route | the VM's address | yes, where a runc container's published port also works |
| Any traffic to the LAN, on a macvlan network | the container's processes | a LAN peer | subnet route or default route | `169.254.53.1`, or the VM's address | yes, through the ARP rules in [macvlan networks](#macvlan-networks) |
| A peer that sends to the bridge's MAC address (routed path) | the container's IP stack | the VM | subnet route, with forwarding on | the peer's | yes; unwanted |

Under Podman, the VM queries the DNS server at the network's gateway address directly. On Docker's default bridge network, the VM queries the container's DNS servers directly. In both cases the container sends no DNS traffic. Podman's DNS server, `aardvark-dns`, sends its queries from the host's network namespace.

### macvlan networks

On a macvlan network, the macvlan interface receives only frames for its own MAC address, which the VM holds. The container sends its ARP requests from the bridge's MAC address, as ARP probes, with the sender address `0.0.0.0`. The LAN sends each reply to the MAC address that sent the probe. Without other rules, the replies do not arrive, and this traffic from the container's processes to the LAN gets no replies:

- VNC replies, to a client on the LAN or to a sibling container;
- Docker's DNS, to a `--dns` server on the LAN, and before Docker 28 to the host's servers.

The source NAT in Decision does not change this, because it changes the IP source address only. So on each macvlan interface where the VM holds the interface's MAC address, `runcvm-ctr-entrypoint` adds two rules to the bridge table:

- in the output chain, the container's ARP requests leave from the interface's MAC address, in the Ethernet source and the ARP sender;
- in the prerouting chain, ARP replies to a probe go to the container, except replies about the VM's own address.

A reply to a probe does not show which host sent the probe. So the container also receives the LAN's replies to the VM's own probes for other addresses, and the VM does not see them.

### Docker's DNS, by Docker version

On a user-defined network, the container's `/etc/resolv.conf` names Docker's DNS, `127.0.0.11`. Docker's DNS answers container names itself. It sends other names to upstream servers. The Docker version sets which upstream servers `dockerd` queries from the container's network namespace. The container's `/etc/resolv.conf` shows the version's behaviour:

| Docker | `# ExtServers:` line | The host's servers | `--dns` servers, and dockerd's own `--dns` servers |
|---|---|---|---|
| 28 and later | the servers, with the host's servers marked `host(…)` | from the host's network namespace | from the container's network namespace |
| 26 and 27 | the servers, with only a loopback server, such as `127.0.0.53`, marked `host(…)` | from the container's network namespace, except a loopback server | from the container's network namespace |
| 20.10 to 25 | none | from the container's network namespace | from the container's network namespace |

So before Docker 28, every Container/VM on a user-defined network needs the source NAT in Decision to resolve names other than container names. With Docker 28 and later, only a Container/VM with `--dns`, or on a host where dockerd has its own `--dns` setting, needs it.

On networks with no default route, such as `--internal` networks, the container has no default route. Docker's DNS then cannot reach a `--dns` server off the attached networks. This is true for a runc container and for a Container/VM.

### Decision tree

For a packet that the container's network namespace sends or routes:

1. Does a process in the VM send it? Then it crosses the bridge, and the container's routes do not apply.
2. Is the destination a loopback address? Then no route on a bridge applies.
3. Does `dockerd` send it from the host's network namespace? This is true for DNS servers marked `host(…)`, which Docker 28 and later mark. Then the container's routes do not apply.
4. Is the destination on an attached network's subnet? Then the subnet route on that network's bridge applies.
5. Otherwise, the default route applies. The source address is `169.254.53.1`, so the packet needs source NAT to an address that the network routes.

A packet can arrive at the container's IP stack with the VM's address as its destination. With IPv4 forwarding on, the container sends it to the VM through the subnet route. Nothing that RunCVM supports needs this path.

## Decision

- **Subnet routes:** keep them. `docker exec`, and VNC replies to clients on an attached network, need them.
- **The default route:** keep it. Docker's DNS needs it to reach upstream servers off the attached networks, where it queries them from the container's network namespace. VNC replies to clients off the attached networks need it.
- **Source NAT for Docker's DNS:** on each bridge, a rule source-NATs Docker's DNS queries from `169.254.53.1`. It matches UDP and TCP to port 53. It changes the source to the VM's address on that bridge, with a port in the range 61000-65535. A bridge-family rule matches the replies: source port 53, and a destination port in that range. It delivers them to the container. The VM's own traffic does not use those ports, because Linux's default range of ephemeral ports ends at 60999.
- **Which servers the source NAT matches:** `runcvm-ctr-entrypoint` reads the `# ExtServers:` line in the container's `/etc/resolv.conf`:
  - The rules match the IPv4 servers that the line does not mark `host(…)`.
  - If there is no such line, the rules match any server.
  - If the line marks every server `host(…)`, there are no rules, and no ports are reserved.
- **IP forwarding:** RunCVM does not depend on it in bridged mode, and does not need to turn it off. A rule in `table inet runcvm` drops routed TCP to the VM's `dropbear` port. This works with forwarding on or off.
- **The routed path:** where the VM holds the container interface's MAC address, normal peers do not use the routed path. Only a peer that sends to the bridge's MAC address uses it.
- **Supported versions:** RunCVM supports Docker Engine 26 and later, and Podman 4.9 and later. From Docker 26, the rules match only the servers that need them. Docker Engine 20.10 to 25 are not supported. The integration tests do not use them. The tests below found that RunCVM works with them.
- **macvlan networks:** the source NAT does not make the LAN's replies reach the container. The ARP rules in [macvlan networks](#macvlan-networks) send those replies to the container.

## Consequences

- A Container/VM on a Docker user-defined network resolves names through the upstream servers, as a runc container does. This is true with every Docker version tested, 20.10 to 29.
- Under Podman, the rules never apply.
- Where the rules apply, a workload in the VM that receives packets from the matched servers' port 53 on ports 61000-65535 does not get them, because the container receives them. Before Docker 26, the rules match any server.
- The rules depend on the format of Docker's `# ExtServers:` line. If a later Docker version changes the format, `runcvm-ctr-entrypoint` must read the new format.
- A future NAT mode, which publishes the VM's ports through the container without the bridge, needs IP forwarding on. It also needs a forward filter in the container that allows only the published ports and the replies.

## Tests

The cases ran in Docker-in-Docker with Docker 20.10, 24, 25, 26, 27, 28 and 29, and on the host with Podman 4.9.3, 5.4.2, 5.7.0, 5.8.10 and 6.2.0. Each case ran twice: with RunCVM's scripts without the source NAT, and with the source NAT. Each DNS check also ran in a plain runc container with the same options.

- **Cases:** the default bridge network, without and with `--dns`; a user-defined network, without `--dns`, with a public `--dns` server, and with a `--dns` server on the network; two networks, with the `--dns` server on the second; an `--internal` network. With Docker 24, 27 and 29, dockerd also ran with its own `--dns`. With Docker 27 and 29, dockerd also ran with `"userland-proxy": false`.
- **Checks:** `docker exec`; a container's name; an external name; a name that only the local `--dns` server knows; which rules RunCVM installs; VNC through a published port, from the host and from a client on another network.

Results:

- `docker exec` and VNC from the host worked in every case.
- Without the source NAT, DNS failed in every case that needs it. With it, every DNS check gave the same result as the runc container.
- With Docker 28 and later, without `--dns`, RunCVM installed no rules. Under Podman, it installed no rules in any case.
- VNC from a client on another network worked in every case, except with Docker 27 and `"userland-proxy": false`, and with Podman 6.2.0. A runc container's published port fails in the same way in both.
- Docker 20.10 and 24 do not accept more than one `--network` option to `docker run`. The two-network case ran with Docker 25 and later.
- On a macvlan network without the ARP rules, the cases ran with Docker 29 and each Podman version. VNC from a LAN peer and from a sibling container failed, with and without the source NAT. With Docker, a `--dns` server on the LAN also failed. A runc container's port worked.
- With the ARP rules, test `58-macvlan-bridge` checks these on a macvlan network:
  - a LAN peer and a sibling container receive QEMU's VNC greeting;
  - the Container/VM resolves a name through a `--dns` server on the LAN.
