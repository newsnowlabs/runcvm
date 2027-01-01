# RunCVM Container Runtime

> This README describes the `main` branch, from which v2.0.0 pre-releases are built. For the latest stable release, v1.8.0, which the installation commands below install by default, see [its README](https://github.com/newsnowlabs/runcvm/blob/v1.8.0/README.md).

## Introduction

RunCVM (Run Container Virtual Machine) is an open-source Docker container runtime for Linux, created by Struan Bartlett at NewsNow Labs, that makes launching standard containerised workloads and system workloads (e.g. Systemd, Docker, even OpenWrt) in VMs as easy as launching a container.

RunCVM:

- works with plain `docker run` (and rootful `podman run`): add `--runtime=runcvm`, with no changes to images or the rest of the command line;
- boots the VM from the container's own filesystem, served over virtiofs, so that images stay images, and ports, volumes and `docker exec` work as for a container;
- boots stock distribution kernels, chosen to match the image, or a kernel of your own;
- is a small 'wrapper' runtime around `runc`, written almost entirely in shell script, so it is easy to read and adapt.

<p align="center">
<a title="Click to view on YouTube" href="https://www.youtube.com/watch?v=OENaWDlCWKg" target="_blank"><img src="https://i.ytimg.com/vi/OENaWDlCWKg/maxresdefault.jpg" alt="Playing around with RunCVM, a docker runtime plugin" width="900"></a>
<br clear="all" />
<a title="Click to view on YouTube" href="https://www.youtube.com/watch?v=OENaWDlCWKg" target="_blank">Watch the RunCVM-in-Portainer walk-through on YouTube</a>
</p>

## Quick start

Install RunCVM, on an x86-64 or arm64 Linux host with Docker and KVM (see [System requirements](#system-requirements) and [Installation](#installation), including on [Google Cloud](#install-on-google-cloud), [AWS](#install-on-aws) and [Azure](#install-on-azure-untested), in [GitHub Codespaces](#install-on-github-codespaces), and on [Macs with M3 or later chips](#macos-on-apple-silicon)):

```sh
curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo sh
```

On an arm64 host, install the most recent v2.0.0 pre-release instead. The latest stable release, v1.8.0, has no arm64 image:

```sh
curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo REPO=newsnowlabs/runcvm:next sh
```

Launch a Container/VM, and see that it boots a kernel of its own, whatever the host's, with the CPUs and memory given by `--cpus` and `--memory`:

```console
docker run --runtime=runcvm --rm --cpus=2 --memory=1g alpine sh -c 'uname -r; nproc; free -m'
```

Launch nginx in a VM, listening on port 8080, as you would in a container:

```console
docker run --runtime=runcvm --name=nginx1 --rm -p 8080:80 nginx
```

Launch an Ubuntu VM with an interactive terminal:

```console
docker run --runtime=runcvm --name=ubuntu1 --rm -it ubuntu
```

Gain another interactive console on `ubuntu1`, from a second terminal:

```console
docker exec -it ubuntu1 bash
```

Launch Ubuntu running systemd as PID 1, and wait for it to finish booting:

```console
cat <<EOF | docker build --tag=ubuntu-systemd -
FROM ubuntu:noble
RUN apt-get update && apt-get -y install --no-install-recommends systemd dbus kmod
ENTRYPOINT ["/lib/systemd/systemd"]
EOF

docker run -d --runtime=runcvm --name=systemd1 ubuntu-systemd
docker exec systemd1 systemctl is-system-running --wait
```

Launch Docker in a VM, with a 1G disk for Docker's storage, and run a container in it, without `--privileged` (see [Running Docker in a RunCVM Container/VM](#running-docker-in-a-runcvm-containervm)):

```console
docker run -d --runtime=runcvm --init --name=dind1 --memory=1G --env=RUNCVM_DISKS=/disks/docker,/var/lib/docker:/var/lib/containerd,ext4,1G docker:dind
docker exec dind1 sh -c 'until docker info >/dev/null 2>&1; do sleep 1; done; docker run --rm hello-world'
```

Remove these two Container/VMs when you have finished with them:

```console
docker rm -f systemd1 dind1
```

Launch a 3-node [Kubernetes](https://kubernetes.io/) cluster, using [k3s](https://k3s.io/) with Docker Compose, each node a VM booted from the stock `rancher/k3s` image (see [tests/52-k3s-cluster](tests/52-k3s-cluster/README.md), which also shows deploying a workload to it):

```console
git clone https://github.com/newsnowlabs/runcvm.git && \
cd runcvm/tests/52-k3s-cluster && \
docker compose up -d
```

Within a minute or so, its nodes are Ready:

```console
docker compose exec server kubectl --kubeconfig /etc/rancher/k3s/k3s.yaml get nodes
```

Remove the cluster, with its disks:

```console
docker compose down --volumes
```

Then, from the same clone, launch a 3-node Docker Swarm on a network with 9000 MTU and, on the swarm, an http global service:

```console
cd ../50-http-docker-swarm && \
NODES=3 MTU=9000 ./test
```

[More examples](#more-examples), each building an image or needing more setup:

- [Running Docker in a RunCVM Container/VM](#running-docker-in-a-runcvm-containervm), with a disk for Docker's storage
- [Container runtimes inside RunCVM](#container-runtimes-inside-runcvm): RunCVM, gVisor and Sysbox, each run by Docker inside a Container/VM
- [Graphical workloads with VNC](#graphical-workloads-with-vnc), including an Ubuntu desktop
- [OpenWrt](#openwrt), with its web UI
- [Booting your own kernel](#booting-your-own-kernel), for kernel development and bug-hunting, and for building and testing kernel modules
- [RunCVM in CI](#runcvm-in-ci), on GitHub Actions' hosted runners

## Use cases

RunCVM suits workloads that need what a container cannot give them, a whole machine, while keeping a container's image, command line and lifecycle:

- **System services that need `systemd` as PID 1**, and the units, timers and socket activation it manages, such as a package's services, or configuration-management code (e.g. Ansible roles) that manages them. [Quick start](#quick-start) and [Container runtimes inside RunCVM](#container-runtimes-inside-runcvm) have examples of images that run `systemd`.
- **Docker, Docker Swarm or [Kubernetes](https://kubernetes.io/) inside a VM**, without `--privileged`: Docker tooling tested against its own dockerd, which its tests may reconfigure, restart or break, or a multi-node cluster on one host, each node a VM with its own kernel, firewall and cgroups. See [Running Docker in a RunCVM Container/VM](#running-docker-in-a-runcvm-containervm), and the k3s and Docker Swarm examples in [Quick start](#quick-start).
- **Software that needs a kernel of its own**: kernel modules, eBPF tools, sysctls, netfilter and routing (e.g. firewalls, VPNs and routing daemons), memory pressure and out-of-memory handling in the VM's own kernel (sized by the container's memory and CPU limits), or a kernel version other than the host's. An image of a supported distribution boots RunCVM's kernel for that distribution, unless the image has a kernel of its own; other images need `RUNCVM_KERNEL`. See [Kernel selection and auto-detection](#kernel-selection-and-auto-detection) and [`RUNCVM_KERNEL`](#runcvm_kernel).
- **Kernel development and bug-hunting** in realistic machine environments: boot a patched kernel under a real distribution's userland, with systemd, Docker, real networking or a multi-node cluster around it, run the reproducer or the tests, and iterate on the patch, with each attempt as quick as launching a container. See [Booting your own kernel](#booting-your-own-kernel).
- **Developing, testing or experimenting with container runtimes**, such as gVisor, Sysbox or RunCVM itself, run by Docker inside a disposable VM, where a broken runtime, kernel module or daemon configuration cannot affect the host. See [Container runtimes inside RunCVM](#container-runtimes-inside-runcvm).
- **Storage tools that need block devices**, to make filesystems, mount them, or use btrfs or xfs features. See [`RUNCVM_DISKS`](#runcvm_disks).
- **Appliances and system images** that expect a machine of their own, such as [OpenWrt](#openwrt), and container workloads intended for VM platforms such as [fly.io](https://fly.io).
- **Graphical desktops**, served over VNC. See [Graphical workloads with VNC](#graphical-workloads-with-vnc).
- **Existing container workloads with stronger isolation** than a standard container's, behind hardware virtualisation. For how RunCVM's isolation compares with Kata Containers', see [RunCVM vs Kata comparison](#runcvm-vs-kata-comparison).
- **Development environments for any of the above**, in [Dockside](https://dockside.io/). See [RunCVM and Dockside](#runcvm-and-dockside).
- **Testing any of the above in continuous integration**, on any CI host with KVM. See [RunCVM in CI](#runcvm-in-ci).

### When RunCVM is not the right fit

- **Very short-lived containers in large numbers.** Each Container/VM boots a kernel, taking a few seconds, and runs a VM of its own, sized by its memory and CPU limits.
- **Workloads that rely on container features RunCVM does not provide**, such as adding networks to, or removing them from, a running Container/VM (`docker network connect` and `disconnect`): networks may be attached before a Container/VM starts, or while it is stopped. See [Features and limitations](#features-and-limitations).
- **Hosts without KVM.** Without KVM, a Container/VM runs only under QEMU's software emulation, which is much slower, and only when allowed to (see [`RUNCVM_QEMU_ACCEL`](#runcvm_qemu_accel)).
- **Rootless Podman, and Macs with M1 or M2 chips.**
  - RunCVM supports rootful Podman only. Rootless Podman is not supported. See [Podman support](#podman-support).
  - Macs with M1 or M2 chips are not supported. See [macOS on Apple Silicon](#macos-on-apple-silicon).

## Contents

- **Getting started**
  - [Introduction](#introduction)
  - [Quick start](#quick-start)
  - [Use cases](#use-cases)
- **About RunCVM**
  - [How RunCVM works](#how-runcvm-works)
  - [Motivation](#motivation)
  - [Project aims](#project-aims)
  - [Project ambitions](#project-ambitions)
- **Installing**
  - [System requirements](#system-requirements)
    - [Podman support](#podman-support)
  - [Installation](#installation)
    - [Registering the runtime by hand](#registering-the-runtime-by-hand)
    - [Install on Google Cloud](#install-on-google-cloud)
    - [Install on AWS](#install-on-aws)
    - [Install on Azure (Untested)](#install-on-azure-untested)
    - [Install on GitHub Codespaces](#install-on-github-codespaces)
    - [macOS on Apple Silicon](#macos-on-apple-silicon)
- **Using RunCVM**
  - [Supported distributions](#supported-distributions)
  - [Kernel selection and auto-detection](#kernel-selection-and-auto-detection)
  - [Features and limitations](#features-and-limitations)
  - [macvlan and ipvlan networks](#macvlan-and-ipvlan-networks)
  - [RunCVM vs Kata comparison](#runcvm-vs-kata-comparison)
  - [More examples](#more-examples)
  - [Option reference](#option-reference)
  - [Host settings](#host-settings)
- **Maintaining and developing**
  - [Upgrading](#upgrading)
  - [Building](#building)
  - [Developing](#developing)
  - [Testing](#testing)
  - [Uninstallation](#uninstallation)
  - [Contributing](#contributing)
- **The project**
  - [Support](#support)
  - [RunCVM and Dockside](#runcvm-and-dockside)
  - [Licence](#licence)
  - [Legals](#legals)

## How RunCVM works

RunCVM's 'wrapper' runtime, `runcvm-runtime`, receives container create commands triggered by `docker` `run`/`create` commands, modifies the configuration of the requested container in such a way that the created container will launch a VM that boots from the container's filesystem, and then passes the request on to the standard container runtime (`runc`) to actually create and start the container.

This 'wrapper-runtime' approach keeps RunCVM's code footprint and external dependencies extremely small. RunCVM is written, using off-the-shelf open-source components, almost entirely in shell script, for simplicity, portability and ease of development, so its internals are easy to understand and to tailor for specific purposes. It makes some trade-offs in return for this simplicity: see [Features and limitations](#features-and-limitations).

For a deep dive into RunCVM's internals, see the section on [Developing RunCVM](#developing).

## Motivation

RunCVM was born out of difficulties experienced using the Docker and Podman CLIs to launch [Kata Containers v2](https://katacontainers.io/), and a belief that launching containerised workloads in VMs using Docker needn't be so complicated.

> Motivations included: efforts to [re-add OCI CLI commands for docker/podman](https://github.com/kata-containers/kata-containers/issues/722) to Kata v2 to support Docker & Podman; other Kata issues [#3358](https://github.com/kata-containers/kata-containers/issues/3358), [#1123](https://github.com/kata-containers/kata-containers/issues/1123), [#1133](https://github.com/kata-containers/kata-containers/issues/1133), [#3038](https://github.com/kata-containers/runtime/issues/3038); [#5321](https://github.com/kata-containers/runtime/issues/5321); [#6861](https://github.com/kata-containers/runtime/issues/6861); Podman issues [#8579](https://github.com/containers/podman/issues/8579) and [#17070](https://github.com/containers/podman/issues/17070); and Kubernetes issue [#40114](https://github.com/kubernetes/website/issues/40114); though please note, since authoring RunCVM some of these issues may have been resolved.

Like Kata, RunCVM aims to be a secure container runtime with lightweight virtual machines that feel and perform like containers, but provide stronger workload isolation using hardware virtualisation technology.

However, while Kata aims to launch standard container images inside a restricted-privileges namespace inside a VM running a single fixed and heavily customised kernel and Linux distribution optimised for this purpose, RunCVM intentionally aims to launch container _or VM_ images as the _VM's root filesystem_ using stock or bespoke Linux kernels, the upshot being RunCVM's can run VM workloads that Kata's security and kernel model would explicitly prevent.

For example, RunCVM can launch [OpenWrt](#openwrt), and is 're-entrant', in the sense it can run inside itself (see [Container runtimes inside RunCVM](#container-runtimes-inside-runcvm)).

## Project aims

- Run any standard container workload in a VM using `docker run` with no need to customise images or the command line (except adding `--runtime=runcvm`)
- Run unusual container workloads, like `dockerd` and `systemd` that will not run in standard container runtimes
- Maintain a similar experience within a RunCVM VM as within a container: process table, network interfaces, stdio, exit code handling should be broadly similar to maximise compatibility
- Container start/stop/kill semantics respected, where possible providing clean VM shutdown on stop
- VM console accessible as one would expect using `docker run -it`, `docker start -ai` and `docker attach` (and so on), generally good support for other `docker container` subcommands
- Efficient container startup, by using virtiofs to serve a container's filesystem directly to a VM (instead of unpacking an image into a backing file)
- Improved security compared to the standard container runtime, and as much security as possible without compromising the simplicity of the implementation
- Command-line and image-embedded options for customising the a container's VM specifications, devices, kernel
- Intelligent kernel selection, according to the distribution used in the image being launched
- No external dependencies, except for Docker/Podman and the Linux kernel features listed in [System requirements](#system-requirements)
- Support multiple Docker network interfaces attached to a container that is not running (created but not yet started, or stopped) using `docker run --network=<network>` and `docker network connect`
- Dual-stack (IPv4 and IPv6) networking, where the host and Docker are already configured to support it

## Project ambitions

Under way:

- Kubernetes pods as Container/VMs, through a containerd RuntimeClass
- A stdio bridge for Container/VMs run without a terminal

## System requirements

RunCVM should run on any amd64 (x86_64) or arm64 (aarch64) hardware (or VM) running Linux Kernel >= 5.10, and that supports [KVM](https://www.linux-kvm.org/page/Main_Page) and [Docker](https://docker.com). So if your host can already run [KVM](https://www.linux-kvm.org/page/Main_Page) VMs and [Docker](https://docker.com) then it should run RunCVM. It is highly portable among Linux distributions and development platforms providing KVM, including [GitHub Codespaces](#install-on-github-codespaces).

Releases from v2.0.0 onwards, and their pre-releases, publish images for both amd64 and arm64. The installer installs the image for the host's architecture. Releases up to v1.8.0 publish images for amd64 only. Thus, on an arm64 host, install a v2.0.0 pre-release until v2.0.0 is released. The image tag `next` is always the most recent pre-release: to install it, pass the installer `REPO=newsnowlabs/runcvm:next` (see [Installation](#installation)). To move to a newer pre-release, run the installer again with `--pull`, which pulls `next` afresh rather than reinstalling the copy already on the host: `curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo REPO=newsnowlabs/runcvm:next sh -s -- --pull`. Each pre-release also has a tag of its own, `v2.0.0-pre<N>`, listed, with what it contains, on the [Releases](https://github.com/newsnowlabs/runcvm/releases) page. Alternatively, build RunCVM on the host and install that build (see [Building](#building)). RunCVM detects the host's architecture when it creates a Container/VM; `--env=RUNCVM_QEMU_ARCH=<x86_64|arm64>` overrides it.

RunCVM has no other host dependencies, apart from Docker (or rootful Podman) and these features of the host's kernel, which the kernels of common distributions provide, built in or as modules that load on demand:
- KVM: `kvm`, with `kvm_intel` or `kvm_amd` on x86_64 (on arm64, KVM is part of `kvm` itself);
- `tun` (`CONFIG_TUN`), for the tap device that connects the VM to the container;
- the Linux bridge, `bridge` (`CONFIG_BRIDGE`), which RunCVM creates in each container between the tap device and the container's network interface;
- `nf_tables`, with which RunCVM installs firewall rules in each container, as Docker's own networking does: its IPv4, ARP, bridge and inet families (`CONFIG_NF_TABLES_IPV4`, `CONFIG_NF_TABLES_ARP`, `CONFIG_NF_TABLES_BRIDGE`, `CONFIG_NF_TABLES_INET`), bridge `meta` expressions (`nft_meta_bridge`, `CONFIG_NFT_BRIDGE_META`), NAT (`nft_nat` and `nft_chain_nat`, `CONFIG_NFT_NAT`) and redirection (`nft_redir`, `CONFIG_NFT_REDIR`), with connection tracking;
- optionally, `vhost_net` (`CONFIG_VHOST_NET`), for `RUNCVM_QEMU_NET_VHOST=1`.

RunCVM does not need the `br_netfilter` module; [docs/adr/0001-container-firewall-without-br-netfilter.md](docs/adr/0001-container-firewall-without-br-netfilter.md) records why, and how RunCVM would support a host whose kernel lacks bridge-family `nf_tables`.

RunCVM works with Docker's default configuration. It also works with `"userland-proxy": false` in `/etc/docker/daemon.json`. With this setting, Docker 29 and later load the `br_netfilter` module on the host, and do not start if they cannot load it.

RunCVM comes packaged with all binaries and libraries it needs to run (including its own QEMU binary).

RunCVM's CI runs the integration tests with KVM on hosts running Ubuntu 24.04 LTS (Noble Numbat), with Docker's own packages (Docker Engine and containerd), at the versions in [`tests/engines/docker/versions`](tests/engines/docker/versions):

- The newest release: the tests that each pull request selects (by default the core tier), and every tier nightly.
- The newest release of each earlier major version from 26, on x86-64: a small set of tests (networking, DNS, `docker exec` and lifecycle) on each pull request, and the core tier nightly. The label `ci:docker:all` runs the pull request's whole tier under each.
- Ubuntu's `docker.io` package, on x86-64: the core tier nightly, and the pull request's whole tier with the label `ci:docker:all`.

CI sets `"userland-proxy": false` in `/etc/docker/daemon.json` for these tests. CI also runs tests with `"userland-proxy": true`, the default of Docker:

- The newest release, on x86-64: the core tier, on each pull request and nightly.
- The newest release, on arm64: the small set of tests on each pull request, and the core tier nightly.
- Each other Docker that a run tests, on x86-64: the small set of tests.

Kernel modules such as `br_netfilter`, and the firewall rules of an engine, change how the host handles container traffic. Before the tests run under an engine, CI removes the firewall rules of all engines. CI then unloads `br_netfilter` and starts the engine. CI compares the host with [`tests/engines/host-state.conf`](tests/engines/host-state.conf). If the host differs from that file, CI does not run the tests under that engine. The job then fails.

The hosts:

- x86-64: on GitHub's runners, which provide nested KVM, for each pull request and nightly.
- arm64: on AWS Graviton bare-metal hosts, for each pull request and nightly. CI also builds RunCVM on GitHub's arm64 runners. These runners have no KVM, so CI runs only a smoke test there, under software emulation.

RunCVM supports Docker Engine 26 and later. CI uses the latest release of Docker Engine. Docker Engine 20.10 to 25 are not supported. CI does not test them, but tests by hand found that RunCVM works with them.

RunCVM is also tested periodically on Macs with Apple M3 or later chips, in Lima's `docker-rootful` VM (see [macOS on Apple Silicon](#macos-on-apple-silicon)), and in GitHub Codespaces (see [Install on GitHub Codespaces](#install-on-github-codespaces)). The integration tests can also run where KVM is unavailable, under software emulation (see [Testing](#testing)).

### Podman support

RunCVM supports rootful Podman only. Rootless Podman is not supported.

The integration tests are run with rootful Podman, running Ubuntu 24.04 LTS, on x86-64 hosts with KVM and on arm64 AWS Graviton bare-metal hosts with KVM. These Podman versions are tested:
- on each pull request without the label `ci:-podman`, 5.8, as a static build;
- 4.9.3, from Ubuntu's `podman` package, which Ubuntu 24.04 LTS packages;
- 5.4, 5.7 and 6.2, as static builds. Debian 13 packages 5.4. Ubuntu 26.04 LTS packages 5.7.

The tests run under every version in each nightly run.

RunCVM supports Podman 4.9 and later.

To run a Container/VM, use `podman run --runtime=runcvm`. The installer registers RunCVM with Podman. See [Registering the runtime by hand](#registering-the-runtime-by-hand).

These limits apply under Podman:
- **Runtime selection through Podman's Docker-compatible API.** Podman's Docker-compatible API ignores the runtime that a client names. Thus `docker compose` and other Docker clients that connect to Podman's socket run every container with Podman's default runtime, not with RunCVM. This applies to `podman compose` when it runs Docker Compose. Use `podman run --runtime=runcvm` or `podman create --runtime=runcvm`.
- **Stop signals on hosts with AppArmor.** On some hosts, `podman stop` cannot send a stop signal other than SIGTERM, SIGINT or SIGQUIT. See [Registering the runtime by hand](#registering-the-runtime-by-hand).
- **Restart policies before Podman 5.1.** If a restart policy (e.g. `--restart=on-failure`) restarts a Container/VM, Podman before 5.1 keeps the container's network namespace. RunCVM needs a new network namespace each time the Container/VM starts. Thus the restarted Container/VM exits with status 241 and the error "the container's network namespace holds an earlier run's network set-up". Podman 5.1 and later give the container a new network namespace. Restart policies then work. `podman restart` works in all versions.
- **Features not tested under Podman.** IPv6, and Container/VMs with more than one network, are tested only under Docker.

## Installation

Run:

```sh
curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo sh
```

This installs the latest release of RunCVM, the image `newsnowlabs/runcvm:latest`, which is always the most recent stable release, never a prerelease. To install a particular release, name its image in `REPO`:

```sh
curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo REPO=newsnowlabs/runcvm:v<version> sh
```

For CI workflows, cloud-init scripts and other automated or long-lived installations, name a release in this way rather than relying on `latest`, so that RunCVM changes version only when you choose.

The [releases](https://github.com/newsnowlabs/runcvm/releases) are tagged `v<version>`, on Docker Hub (`newsnowlabs/runcvm:<tag>`) and on GitHub's container registry (`ghcr.io/newsnowlabs/runcvm:<tag>`). From v1.7.0, every tag, `latest` included, is on both. Where pulls from Docker Hub are rate-limited or blocked, as in some cloud development environments, CI systems and corporate networks, install from GitHub's container registry instead:

```sh
curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo REPO=ghcr.io/newsnowlabs/runcvm:latest sh
```

To build RunCVM from source and install that instead, see [Building](#building).

The installation script:
- Installs the RunCVM software package from the image to `/opt/runcvm` (installation elsewhere is currently unsupported)
- Runs the installer in that package, `/opt/runcvm/scripts/runcvm-install-runtime.sh --no-dockerd`, so the remaining steps are those of the release installed, whichever version of the script was downloaded. In the version of RunCVM this README describes, the package's installer:
  - For Docker support:
    - Enables the RunCVM runtime, by setting `runtimes.runcvm.path` in `/etc/docker/daemon.json` to `/opt/runcvm/scripts/runcvm-runtime`, leaving any other runtimes there unchanged (see [Registering the runtime by hand](#registering-the-runtime-by-hand))
    - Restarts `dockerd`, if it can be detected how for your system (e.g. `systemctl restart docker`)
    - Verifies that RunCVM is recognised via `docker info`
  - For Podman, where Podman is installed:
    - Registers the RunCVM runtime with Podman, in a drop-in file of its own, `/etc/containers/containers.conf.d/runcvm.conf`, leaving `/etc/containers/containers.conf` unchanged

Following installation, launch a basic test RunCVM Container/VM:

```console
docker run --runtime=runcvm --rm -it hello-world
```

### Registering the runtime by hand

The installation script registers RunCVM with Docker by adding a `runcvm` entry to the `runtimes` property of `/etc/docker/daemon.json`, creating the file if there is none. To do the same yourself, for example where `daemon.json` is managed by configuration management, add the entry alongside any runtimes already there. For instance, a `daemon.json` that makes [crun](https://github.com/containers/crun) the default runtime, with RunCVM registered, reads:

```json
{
  "default-runtime": "crun",
  "runtimes": {
    "crun": {
      "path": "/opt/crun/bin/crun"
    },
    "runcvm": {
      "path": "/opt/runcvm/scripts/runcvm-runtime"
    }
  }
}
```

Then restart `dockerd` (e.g. `sudo systemctl restart docker`), and check that Docker lists the runtime, which prints its path:

```console
docker info --format '{{.Runtimes.runcvm.Path}}'
```

For Podman, the RunCVM runtime is an entry in the `[engine.runtimes]` table of Podman's configuration, which the installer writes to `/etc/containers/containers.conf.d/runcvm.conf`; the same entry may instead be added to that table in `/etc/containers/containers.conf`:

```toml
[engine.runtimes]
runcvm = [ "/opt/runcvm/scripts/runcvm-runtime" ]
```

On hosts that enforce AppArmor with Podman's own profiles, such as Ubuntu 24.04, Podman's profile for containers (`containers-default`) lets a container receive only SIGINT, SIGQUIT, SIGKILL and SIGTERM from Podman's OCI runtime, for any runtime, not only RunCVM. So `podman stop` cannot deliver another stop signal, such as the SIGRTMIN+3 that images for systemd declare, and that Podman uses for any container it runs in systemd mode (e.g. with `/sbin/init` as its command): the Container/VM is killed when the stop timeout runs out, rather than shut down cleanly. To stop it cleanly there, launch it with `--stop-signal=SIGTERM`, which RunCVM treats the same way (see [`RUNCVM_SHUTDOWN`](#runcvm_shutdown)), or with `--security-opt apparmor=unconfined`.

### Install on Google Cloud

Create an image that will allow instances to have VMX capability:

```console
gcloud compute images create debian-13-vmx --source-image-project=debian-cloud --source-image-family=debian-13   --licenses="https://compute.googleapis.com/compute/v1/projects/vm-options/global/licenses/enable-vmx"
```

Now launch a VM, install Docker and RunCVM:

```console
cat >/tmp/startup-script.sh <<'EOF'
#!/bin/bash

apt update && apt -y install apt-utils kmod wget iproute2 systemd \
    ca-certificates curl gnupg udev dbus jq && \
    curl -fsSL https://get.docker.com | bash && \
    curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo REPO=newsnowlabs/runcvm:latest sh
EOF

gcloud compute instances create runcvm-vmx-test --zone=us-central1-a --machine-type=n2-highmem-2 --network-interface=network-tier=PREMIUM,stack-type=IPV4_ONLY,subnet=default --metadata-from-file=startup-script=/tmp/startup-script.sh --no-restart-on-failure --maintenance-policy=TERMINATE --provisioning-model=SPOT --instance-termination-action=STOP  --no-service-account --no-scopes --create-disk=auto-delete=yes,boot=yes,image=debian-13-vmx,mode=rw,size=50,type=pd-ssd --no-shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring --labels=goog-ec-src=vm_add-gcloud --reservation-affinity=any
```

### Install on AWS

The commands below can all be run in [AWS CloudShell](https://docs.aws.amazon.com/cloudshell/latest/userguide/welcome.html), the browser-based shell in the AWS console, which has the AWS CLI installed and signed in to your account, and uses the console's current region. Run there, the security group allows SSH from CloudShell, and the key pair file is kept in CloudShell's home directory, so the `ssh` command below works from CloudShell too.

RunCVM needs an EC2 instance with nested virtualisation, so that it has `/dev/kvm`: a bare-metal instance (`*.metal`), or a virtual instance of a type that supports nested virtualisation, launched with it enabled. The types that support it are Intel-based families such as `m7i`, `c7i`, `r7i`, `m8i`, `c8i` and `r8i` (AWS's [nested virtualisation guide](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/amazon-ec2-nested-virtualization.html) has the current list). To list them for a region:

```console
aws ec2 describe-instance-types --filters "Name=processor-info.supported-features,Values=nested-virtualization" --query "InstanceTypes[].InstanceType" --output text | tr '\t' '\n' | sort
```

Create a key pair to log in with, and a security group that allows SSH from your current IP address (or use ones you already have):

```console
aws ec2 create-key-pair --key-name runcvm-test --query KeyMaterial --output text >runcvm-test.pem && chmod 600 runcvm-test.pem
SG=$(aws ec2 create-security-group --group-name runcvm-test --description runcvm-test --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id $SG --protocol tcp --port 22 --cidr $(curl -s https://checkip.amazonaws.com)/32
```

On arm64, use a Graviton bare-metal instance, such as `c6g.metal` or `c7g.metal`. Graviton instances do not support nested virtualisation.

Launch an Ubuntu 24.04 LTS instance with nested virtualisation enabled, and a user-data script that installs Docker and RunCVM:

```console
cat >/tmp/user-data.sh <<'EOF'
#!/bin/bash

curl -fsSL https://get.docker.com | sh && \
    curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sh
EOF

ID=$(aws ec2 run-instances --image-id resolve:ssm:/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id --instance-type m8i.large --cpu-options "NestedVirtualization=enabled" --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=50,VolumeType=gp3}' --user-data file:///tmp/user-data.sh --key-name runcvm-test --security-group-ids $SG --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=runcvm-test}]' --query 'Instances[0].InstanceId' --output text)
```

For a Graviton bare-metal instance, replace `amd64` with `arm64` in the image's path, replace the instance type, and remove `--cpu-options`. In the user-data script, also give the installer `REPO=newsnowlabs/runcvm:next` (see [System requirements](#system-requirements)).

This launches the instance into the region's default VPC, whose subnets give instances a public IP address. In an account without a default VPC, or to use another subnet, add `--subnet-id <subnet>` and `--associate-public-ip-address` (and create the security group in that subnet's VPC with `--vpc-id`).

To enable nested virtualisation on an existing instance of a supported type, stop it, then choose Actions > Instance settings > Change CPU options in the EC2 console.

Log in as `ubuntu`, at the instance's public IP address:

```console
aws ec2 wait instance-running --instance-ids $ID
ssh -i runcvm-test.pem ubuntu@$(aws ec2 describe-instances --instance-ids $ID --query 'Reservations[].Instances[].PublicIpAddress' --output text)
```

When you have finished with it, terminate the instance, which also deletes its root disk:

```console
aws ec2 terminate-instances --instance-ids $ID
```

### Install on Azure (Untested)

RunCVM needs an Azure VM with nested virtualisation, so that it has `/dev/kvm`. Azure documents nested virtualisation as supported on, among others, its Dv5 and Dsv5 series (Intel): the "Feature support" table on each size series' page in the [Azure VM sizes documentation](https://learn.microsoft.com/en-us/azure/virtual-machines/sizes/overview) says whether that series supports it.

Create a resource group, then an Ubuntu 24.04 LTS VM with a cloud-init script that installs Docker and RunCVM:

```console
cat >/tmp/cloud-init.sh <<'EOF'
#!/bin/bash

curl -fsSL https://get.docker.com | sh && \
    curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sh
EOF

az group create --name runcvm-test --location <your-region>
az vm create --resource-group runcvm-test --name runcvm-test --image Canonical:ubuntu-24_04-lts:server:latest --size Standard_D2s_v5 --os-disk-size-gb 50 --admin-username azureuser --generate-ssh-keys --custom-data /tmp/cloud-init.sh
```

Log in as `azureuser`, at the public IP address that `az vm create`'s output shows (`publicIpAddress`). When you have finished with the VM, `az group delete --name runcvm-test` deletes it, with everything else in the resource group.

On either platform, once the first-boot script has finished (`cloud-init status --wait` waits for it), `ls -l /dev/kvm` shows the KVM device, and `sudo docker run --runtime=runcvm --rm hello-world` runs a Container/VM.

### Install on GitHub Codespaces

A GitHub codespace has `/dev/kvm` and a running Docker daemon, so RunCVM runs in it. In a codespace, `docker-init` is PID 1, not systemd. The installer restarts `dockerd` with `/usr/local/share/docker-init.sh`.

1. Create a codespace on a machine type with 4 cores. RunCVM is tested on a 4-core machine type with 16 GB of memory.
2. In the codespace, install RunCVM:

   ```console
   curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo REPO=newsnowlabs/runcvm:next sh
   ```

3. Run a Container/VM:

   ```console
   docker run --runtime=runcvm --rm hello-world
   ```

The codespace's user is in the `docker` group, so `docker` needs no `sudo`.

To run the integration tests in a codespace, as `/opt/runcvm/tests/run`:

- Install `ping` (`sudo apt-get install iputils-ping`). The test `58-macvlan-bridge` needs it.
- Reserve hugepages, for the hugepages case of the test `60-option-matrix`. The codespace's page cache can hold most of its memory, so empty the cache before you reserve them: `sudo sh -c 'sync; echo 3 >/proc/sys/vm/drop_caches; echo 1 >/proc/sys/vm/compact_memory; sysctl -w vm.nr_hugepages=512'`.

### macOS on Apple Silicon

RunCVM runs on Macs with M3 or later chips. On macOS, Docker runs in an arm64 Linux VM, such as one made from [Lima](https://lima-vm.io/)'s `docker-rootful` template, and RunCVM runs inside it as on any arm64 host: install the most recent v2.0.0 pre-release in the VM (see [System requirements](#system-requirements)), or build and install RunCVM there. KVM acceleration needs nested virtualisation, so that the VM has `/dev/kvm`; Apple's Virtualization framework offers it on M3 and later chips, with macOS 15 or later.

**Macs with M1 or M2 chips are not supported.** Their Linux VMs have no `/dev/kvm`, so Container/VMs there run only under software emulation (`--env=RUNCVM_QEMU_ACCEL=auto` or `tcg`), which is much slower.

Quick start, on a Mac with an M3 or later chip and macOS 15 or later, installing the most recent v2.0.0 pre-release (`next`):

```console
# Make and start a Linux VM named runcvm, with Docker, 4 CPUs, 8 GB and nested virtualisation, without Lima's interactive prompts
limactl start --name=runcvm --tty=false --cpus=4 --memory=8 --set='.nestedVirtualization=true' template://docker-rootful
# Check that the Linux VM has KVM
limactl shell runcvm ls -l /dev/kvm </dev/null
# Reserve a pool of 1024 hugepages (2 GB) in the Linux VM, kept across its restarts
limactl shell runcvm sudo sh -c 'echo "vm.nr_hugepages = 1024" >/etc/sysctl.d/99-hugepages.conf && sysctl -p /etc/sysctl.d/99-hugepages.conf' </dev/null
# Install RunCVM from the most recent v2.0.0 pre-release in the Linux VM
limactl shell runcvm sh -c 'curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo REPO=newsnowlabs/runcvm:next sh' </dev/null
# Launch an Alpine Container/VM, with the settings, described below, that make it start quickly there
limactl shell runcvm docker run --rm -it --runtime=runcvm --cpus=1 --memory=512M --env=RUNCVM_HUGETLB=auto --env=RUNCVM_VIRTIOFSD_CACHE=always alpine
```

Like `ssh`, `limactl shell` passes the terminal's input to the command it runs, so the steps that need none take it from `/dev/null`, leaving the rest of the block, if pasted whole, to the Mac's shell.

Lima also forwards the VM's Docker socket to a path of the VM's own on the Mac, leaving the Mac's `/var/run/docker.sock` and default Docker context unchanged, so the Mac's `docker` CLI can reach the VM's Docker through a context named per command:

```console
docker context create lima-runcvm --docker "host=$(limactl list runcvm --format 'unix://{{.Dir}}/sock/docker.sock')"
docker --context=lima-runcvm run --rm -it --runtime=runcvm --cpus=1 --memory=512M --env=RUNCVM_HUGETLB=auto --env=RUNCVM_VIRTIOFSD_CACHE=always alpine
```

The Linux VM may lack `/dev/vhost-net`, which `RUNCVM_QEMU_NET_VHOST=1` (off by default) needs.

With RunCVM's defaults, a Container/VM starts slowly under nested virtualisation: on an M3 Mac, `docker run --rm --runtime=runcvm alpine true` takes about 21 seconds. Three settings, all used in the quick start above, speed it up:

- **Hugepages.** By default (`RUNCVM_HUGETLB=0`), the Container/VM's memory is a file in the container's `/dev/shm`, allocated page by page as it is first used, which is slow under nested virtualisation. `--env=RUNCVM_HUGETLB=auto` (see [`RUNCVM_HUGETLB`](#runcvm_hugetlb)) takes it instead from the Linux VM's pool of 2 MB hugepages, where the pool has enough pages available, and from `/dev/shm` otherwise, cutting the start time to about 5 seconds; `RUNCVM_HUGETLB=1` takes it from the pool alone, so the Container/VM fails to start if the pool falls short. A Container/VM reserves its memory's pages from the pool when it starts (256 pages for the default 512 MB) and releases them when it ends. The pool's memory, used or not, is unavailable to anything else in the Linux VM, so leave enough outside it for Docker, QEMU and the VM's other processes: up to about half of the Linux VM's memory suits most uses, e.g. the quick start's 1024 pages (2 GB) of 8 GB. RunCVM's installer, run in such a VM with no pool reserved, suggests about a third. If memory is fragmented, the pool can come out smaller than asked for, as `limactl shell runcvm grep HugePages_Total /proc/meminfo` shows; then free and compact memory with `limactl shell runcvm sudo sh -c 'echo 3 >/proc/sys/vm/drop_caches; echo 1 >/proc/sys/vm/compact_memory'`, and reserve it again. To release the pool, remove `/etc/sysctl.d/99-hugepages.conf` and run `sudo sysctl -w vm.nr_hugepages=0` in the Linux VM.
- **Caching.** Under the default cache policy, `RUNCVM_VIRTIOFSD_CACHE=auto`, the Container/VM rereads a file's contents from the container's filesystem each time it opens the file, including every program and library it runs, and reads over virtiofs are slow there. `--env=RUNCVM_VIRTIOFSD_CACHE=always` keeps files' contents cached in the Container/VM, cutting the start time to about 14 seconds alone, or about 4 seconds with hugepages. Don't use `always` where a volume's or bind mount's files change outside the VM, e.g. files edited on the host, as the Container/VM may not see the changes for up to a day: keep the default for those, or use `none` for volumes shared with other Container/VMs (see [`RUNCVM_VIRTIOFSD_CACHE`](#runcvm_virtiofsd_cache)).
- **vCPUs.** A `docker run` without `--cpus` launches a Container/VM with a vCPU count equal to that of the Lima Linux VM. Since a nested VM with more vCPUs is slower to start, use `docker run --cpus=<cpus>` to limit it to just the vCPUs you need.

To run RunCVM's integration tests on such a host, see [Running the integration tests](#running-the-integration-tests).

## Supported distributions

RunCVM aims to support each distribution's latest release and one or two before it (for Ubuntu, its LTS releases), while they remain supported upstream, as the image a Container/VM runs. It bundles a kernel for each of these distributions, built from the release shown, which a Container/VM boots unless its image has a kernel of its own (see [Kernel selection and auto-detection](#kernel-selection-and-auto-detection)). The table lists the image releases that the integration tests (`tests/25-images-kernels`) boot, and the image tag each is booted from. A tag is re-pointed upstream as its release is updated, so a host tests the copy of each tag it first pulled, unless the tests are run with `tests/run --pull` (see [Testing](#testing)):

| Distribution | Image releases tested | RunCVM's kernel (`RUNCVM_KERNEL`) | Kernel built from | Kernel series | Module compression | Image releases whose own `modprobe` can load the kernel's modules |
|---|---|---|---|---|---|---|
| Debian | 12 (Bookworm) and 13 (Trixie): `debian:bookworm-slim`, `debian:trixie-slim` | `debian` | Debian 13 (Trixie) | 6.12 | xz | 10 (Buster) and later |
| Ubuntu | 22.04 LTS (Jammy Jellyfish), 24.04 LTS (Noble Numbat) and 26.04 LTS (Resolute Raccoon): `ubuntu:22.04`, `ubuntu:24.04`, `ubuntu:26.04` | `ubuntu` | Ubuntu 26.04 LTS (Resolute Raccoon) | 7.0 | xz (recompressed from Ubuntu's zstd) | 20.04 LTS (Focal Fossa) and later |
| AlmaLinux, and the RHEL family (see [Other distributions](#other-distributions)) | AlmaLinux 8, 9 and 10 (`almalinux:<n>`), Rocky Linux 8, 9 and 10 (`rockylinux/rockylinux:<n>`), Oracle Linux 8, 9 and 10 (`oraclelinux:<n>`), and Amazon Linux 2023 (`amazonlinux:2023`) | `almalinux` | AlmaLinux 10 | 6.12 | xz | all, once `kmod` is installed |
| Fedora | 44 and 45: `fedora:44`, `fedora:45` | `fedora` | Fedora 45 | 7.3 | xz | all, once `kmod` is installed |
| openSUSE Leap, openSUSE Tumbleweed | Leap 16.0 and 16.1: `opensuse/leap:16.0`, `opensuse/leap:16.1`; Tumbleweed, a rolling release: `opensuse/tumbleweed` | `opensuse` | openSUSE Leap 16.1 | 6.12 | xz (recompressed from openSUSE's zstd) | all, once `kmod` is installed |
| Alpine Linux | 3.22, 3.23 and 3.24: `alpine:3.22`, `alpine:3.23`, `alpine:3.24` | `alpine` | Alpine Linux 3.24 (`linux-virt`) | 6.18 | gzip | all |
| OpenWrt | 25.12.6, imported from OpenWrt's x86 rootfs, as OpenWrt publishes no container image; tested on x86-64 hosts only | `openwrt` | Alpine Linux 3.24 (`linux-virt`) | 6.18 | none | all |

Each kernel comes from the release in the "Kernel built from" column, which stays fixed for a given RunCVM version: its series (as shown) does not change, and each build of RunCVM takes that release's newest kernel update (e.g. Debian 13's newest 6.12 kernel).

The Debian, Ubuntu, AlmaLinux, Fedora and openSUSE kernels' modules are xz-compressed by default, which the releases RunCVM aims to support all read. For an image whose own `modprobe` reads only uncompressed modules, such as Debian 9 (Stretch), Ubuntu 16.04 LTS (Xenial Xerus) or Ubuntu 18.04 LTS (Bionic Beaver), build RunCVM with the build argument `KERNEL_MODULE_COMPRESSION=none`, which leaves those kernels' modules uncompressed, at the cost of a larger RunCVM image (the Debian and Ubuntu kernels' modules together take of the order of 1 GB uncompressed, and roughly a quarter of that compressed), e.g. `DOCKER_BUILDKIT=1 docker build --build-arg KERNEL_MODULE_COMPRESSION=none -t newsnowlabs/runcvm .`.

The last column concerns the workload's own module loading, e.g. `modprobe`, `dockerd` loading `overlay`, or k3s loading `br_netfilter`, in the VM. It reflects which compressed formats each release's `kmod` (or, for Alpine Linux, BusyBox) can read: for example, Debian 9 (Stretch), Ubuntu 16.04 LTS (Xenial Xerus) and Ubuntu 18.04 LTS (Bionic Beaver) read only uncompressed modules, Debian 10 (Buster), Debian 11 (Bullseye) and Ubuntu 20.04 LTS (Focal Fossa) also read xz, and later releases also read zstd. The AlmaLinux, Rocky Linux, Oracle Linux, Fedora and openSUSE images include no `kmod` until it is installed; their own releases' `kmod` reads xz (AlmaLinux 8's, for example, reads xz and gzip, and later releases' also zstd). RunCVM itself loads the modules it needs, while the VM boots, with its own bundled BusyBox `modprobe`, which reads uncompressed, gzip and xz modules, whatever the image.

Other releases of these distributions, including the older releases RunCVM aims to support, may work, but are not yet tested.

### Other distributions

RunCVM bundles no kernel for other distributions. It looks at the distributions an image's `/etc/os-release` names, first as `ID`, then in `ID_LIKE`, and boots the kernel of the first that RunCVM has a kernel for, counting the RHEL family (`rhel`, `centos`, `rocky`, `amzn`, `ol`) as AlmaLinux's and the SUSE family (`sles`, `sled`, `sles_sap`, `sle-micro`, `sl-micro`, `suse`, and `opensuse` and `opensuse-*`) as openSUSE's. An image whose `ID` names a distribution of any other kind boots the Debian kernel, with a warning in the Container/VM's output. How RunCVM treats some popular distributions:

| Distribution | `ID` | `ID_LIKE` | Kernel |
|---|---|---|---|
| Oracle Linux (including the `mysql` image) | `ol` | `fedora` | AlmaLinux's (RHEL family) |
| Rocky Linux | `rocky` | `rhel centos fedora` | AlmaLinux's (RHEL family) |
| CentOS Stream | `centos` | `rhel fedora` | AlmaLinux's (RHEL family) |
| Red Hat Universal Base Image (UBI) | `rhel` | `fedora` | AlmaLinux's (RHEL family) |
| Amazon Linux | `amzn` | `fedora` | AlmaLinux's (RHEL family) |
| SUSE Linux Enterprise (SLE BCI) | `sles` | `suse` | openSUSE's (SUSE family) |
| Kali Linux | `kali` | `debian` | Debian's |
| Distroless (Debian-based, e.g. `gcr.io/distroless/base-debian12`) | `debian` | | Debian's |
| BusyBox, and images built `FROM scratch` | (no `/etc/os-release`) | | Debian's |
| Arch Linux | `arch` | | Debian's, with a warning |
| Wolfi (Chainguard) | `wolfi` | | Debian's, with a warning |

A Container/VM launched with `RUNCVM_KERNEL` boots the named kernel, whatever the image. A distribution of either family may be named in place of its family's kernel, e.g. `RUNCVM_KERNEL=ol` boots AlmaLinux's.

## Kernel selection and auto-detection

<a id="kernel-auto-detection"></a>

When creating a container, RunCVM will examine the image being launched to try to determine a suitable kernel to boot the VM with. Its process is as follows:

1. If `--env=RUNCVM_KERNEL=<dist>[/<version>]` specified, use the indicated kernel
2. Otherwise, identify distro from `/etc/os-release`
   1. If RunCVM bundles a kernel for the image's own distribution (its `ID`), and one is found in the appropriate distro-specific location in the image, select an in-image kernel. The locations are:
      - Debian: `/vmlinuz` and `/initrd.img`
      - Ubuntu: `/boot/vmlinuz` and `/boot/initrd.img`
      - Alpine: `/boot/vmlinuz-virt` `/boot/initramfs-virt`
      - AlmaLinux, Fedora: `/boot/vmlinuz` and `/boot/initramfs`
      - openSUSE images, whose `ID` is e.g. `opensuse-leap`, never `opensuse`, always boot RunCVM's kernel
   2. Otherwise, select the latest RunCVM kernel for the first distro named by `ID`, then by each word of `ID_LIKE`, for which RunCVM has a kernel (`debian`, `ubuntu`, `almalinux`, `fedora`, `opensuse`, `alpine` or `openwrt`), counting the RHEL family as AlmaLinux's and the SUSE family as openSUSE's (see [Other distributions](#other-distributions))
   3. If the image has no `/etc/os-release`, or it gives no `ID`, use the Debian kernel from the RunCVM package; if it gives an `ID`, but names no distro RunCVM has a kernel for, use the Debian kernel, with a warning in the Container/VM's output

RunCVM reads `/etc/os-release`, or else `/usr/lib/os-release`, resolving any symbolic links within the image's own filesystem, never the host's.

An in-image kernel's initramfs must include the `virtiofs` and `virtio_net` modules, and `virtio_blk` where the Container/VM has disks (or the kernel must have them built in): without `virtiofs`, the VM cannot mount its root filesystem, and halts; without `virtio_net` or `virtio_blk`, its network interfaces or disks are missing when `runcvm-vm-init` configures them, and it fails to boot. See [Booting your own kernel](#booting-your-own-kernel).

## Features and limitations

In the below summary of RunCVM's current main features and limitations, [+] is used to indicate an area of compatibility with standard container runtimes and [-] is used indicate a feature of standard container runtimes that is unsupported.

> N.B. `docker run` and `docker exec` options not listed below are unsupported and their effect, if used, is unspecified.

- `docker run`
   - Mounts
      - [+] `--mount` (or `-v`) is supported for volume mounts, tmpfs mounts, and host file and directory bind-mounts (the `dst` mount path `/disks` is reserved)
      - [-] A mount's destination may not contain an ASCII control character (a byte 0x01–0x1F or 0x7F, such as a tab or a newline), as given or once symbolic links in the image are resolved: RunCVM rejects such a Container/VM when it is created, showing the path in bash's `$'…'` notation. Every other character, including spaces and UTF-8 characters, is kept exactly.
      - [-] Bind-mounting host sockets or devices, and `--device` is unsupported
   - Networking
      - [+] The default bridge network is supported
      - [+] Custom/user-defined networks specified using `--network` are supported, including Docker DNS resolution of container names and respect for custom network MTU
      - [+] Multiple network interfaces - when attached via `docker run --network`, or via `docker network connect` to a container that is not running (created but not yet started, or stopped) - are supported (including `scope=overlay` networks, and networks on different subnets); likewise, `docker network disconnect` on a container that is not running takes effect when it next starts
      - [-] The VM takes one IPv4 address, and one global IPv6 address, from each container interface. On a network with more than one IPv4 subnet, the container interface has an address in each, but the VM has only the first, and the others are unreachable. Podman can create such a network (`podman network create --subnet <A> --subnet <B>`); Docker's bridge driver cannot
      - [+] `macvlan` networks are supported, in `bridge` mode (the default) and `passthru` mode, giving the Container/VM its own MAC address on the physical LAN; see [macvlan and ipvlan networks](#macvlan-and-ipvlan-networks)
      - [-] `ipvlan` networks are not supported: the Container/VM is rejected when it starts (ipvlan has no MAC of its own and the kernel does not allow it as a bridge port); see [macvlan and ipvlan networks](#macvlan-and-ipvlan-networks)
      - [-] Stacked VLAN tags (802.1ad, or two 802.1Q tags) on the VM's network interfaces are not supported: RunCVM does not forward frames with such tags to the VM, as its firewall cannot find their TCP header. A single 802.1Q tag works
      - [+] `--publish` (or `-p`) is supported
      - [+] `--dns`, `--dns-option`, `--dns-search` are supported
      - [+] `--ip` is supported
      - [+] `--hostname` (or `-h`) is supported
      - [-] `docker network connect` and `docker network disconnect` on a running container are not supported
      - [-] `--network=host` and `--network=container:name|id` are not supported (`--network=host` is rejected when the Container/VM is created)
      - [+] Networks with no gateway are supported: `--internal` networks, and macvlan networks created without `--gateway`. The Container/VM has no default route, and reaches other containers on the network, by address and by name; `docker exec` and DNS work as on any other network
      - [-] A container interface's name (which Docker 28 and later can set with the endpoint driver option `com.docker.network.endpoint.ifname`, and Podman with `interface_name`) must have at most 11 characters, no `"` or `\` character, and not be `tap-<name>` or `br-<name>` for another of the container's interfaces `<name>`: RunCVM names a device `tap-<name>` and a bridge `br-<name>` for each interface. A Container/VM with another name fails to start, with an error saying so
      - [-] `--network=none` is not supported: a Container/VM needs a network, over which `docker exec` reaches the VM
      - [+] Dual-stack (IPv4 and IPv6) networking is supported, automatically, where the host and Docker are already configured for IPv6 (see `--env=RUNCVM_IPV6=<0|1>`)
      - [-] IPv6-only networks (i.e. with no IPv4 connectivity at all) are not supported: a working IPv4 leg is required
      - [-] `--dns=<IPv6 address>` is not supported: the VM's DNS requests are proxied via `dnsmasq` running in the container, whose own traffic reaches the network only over IPv4 (as with IPv4, the VM holds the container's Docker-assigned address, and the container has no IPv6 address or route of its own)
   - Execution environment
      - [+] `--user` (or `-u`) is supported
      - [+] `--workdir` (or `-w`) is supported
      - [+] `--env` (or `-e`), `--env-file` is supported
      - [+] `--entrypoint` is supported
      - [+] `--init` - is supported (but runs RunCVM's own VM init process rather than Docker's default, `tini`)
      - [-] `--cap-add`, `--cap-drop` and `--security-opt=no-new-privileges` are unsupported: the Container/VM starts, but they have no effect on the workload, which runs under the VM's own kernel, and a future release may apply them to the VM's processes. Nor are they a supported way to change how RunCVM's own processes in the container are confined: by default ([`RUNCVM_CAPS=minimal`](#runcvm_caps)) those processes hold exactly the capabilities they need, whatever the container was given (see [Security](#features-and-limitations)), and [`RUNCVM_SYS_ADMIN=1`](#runcvm_sys_admin) adds `CAP_SYS_ADMIN` where it's needed.
      - [-] `--pid=host`, `--pid=container:<name|id>`, `--ipc=host`, `--uts=host` and `--cgroupns=host` are not supported. RunCVM rejects the Container/VM when the engine creates it. The workload runs in the VM, which has its own processes, IPC objects, hostname and cgroups. On a host with cgroup v1, `--cgroupns=host` is the engine's default, and RunCVM accepts it. RunCVM also accepts `--ipc=container:<name|id>`, but the option has no effect on the workload.
   - stdio/Terminals
      - [+] `--detach` (or `-d`) is supported
      - [+] `--interactive` (or `-i`) is supported
      - [-] Without `--tty` (or `-t`), the end of standard input is not passed on to the workload, so a workload reading piped input until its end (e.g. `printf abc | docker run -i --runtime=runcvm alpine cat`) does not finish; a stdio bridge to address this is in development (see [Project ambitions](#project-ambitions))
      - [-] With `--interactive` (or `-i`) but without `--tty` (or `-t`), input that reaches the VM while it boots, before the workload starts, is echoed into the output
      - [+] `--tty` (or `-t`) is supported (but to enter CTRL-T one must press CTRL-T twice)
      - [+] `--attach` (or `-a`) is supported
      - [+] Stdout and Stderr output should be broadly similar to running the same workload in a standard `runc` container
      - [-] Stdout and Stderr are not independently multiplexed so `docker run --runtime=runcvm debian bash -c 'echo stdout; echo stderr >&2' >/tmp/stdout 2>/tmp/stderr` does not produce the expected result
      - [-] Stdout and Stderr sent very soon after VM launch might be corrupted due to serial console issues
      - [-] Stdout and Stderr sent immediately before VM shutdown might not always be fully flushed
   - Resource allocation and limits
      - [+] `--cpus` is supported: it sets the number of VM CPUs, rounded up to a whole number, and the container's CPU quota, with [`RUNCVM_CPU_HEADROOM`](#runcvm_cpu_headroom)'s CPUs more (one by default) for QEMU and `virtiofsd`: e.g. `--cpus=2` gives two CPUs and a quota of three; `--cpus=0.5` gives one CPU and a quota of one and a half
      - [+] `--memory` (or `-m`) is supported to specify VM memory (and limit container memory to this value plus a 256Mb contingency)
      - [-] Other container resource limit options such as (`--cpu-*`), block IO (`--blkio-*`), kernel memory (`--kernel-memory`) are unsupported or untested
      - [-] `docker update` of a running Container/VM's memory or CPU resources takes effect when the Container/VM next starts. These are `--memory`, `--memory-swap`, `--memory-reservation`, `--cpus`, and the options that start with `--cpu-` or `--cpuset-`. Until the next start, the Container/VM keeps its limits, and the VM keeps the memory and CPUs that it started with. At the next start, RunCVM applies the new resources as for `docker run`. Podman 5 and later do the same. Podman 4 does not keep an update for the next start, so there the update has no effect
      - [+] `docker update` of a stopped Container/VM's memory or CPU resources takes effect when it starts. Podman 4 refuses an update of a stopped Container/VM
      - [+] `docker update --restart` takes effect at once
      - [-] `--ulimit`, `--pids-limit` and `docker update --pids-limit` have no effect. The workload runs in the VM, and the VM's kernel sets its limits. In the container on the host, RunCVM's own processes have RunCVM's own limits: 1000000 open files for each process, and 4096 processes and threads in total. To limit the workload, use the image's own tools, such as `ulimit` in its entrypoint
   - Exit code
      - [+] Without `--init`, the entrypoint's exit status is the Container/VM's, as for a container (e.g. 127 where the entrypoint does not exist, and 128 plus the signal's number where a signal ends it): the entrypoint is the VM's PID 1, and RunCVM reads its exit status from the kernel's panic when PID 1 exits ("Attempted to kill init! exitcode=…"), which the kernel writes to a console of its own that QEMU saves in `/.runcvm/state/kernel.log` in the container. With [`RUNCVM_KERNEL_DEBUG=1`](#runcvm_kernel_debug), there is no such console, and without `--init` the entrypoint's exit status is not passed through (the kernel's panic, with the status, is shown on the console). With `--init`, the entrypoint is busybox init's child, and its exit status is passed through likewise: `runcvm-exit-watcher`, which RunCVM starts before the entrypoint, receives each process's exit from the kernel's process events connector (`CONFIG_PROC_EVENTS`, enabled in every kernel RunCVM bundles), and records the entrypoint's. (Releases before v2.0.0 pass the entrypoint's exit status through in neither mode: there, a workload sets the exit status only as below.)
      - [+] Either way, a workload may set the exit status itself, in one of two ways. It can write the exit status to `/.runcvm/exitcode` as a whole number of at most 19 digits, which RunCVM reduces modulo 256. If the file holds other content, the Container/VM exits with an error, status 242. It can also call `/.runcvm/guest/sbin/qemu-exit <status>`, which takes precedence. `qemu-exit` takes exit statuses 0-127 on x86-64 and 0-255 on arm64. Both require the application to run as root, as `/.runcvm` is accessible only to root.
      - [+] RunCVM's own failures after the container starts have exit statuses of their own, which workloads seldom use, each with an error that starts "RunCVM: Error:" or "Error:". Errors that RunCVM finds when Docker creates the container (e.g. an invalid setting) make `docker run` exit with Docker's status 125 (Podman's 126 or 127), before the container starts.
         - **241**: a configuration that cannot work. The same command fails again until the configuration changes. Examples:
            - an invalid disk spec, or a disk whose filesystem cannot be mounted;
            - a filesystem or kernel module that the VM's kernel lacks;
            - no `/dev/kvm`, where [`RUNCVM_QEMU_ACCEL`](#runcvm_qemu_accel) does not allow software emulation;
            - a network that RunCVM cannot bridge.
         - **242**: the VM failed, or RunCVM failed while it prepared or ran the VM. Such a failure may not happen again. Examples:
            - the VM's kernel panicked while it booted;
            - `runcvm-vm-init` failed;
            - a filesystem could not be made on a new disk;
            - `virtiofsd` did not start.
      - [+] If the VM's kernel panics for another reason (e.g. it runs out of memory while it boots), the Container/VM exits with status 242. The error gives the panic's message: "RunCVM: Error: the VM's kernel panicked: …". This does not apply if the workload set an exit status before the panic. RunCVM finds the panic in the kernel log. With [`RUNCVM_KERNEL_DEBUG=1`](#runcvm_kernel_debug) there is no kernel log, so RunCVM does not find the panic.
   - Disk performance
      - [+] No mountpoints are required for basic operation for most applications. Volume or disk mountpoints may be needed for running `dockerd` or to improve disk performance
      - [-] `dockerd` needs a disk holding `/var/lib/docker` and `/var/lib/containerd`: see [Running Docker in a RunCVM Container/VM](#running-docker-in-a-runcvm-containervm)
- `docker exec`
   - [+] `--user` (or `-u`), `--workdir` (or `-w`), `--env` (or `-e`), `--env-file`, `--detach` (or `-d`), `--interactive` (or `-i`) and `--tty` (or `-t`) are all supported
   - [+] Stdout and Stderr _are_ independently multiplexed so `docker exec <container> bash -c 'echo stdout; echo stderr >&2' >/tmp/stdout 2>/tmp/stderr` _does_ produce the expected result
   - [-] `docker exec <container> --- <command>` runs `<command>` in the container on the host, rather than in the VM, only where the host enables it: see [`RUNCVM_EXEC_PASSTHROUGH`](#runcvm_exec_passthrough)
- Security
   - [+] The processes that RunCVM runs in the container on the host are seccomp-filtered. By default, their profile is narrower than a standard container's: see [`RUNCVM_SECCOMP`](#runcvm_seccomp). The filter does not apply to the workload, which runs in the VM.
   - [-] `--security-opt seccomp=unconfined`, `--security-opt seccomp=<file>` and `--privileged` do not set this filter as they set a standard container's: see [`RUNCVM_SECCOMP`](#runcvm_seccomp).
   - [+] RunCVM's processes in the container on the host hold, by default, only the capabilities they need, whatever the container was given (`--cap-add`, `--cap-drop`, `--privileged` or `--security-opt=no-new-privileges`): see [`RUNCVM_CAPS`](#runcvm_caps). The workload keeps its own capabilities under the VM's kernel.
   - [+] RunCVM's container on the host is otherwise confined at least as the engine confines a standard container, whatever the container was given (e.g. `--privileged`): the paths in `/proc` and `/sys` that any supported Docker or Podman version masks or makes read-only; of the host's devices, only those RunCVM's processes use (`/dev/net/tun`, `/dev/kvm` and, with [`RUNCVM_QEMU_NET_VHOST=1`](#runcvm_qemu_net_vhost), `/dev/vhost-net`); `/sys` and `/sys/fs/cgroup` read-only; and, where AppArmor has it loaded, the engine's default AppArmor profile (`docker-default`, or Podman's `containers-default-*`). The workload runs under the VM's own kernel, so `--privileged` gives it nothing on the host. `--privileged` does still leave RunCVM's processes without a seccomp profile under `RUNCVM_SECCOMP=engine` (see above).
   - [+] RunCVM's processes in the container, including those `docker exec` starts to relay each command to the VM, run with `no_new_privs`, whatever the container or the exec was given: executing a setuid or setgid file, or one with file capabilities, gives them no privileges they do not already hold. The workload runs under the VM's own kernel, where this does not apply.
   - [+] RunCVM's processes in the container, including those that relay `docker exec`, dump no core (`RLIMIT_CORE` 0), whatever the container was given (e.g. `--ulimit core=-1`), as QEMU's core dump would hold the VM's memory. The workload runs under the VM's own kernel, whose limits apply to it.
   - [+] In the container on the host, the VM's root filesystem is mounted `nosuid` and `nodev`, so that no process there gains privileges from a setuid file, or reaches a device through a device node, that the workload creates; in the VM, setuid files and device nodes work as the VM's kernel allows.
   - The RunCVM software package at `/opt/runcvm` is mounted read-only (and `nosuid` and `nodev`) within RunCVM containers. Container applications cannot compromise RunCVM, but they can execute binaries from within the RunCVM package. The set of binaries available to the VM may be reduced to a minimum in a later version.
- Kernels
   - [+] Use any kernel, either one pre-packaged with RunCVM or roll your own
   - [+] RunCVM will try to select an appropriate kernel to use based on examination of `/etc/os-release` within the image being launched.
- Firmware
  - [+] [SeaBIOS](https://github.com/qemu/seabios)
  - [+] [OVMF EFI](https://github.com/tianocore/tianocore.github.io/wiki/OVMF)

## macvlan and ipvlan networks

On a Docker `macvlan` network, the Container/VM becomes a full host on the physical LAN. Its network interface has its own MAC address on the LAN's Ethernet segment, so it sends and receives broadcast and multicast, and it can use DHCP, mDNS, VRRP and VLAN parents. This suits appliance VMs, routers and clustering software, which a bridge or user-defined network cannot serve. RunCVM supports the two macvlan modes that give the Container/VM a working LAN interface, `bridge` and `passthru`.

Most cloud virtual NICs accept only one MAC address per port and drop the extra MAC a macvlan adds. macvlan networks therefore do not work on most cloud instances. Use a bridge or user-defined network there.

### macvlan bridge mode

`bridge` is the default mode for a Docker macvlan network, and the mode RunCVM recommends. Each Container/VM on the parent interface gets its own MAC address, so one parent carries many Container/VMs. The host keeps the use of the parent interface: its own address, its services on it and its LAN traffic are unaffected.

```console
docker network create -d macvlan --subnet=192.168.1.0/24 --gateway=192.168.1.1 -o parent=eth0 lan
docker run -d --runtime=runcvm --network=lan --ip=192.168.1.50 --name=appliance <image>
```

The LAN reaches the Container/VM directly, by its address. `docker exec` reaches it as on any other network. `docker exec` and the DNS names of containers do not need a router at the network's gateway address, so they also work on an isolated LAN segment. They do not need a gateway at all: on a macvlan network created without `--gateway`, the Container/VM has no default route, and `docker exec` and DNS still work. On a dual-stack macvlan network (`--ipv6`), the Container/VM has its IPv6 address, and its own IPv6 link-local address, on the LAN.

To do this, RunCVM gives the VM one route of its own: a route on the link to RunCVM's DNS address (`169.254.53.53`, or the value of `RUNCVM_DNS_IP`), in the VM's `local` routing table. The kernel looks in that table before the `main` table, so the route takes precedence over the default route. `ip route` shows only the `main` table, so it shows the routes that Docker configured and not this route. To see the route, use `ip route show table local` or `ip route get 169.254.53.53`. If software in the VM flushes the `main` table, for example a DHCP client, the route stays.

Some traffic starts in the container, not in the VM: VNC replies from QEMU, and the queries that Docker's DNS sends to a `--dns` server. The macvlan interface receives only frames for its own MAC address, which the VM holds. So RunCVM sends the container's ARP requests from that MAC address, as ARP probes (sender address `0.0.0.0`), and delivers the replies to probes to the container. The LAN's replies to a probe do not show which host sent the probe. So the container also receives the replies to the VM's own ARP probes, except for a probe for the VM's Docker address. Software in the VM that probes for another address, for example to detect an address conflict before it uses a DHCP lease, does not find the conflict.

The host cannot reach its own macvlan Container/VMs, and they cannot reach the host, although both reach the rest of the LAN. This is a property of the macvlan driver, which does not pass traffic between the parent interface and its own children. To give the host access, add a macvlan interface on the same parent, in bridge mode, and move the host's address onto it:

```console
ip link add lan-shim link eth0 type macvlan mode bridge
ip addr add 192.168.1.2/24 dev lan-shim
ip link set lan-shim up
```

The shim and the Container/VM are then siblings on the parent, and bridge mode passes traffic between siblings. A host firewall rule cannot do this in place of the shim, because the isolation is in the driver's receive path, not a filtering decision.

### macvlan passthru mode

`passthru` gives the Container/VM the parent interface itself. The kernel allows only one passthru macvlan per parent, so one parent carries one Container/VM.

> **Warning:** a running passthru Container/VM takes over the parent interface. The kernel gives the Container/VM the parent's MAC address and sends it every frame the parent receives. While the Container/VM runs, the host loses the use of that interface: its own address on it, its services on it, its connections to the LAN over it, and its DHCP lease renewals on it all stop, and they return only when the Container/VM is removed. Use passthru only on an interface the host does not use for itself, such as a second NIC, a VLAN sub-interface (`eth0.100`) or an SR-IOV virtual function.

### Addressing from the LAN's DHCP server

Docker's IPAM gives each container an address by default, which the Container/VM uses. To take an address from the LAN's DHCP server instead, run a DHCP client in the Container/VM against its macvlan interface, and keep Docker's address range clear of the server's pool. `docker inspect` still shows Docker's assigned address, not the leased one.

### ipvlan networks

RunCVM does not support Docker `ipvlan` networks. An ipvlan interface has no MAC address of its own and the kernel does not allow it as a bridge port, so RunCVM cannot give it to the VM. A Container/VM created on an ipvlan network is rejected when it starts, with an error that names the network interface and its mode. Layer-3 networking for ipvlan is planned for a later release, through a ports-only mode.

## RunCVM vs Kata comparison

This table provides a high-level comparison of RunCVM and Kata across various features like kernels, networking/DNS, memory allocation, namespace handling, method of operation, and performance characteristics:

| Feature | RunCVM | Kata |
|---------|--------|------|
| **Methodology** | Boots VM from distribution kernels with container's filesystem directly mounted as root filesystem, using virtiofs. VM setup code and kernel modules are bind-mounted into the container. VM's PID1 runs setup code to reproduce the container's networking environment within the VM before executing the container's original entrypoint. | Boots VM from custom kernel with custom root disk image, mounts the virtiofsd-shared host container filesystem to a target folder and executes the container's entrypoint within a restricted namespace having chrooted to that folder. |
| **Privileges/restrictions** | Container code has full root access to VM and its devices. It may run anything that runs in a VM, mounting filesystems, installing kernel modules, accessing devices. RunCVM helper processes are visible to `ps` etc. | Runs container code inside a VM namespace with restricted privileges. Use of mounts, kernel modules is restricted. Kata helper processes (like kata-agent and chronyd) are invisible to `ps`.|
| **Kernels** | Launches stock Debian, Ubuntu, AlmaLinux, Fedora, openSUSE and Alpine kernels. Kernel `/lib/modules` automatically mounted within VM. Install any needed modules without host reconfiguration. | Launches custom kernels. Kernel modules aren't mounted and need host reconfiguration to be installed. |
| **Networking/DNS** | Docker container networking + internal/external DNS out-of-the-box. No support for `docker network connect/disconnect` | DNS issues presented: with custom network, external ping works, but DNS lookups fail both for internal docker hosts and external hosts.[^1] |
| **Memory** | VM assigned and reports total memory as per `--memory <mem>` | VM total memory reported by `free` appears unrelated to `--memory <mem>` specified [^2] |
| **CPUs** | VM assigned and reports CPUs as per `--cpus <cpus>` | CPUs must be hardcoded in Kata host config |
| **Performance** | | Custom kernel optimisations may deliver improved startup (~3.2s) or operational performance (~15%) |
| **virtiofsd** | Runs `virtiofsd` in container namespace | Unknown |

[^1]: `docker network create --scope=local testnet >/dev/null && docker run --name=test --rm --runtime=kata --network=testnet --entrypoint=/bin/ash alpine -c 'for n in test google.com 8.8.8.8; do echo "ping $n ..."; ping -q -c 8 -i 0.5 $n; done'; docker network rm testnet >/dev/null` succeeds on `runc` and `runcvm` but at time of writing (2023-12-31) the DNS lookups needed fail on `kata`.
    ```
    $ docker network create --scope=local testnet >/dev/null && docker run --name=test --rm -it --runtime=kata --network=testnet --entrypoint=/bin/ash alpine -c 'for n in test google.com 8.8.8.8; do echo "ping $n ..."; ping -q -c 8 -i 0.5 $n; done'; docker network rm testnet >/dev/null
    ping test ...
    ping: bad address 'test'
    ping google.com ...
    ping: bad address 'google.com'
    ping 8.8.8.8 ...
    PING 8.8.8.8 (8.8.8.8): 56 data bytes

    --- 8.8.8.8 ping statistics ---
    8 packets transmitted, 8 packets received, 0% packet loss
    round-trip min/avg/max = 0.911/1.716/3.123 ms
    
    $ docker network create --scope=local testnet >/dev/null && docker run --name=test --rm -it --runtime=runcvm --network=testnet --entrypoint=/bin/ash alpine -c 'for n in test google.com 8.8.8.8; do echo "ping $n ..."; ping -q -c 8 -i 0.5 $n; done'; docker network rm testnet >/dev/null
    ping test ...
    PING test (172.25.8.2): 56 data bytes

    --- test ping statistics ---
    8 packets transmitted, 8 packets received, 0% packet loss
    round-trip min/avg/max = 0.033/0.085/0.137 ms
    ping google.com ...
    PING google.com (172.217.16.238): 56 data bytes

    --- google.com ping statistics ---
    8 packets transmitted, 8 packets received, 0% packet loss
    round-trip min/avg/max = 8.221/8.398/9.017 ms
    ping 8.8.8.8 ...
    PING 8.8.8.8 (8.8.8.8): 56 data bytes

    --- 8.8.8.8 ping statistics ---
    8 packets transmitted, 8 packets received, 0% packet loss
    round-trip min/avg/max = 1.074/1.491/1.801 ms
    ```

[^2]: `docker run --rm -it --runtime=kata --entrypoint=/bin/ash -m 500m alpine -c 'free -h; df -h /dev/shm'`
    ```
    $ docker run --rm --runtime=kata --name=test -m 2g --env=RUNCVM_KERNEL_DEBUG=1 -it alpine ash -c 'free -h'
                total        used        free      shared  buff/cache   available
    Mem:           3.9G       94.4M        3.8G           0        3.7M        3.8G
    Swap:             0           0           0
    $ docker run --rm --runtime=kata --name=test -m 3g --env=RUNCVM_KERNEL_DEBUG=1 -it alpine ash -c 'free -h'
                total        used        free      shared  buff/cache   available
    Mem:           4.9G      107.0M        4.8G           0        3.9M        4.8G
    Swap:             0           0           0
    $ docker run --rm --runtime=kata --name=test -m 0g --env=RUNCVM_KERNEL_DEBUG=1 -it alpine ash -c 'free -h'
                total        used        free      shared  buff/cache   available
    Mem:           1.9G       58.8M        1.9G           0        3.4M        1.9G
    Swap:             0           0           0
    ```

## More examples

Examples that build an image or need more setup than those in [Quick start](#quick-start).

### Running Docker in a RunCVM Container/VM

RunCVM runs `dockerd` in a Container/VM without `--privileged` or any special Docker options. All it needs is a disk for Docker's storage.

The VM's root filesystem is the container's own filesystem, served over virtiofs. Neither Docker's `overlay2` storage driver nor containerd's `overlayfs` snapshotter can use virtiofs as its upper layer. Without a disk, with Docker's containerd image store, `dockerd` starts but cannot run containers: its overlay mounts fail with `invalid argument`. With the classic image store, it falls back to the `vfs` storage driver, which copies every image layer in full, and is extremely slow and uses a lot of space. So give `dockerd` a [`RUNCVM_DISKS`](#runcvm_disks) disk that holds both of its storage directories:

- `/var/lib/docker`: containers, volumes, networks and, with Docker's classic image store, images.
- `/var/lib/containerd`: the storage of the containerd service that Docker's packages (e.g. as installed by `get.docker.com`) run `dockerd` with. With Docker's [containerd image store](https://docs.docker.com/engine/storage/containerd/), the default for new installations of Docker Engine 29 and later, this holds images and their unpacked layers.

One disk can hold both directories, in its subdirectories `var-lib-docker` and `var-lib-containerd` (see [Disk layouts](#disk-layouts)), so the two share the disk's space and you size only one disk. Give the disk both destinations whichever image store `dockerd` uses, and however it was installed: a `dockerd` that starts its own containerd, as in the `docker:dind` image, keeps containerd's storage under `/var/lib/docker`, and leaves `/var/lib/containerd` empty.

Podman in a Container/VM has the same requirement. Rootful Podman keeps its storage in `/var/lib/containers`. Give Podman a disk that holds this directory, e.g. `RUNCVM_DISKS=/disks/podman,/var/lib/containers,ext4,10G`. One disk can hold the storage of Docker and of Podman: add `/var/lib/containers` to the destinations of the disk.

For example, to launch `dockerd` from the `docker:dind` image with a 10G disk, whose backing file is in a Docker volume on the host, and run a container in it:

```console
docker run -d --runtime=runcvm --init --name=dind --memory=2g \
  --mount=type=volume,src=dind-disks,dst=/disks \
  --env=RUNCVM_DISKS=/disks/docker,/var/lib/docker:/var/lib/containerd,ext4,10G \
  docker:dind

docker exec dind sh -c 'until docker info >/dev/null 2>&1; do sleep 1; done; docker run --rm hello-world'
```

In the keyed form, the same disk is `RUNCVM_DISKS=src=/disks/docker,dst=/var/lib/docker,dst=/var/lib/containerd,fs=ext4,size=10G`.

Images built to run Docker under systemd, such as the one in [Container runtimes inside RunCVM](#container-runtimes-inside-runcvm), can set the disk in their own `ENV RUNCVM_DISKS`, and use `VOLUME /disks` to keep the backing file in a volume.

Some points to bear in mind:

- **Where to keep the backing file.** A backing file under `/disks` in a named Docker volume, as above, is kept outside the container's overlay filesystem, survives removal of the container, and can be reused by a later Container/VM. Without the `--mount`, the backing file is created in the container's own filesystem, and goes when the container is removed.
- **Disk size.** A backing file is sparse by default, so it takes host space only as `dockerd` writes to it. Size the disk for every image, container and volume `dockerd` will hold. With the containerd image store, each image takes space twice: once compressed, and once unpacked. If the host's filesystem fills up, `dockerd`'s writes to a sparse disk fail with I/O errors, which can leave Docker's storage inconsistent. For a long-lived `dockerd`, consider adding `prealloc=on` (e.g. `RUNCVM_DISKS=/disks/docker,/var/lib/docker:/var/lib/containerd,ext4,10G,prealloc=on`), which takes the disk's full size on the host from the start, and keeps it taken, even after images are removed (see [Preallocated disks](#preallocated-disks)).
- **Keeping the data.** Launch with `--init`, or from an image whose entrypoint is its own init, such as systemd, so that the VM flushes the disk when it stops (see [Shutdown and disk data integrity](#shutdown-and-disk-data-integrity) under [`RUNCVM_DISKS`](#runcvm_disks)). A disk thrown away after each run needs no flushing.
- **Existing disks.** A destination cannot be added to an existing disk. A disk created for `/var/lib/docker` alone (e.g. with `RUNCVM_DISKS=/disks/docker,/var/lib/docker,ext4,5G`), by this or an earlier release, has layout `root` and holds only that one destination. To add `/var/lib/containerd`, give the new spec a new backing file, or remove the old one, losing its contents.
- **Nested RunCVM.** When the inner `dockerd` itself runs RunCVM Container/VMs, as in [Container runtimes inside RunCVM](#container-runtimes-inside-runcvm), consider adding `/opt/runcvm` to the disk's destinations too, so the inner Container/VMs are not served RunCVM over nested virtiofs. RunCVM's own test environment, in `tests/env/Dockerfile`, uses `RUNCVM_DISKS=/disks/l1,/var/lib/docker:/var/lib/containerd:/opt/runcvm:/home,ext4,40G`.

#### Docker volumes mounted at `/var/lib/docker` and `/var/lib/containerd` (NOT RECOMMENDED)

Instead of a disk, you can mount Docker volumes at `/var/lib/docker` and `/var/lib/containerd` and launch with `--env=RUNCVM_SYS_ADMIN=1`. This lets `dockerd` use overlay filesystems on the volumes, at the cost of security. It is _not recommended_, and is not covered by RunCVM's automated tests. e.g.

```console
docker run --runtime=runcvm --mount=type=volume,src=mydocker1,dst=/var/lib/docker --mount=type=volume,src=mycontainerd1,dst=/var/lib/containerd --env=RUNCVM_SYS_ADMIN=1 docker:dind
```

> N.B. This option adds `CAP_SYS_ADMIN` capabilities to the container and then launches `virtiofsd` with `--modcaps=+sys_admin`.

### Container runtimes inside RunCVM

A Container/VM gives Docker a VM of its own, which makes it a disposable sandbox for testing, experimenting with or developing container runtimes: a broken runtime, kernel module or daemon configuration affects only that VM, not the host.

This example builds an Ubuntu image running systemd and Docker, with three more runtimes installed: RunCVM itself, [gVisor](https://gvisor.dev/) and [Sysbox](https://github.com/nestybox/sysbox). It launches the image as a Container/VM and, inside it, runs a container with each runtime: under gVisor, the `hello-world` image; and under Sysbox and under RunCVM, an Alpine container that itself runs Docker, which runs `hello-world`. RunCVM inside RunCVM needs a host with nested virtualisation (on AMD hosts, replace `kvm_intel` with `kvm_amd`). The example installs amd64 packages of gVisor and Sysbox, so it runs on x86-64 hosts only.

```console
cat <<EOF | docker build --tag=ubuntu-docker-runtimes -
FROM ubuntu:noble
RUN apt update && apt -y install apt-utils kmod wget iproute2 systemd \
    ca-certificates curl gnupg udev dbus jq fuse3 && \
    curl -fsSL https://get.docker.com | bash
COPY --from=newsnowlabs/runcvm:latest /opt /opt/
RUN rm -f /etc/init.d/docker && \
    bash /opt/runcvm/scripts/runcvm-install-runtime.sh --no-dockerd && \
    echo kvm_intel >>/etc/modules
RUN curl -fsSL https://gvisor.dev/archive.key | gpg --dearmor -o /usr/share/keyrings/gvisor-archive-keyring.gpg && \
    echo "deb [arch=amd64 signed-by=/usr/share/keyrings/gvisor-archive-keyring.gpg] https://storage.googleapis.com/gvisor/releases release main" >/etc/apt/sources.list.d/gvisor.list && \
    apt update && apt -y install runsc && \
    jq '.runtimes.runsc.path="/usr/bin/runsc"' /etc/docker/daemon.json >/tmp/daemon.json && \
    mv /tmp/daemon.json /etc/docker/daemon.json
RUN wget -O /tmp/sysbox.deb \
    https://github.com/nestybox/sysbox/releases/download/v0.7.1/sysbox-ce_0.7.1.linux_amd64.deb && \
    apt -y install /tmp/sysbox.deb
ENTRYPOINT ["/lib/systemd/systemd"]
ENV RUNCVM_DISKS='/disks/docker,/var/lib/docker:/var/lib/containerd:/var/lib/sysbox,ext4,2G'
VOLUME /disks
EOF

docker run -d --runtime=runcvm -m 2g --name=runtimes ubuntu-docker-runtimes

docker exec runtimes bash -c "until docker info &>/dev/null; do sleep 1; done; docker run --rm --runtime=runsc hello-world"

docker exec runtimes docker run --rm --runtime=sysbox-runc alpine ash -c 'apk add docker; dockerd &>/dev/null & until docker info >/dev/null 2>&1; do sleep 1; done; docker run --rm hello-world'

docker exec runtimes docker run --rm --runtime=runcvm --env=RUNCVM_DISKS=/disks/docker,/var/lib/docker:/var/lib/containerd,ext4,1G alpine ash -c 'apk add docker; dockerd &>/dev/null & until docker info >/dev/null 2>&1; do sleep 1; done; docker run --rm hello-world'

docker rm -fv runtimes
```

- [Watch an earlier version of the Sysbox demo on Asciinema](https://asciinema.org/a/630032)

### Graphical workloads with VNC

Serve any Container/VM's console over VNC, on port 5900:

```console
docker run --runtime=runcvm --name ubuntu2 --env=RUNCVM_DISPLAY_MODE=vnc -p 5900:5900 ubuntu
```

Launch an Ubuntu desktop, with a graphical login:

```console
cat <<EOF | docker build --tag=ubuntu-x -
FROM ubuntu:noble
ENV DEBIAN_FRONTEND=noninteractive
RUN apt update && apt -y install --install-recommends apt-utils kmod wget iproute2 systemd ca-certificates curl gnupg udev dbus lightdm
ENTRYPOINT ["/lib/systemd/systemd"]
ENV RUNCVM_DISPLAY_MODE=vnc
EOF

docker run -d --runtime=runcvm -m 2g --name=vnc -p 5900:5900 ubuntu-x
```

### OpenWrt

Launch [OpenWrt](https://openwrt.org/), with a port forward to its LuCI web UI on port 10080. This example imports OpenWrt's x86 rootfs, so it runs on x86-64 hosts only:

```console
docker import --change='ENTRYPOINT ["/sbin/init"]' https://downloads.openwrt.org/releases/25.12.6/targets/x86/generic/openwrt-25.12.6-x86-generic-rootfs.tar.gz openwrt-25.12.6 && \
docker network create --subnet 172.128.0.0/24 runcvm-openwrt && \
echo -e "config interface 'loopback'\n\toption device 'lo'\n\toption proto 'static'\n\toption ipaddr '127.0.0.1'\n\toption netmask '255.0.0.0'\n\nconfig device\n\toption name 'br-lan'\n\toption type 'bridge'\n\tlist ports 'eth0'\n\nconfig interface 'lan'\n\toption device 'br-lan'\n\toption proto 'static'\n\toption ipaddr '172.128.0.5'\n\toption netmask '255.255.255.0'\n\toption gateway '172.128.0.1'\n" >/tmp/runcvm-openwrt-network && \
docker run -it --rm --runtime=runcvm --name=openwrt --network=runcvm-openwrt --ip=172.128.0.5 -v /tmp/runcvm-openwrt-network:/etc/config/network -p 10080:80 openwrt-25.12.6
```

- [Watch on Asciinema](https://asciinema.org/a/631857)

### Booting your own kernel

RunCVM boots a kernel found in the image, at its distribution's usual location, in preference to its own (see [Kernel selection and auto-detection](#kernel-selection-and-auto-detection)). That makes it a quick way to run a patched kernel in a realistic machine environment: install the kernel in an image, with whatever userland, services and tools reproduce the problem, and launch it with `docker run`.

The kernel's initramfs must include the drivers the VM needs before anything else loads drivers, unless the kernel has them built in: `virtiofs`, to mount the VM's root filesystem; `virtio_net`, for its network interfaces; and `virtio_blk`, for any disks (see [`RUNCVM_DISKS`](#runcvm_disks)). How to add them depends on the distribution's initramfs generator:

| Distribution | Kernel package | Initramfs drivers |
|---|---|---|
| Debian | `linux-image-cloud-amd64` (or `linux-image-amd64`) | `echo virtiofs >>/etc/initramfs-tools/modules`, before installing the kernel; `initramfs-tools` includes the virtio drivers itself |
| Ubuntu | `linux-image-virtual` | as Debian |
| Fedora, AlmaLinux | `kernel-core` | `echo 'add_drivers+=" virtiofs virtio_net virtio_blk "' >/etc/dracut.conf.d/runcvm.conf`; then build the initramfs, and link the kernel and initramfs to `/boot/vmlinuz` and `/boot/initramfs` (see below) |
| Alpine | `linux-virt` | `echo 'kernel/fs/fuse/virtiofs*' >>/etc/mkinitfs/features.d/virtio.modules`, before installing the kernel |

For example, this image installs Ubuntu 24.04's own kernel package, standing in for a kernel of your own:

```console
cat <<EOF | docker build --tag=ubuntu-own-kernel -
FROM ubuntu:noble
RUN mkdir -p /etc/initramfs-tools && echo virtiofs >>/etc/initramfs-tools/modules && \
    apt-get update && apt-get -y install --no-install-recommends linux-image-virtual initramfs-tools kmod
EOF

docker run --rm --runtime=runcvm ubuntu-own-kernel uname -r
```

This prints the version of the image's kernel (e.g. `6.8.0-149-generic`), not that of RunCVM's Ubuntu kernel, and the VM loads modules from the image's own `/lib/modules`.

Fedora's kernel package leaves the kernel in `/lib/modules/<version>`, and installs no initramfs in a container build, so the image builds one with `dracut` and links both where RunCVM looks for them:

```dockerfile
FROM fedora:44
RUN mkdir -p /etc/dracut.conf.d && \
    echo 'add_drivers+=" virtiofs virtio_net virtio_blk "' >/etc/dracut.conf.d/runcvm.conf && \
    dnf -y install --setopt=install_weak_deps=False kernel-core dracut kmod && \
    K=$(ls /lib/modules) && cp /lib/modules/$K/vmlinuz /boot/vmlinuz-$K && \
    dracut --force --no-hostonly --kver $K /boot/initramfs-$K.img && \
    ln -sf vmlinuz-$K /boot/vmlinuz && ln -sf initramfs-$K.img /boot/initramfs
```

To boot your own build, install its package instead (e.g. one made with `make bindeb-pkg`), checking that the kernel and its initramfs end up at the locations that [Kernel selection and auto-detection](#kernel-selection-and-auto-detection) gives for the image's distribution (for Ubuntu, `/boot/vmlinuz` and `/boot/initrd.img`). Each iteration on a patch is then a rebuild of the image and a fresh `docker run`; a change confined to modules can instead be rebuilt and reloaded in the running VM, with `rmmod` and `insmod`. With `--env=RUNCVM_KERNEL_DEBUG=1`, the Container/VM's output includes the kernel's console messages, such as its boot log and any oops.

#### Building and testing kernel modules

The same images make a test bed for a kernel module, such as an out-of-tree driver or a DKMS package, in development or in CI (see [RunCVM in CI](#runcvm-in-ci)), against each distribution's own kernel. The module may be built outside the VM, against the image kernel's headers, and only loaded and tested in the VM; or built in the VM, against the running kernel, and tested there.

To build it outside the VM, build it in a stage of the image's own build, which has the kernel's headers, and copy only the module into the image that RunCVM boots:

```dockerfile
FROM ubuntu:noble AS kernel
RUN mkdir -p /etc/initramfs-tools && echo virtiofs >>/etc/initramfs-tools/modules && \
    apt-get update && apt-get -y install --no-install-recommends linux-image-virtual initramfs-tools kmod

FROM kernel AS build
RUN apt-get -y install --no-install-recommends linux-headers-virtual gcc make libc6-dev
COPY src /src
RUN make -C /lib/modules/$(ls /lib/modules)/build M=/src modules

FROM kernel AS test
COPY --from=build /src/mymodule.ko /opt/
```

Built as `mymodule-test` (with `--target test`), it loads and tests the module in the VM:

```console
docker run --rm --runtime=runcvm mymodule-test sh -c 'insmod /opt/mymodule.ko && <tests> && rmmod mymodule'
```

To build the module in the VM instead, boot the `build` stage, which has the headers, the compiler and the source, built as `mymodule-build` (with `--target build`):

```console
docker run --rm --runtime=runcvm mymodule-build sh -c 'make -C /lib/modules/$(uname -r)/build M=/src modules && insmod /src/mymodule.ko && <tests> && rmmod mymodule'
```

`docker run` exits with each command's exit status, so that a CI step fails when the module does (see [Features and limitations](#features-and-limitations)). Other distributions' images follow the same pattern, with their own headers packages: `linux-headers-cloud-amd64` (Debian), `kernel-devel-<version>` (Fedora, installed with `kernel-core` so that the two match) and `linux-virt-dev` (Alpine, with `musl-dev`).

### RunCVM in CI

GitHub Actions' hosted Linux runners (e.g. `ubuntu-24.04`) provide KVM, so a workflow can install RunCVM and run Container/VMs in its jobs, for example to test packages across distributions, configuration-management code against a real `systemd`, or a multi-node cluster described in one Compose file. The runner user needs access to `/dev/kvm`, which a udev rule gives it:

```yaml
    steps:
      - name: Install RunCVM
        run: |
          echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
          sudo udevadm control --reload-rules
          sudo udevadm trigger --name-match=kvm
          curl -s -o - https://raw.githubusercontent.com/newsnowlabs/runcvm/main/runcvm-scripts/runcvm-install-runtime.sh | sudo REPO=ghcr.io/newsnowlabs/runcvm:latest sh
      - run: docker run --rm --runtime=runcvm alpine uname -a
```

The workflow installs RunCVM from GitHub's container registry, which GitHub's runners reach without Docker Hub's pull limits.

A hosted runner (4 vCPUs and 16 GB for public repositories) has room for a few Container/VMs at once, depending on their memory limits. On a self-hosted runner with RunCVM installed, a job's `container:` (and its `services:`) can run under RunCVM, with `options: --runtime=runcvm`, giving each a VM of its own: this suits projects that run untrusted pull requests' code on their own hardware.

## Option reference

RunCVM options are specified either via standard `docker run` options (see [Features and limitations](#features-and-limitations)) or via environment variables named `RUNCVM_*`, below. RunCVM reads these from the container's environment when it creates the Container/VM, so they may be set in any way that sets a container's environment:

- on the `docker run` or `docker create` command line: `--env=RUNCVM_<KEY>=<VALUE>` (or `-e`), or `--env-file=<file>`;
- in the image: `ENV RUNCVM_<KEY>=<VALUE>` in its Dockerfile;
- in Docker Compose: a service's `environment` or `env_file`.

A value set on the command line overrides the image's. Variables set with `docker exec --env` have no effect, except [`RUNCVM_RUNTIME_DEBUG=1`](#runcvm_runtime_debug), which logs the runtime's handling of that `docker exec`. On a shell command line, quote a value that holds shell metacharacters, such as `;` in `--env='RUNCVM_DISKS=<disk1>;<disk2>'`.

Settings for the whole host, which no container can override, are in [Host settings](#host-settings).

### RUNCVM_KERNEL

**`RUNCVM_KERNEL=<dist>[/<version>]`**

Specify with which RunCVM kernel (from `/opt/runcvm/kernels`) to boot the VM. Values must be of the form `<dist>/<version>`, where `<dist>` is a directory under `/opt/runcvm/kernels` and `<version>` is a subdirectory (or symlink to a subdirectory) under that. If `<version>` is omitted, `latest` will be assumed. Here is an example command that will list available values of `<dist>/<version>` on your installation.

```console
$ find /opt/runcvm/kernels/ -maxdepth 2 | sed 's!^/opt/runcvm/kernels/!!; /^$/d'
debian
debian/latest
debian/6.12.115+deb13.1-amd64
alpine
alpine/latest
alpine/6.18.60-0-virt
openwrt
openwrt/latest
openwrt/6.18.60-0-virt
ubuntu
ubuntu/latest
ubuntu/7.0.0-14-generic
almalinux
almalinux/6.12.0-211.73.1.el10_2.x86_64
almalinux/latest
fedora
fedora/7.2.15-300.fc45.x86_64
fedora/latest
opensuse
opensuse/6.12.0-160100.8-default
opensuse/latest
```

RunCVM bundles the kernels of Debian 13 (trixie), Ubuntu 26.04 (resolute), AlmaLinux 10, Fedora 45, openSUSE Leap 16.1 and Alpine (`linux-virt`, also used for OpenWrt images), each at the version its distribution provides when the RunCVM image is built. The Alpine kernel's release is set by the build argument `ALPINE_KERNEL_VERSION` (by default `3.24`), separately from `ALPINE_VERSION` (by default `3.24`), the release RunCVM's own binaries and libraries are built from, e.g. `DOCKER_BUILDKIT=1 docker build --build-arg ALPINE_KERNEL_VERSION=3.23 -t newsnowlabs/runcvm .`.

Example:

```console
docker run --rm --runtime=runcvm --env=RUNCVM_KERNEL=almalinux hello-world
```

### RUNCVM_KERNEL_APPEND

**`RUNCVM_KERNEL_APPEND=<option>[ <option>...]`**

Options to append to the VM kernel's command line, separated by spaces, e.g. `--env='RUNCVM_KERNEL_APPEND=apparmor=0 systemd.unified_cgroup_hierarchy=0'`.

RunCVM names the kernel's consoles itself (`console=`), and these options follow them, so a `console=` here is the last named, which the kernel makes `/dev/console`. In headless mode, however, where the user's console (`hvc0`) and RunCVM's kernel log (`hvc1`) are both virtio console ports, the kernel uses only the first of those named, the kernel log, so `console=hvc0` here does not show the kernel's messages on the user's console. Use [`RUNCVM_KERNEL_DEBUG=1`](#runcvm_kernel_debug) for that.

RunCVM also gives the kernel `initramfs_async=0`, so that the kernel unpacks its initramfs before the rest of its start-up. In parallel, a kernel with a large initramfs can run out of memory while it boots, and panic. `RUNCVM_KERNEL_APPEND=initramfs_async=1` restores the kernel's default.

### RUNCVM_KERNEL_MODULES

**`RUNCVM_KERNEL_MODULES=<module>[,<module>...]`**

Kernel modules to load into the VM's kernel when it boots, before the workload starts, e.g. `--env=RUNCVM_KERNEL_MODULES=kvm_intel` for VMs nested in the Container/VM. The kernel loads most modules on demand, when they are first needed (e.g. a filesystem's, on its first mount), so this is for modules that nothing requests. A value that is not a comma-separated list of module names is rejected when the Container/VM is created; a module that the VM's kernel lacks stops the Container/VM before its workload starts, with exit status 241 and an error naming the module.

### RUNCVM_DISKS

**`RUNCVM_DISKS=<disk1>[;<disk2>;...]`**

Automatically create, format, prepopulate and mount backing files as virtual disks on the VM.

Each `<diskN>` is a comma-separated list of fields, in either of two forms. Whitespace around each `<diskN>`, such as the newlines of a YAML block scalar (e.g. one `<diskN>;` per line), is ignored:

- positional: `<src>,<dst>[:<dst2>:...],<filesystem>[,<size>][,layout=subdirs|root][,prealloc=on|off]`
- keyed: `src=<src>,dst=<dst>[,dst=<dst2>...],fs=<filesystem>[,size=<size>][,layout=subdirs|root][,prealloc=on|off]`, with the fields in any order, recognised by its first field beginning with one of these keys and `=`; as in Docker's `--mount`, `source` may be given for `src`, and `target` or `destination` for `dst`

where:

- `<src>` is the absolute path _within the container_ where the virtual disk backing file should be located, without `.` or `..` components. This may be in the container's overlayfs or within a volume (mounted using `--mount=type=volume`). A symbolic link there is followed, as creating the file would follow it.
- `<dst>` is both (a) the path within the VM where the disk's files should appear; and (b) the location of the directory with which contents the disk should be prepopulated. Several destinations may share one disk: separated by `:` in the positional form, or each given by its own `dst=` in the keyed form, where a destination may also contain `:`.
- `<filesystem>` is the filesystem with which the backing disk should be formatted when first created: by default, `ext4`, `xfs` or `btrfs` (see [Disk filesystems](#disk-filesystems) below).
- `<size>` is the size of the backing file (in `truncate` format), and must be specified if `<src>` does not exist.
- `layout=subdirs` or `layout=root` chooses the disk's layout (see [Disk layouts](#disk-layouts) below). It applies when the disk is created, and defaults to `subdirs`.
- `prealloc=on` allocates every block of the backing file, so that it takes its full size on the host from the start, and keeps it allocated (see [Preallocated disks](#preallocated-disks) below). `prealloc=off`, the default, leaves the backing file sparse.

In the keyed form, each field is split at its first `=`, so values may contain `=`; only `dst` may be given more than once. In either form, no value may contain `,` or `;`, and an unknown or repeated option is rejected.

Every destination, whatever the disk's layout, other than a whole-root disk's `/`, must be an absolute path other than `/`, without `.` or `..` components, whitespace or `\`. No destination or backing file path may contain an ASCII control character (a byte 0x01–0x1F or 0x7F), as given or once symbolic links are resolved, including links in the directories above a backing file; such a spec is rejected, shown in bash's `$'…'` notation. (Whitespace here means ASCII whitespace: UTF-8 characters, such as a non-breaking space, are allowed.) No two disks may have one backing file, whether named by one path, by another path leading to the same file, or as hard links to one file; nor may two existing disks have one filesystem UUID (as a copy of a disk's backing file does), by which the VM finds each disk. Every spec is checked, including each existing disk's filesystem, layout and UUID, and each new disk's size, before anything is created: an invalid spec anywhere in `RUNCVM_DISKS` creates no directory, backing file or filesystem. A new `ext4` disk, which RunCVM's `mke2fs` populates, can leave out at most 256 paths below its destinations, and with layout `subdirs` have at most 64 destinations; a spec beyond either limit is rejected likewise.

When first created, the backing file will be created as a sparse file to the specified `<size>`, formatted with the specified `<filesystem>`, and prepopulated with any files preexisting at each `<dst>`, with their ownership, modes, timestamps, extended attributes and hard links. An `ext4` disk is formatted and prepopulated in the container, by `mke2fs`. A disk with another filesystem is formatted empty in the container, then prepopulated when the VM first boots with it, before anything is mounted over the destinations, by copying each `<dst>` with RunCVM's own `cp -a`, before the VM switches to any whole-root disk. (`trusted.*` extended attributes are copied only with [`--env=RUNCVM_SYS_ADMIN=1`](#runcvm_sys_admin), which gives RunCVM's processes in the container `CAP_SYS_ADMIN`, needed to read them.)

A new disk gets a copy of the image's files at each `<dst>`, with these exceptions:

- **Volumes, bind mounts and tmpfs mounts.** If a volume, bind mount or tmpfs mount has its destination below a `<dst>` (for example, a volume at `/home/user/shared` and a disk at `/home`), RunCVM does not copy that mount's contents onto the disk. In the VM, RunCVM mounts the volume, bind mount or tmpfs mount over the disk at that destination, so the VM sees the mount's contents there, not the disk's. This applies even when the mount is on the same host filesystem as the image.
- **Other disks.** If another disk's `<dst>` is below this disk's `<dst>` (for example, one disk at `/home/b` and another at `/home`), RunCVM does not copy the image's files at `/home/b` onto the `/home` disk. The `/home/b` disk holds those files, and RunCVM mounts it over that path.
- **Backing files.** If the VM can see a disk's backing file below a `<dst>`, RunCVM does not copy that backing file onto the disk. This includes the disk's own backing file. For example, with one volume mounted at both `/disks` and `/data`, and the disk `/disks/data.img,/data,ext4,1G`, the VM sees the backing file at `/data/data.img`, so RunCVM does not copy it. A different file that only has the same name is copied as usual.

On the new disk, RunCVM creates an empty directory at each excluded directory. RunCVM creates no file at an excluded file's path. When the VM boots, RunCVM creates an empty file at the path of each bind-mounted file, such as Docker's `/etc/hosts`, and mounts the bind-mounted file over it.

RunCVM formats disks with its own bundled `mkfs` commands, and `ext4` disks with its own `mke2fs.conf`, ignoring any `/etc/mke2fs.conf` in the container's image, so a disk is formatted the same way whatever the image. For `ext4`, the configuration leaves out the `orphan_file` and `metadata_csum_seed` features, as Debian's and Ubuntu's do, so that the disk can also be checked, resized and tuned with older versions of e2fsprogs: `orphan_file` needs e2fsprogs 1.47 or later, and `metadata_csum_seed` 1.43 or later.

When RunCVM creates a Container/VM, fstab entries will be drafted, identifying each disk by its filesystem's UUID. After the VM boots, the fstab entries will be mounted, in order. Typically, the first disk will be mounted as `/dev/vda`, the second as `/dev/vdb`, and so on. RunCVM finds each disk with its own bundled `blkid.conf`, which scans the VM's block devices and keeps no cache, ignoring any `/etc/blkid.conf` in the image.

As in Docker, where a deeper mount is mounted over a shallower one, disks, volumes, bind mounts and tmpfs mounts (`--mount type=tmpfs`, `--tmpfs`) are mounted in the VM in order of the depth of their destinations, whatever the order of the disks in `RUNCVM_DISKS`, so each path is the deepest mount at or above it: e.g. with `--mount=type=volume,src=shared,dst=/home/user/shared` and a disk with destination `/home`, the VM's `/home` is on the disk, and `/home/user/shared` is the volume; with disks at `/home` and `/home/b`, or a tmpfs mount or volume at `/home` and a disk at `/home/b`, `/home/b` is that disk; and with a disk at `/home`, a volume at `/home/user/shared` and a disk at `/home/user/shared/db`, each is at its own destination. If the mount above lacks a mountpoint for a mount below it, RunCVM creates one. A disk may not share a destination with another disk or a tmpfs mount. A destination that does not exist in the image is created before any disk is, as a directory with mode `0755`, owned by `root`, as are any missing directories above it. A disk at a volume's or bind mount's destination is mounted over it, so is prepopulated from its contents when created: e.g. a disk at `/var/lib/docker`, where the `docker:dind` image declares a `VOLUME`; this holds too where that disk is itself below another disk or a tmpfs mount. Docker's volumes and bind mounts that a disk or tmpfs mount hides are held during boot and mounted again over it; how they appear in the VM's `/etc/fstab` is set by [`RUNCVM_FSTAB`](#runcvm_fstab). [docs/adr/0002-disk-mount-planning.md](docs/adr/0002-disk-mount-planning.md) records how RunCVM plans the disks, their population and the VM's mounts. A new disk leaves an empty directory at each other disk's `<dst>` below its own, whatever their order, as that disk is mounted there in the VM and holds its files.

Data written to a disk stays in the VM's memory until the VM's kernel writes it out, so whether a disk's contents survive the VM ending depends on how the VM shuts down: see [Shutdown and disk data integrity](#shutdown-and-disk-data-integrity) below.

#### Disk I/O

QEMU accesses each disk's backing file with direct I/O (`cache=none`), bypassing the host's page cache, and asynchronously through Linux io_uring (`aio=io_uring`). RunCVM chooses the asynchronous I/O mode from `/proc` alone, without starting QEMU, and logs a warning to the container's output (`docker logs`) whenever it does not use io_uring. If a Container/VM with disks has a seccomp profile and `RUNCVM_DISK_AIO` is not `native` or `threads`, the profile allows io_uring's system calls (see [`RUNCVM_SECCOMP`](#runcvm_seccomp)). Unless `RUNCVM_DISK_AIO` sets the mode, RunCVM uses `io_uring`, unless `kernel.io_uring_disabled` turns it off (2 for every process, or 1 for a process without `CAP_SYS_ADMIN`), in which case RunCVM uses Linux AIO (`aio=native`). Setting the `RUNCVM_DISK_AIO` environment variable to `io_uring`, `native` or `threads` (a pool of I/O threads, which works wherever the backing file does) forces that mode. With `native` or `threads`, the container's seccomp profile does not allow io_uring's system calls at all, as for a Container/VM with no disks.

The host kernel must have io_uring compiled in (`CONFIG_IO_URING`), as every mainstream kernel since Linux 5.1 has. On a kernel built entirely without it, `kernel.io_uring_disabled` is absent and indistinguishable from a pre-6.6 kernel that supports io_uring, so RunCVM selects `io_uring` and QEMU fails to open the disk; set `RUNCVM_DISK_AIO=native` (or `threads`) on such a host.

#### Preallocated disks

A backing file is sparse by default: it takes space on the host only as the VM writes to the disk, and QEMU passes the VM's discards (e.g. from `fstrim`) and its writes of zeroes on to the backing file, freeing that space again. So the host's filesystem can fill up while the VM runs, after which the VM's writes to the disk fail with I/O errors.

With `prealloc=on`, every time the Container/VM starts, RunCVM allocates every block of the backing file with `fallocate`, keeping its contents: a new disk once it is formatted and, for `ext4`, prepopulated (as `mke2fs` frees the blocks of a backing file it formats), and an existing disk, sparse or not, before the VM boots. QEMU then attaches the disk ignoring the VM's discards, and writing its zeroes as data, so the backing file stays fully allocated. Allocating fails, and the Container/VM does not start, if the host's filesystem lacks the space or does not support `fallocate`. A preallocated disk's blocks are allocated on the host, but they are not necessarily contiguous.

`prealloc=on` applies to a disk of any filesystem, including a whole-root disk. Removing it again leaves the backing file allocated until the VM discards its free blocks.

#### Disk layouts

A disk with layout `subdirs`, the default, holds a top-level directory for each destination, prepopulated from it. On every boot, the disk is mounted at a hidden mountpoint, `/.runcvm/vm/disks/<n>` (where `<n>` counts disks from 0 in `RUNCVM_DISKS` order), and each directory is bind-mounted over its destination. Such a disk is created with the filesystem label `runcvm-subdirs` (`rcvm-subdirs` for `xfs`, whose labels are at most 12 characters), by which RunCVM recognises its layout thereafter; relabelling the disk would change how it is mounted.

Each directory is named after its destination: the path without its leading `/`, with each `%`, `-` and `=` encoded as `%25`, `%2D` and `%3D`, and then each `/` replaced by `-`. For example, `/var/lib/docker` is held in `var-lib-docker`, `/a/b` in `a-b`, and `/a-b` in `a%2Db`. The name depends only on the destination, so it is the same on every boot, and distinct destinations always have distinct names.

The destinations of a disk with layout `subdirs`, besides the rules for every destination above:
- must not overlap: no destination may be the same as, or an ancestor of, another, once any symbolic links in the image are resolved (e.g. `/var/lib` and `/var/lib/docker` are rejected, as are `/var/run` and `/run` in an image where `/var/run` links to `/run`);
- must not be `/lost+found`, whose directory name would clash with the `lost+found` that `mke2fs` creates in every filesystem's root (use `layout=root` for it).

Destinations may be left out of an existing disk's spec, leaving their directories on the disk unmounted, so long as at least one remains; but destinations cannot be added: when a destination has no directory on an existing disk, the VM reports the error and powers off with exit status 241.

A disk with layout `root` has exactly one destination, holds its files at its root, and is mounted directly at the destination. Any existing disk without its filesystem's `subdirs` label, including any disk created by an earlier RunCVM release, has layout `root`.

An existing disk keeps its layout and filesystem: a spec giving a different `layout`, several destinations for a disk with layout `root`, or a different `<filesystem>`, is rejected.

#### Disk filesystems

The filesystems a disk may have are listed in `runcvm-etc/disk-filesystems`, which is installed with RunCVM as `/opt/runcvm/etc/disk-filesystems`. Each line gives a filesystem's name, its kernel modules, the Alpine packages that provide its `mkfs` command, the `mkfs` option that sets a label, the label that marks layout `subdirs`, and the `mkfs` command with its options. The build installs the packages and bundles each `mkfs` command; RunCVM accepts only the filesystems listed, and loads each disk's modules in the VM before mounting it. To support another filesystem, add its line to the file before building RunCVM.

By default, the list holds:

| Filesystem | `mkfs` command | Notes |
|---|---|---|
| `ext4` | `mke2fs` (RunCVM's own build) | The only filesystem a whole-root disk may have. |
| `xfs` | `mkfs.xfs`, from `xfsprogs` | `mkfs.xfs` rejects a disk smaller than 300M. |
| `btrfs` | `mkfs.btrfs`, from `btrfs-progs` | `mkfs.btrfs` rejects a disk smaller than 114294784 bytes (109M). Formatted without subvolumes. |

The VM's kernel must provide each filesystem used. Every kernel that RunCVM bundles provides all three. An in-image kernel can lack one. A disk whose filesystem the kernel lacks stops the VM at boot, reporting the missing module.

#### Whole-root disks

A disk with destination `/` is a _whole-root disk_: it holds the VM's whole root filesystem. For example:

```console
docker run -it --runtime=runcvm --init --mount=type=volume,src=runcvm-disks,dst=/disks --env=RUNCVM_DISKS=/disks/root,/,ext4,40G <docker-image>
```

A whole-root disk must have `/` as its only destination, filesystem `ext4` and layout `root` (`layout=root` may be given, but need not be). Only one disk may have destination `/`; other disks in `RUNCVM_DISKS` are mounted onto it as usual.

When first created, a whole-root disk is prepopulated with a copy of the container's filesystem: the image and any changes made to it in the container. The copy leaves out everything that must stay live, as it is mounted from the container: `/.runcvm`, volumes, bind mounts, the files Docker mounts such as `/etc/hosts`, `/etc/hostname` and `/etc/resolv.conf`, and the kernel modules. Each mountpoint that is a directory is left as an empty directory. The copy also leaves out every disk's backing file that the VM sees, so that a backing file in the container's own filesystem is not copied into the disk, and the image's files at other disks' and tmpfs mounts' destinations, which those mounts hold instead, leaving an empty directory at each. A new `xfs` or `btrfs` disk alongside a whole-root disk is populated from the image before the VM switches to the whole-root disk.

The VM still boots from the container's filesystem over virtiofs. Early in boot, before setting up the network, mounting the other disks or starting the entrypoint, `runcvm-vm-init` mounts the whole-root disk, binds everything that must stay live onto it, and switches to it as the root filesystem with `pivot_root`. Everything after that, including the entrypoint and `docker exec`, sees the disk as `/`.

The disk is populated only when it is created. While it exists, later changes to the image, or to the container's own filesystem, are not seen in the VM; and changes the VM makes outside volumes are made to the disk, not the container's filesystem, so `docker diff`, `docker cp`, `docker commit` and `docker export` do not see them. To start afresh from the image, remove the disk's backing file.

Every write outside volumes goes to the disk, so [Shutdown and disk data integrity](#shutdown-and-disk-data-integrity) below applies to all of them. With `--init`, RunCVM's init syncs every disk, the whole-root disk included, and remounts the whole-root disk read-only before the VM powers off; an image whose entrypoint is its own init (such as systemd) unmounts its file systems, and remounts its root file system read-only, as it powers off. Without either, a workload whose data must survive should run `sync -f /` before it exits. This flushes the whole-root disk only.

Compared with disks whose destinations are other paths, such as `/var/lib/docker` or `/home` (here called multi-path disks):

| | Multi-path disk | Whole-root disk |
|---|---|---|
| What must be specified | Each path that needs the disk | Only the disk and its size |
| I/O on the block device | The listed paths | Everything except volumes, bind mounts and other live mounts |
| Creation cost | Copying the listed paths' contents | Copying the whole image plus the container's changes |
| Host space | The listed paths' contents | The whole image's contents, duplicated |
| `docker diff`, `docker cp`, `docker commit`, `docker export` | Unaffected, except for the listed paths | Do not see changes made in the VM outside volumes |
| If the disk outlives the image | The listed paths are stale | The whole root is stale: image updates are not seen |

#### Shutdown and disk data integrity

Data written to a disk stays in the VM's memory until the VM's kernel writes it out, so whether it reaches the backing file depends on how the VM ends:

- With `--init`, RunCVM's init ends every other process, then syncs and unmounts the disks (remounting read-only any it cannot unmount) before powering off, so each disk's file system is left clean. On `docker stop`, or another stop signal (see [`RUNCVM_SHUTDOWN`](#runcvm_shutdown)), it sends every process SIGTERM and waits for them however long they take, syncing the disks every second (each with `sync -f`, so as not to sync the host's file systems shared with the VM), so that Docker's stop timeout (`-t`) alone limits the wait, as for any container; writes made before Docker ends the VM are kept. When the entrypoint exits by itself, it kills any process left at once, as Docker's own init does.
- With an image whose entrypoint is its own init, such as systemd, launched without `--init` (which would displace it as the VM's PID 1): on `docker stop`, RunCVM asks that init to power off (see [`RUNCVM_SHUTDOWN`](#runcvm_shutdown)), and it stops its services and unmounts its file systems first.
- Without `--init`, with an entrypoint that is not an init, `docker stop` sends the entrypoint, the VM's PID 1, SIGTERM and SIGUSR2, and presses the VM's ACPI power button. When the entrypoint exits, on those signals or by itself, the VM ends at once: nothing runs after the VM's PID 1. Data not yet written out is lost, and the file system needs journal recovery when next mounted.
- `docker kill` (SIGKILL), `docker stop -t 0` and `docker rm -f` end the VM at once in every mode.

So for a disk's contents to survive the VM ending, launch with `--init`, or with an image whose entrypoint is its own init. Otherwise, the workload must flush the disk before its entrypoint exits, with `sync -f <dst>` for one `<dst>` of each disk, which flushes only that disk's file system and needs no special privileges. A workload running as root may instead unmount the disk once nothing still uses it, which also leaves the disk's file system clean, needing no journal recovery. That means unmounting the disk's own mount: `umount <dst>` does so only where the disk is mounted directly at `<dst>`. Where `<dst>` is a bind mount from the disk, `umount <dst>` removes only the bind mount and leaves the disk mounted, unflushed. A plain `sync` also works, but flushes every file system in the VM, including its root file system, whether that is shared with the container or is a whole-root disk.

A disk whose contents are thrown away after each run, such as a `/var/lib/docker` for a disposable test, needs no flushing.

#### Examples

##### Example #1

```console
docker run -it --runtime=runcvm --init --env=RUNCVM_DISKS=/disk1,/home,ext4,5G <docker-image>
```

In this example, RunCVM will check for existence of a file at `/disk1` within `<docker-image>`, and if not found create a 5G backing file (in the container's filesystem, typically overlay2) with an ext4 filesystem holding a directory `home` prepopulated with any preexisting contents of `/home`, then add the disk to `/etc/fstab`, mount it within the VM, and bind-mount its `home` directory at `/home`. With `--env=RUNCVM_DISKS=/disk1,/home,ext4,5G,layout=root`, the disk would instead hold the contents of `/home` at its root, and be mounted directly at `/home`.

##### Example #2

```console
docker run -it --runtime=runcvm --init --mount=type=volume,src=runcvm-disks,dst=/disks --env='RUNCVM_DISKS=/disks/disk1,/home,ext4,5G;/disks/disk2,/opt,ext4,2G' <docker-image>
```

This example behaves similarly, except that the `runcvm-disks` persistent Docker volume is first mounted at `/disks` within the container's filesystem, and therefore the backing files at `/disks/disk1` and `/disks/disk2` (mounted in the VM at `/home` and `/opt` respectively) are stored in the _persistent volume_ (typically stored in `/var/lib/docker` on the host, bypassing overlay2).

##### Example #3

```console
docker run -it --runtime=runcvm --init --mount=type=volume,src=runcvm-disks,dst=/disks --env='RUNCVM_DISKS=/disks/data,/var/lib/docker:/var/lib/containerd:/var/lib/containers:/home,ext4,40G' <docker-image>
```

In this example, a single 40G backing file at `/disks/data`, in the `runcvm-disks` volume, holds `/var/lib/docker`, `/var/lib/containerd`, `/var/lib/containers` and `/home`, in its directories `var-lib-docker`, `var-lib-containerd`, `var-lib-containers` and `home`. `/var/lib/containers` is the storage of rootful Podman. `<docker-image>` would typically run `dockerd`, Podman or both: e.g. `docker:dind`, or an image that runs Docker under systemd, like the one in [Container runtimes inside RunCVM](#container-runtimes-inside-runcvm).

The same disk, in the keyed form:

```console
docker run -it --runtime=runcvm --init --mount=type=volume,src=runcvm-disks,dst=/disks --env='RUNCVM_DISKS=src=/disks/data,dst=/var/lib/docker,dst=/var/lib/containerd,dst=/var/lib/containers,dst=/home,fs=ext4,size=40G' <docker-image>
```

> N.B. `/disks` and any paths below it are _reserved mountpoints_. Unlike other mountpoints, these are *NOT* mounted into the VM but only into the container, and are therefore suitable for use for mounting VM disks from backing files that cannot be accessed within the VM's filesystem.

### RUNCVM_FSTAB

**`RUNCVM_FSTAB=disks|all`** (default `disks`)

Sets what RunCVM's fstab lists of the volumes and bind mounts that a disk or tmpfs mount hides (see [`RUNCVM_DISKS`](#runcvm_disks)), which RunCVM holds during boot and mounts again over the disk or tmpfs mount. RunCVM's fstab lists every disk other than a whole-root disk (which `runcvm-vm-init` mounts itself, before anything else; see [Whole-root disks](#whole-root-disks)) and every tmpfs mount, in the order they are mounted, and is mounted over the image's `/etc/fstab`. Where there are no such mounts, as with a whole-root disk alone, RunCVM writes no fstab, and the image's `/etc/fstab` is left as it is.

- `disks`: each such volume and bind mount appears only as a comment, `#runcvm-held <id> <path>`, in its place among the mounts, and the tmpfs that held it during boot is detached, leaving nothing of it in the VM. Unmounting the volume, or restarting a systemd mount unit above it (such as `home.mount` for a volume at `/home/user/shared` below a disk at `/home`), loses it until the Container/VM restarts. An image without an `/etc/fstab` is left without one.
- `all`: each appears as a bind mount from where it is held, `/.runcvm/vm/submounts/<id> <path> none bind 0 0`, and the tmpfs holding it stays mounted at `/.runcvm/vm/submounts`, so that `mount -a` mounts it again, as systemd does when restarting the volume's own mount unit, or the unit of a mount above it (such as `home.mount`; systemd restarts the volume's unit in a job of its own, which `systemctl restart home.mount` does not wait for). An image without an `/etc/fstab`, such as `almalinux/9-init`, is given an empty one, for RunCVM's to be mounted over. Without a whole-root disk, that file is in the container's own filesystem, and is created there only at this setting's request. Where it cannot be created, as on a read-only root, the Container/VM boots without RunCVM's fstab, which means `mount -a` and systemd will not be able to mount the held volumes again; a console warning says so.

Paths in RunCVM's fstab are written with fstab's octal escapes for space and `\` (`\040` and `\134`; and, as a safeguard, for tab and newline, which no mount path may contain), which `mount`, systemd and RunCVM decode.

### RUNCVM_DISPLAY_MODE

**`RUNCVM_DISPLAY_MODE=<value>`**

Shortcut to select a display mode:
- `headless` is traditional headless runc-like behaviour over hvc0;
- `serial` is similar over `ttyS0`;
- `vnc`, enables launches a VNC server over a VGA device (`virtio`, the default; or `std`) on VNC display `RUNCVM_QEMU_VNC_DISPLAY` (default display is `0` aka `:0`) with virtual tablet and audio device.

> N.B. Use `--env=RUNCVM_DISPLAY_MODE=vnc` always with `-p <hostport>:<guestport>` where `<guestport> = <display> + 5900` and `<display>` is 0 (unless, optionally, `--env=RUNCVM_QEMU_VNC_DISPLAY=<display>` is used to specify a different `<display>` >= 0) to initiate a VNC server to which a VNC client can connect on host port `<hostport>`.
>
> e.g. `docker run --runtime=runcvm --env=RUNCVM_DISPLAY_MODE=vnc -p 5900:5900 ubuntu`

### RUNCVM_QEMU_VGA

**`RUNCVM_QEMU_VGA=<value>`**

Selects a QEMU guest VGA adaptor: `none`, `virtio`, `std`, `cirrus`. Can be used with `--env=RUNCVM_DISPLAY_MODE=vnc` to override default `virtio` VGA device.

### RUNCVM_QEMU_VNC_DISPLAY

**`RUNCVM_QEMU_VNC_DISPLAY=<display>`**

With `--env=RUNCVM_DISPLAY_MODE=vnc`, overrides the VNC display number (and hence `<guestport>`).

`<display>` is a decimal number from 0 to 59635. RunCVM does not start a Container/VM with another value.

With `--env=RUNCVM_DISPLAY_MODE=headless`, a VNC server starts on the given display number only if [`RUNCVM_QEMU_VGA`](#runcvm_qemu_vga) is also set, to a VGA device (`std` or `virtio`, or on x86-64 `cirrus`): QEMU serves VNC only with a VGA device, and in headless mode there is none by default.

### RUNCVM_QEMU_DISPLAY

**`RUNCVM_QEMU_DISPLAY=<value>`** (experimental)

Specify a QEMU frontend display. Normally RunCVM runs headless, without any frontend display, so the default is `none`. Currently only `curses` is supported.

### RUNCVM_QEMU_USB

**`RUNCVM_QEMU_USB=<value>`**

Enable USB interface.

### RUNCVM_BIOS

**`RUNCVM_BIOS=EFI`**

By default SeaBIOS is used to boot the VM (on arm64, QEMU boots the kernel directly, without firmware). Enable OVMF EFI boot with this option, on x86_64 only: on arm64, the Container/VM fails to start with an error.

### RUNCVM_QEMU_NET_VHOST

**`RUNCVM_QEMU_NET_VHOST=1`**

Enable use of [virtio vhost-net](https://www.redhat.com/en/blog/introduction-virtio-networking-and-vhost-net) (reliant on host `vhost_net` module and `/dev/vhost-net` device) to accelerate networking.

### RUNCVM_IPV6

**`RUNCVM_IPV6=<0|1>`**

By default, IPv6 is enabled in the VM automatically if a global IPv6 address was assigned to the container (i.e. the Docker network is dual-stack), and disabled otherwise. Set to `1` to force IPv6 on regardless, or `0` to force it off (e.g. to keep a container IPv4-only despite being attached to a dual-stack network).

### RUNCVM_DNS_IP

**`RUNCVM_DNS_IP=<IPv4 address>`**

Sets the address, `169.254.53.53` by default, at which the VM reaches RunCVM's own services in the container:
- where the container's DNS server is Docker's embedded one (`127.0.0.11`, on Docker's user-defined networks), which only the container can reach, the VM's DNS server: the VM's `/etc/resolv.conf` names this address in its place, and `dnsmasq` in the container answers it, forwarding to Docker's DNS. RunCVM mounts this version of the file over `/etc/resolv.conf` in the VM. It does not change the image's file or Docker's file for the container, so `docker diff` does not list `/etc/resolv.conf`. Elsewhere, the VM's `/etc/resolv.conf` names the container's DNS servers unchanged, and the VM queries them directly: on Docker's default bridge network, and under Podman, whose DNS server on a user-defined network (`aardvark-dns`, at the network's gateway address) the VM reaches through the container's network, as it does the host's servers on Podman's default network;
- the source address of `docker exec`'s connections to the VM's SSH server, so the VM sees each `docker exec` session as coming from this address, and replies to it.

On a Docker user-defined network, Docker's DNS sends queries for names that it does not know to upstream servers. It sends some of them from the container's network namespace: queries to the servers given with `--dns`, and before Docker 28, queries to the host's servers too, except a loopback server such as `127.0.0.53`, which Docker 26 and 27 query from the host. RunCVM gives these queries the VM's address as their source, with a source port in the range 61000-65535. RunCVM delivers the replies, from source port 53 to those ports, to the container, not to the VM. From Docker 26, RunCVM finds these servers in the container's `/etc/resolv.conf`, and its rules apply only to them. Before Docker 26, `/etc/resolv.conf` does not identify the servers, so the rules apply to all servers. Docker 28 and later also write no list of servers where Docker's DNS has no upstream server; the rules then apply to all servers, but Docker's DNS sends no upstream queries. A workload in the VM that listens on a port in that range does not receive packets from those servers' port 53. Where Docker's DNS sends no queries from the container's network namespace, RunCVM adds no such rules. This is the case with Docker 28 and later, for a Container/VM without `--dns`, where dockerd has no `--dns` setting of its own. It is also the case under Podman, whose DNS server sends its queries from the host. These rules are for IPv4 only. The container has no IPv6 address or route, because the VM holds them. So Docker's DNS cannot reach a server that it queries from the container's network namespace by IPv6, for example a `--dns` server given by its IPv6 address. Container names still resolve. With Linux's default range of ephemeral ports (`net.ipv4.ip_local_port_range`, 32768-60999), the VM's own connections do not use these ports.

The default is link-local, so that the VM's traffic to it is never routed beyond the host, and lies outside the link-local addresses that cloud platforms and Kubernetes are known to use: notably `169.254.169.254`, the instance metadata address of AWS, Azure, Google Cloud, OpenStack and others (which on Google Cloud is also the VM's DNS server); AWS's other services in `169.254.169.0/24` and `169.254.170.0/24`; Scaleway's `169.254.42.42`; and Kubernetes NodeLocal DNSCache's `169.254.20.10`. Firewall rules in the VM that block one of those, as hardening against server-side request forgery commonly does, therefore leave RunCVM's DNS and `docker exec` working.

Set another address only if the default clashes with something in your environment, such as software in the VM that intercepts or blocks it. The address must be a unicast IPv4 address, outside `0.0.0.0/8` and `127.0.0.0/8`, and none of the container's own addresses, its gateway's, or RunCVM's bridge address in the container ([`RUNCVM_BRIDGE_IP`](#runcvm_bridge_ip)); a Container/VM with an invalid one fails to start, with an error saying so. An address in `169.254.0.0/16` keeps the VM's traffic to it on the host.

### RUNCVM_BRIDGE_IP

**`RUNCVM_BRIDGE_IP=<IPv4 address>`**

Sets the address, `169.254.53.1` by default, of the bridge RunCVM creates in the container to join the VM's network interface to the container's network. The bridge needs an address of its own to receive the VM's traffic, but the address is not seen beyond the container: `docker exec`'s connections to the VM leave the bridge from [`RUNCVM_DNS_IP`](#runcvm_dns_ip)'s address instead. The default is link-local, and lies outside both the addresses listed for `RUNCVM_DNS_IP` and those that container engines' networking is known to use in the container, such as `169.254.1.1`, at which rootless Podman's network (`pasta`) answers DNS.

Set another address only if the default clashes with something in your environment. The address must be a unicast IPv4 address, outside `0.0.0.0/8` and `127.0.0.0/8`, other than `RUNCVM_DNS_IP`'s, and none of the container's own addresses or its gateway's; a Container/VM with an invalid one fails to start, with an error saying so.

### RUNCVM_QEMU_ACCEL

**`RUNCVM_QEMU_ACCEL=<kvm|auto|tcg>`**

Selects how QEMU runs the VM:
- `kvm` (the default) uses KVM, and fails with an error if `/dev/kvm` is unavailable on the host;
- `auto` uses KVM if `/dev/kvm` is available, and otherwise falls back to software emulation (TCG), with a warning;
- `tcg` always uses software emulation, which is much slower but works without KVM (for example, for testing in environments without nested virtualisation).

### RUNCVM_QEMU_TCG_TB_MEM_SIZE

**`RUNCVM_QEMU_TCG_TB_MEM_SIZE=<Mb>`**

Under software emulation (see `RUNCVM_QEMU_ACCEL`), sets the size of QEMU's cache of translated code, in Mb (default 128; from 32 to 4096). This is added to the container's memory limit, in addition to the VM's memory (`--memory`) and the usual allowance for RunCVM's helper processes. Increase it for workloads that run a large amount of code. It has no effect when KVM is used.

### RUNCVM_SECCOMP

**`RUNCVM_SECCOMP=engine-plus|engine|minimal|unconfined`**

The seccomp profile of the processes that RunCVM runs in the container on the host. These are QEMU, `virtiofsd`, `dnsmasq` and RunCVM's own scripts and tools. The profile does not apply to the workload, which runs in the VM.

- `engine-plus` (the default): the engine's default profile, with two changes:
  - It allows the calls that RunCVM's processes need beyond the engine's profile, as `engine` does.
  - It denies the calls that RunCVM's processes never make, whatever capabilities the container was given. These are the calls that would most help an attacker to reach the host from a compromised process, such as QEMU. The denied calls are:
    - the mount API: `mount`, `umount2`, `pivot_root`, `open_tree`, `fsopen` and the rest;
    - `unshare` and `setns`;
    - the kernel's keyrings: `keyctl`, `add_key` and `request_key`;
    - other processes' memory: `ptrace`, `process_vm_readv`, `process_vm_writev`, `pidfd_getfd` and `kcmp`;
    - the host's kernel, modules, log and swap: `reboot`, `syslog`, `kexec_load`, `init_module`, `swapon` and others;
    - `bpf`, `perf_event_open` and `userfaultfd`;
    - file handles: `name_to_handle_at` and `open_by_handle_at`;
    - `vmsplice` and `personality`;
    - the NUMA memory-policy calls: `get_mempolicy`, `set_mempolicy` and `mbind`.

  `/opt/runcvm/scripts/seccomp/engine-plus-deny` lists all the denied calls. As under `minimal`, `clone` is allowed only without the flags that create namespaces. A filter cannot inspect the flags of `clone3`, so `clone3` fails with `ENOSYS`, and its callers use `clone`. Thus no process can create or enter namespaces.

  Docker's default profile already denies most of these calls. Podman's default profile allows many of them, such as `mount`, `unshare`, `setns` and `keyctl`. It also allows `clone3` with all flags. If a process needs a call that `engine-plus` denies, use `engine`.
- `engine`: the engine's default profile, with the calls that RunCVM's processes need beyond it also allowed:
  - `chroot`, for the sandbox of `virtiofsd`;
  - io_uring's calls (`io_uring_setup`, `io_uring_enter` and `io_uring_register`), for QEMU's disks.

  RunCVM allows io_uring's calls only for a Container/VM with disks ([`RUNCVM_DISKS`](#runcvm_disks)) that can use io_uring. That is, `RUNCVM_DISK_AIO` must not be `native` or `threads`. QEMU also tries io_uring for its event loop. Without io_uring, QEMU uses epoll. The engine makes this profile from the options that the container was given. Thus it can allow more calls than RunCVM's processes use.
- `minimal`: RunCVM's own profile, `/opt/runcvm/scripts/seccomp/profile.json`. It replaces the engine's profile, and it also applies where the engine gives no profile.
  - It allows only the calls that RunCVM's processes need, and io_uring's calls as for `engine`.
  - Any other call fails with `EPERM`, the profile's default. For a system call that is newer than all the calls that the profile names, runc returns `ENOSYS`.
  - `clone` is allowed only without the flags that create namespaces, and `clone3` fails with `ENOSYS`. Docker's default profile does the same for a container without `CAP_SYS_ADMIN`.

  The image build makes the profile from lists in `/opt/runcvm/scripts/seccomp/`, for x86-64 and arm64. The lists contain:
  - the calls that RunCVM's processes make across RunCVM's configurations, found by tracing the processes;
  - the calls that the seccomp filter of `virtiofsd` allows, for the `virtiofsd` version that RunCVM builds.

  The tracing can miss a call that a process makes only on a rare path. The profile denies such a call. Report such a failure as a bug.
- `unconfined`: no seccomp profile.

Under `engine-plus` and `engine`, `--security-opt seccomp=unconfined` and `--privileged` also leave RunCVM's processes with no profile. The engine then gives the container no profile. These options are not supported ways to remove the profile. Their effect on a Container/VM can change in a later version, for example to apply to the VM. A profile of your own (`--security-opt seccomp=<file>`) is not supported. `engine-plus` and `engine` change it, and `minimal` replaces it.

### RUNCVM_CAPS

**`RUNCVM_CAPS=minimal|engine`**

The capabilities of the processes RunCVM runs in the container on the host. RunCVM sets them as the bounding, effective and permitted sets of the container's processes, and `virtiofsd` then drops those it does not keep. The workload, which runs in the VM, keeps its own capabilities under the VM's kernel either way.

The processes `docker exec` starts in the container, which relay each command to the VM, hold the `minimal` capabilities whatever `RUNCVM_CAPS` is, and whatever the exec was given.

- `minimal` (the default): exactly those RunCVM's processes need, whatever the container was given (`--cap-add`, `--cap-drop`, `--privileged` or `--security-opt=no-new-privileges`), with the inheritable and ambient sets empty:
  - `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`, `CAP_FSETID`, `CAP_MKNOD`, `CAP_SETFCAP`, `CAP_SETGID`, `CAP_SETUID` and `CAP_SYS_CHROOT`, for `virtiofsd`, which serves the VM's file operations from a chroot sandbox;
  - `CAP_NET_ADMIN`, for the container's network configuration and QEMU's tap devices;
  - `CAP_NET_BIND_SERVICE`, for `dnsmasq`'s port 53.
- `engine`: Docker's default capabilities and `CAP_NET_ADMIN`, added to those the container was given.

[`RUNCVM_SYS_ADMIN=1`](#runcvm_sys_admin) adds `CAP_SYS_ADMIN`, whichever mode is chosen.

### RUNCVM_SYS_ADMIN

**`RUNCVM_SYS_ADMIN=1`**

By default, the processes RunCVM runs in the container on the host (QEMU, `virtiofsd`, `dnsmasq`, `mke2fs` and RunCVM's scripts) lack `CAP_SYS_ADMIN`; the workload, as root under the VM's own kernel, has it there either way. This option gives those processes `CAP_SYS_ADMIN`, whether [`RUNCVM_CAPS`](#runcvm_caps) is `minimal` or `engine`, and launches `virtiofsd` with `--modcaps=+sys_admin`. `virtiofsd` can then read and write `trusted.*` extended attributes on the container's files, so the VM can use them, and overlay filesystems that depend on them, on its root filesystem and volumes. [`RUNCVM_DISKS`](#runcvm_disks) can also copy them onto the disks it prepopulates. The capability goes to all of those processes, not to `virtiofsd` and `mke2fs` alone. The seccomp profile limits what the capability can do. Under the default [`RUNCVM_SECCOMP=engine-plus`](#runcvm_seccomp), as under `minimal`, those processes cannot mount filesystems or create or enter namespaces. This is true under Docker and under Podman.

### RUNCVM_KERNEL_MOUNT_LIB_MODULES

**`RUNCVM_KERNEL_MOUNT_LIB_MODULES=1`**

If a RunCVM kernel (as opposed to an in-image kernel) is chosen to launch a VM, by default that kernel's modules will be mounted at `/lib/modules/<version>` in the VM. If this variables is set, that kernel's modules will instead be mounted over `/lib/modules`.

### RUNCVM_KERNEL_DEBUG

**`RUNCVM_KERNEL_DEBUG=1`**

Show the VM kernel's messages, from its boot onwards, on the Container/VM's console: the kernel's `console=` is the user's console (`hvc0` in headless mode, the serial port in serial mode, `tty0` in vnc mode), and on arm64 in headless mode, `earlycon` shows its early messages, before `hvc0` exists, on the container's stderr.

Without `--init`, the entrypoint's exit status is then not passed through: RunCVM has no kernel log console from which to read the kernel's panic when the entrypoint exits (see [Features and limitations](#features-and-limitations)), and the Container/VM's exit status is as a workload sets it (`/.runcvm/exitcode` or `qemu-exit`), or 0.

### RUNCVM_BIOS_DEBUG

**`RUNCVM_BIOS_DEBUG=1`**

By default BIOS console output is hidden. Enable it with this option. With `--env=RUNCVM_BIOS=EFI`, this option has no effect.

### RUNCVM_RUNTIME_DEBUG

**`RUNCVM_RUNTIME_DEBUG=1`**

Enable debug logging for the runtime (the portion of RunCVM directly invoked by `docker run`, `docker exec` etc).
Debug logs, and copies of the configuration the runtime is given and returns, are written to files in the host's `/run/runcvm`, a directory only root can read: `runtime-<pid>.log`, `config.json-<pid>-1` and `-2` (for `docker run`), and `process.json-<pid>-1` and `-2` (for `docker exec`).

### RUNCVM_QEMU_DEBUG

**`RUNCVM_QEMU_DEBUG=1`**

Enable logging the exit code from QEMU and OOM statistics.

### RUNCVM_BREAK

**`RUNCVM_BREAK=<values>`**

Enable breakpoints (falling to bash shell) during the RunCVM Container/VM boot process.

`<values>` must be a comma-separated list of: `prenet`, `postnet`, `preqemu`.

### RUNCVM_CPU_HEADROOM

**`RUNCVM_CPU_HEADROOM=<cpus|max>`** (default `1`)

How many CPUs, from `0` to `64` (fractions allowed), to add to the CPU quota that `docker run --cpus` sets, for the Container/VM's own processes: QEMU's threads and `virtiofsd`, which run in the container alongside the VM's CPUs and share its quota. Without `--cpus`, the container has no quota, and nothing is added, though an invalid value still fails creation.

`--cpus=N` gives the VM N CPUs (rounded up), each of which can keep a host CPU busy. With a quota of exactly N, QEMU and `virtiofsd` then have no time of their own: whenever they need CPU while the VM's CPUs are busy, Linux stops every thread in the container, the VM's CPUs included, until the next 100 ms period. With `--cpus=1` and no headroom, a Container/VM can take about 60% longer to create 2,000 small files or copy a directory tree of about 1,400 files, and a third longer to run a small program 300 times, than with one CPU of headroom, under which it is not throttled.

`0` keeps Docker's quota exactly, so that the container never uses more than `--cpus` CPUs. `max` removes the quota, so that `--cpus` sets only the number of VM CPUs. `docker update --cpus` takes effect when the Container/VM next starts, with `RUNCVM_CPU_HEADROOM`'s CPUs added to the quota.

With `--cpus` equal to the host's CPU count (or more), and any headroom but `0`, the quota can never be reached, so the Container/VM behaves as without `--cpus`; to leave CPU for QEMU and `virtiofsd` when the VM keeps all its CPUs busy, give it fewer CPUs than the host has.

### RUNCVM_HUGETLB

**`RUNCVM_HUGETLB=<0|1|auto>`**

**[EXPERIMENTAL]** Specifies where the VM's memory comes from:

- `0` (the default): a file in the container's `/dev/shm`, whose pages are allocated as the VM first uses them, unless preallocated (see [`RUNCVM_QEMU_MEM_PREALLOC`](#runcvm_qemu_mem_prealloc)).
- `1`: the host's pool of hugepages (e.g. 2 MB each), which can improve performance in some scenarios, and makes the VM much faster to start under nested virtualisation, e.g. on macOS (see [macOS on Apple Silicon](#macos-on-apple-silicon)). The pool must be reserved in advance with the host's `vm.nr_hugepages` sysctl, and have enough pages available (free and not reserved by another Container/VM) for the VM's memory (512 MB by default, or as given by `--memory`), or the Container/VM fails to start. The pool's memory is set aside for hugepages alone, whether used or not.
- `auto`: hugepages where the host's pool has enough pages available for the VM's memory (free and not reserved by another Container/VM), and `/dev/shm` otherwise, noting on the container's standard error where a pool exists but has too few pages available. Should other Container/VMs take the available pages between that check and QEMU starting, the Container/VM fails to start, as with `1`.

The kernel reserves each hugepage as a physically contiguous block of RAM. Where a running host's free memory is fragmented, `sysctl vm.nr_hugepages=<n>` reserves fewer pages than asked, without an error, and a Container/VM then fails to start for want of them (QEMU reports `unable to map backing store for guest RAM: Out of memory`). Check `HugePages_Total` and `HugePages_Free` in `/proc/meminfo` after setting it. Reserving the pool at boot, before memory fragments, is the most reliable: e.g. `vm.nr_hugepages=<n>` in a file in `/etc/sysctl.d/`, or `hugepages=<n>` on the kernel's command line. On a running host, freeing the page cache and compacting memory first usually lets the whole pool be reserved:

```console
sync
echo 3 | sudo tee /proc/sys/vm/drop_caches     # free the page cache and slab caches
echo 1 | sudo tee /proc/sys/vm/compact_memory  # gather free memory into contiguous blocks
sudo sysctl vm.nr_hugepages=<n>
grep -E 'HugePages_(Total|Free)' /proc/meminfo
```

### RUNCVM_QEMU_MEM_PREALLOC

**`RUNCVM_QEMU_MEM_PREALLOC=<on|off>`**

Specify whether QEMU VM memory should be preallocated, or allocated on the host only as required by the guest.

Default is `off`, but `on` may deliver improved performance in some scenarios at expense of ability to overcommit.

### RUNCVM_VIRTIOFSD_CACHE

**`RUNCVM_VIRTIOFSD_CACHE=<auto|always|metadata|none>[,writeback]`**

Sets how the VM caches the files it reads over virtiofs: their names, their attributes (such as size, ownership and modification time) and their contents. The container's root filesystem, its volumes and its bind mounts are all served by one `virtiofsd`, so one policy applies to all of them. The policy is passed to `virtiofsd` as `--cache=<value>`; `none` is passed as `never`, which is also accepted. The default is `auto`.

| Policy | Names and attributes | File contents | Suits |
|---|---|---|---|
| `auto` (default) | cached for 1 second | cached while a file is open, and dropped each time it is opened | most uses, including files that change outside the VM, such as a bind mount edited on the host |
| `always` | cached for up to a day | cached across opens | Container/VMs whose files nothing outside the VM changes, e.g. build or CI workloads without shared volumes or bind mounts; the fastest policy |
| `metadata` | cached for up to a day | not cached | the same restriction as `always`, with slower reads; rarely useful |
| `none` | not cached | not cached | volumes or bind mounts through which several Container/VMs, or a Container/VM and the host, exchange files and must see each other's changes; the slowest policy |

Without `writeback`, the VM's writes reach the host's filesystem as each write is made, so the policy affects only how soon the VM sees changes made outside it: by the host, by other containers sharing a volume, by `docker cp`, or by Docker itself, which can rewrite files such as `/etc/hosts`. Under `always` and `metadata`, the VM may go on seeing a file's old name, attributes or contents for up to a day after it changes, and a program that acts on them can overwrite the newer version.

For volumes that several Container/VMs share, use `none`. Under `auto`, files that one Container/VM writes to a shared volume can stay invisible to the others for many seconds, far longer than its 1-second timeouts suggest; `tests/50-http-docker-swarm`, whose nodes exchange files through a shared volume, uses `none` for this reason. Where the files exchanged are few and small, as there, `none` costs little.

Under `auto` and `always`, programs in the VM can map files with `mmap` and `MAP_SHARED`, as databases such as containerd's do. Under `metadata` and `none`, they can do this with a guest kernel of 6.6 or later, if [`RUNCVM_VIRTIOFSD_SHARED_MMAP`](#runcvm_virtiofsd_shared_mmap) is not `0`.

Reads under `always` can be several times faster than under `none`: e.g. rereading a Debian image's `/usr`, about 230 MB, takes roughly a quarter of the time. Choose a faster policy only where its restriction holds for every file the Container/VM can see.

Adding `writeback` to `auto` or `always`, e.g. `--env=RUNCVM_VIRTIOFSD_CACHE=always,writeback`, launches `virtiofsd` with `--writeback`. The VM then holds writes in its own memory and passes them on to the host in batches: whenever a file is closed or synced (`fsync`), and otherwise within seconds. This makes many small writes faster, e.g. writing a file 512 bytes at a time can take as little as half as long, but makes large copies little faster. It comes with these restrictions, so use it only where nothing outside the VM reads or writes the Container/VM's files while it runs, such as a build whose output is collected after it finishes:

- Until a file is closed or synced, the host and other containers may see old contents, size or modification time for it.
- Appending (`>>`, `O_APPEND`) is done by the VM at the end of the file as the VM knows it, so data appended at the same time from outside the VM can be overwritten.
- If the Container/VM is killed (e.g. `docker kill`, or `docker stop` timing out), writes not yet passed on are lost, as they would be on a machine that loses power. A clean stop passes them all on.
- `virtiofsd` opens files the VM opens write-only for reading as well, so a file `virtiofsd` cannot read, e.g. on a network filesystem that denies root, cannot be written.

`writeback` cannot be combined with `metadata` or `none`, which do not cache file contents, and RunCVM refuses to create the Container/VM if it is.

With [`RUNCVM_VIRTIOFSD_SUBMOUNT_CACHE`](#runcvm_virtiofsd_submount_cache) or [`RUNCVM_VIRTIOFSD_CACHE_PATHS`](#runcvm_virtiofsd_cache_paths), `writeback` applies, with these restrictions, to every mount whose policy is `auto` or `always`, and not to those given `metadata` or `none`, whose files the VM writes straight to the host. So a Container/VM whose own files nothing outside it touches, but whose volumes or bind mounts the host or other containers may write to, can still use `writeback`, by giving those mounts `none`: e.g. `--env=RUNCVM_VIRTIOFSD_CACHE=always,writeback --env=RUNCVM_VIRTIOFSD_SUBMOUNT_CACHE=none`.

### RUNCVM_VIRTIOFSD_SUBMOUNT_CACHE

**`RUNCVM_VIRTIOFSD_SUBMOUNT_CACHE=<auto|always|metadata|none>`**

**[EXPERIMENTAL]** Specifies the cache policy, as for [`RUNCVM_VIRTIOFSD_CACHE`](#runcvm_virtiofsd_cache), for the mounts within the VM's root filesystem: every volume and bind mount, including those of single files, such as the `/etc/hosts`, `/etc/hostname` and `/etc/resolv.conf` that Docker bind-mounts and may rewrite. `RUNCVM_VIRTIOFSD_CACHE`'s policy then applies to the root filesystem alone. Unset, the mounts take `RUNCVM_VIRTIOFSD_CACHE`'s policy too.

This lets the image's own files, which nothing outside the VM normally changes, be cached as with `always`, while volumes and bind mounts, which the host or other containers may change, keep `auto`'s 1-second timeouts and rereading of file contents on each open: e.g. `--env=RUNCVM_VIRTIOFSD_CACHE=always --env=RUNCVM_VIRTIOFSD_SUBMOUNT_CACHE=auto`. With `writeback` in `RUNCVM_VIRTIOFSD_CACHE`, mounts given `auto` or `always` here take its restrictions too, including appends from outside the VM being overwritten; give them `none` or `metadata` to keep them out of it ([`RUNCVM_VIRTIOFSD_CACHE`](#runcvm_virtiofsd_cache)). Mounts are told apart by `virtiofsd` itself: RunCVM builds `virtiofsd` with patches (`patches/virtiofsd/`) that add its `--submount-cache` option, to be dropped once a `virtiofsd` release has it.

With `always` for the root filesystem, the VM may still go on seeing, for up to a day, the old version of a root filesystem file changed from outside it, e.g. with `docker cp` into the running container.

### RUNCVM_VIRTIOFSD_CACHE_PATHS

**`RUNCVM_VIRTIOFSD_CACHE_PATHS=<path>=<policy>[;<path>=<policy>...]`**

**[EXPERIMENTAL]** Specifies a cache policy, as for [`RUNCVM_VIRTIOFSD_CACHE`](#runcvm_virtiofsd_cache) (`auto`, `always`, `metadata` or `none`), for the volumes and bind mounts at or below each `<path>`: e.g. `--env='RUNCVM_VIRTIOFSD_CACHE_PATHS=/data=none;/srv/static=always'`. Each mount takes the policy of the longest `<path>` that is its destination or a directory above it (`/data` covers `/data` and `/data/db`, but not `/database`); a mount no `<path>` covers takes [`RUNCVM_VIRTIOFSD_SUBMOUNT_CACHE`](#runcvm_virtiofsd_submount_cache)'s policy, if set, and otherwise `RUNCVM_VIRTIOFSD_CACHE`'s.

Whitespace around each `<path>=<policy>` is ignored, such as the newlines of a YAML block scalar. Each `<path>` is a path in the container, absolute, other than `/` (however written, e.g. `/./`), without `..`, and need not exist. Two ways of writing one path, e.g. `/data` and `/data/`, name the same path, which may not be given two policies. A `<path>` applies as follows: a mount at or below it is matched when the VM first reaches it. It applies to mounts only: a directory of the root filesystem takes `RUNCVM_VIRTIOFSD_CACHE`'s policy, whatever `<path>` covers it. A `<path>` is matched against mount destinations as the kernel records them, so one leading through a symbolic link matches nothing: give the path with links resolved. A `<path>` may contain `=` (the last `=` in each entry separates it from its policy), but not `;`.

This suits a Container/VM with mounts that need different trade-offs: e.g. `none` for a volume that other containers write to, for which the VM must see each change at once, and `always` for a bind mount of files that do not change while it runs. With `writeback` in `RUNCVM_VIRTIOFSD_CACHE`, a `<path>` given `auto` or `always` takes writeback's restrictions too; one given `none` or `metadata` does not.

### RUNCVM_VIRTIOFSD_SHARED_MMAP

**`RUNCVM_VIRTIOFSD_SHARED_MMAP=<0|1>`** (default `1`)

Sets whether programs in the VM can map files shared (`mmap` with `MAP_SHARED`) under the `metadata` and `none` cache policies ([`RUNCVM_VIRTIOFSD_CACHE`](#runcvm_virtiofsd_cache)). With `1`, RunCVM starts `virtiofsd` with `--allow-mmap`. Under `auto` and `always`, shared mapping works with either value.

Under `metadata` and `none`, `virtiofsd` opens files for direct I/O, so `read()` and `write()` go straight to the host. A mapped file is different: the VM keeps its mapped pages in memory, as it does for every file under `auto`. So, under `metadata` and `none`:

- A `write()` in the VM is visible at once in a mapping of the same file in the VM.
- Data written through a mapping reaches the host when the program calls `msync()`, or when the VM writes the pages back.
- A change to a mapped file from outside the VM is not visible in the mapping until a program in the VM opens the file again.

With `0`, or with a guest kernel older than 6.6, a shared mapping of a file fails with `ENODEV` (`No such device`) under `metadata` and `none`. Programs that keep a database in a mapped file then fail. For example, containerd logs `failed to open database file: no such device`. `dockerd` runs containerd, so `docker run` in the Container/VM then fails. If the Container/VM must use one of these kernels or `0`, mount a tmpfs at the directory that holds the database files, e.g. `--tmpfs /run`.

### RUNCVM_VIRTIOFSD_NEGATIVE_TIMEOUT

**`RUNCVM_VIRTIOFSD_NEGATIVE_TIMEOUT=<seconds>`** (default `1`)

How long, in seconds (fractions allowed, from `0` to `86400`), the VM may remember that a file it looked for over virtiofs does not exist, under the `auto` and `always` cache policies ([`RUNCVM_VIRTIOFSD_CACHE`](#runcvm_virtiofsd_cache)); `0` disables it, as do the `metadata` and `none` policies. It is capped at the policy's own timeout for files that do exist (1 second under `auto`).

Workloads look for many files that do not exist: a shell searching `PATH` for each command, the dynamic loader searching its library path, Python or Node.js probing for modules. Without this, each such lookup is a request to `virtiofsd`, however often it is repeated.

A file the VM creates is visible to it at once, whether or not it looked for it before. A file created outside the VM (on the host in a bind mount, by another container in a shared volume, or with `docker cp`) under a name the VM has just looked for becomes visible to it after at most this long, as other changes made outside the VM already do under `auto`. A workload that waits for another container to create a file, and needs to see it at once, should use `none` for that mount ([`RUNCVM_VIRTIOFSD_CACHE_PATHS`](#runcvm_virtiofsd_cache_paths) or [`RUNCVM_VIRTIOFSD_SUBMOUNT_CACHE`](#runcvm_virtiofsd_submount_cache)), or for the whole Container/VM ([`RUNCVM_VIRTIOFSD_CACHE`](#runcvm_virtiofsd_cache)), or set `RUNCVM_VIRTIOFSD_NEGATIVE_TIMEOUT=0`.

Under `always`, longer values suit a Container/VM whose root filesystem nothing outside the VM changes while it runs, as `always` already assumes for files that do exist: e.g. `--env=RUNCVM_VIRTIOFSD_CACHE=always --env=RUNCVM_VIRTIOFSD_NEGATIVE_TIMEOUT=3600`. A file missing when the VM looked for it is then not looked for again for up to an hour, which helps workloads that repeat the same failed lookups seconds or minutes apart (a shell starting commands, a service starting worker processes), not only in quick succession. A file added from outside under such a name, e.g. with `docker cp`, stays invisible to the VM for as long. The value is capped at each mount's own cache policy, so with [`RUNCVM_VIRTIOFSD_SUBMOUNT_CACHE`](#runcvm_virtiofsd_submount_cache) or [`RUNCVM_VIRTIOFSD_CACHE_PATHS`](#runcvm_virtiofsd_cache_paths) giving volumes and bind mounts `auto`, they forget missing files within a second, however long the value, and those given `none` never remember them: e.g. `--env=RUNCVM_VIRTIOFSD_CACHE=always --env=RUNCVM_VIRTIOFSD_SUBMOUNT_CACHE=auto --env=RUNCVM_VIRTIOFSD_NEGATIVE_TIMEOUT=3600`. Without those, volumes and bind mounts share the root filesystem's policy, so a long value does not suit a Container/VM whose mounts are changed from outside it.

### RUNCVM_VIRTIOFSD_KILLPRIV

**`RUNCVM_VIRTIOFSD_KILLPRIV=<0|1>`**

**[EXPERIMENTAL]** With `1`, `virtiofsd` clears a file's setuid and setgid bits and file capabilities (`security.capability`) when the VM modifies it, as a local file system would (FUSE's `KILLPRIV_V2`). By default (`0`), the VM's kernel does so, at the cost of a request to `virtiofsd`, to check for file capabilities, before each `write()` to a file over virtiofs: with `1`, a workload making many small writes makes about half as many requests.

It comes with these restrictions:

- Volumes and bind mounts on NFS, or other network file systems, are unsupported: there, setuid and setgid bits may survive a write by a process that should clear them.
- `fallocate()` clears the bits for every caller, where a local file system keeps them for a caller with `CAP_FSETID` (e.g. root). (RunCVM's `virtiofsd` patches make `copy_file_range()`, used by `cp`, keep or clear them as a local file system would.)
- A setgid bit without group-execute (a legacy marker, not a privilege) is kept or cleared by a write according to `virtiofsd`'s own group membership (group `root` alone), not the writer's: so it is cleared from files of other groups even when the writer is in the file's group, and kept on files of group `root` even when the writer is not.

### RUNCVM_VIRTIOFSD_POLL

**`RUNCVM_VIRTIOFSD_POLL=<none|fixed|adaptive>`** (default `none`)<br>
**`RUNCVM_VIRTIOFSD_POLL_US=<microseconds>`** (default `50` with `fixed` or `adaptive`)

**[EXPERIMENTAL]** Sets whether, and for how long, `virtiofsd` keeps polling the VM's request queue after handling the last request, before waiting to be notified of the next. A request the VM makes while `virtiofsd` is polling costs neither a notification from the VM (a VM exit) nor waking `virtiofsd`, which shortens each request when one follows another closely: small writes, creating, copying and deleting files, and other metadata-heavy work. Reading large files gains little.

- `none` (the default): `virtiofsd` waits to be notified at once, as it does without RunCVM's patches.
- `fixed`: `virtiofsd` polls for `RUNCVM_VIRTIOFSD_POLL_US` microseconds (`1` to `1000`) each time. `RUNCVM_VIRTIOFSD_POLL_US` alone, without `RUNCVM_VIRTIOFSD_POLL`, also selects `fixed`, and `0` alone selects `none`.
- `adaptive`: `virtiofsd` polls for a window that adapts to how closely the VM's requests follow one another, of at most `RUNCVM_VIRTIOFSD_POLL_US` microseconds. The window starts at nothing; it grows (to 4 microseconds, then doubling) each time a request arrives after polling has given up but within the maximum, and halves (to nothing below 4) each time one takes longer than the maximum. So a VM issuing requests in quick succession is polled for, while an idle VM, or one whose requests are far apart, costs no polling.

Polling uses CPU on the host, up to one core per Container/VM while its VM is issuing requests over virtiofs, so it suits hosts with spare cores. On hosts whose cores are all busy, including laptops on battery, it can slow the VM down, as polling competes for CPU with the VM itself.

Polling can likewise slow the VM down within a Container/VM's own CPU limit (`docker run --cpus`), which `virtiofsd` shares with the VM's CPUs. Polling needs the CPU headroom that [`RUNCVM_CPU_HEADROOM`](#runcvm_cpu_headroom) gives by default: with `RUNCVM_CPU_HEADROOM=0`, polling throttles the whole Container/VM, and can make starting programs up to 40% slower.

`adaptive` spends no more CPU than `none` when requests are not in quick succession, where `fixed` spends CPU polling for requests that do not come, and at its default maximum of 50 microseconds it gains as much as with a maximum of 200, for less CPU: e.g. `--env=RUNCVM_VIRTIOFSD_POLL=adaptive`.

### RUNCVM_CGROUPFS

**`RUNCVM_CGROUPFS=<value>`**

Configures cgroupfs mountpoints in the VM, which may be needed to run applications like Docker if systemd is not running. Acceptable values are:

- `none`/`systemd` - do nothing; leave to the application or to systemd (if running)
- `2`/`cgroup2` - mount only cgroup v2 filesystem to `/sys/fs/cgroup`
- `1`/`cgroup1` - mount only cgroup v1 filesystems supported by the running kernel to subdirectories of `/sys/fs/cgroup`
- `hybrid`/`mixed` - mount cgroup v1 filesystems and mount cgroup v2 filesystem to `/sys/fs/cgroup/unified`

If `RUNCVM_CGROUPFS` is left undefined or set to an empty string, RunCVM chooses:

- `none`, if the specified entrypoint (or, if a symlink, its target) matches the regex `/systemd$`;
- else `2`.

These defaults suit running Docker in (a) stock Alpine/Debian/Ubuntu distributions in which Docker has been installed but systemd is not running; and (b) distributions in which systemd is running. Set `RUNCVM_CGROUPFS` to override them.

Use `1` or `hybrid` only for software that requires cgroup v1. A kernel built without `CONFIG_MEMCG_V1` and `CONFIG_CPUSETS_V1`, as are recent distributions' kernels, has no v1 `memory` or `cpuset` controller, so under `1` or `hybrid` software that uses cgroup v1, such as Docker, cannot apply memory or CPU-set limits: Docker discards them, with a warning. Docker supports cgroup v2 from version 20.10.

If cgroup2 is already mounted on `/sys/fs/cgroup` when the VM starts, as the systemd-based initramfs of some distributions (such as Oracle Linux) leaves it, RunCVM mounts nothing more, whatever the value.

Please also note that in the case your distribution is running Systemd you may instead set `--env=RUNCVM_KERNEL_APPEND='systemd.unified_cgroup_hierarchy=<boolean>'` (where `<boolean>` is `0` or `1`) to request Systemd to create either hybrid or cgroup2-only cgroup filesystem(s) itself.

### RUNCVM_SHUTDOWN

**`RUNCVM_SHUTDOWN=<auto|systemd|busybox|acpi|all|signal:<signal>>`**

Specifies how RunCVM asks the VM to power off when the container is stopped: by `docker stop`, or by any of SIGTERM, SIGINT, SIGPWR, SIGRTMIN+3 and SIGRTMIN+4 (e.g. from `docker kill -s`). RunCVM does not pass these signals to QEMU: the container stops once the VM has powered off, or when `docker stop`'s timeout (`-t`, by default 10 seconds) runs out and Docker kills it. Acceptable values are:

- `systemd` - send the VM's PID 1 SIGRTMIN+4, systemd's request to power off; systemd stops its services and unmounts its file systems first
- `busybox` - run RunCVM's busybox `poweroff`, which asks busybox init, such as RunCVM's own with `--init`, to power off; RunCVM's own init first ends every other process, then syncs and unmounts the disks
- `acpi` - press the VM's ACPI power button, which a VM running `acpid` or `systemd-logind` acts on
- `signal:<signal>` - send the VM's PID 1 `<signal>`, by name (e.g. `PWR` or `SIGINT`) or by number, for an init that RunCVM does not recognise; numbers follow Docker's, in which SIGRTMIN is 34
- `all` - press the ACPI power button, run busybox `poweroff`, and send the VM's PID 1 SIGTERM, all at once

If `RUNCVM_SHUTDOWN` is left undefined, set to an empty string or set to `auto`, RunCVM chooses:

- `busybox`, with `--init`, or if the specified entrypoint ends in `/init` and is (or, if a symlink, its target is) busybox;
- `systemd`, if the specified entrypoint (or, if a symlink, its target) matches the regex `/systemd$`, as for `RUNCVM_CGROUPFS`;
- else `all`.

`systemd`, `busybox` and `signal:<signal>` act through the channel `docker exec` uses; where that fails, e.g. while the VM is still booting, RunCVM does `all` instead.

What happens to the VM's disks as it powers off, whether they are synced and unmounted, depends on the VM's init, provided `RUNCVM_SHUTDOWN` asks it in a way it acts on: see [Shutdown and disk data integrity](#shutdown-and-disk-data-integrity) under [`RUNCVM_DISKS`](#runcvm_disks).

To stop a Container/VM without a clean shutdown, e.g. one whose disks are thrown away, use `docker stop -t 0`, `docker kill` or `docker rm -f`.

## Host settings

Host settings apply to every Container/VM on the host. No container can override them. They are in `/etc/default/runcvm`:

- Each setting is a `NAME=VALUE` line. Where a name is set more than once, the last line counts.
- RunCVM ignores other lines, such as blank lines and comments that start with `#`.
- RunCVM reads the file but never runs it as a script, so quotes are part of a value: write `RUNCVM_EXEC_PASSTHROUGH=1`, not `RUNCVM_EXEC_PASSTHROUGH="1"`.
- RunCVM reads the file each time it needs a setting, so it is not necessary to restart Docker or Podman after a change.

`/opt/runcvm/etc/default/runcvm.example` shows the format and every setting. To use it, copy it to `/etc/default/runcvm` and remove `#` from the settings to set.

### RUNCVM_EXEC_PASSTHROUGH

**`RUNCVM_EXEC_PASSTHROUGH=0|1`**

`1` enables `docker exec <container> --- <command>`, which runs `<command>` in the container on the host, alongside QEMU and `virtiofsd`, rather than in the VM. It is for debugging and diagnostics. The default is `0`, with which such an exec fails with an error. With any other value, such an exec fails with an error that says the value is invalid.

The command runs as `docker exec` would run it in a standard container, with the capabilities the engine gives the exec (e.g. all of them with `docker exec --privileged`). It is outside the VM's isolation. So, where this setting is `1`, anyone who can `docker exec` into a Container/VM (or `kubectl exec` into its pod) can reach QEMU, `virtiofsd` and the VM's disks.

## Upgrading

To upgrade, follow this procedure:

1. Stop all RunCVM containers.
2. Rerun the installation command, which installs the latest release, or the release named in `REPO` (see [Installation](#installation)), and runs that release's own installer.
3. Start any RunCVM containers.

The installer reports the version it installed. To see the version installed later, run `cat /opt/runcvm/VERSION`, which gives the release's tag and commit, e.g. `v2.0.0-pre9 (d60cda2)`; for a build of other commits, see [Building](#building). Releases up to v1.8.0 install no `VERSION` file.

## Building

Building RunCVM requires Docker. To build RunCVM, first clone the repo, then run the build script, as follows:

```console
cd runcvm
./build/build.sh
```

The build script creates a Docker image named `newsnowlabs/runcvm:latest`. To tag it otherwise, give `--tag <tag>`, once or more, e.g. `--tag dev` for a development build, `--tag v1.2.3 --tag latest` for a release, or `--tag v2.0.0-pre<N> --tag next` for a v2.0.0 pre-release. Arguments after `--` are passed to `docker build`.

The build records its version and the commit it was built from: in the image's `org.opencontainers.image.version` and `org.opencontainers.image.revision` labels (the commit's full ID), and in `/opt/runcvm/VERSION`, which the installer reports and installs, as `<version> (<short commit ID>)`, e.g. `v1.8.0-2-ge77f189 (e77f189)` for a build two commits after `v1.8.0`. The version is the nearest tag, as `git describe --tags --dirty` gives it, with `-dirty` added for a build with uncommitted changes, or `untagged` where no tag is reachable, as in a shallow clone. To record another version, e.g. for a build from a source tree without git's history, set `RUNCVM_VERSION`: `RUNCVM_VERSION=my-build ./build/build.sh`. A build outside a git checkout records the commit as `unknown`, and `/opt/runcvm/VERSION` then gives the version alone; without `RUNCVM_VERSION`, it records version `unknown` too, as does `docker build` run alone.

To publish the build, add `--push`, which after a successful build pushes each tag to Docker Hub (`newsnowlabs/runcvm:<tag>`), then copies it to GitHub's container registry (`ghcr.io/newsnowlabs/runcvm:<tag>`) with `docker buildx imagetools create`, giving the copy's index the image's `org.opencontainers.image.*` labels (its source repository, description and licence) as annotations, which GitHub uses to link the package on ghcr.io to this repository; `--push=dockerhub` pushes to Docker Hub only. Both need `docker login` to the registries concerned, and `--push` (with `all`) needs Docker's [containerd image store](https://docs.docker.com/engine/storage/containerd/) (the default for new installations of Docker Engine 29 and later): with Docker's classic store, the copy on ghcr.io would be a Docker manifest list, which cannot carry annotations, so the script stops before building. `./build/build.sh --help` lists the options.

The Alpine build stages fetch Alpine's package build recipes (aports) from `gitlab.alpinelinux.org`. Where that is unreachable, as from GitHub-hosted runners, give its GitHub mirror and Alpine's distfiles mirror as build arguments: `./build/build.sh -- --build-arg APORTS_URL=https://github.com/alpinelinux/aports.git --build-arg ALPINE_DISTFILES_MIRROR=https://distfiles.alpinelinux.org/distfiles`. RunCVM's CI (`.github/workflows/ci.yml`) builds this way.

The build downloads e2fsprogs's source from kernel.org's content delivery network, `https://cdn.kernel.org`. The build argument `KERNEL_ORG_MIRROR` names another kernel.org site to download it from, e.g. kernel.org's mirror network: `./build/build.sh -- --build-arg KERNEL_ORG_MIRROR=https://mirrors.edge.kernel.org`. The download is checked against its SHA-256, whichever site serves it.

To install a build tagged other than `latest`, name it in `REPO` when running the installation script, e.g. `sudo REPO=newsnowlabs/runcvm:dev ./runcvm-scripts/runcvm-install-runtime.sh`.

Now follow the main [installation instructions](#installation) to install your built RunCVM from the Docker image.

## Developing

The following deep dive should help explain the inner workings of RunCVM, and which files to modify to implement fixes, improvements and extensions.

RunCVM's scripts run in the container and in the VM, and in both the root filesystem is the image's. So the scripts use RunCVM's own bundled tools, and invoke them so that they read no configuration files, helpers, plugins or caches from the image, and behave the same in any image. For example, `dnsmasq` runs with `-C /dev/null`, `mount` with `-i` (no `/sbin/mount.<type>` helpers), `ip` with `IP_LIB_DIR` naming a directory that does not exist, and `qemu-ga` with `QGA_CONF` likewise. Any new use of a bundled tool should follow the same rule.

### runcvm-runtime

RunCVM's 'wrapper' runtime, `runcvm-runtime`, intercepts container `create` and `exec` commands and their specifications in JSON format (`config.json` and `process.json` respectively) that are normally provided (by `docker` `run`/`create` and `docker exec` respectively) to a standard container runtime like `runc`.

The JSON file is parsed to retrieve properties of the command, and is modified to allow RunCVM to piggyback by overriding the originally intended behaviour with new behaviour.

The modifications to `create` are designed to make the created container launch a VM that boots off the container's filesystem, served using `virtiofsd`.

The modifications to `exec` are designed to run commands within the VM instead of the container.

`runcvm-runtime` passes every command, modified or not, to `runc`: the first `runc` in its caller's `PATH` (as Docker itself finds `runc`), or else in `/usr/bin`, `/usr/sbin`, `/usr/local/bin`, `/usr/local/sbin`, `/bin` or `/sbin`. Whatever the `PATH`, the directories include both Docker's own packages' `/usr/bin/runc` and Debian's and Ubuntu's `/usr/sbin/runc` (from their `runc` package, on which `docker.io` depends). If it finds none, the command fails with an error naming the places searched.

#### `runcvm-runtime` - `create` command

In more detail, the RunCVM runtime `create` process:
- Modifies the `config.json` file to:
   - Modify the container's entrypoint, to prepend `runcvm-ctr-entrypoint` to the container's original entrypoint and if an `--init` argument was detected, remove any init process and set the container env var `RUNCVM_INIT` to `1`
   - Set the container env var `RUNCVM_UIDGID` to `<uid>:<gid>:<additionalGids>` as intended for the container, then resets both the `<uid>` and `<gid>` to `0`.
   - Set the container env var `RUNCVM_CPUS` to the intended `--cpus` count so it can be passed to the VM
   - Extract and delete all requested tmpfs mounts (these will be independently mounted by the VM).
   - Add a bind mount from `/` to `/vm` that will recursively mount the following preceding mounts:
      - A read-only bind mount from `/opt/runcvm` on the host to `/.runcvm/guest` in the container, inside the tmpfs below.
      - A tmpfs mounted at `/.runcvm/vm`, inside the tmpfs below, for the files that the VM writes.
      - A tmpfs mounted at `/.runcvm`
   - Add a read-only bind mount from `/.runcvm` to `/vm/.runcvm`, over the copy that the bind mount above makes. The VM sees `/.runcvm` read-only, except `/.runcvm/vm`. The container's mount refuses the VM's writes, so a remount in the VM has no effect. `/.runcvm/exitcode` is a symbolic link to `vm/exitcode`, so a workload can write its exit status there.
   - Add a tmpfs at `/run` in the container only.
   - Map all requested bind mounts from their original mountpoint `<mnt>` to `/vm/<mnt>` (except where `<mnt>` is at or below `/disks`).
   - Determine a suitable VM launch kernel by looking for one inside the container's image, choosing a stock RunCVM kernel matching the image, or according to an env var argument.
      - Add a bind mount to `/vm/lib/modules/<version>` for the kernel's modules
      - Set container env vars `RUNCVM_KERNEL_PATH`, `RUNCVM_KERNEL_INITRAMFS_PATH` and `RUNCVM_KERNEL_ROOT`
   - Add device mounts for `/dev/kvm` and `/dev/net/tun`.
   - Set the container's seccomp profile from `RUNCVM_SECCOMP`:
      - With `unconfined`, remove the profile.
      - With `engine-plus` or `engine`, or with `RUNCVM_SECCOMP` unset, if the container has a profile, add RunCVM's further calls to it. These are the calls that RunCVM's processes need and that the engine's default may not allow: `chroot`, and io_uring's calls for a Container/VM with disks if `RUNCVM_DISK_AIO` is not `native` or `threads`.
      - With `engine-plus`, or with `RUNCVM_SECCOMP` unset, also remove the calls listed in `scripts/seccomp/engine-plus-deny`. Allow `clone` only without namespace flags, and make `clone3` fail with `ENOSYS`.
      - With `minimal`, replace the profile with RunCVM's own, `scripts/seccomp/profile.json`. The image build makes it for its architecture. It allows the system calls listed in `scripts/seccomp/<arch>` and `scripts/seccomp/virtiofsd`, and io_uring's calls as above. It denies any other call with `EPERM`. For a system call that is newer than all the calls that the profile names, runc returns `ENOSYS`.
   - Set `/dev/shm` to the size desired for the VM's memory, set `RUNCVM_MEM_SIZE` env var accordingly, and set the container memory limit to the size plus 256Mb (a contingency for QEMU itself, along with virtiofsd, dnsmasq and other container contents)
   - Give the container exactly the capabilities RunCVM's own processes need, whatever it was given (see [Security](#features-and-limitations)), with empty inheritable and ambient sets; or, with `RUNCVM_CAPS=engine`, add Docker's default capabilities and `NET_ADMIN` to those it was given.
   - Only if requested by `--env=RUNCVM_SYS_ADMIN=1`, add the `SYS_ADMIN` capability.
   - Pass the container's environment variables (as given by Docker or Podman) to `runcvm-ctr-entrypoint` as arguments: a count, then one `NAME=VALUE` argument per variable, ahead of the original entrypoint and command line. Then reduce the container's environment to RunCVM's own: its `RUNCVM_*` variables, `TERM` (if set), a `PATH` of RunCVM's own tool directories, and `HOME=/.runcvm`. So RunCVM's scripts and tools are unaffected by the workload's environment (e.g. `LD_LIBRARY_PATH`, `BASH_ENV`, `UID`), which only the workload receives.
- Executes the standard container runtime `runc` with the modified `config.json`.

The `runcvm-ctr-entrypoint`:
- Is always launched as PID1 within the standard Docker container.
- Saves the container's originally-intended entrypoint and command line, the workload's environment variables (the container's, without RunCVM's own `RUNCVM_*` settings), RunCVM's own environment and network configuration (IPv4, and IPv6 if a global IPv6 address is present) to files inside `/.runcvm`.
- Creates the keys for `docker exec`: `dropbear`'s host key, and the key that `dbclient` uses. The private half of the `dbclient` key stays in the container's `/run`, which the VM cannot see.
- Creates a bridge (acting as a hub) for each container network interface, to join that interface to a VM tap network interface.
- Launches `virtiofsd` to serve the container's root filesystem.
- Configures `/etc/resolv.conf` in the container.
- Where the container's DNS server is Docker's embedded one (`127.0.0.11`, on user-defined networks), which only the container can reach, rewrites that server in `/vm/etc/resolv.conf` to RunCVM's DNS address (`RUNCVM_DNS_IP`, by default `169.254.53.53`), and launches `dnsmasq`, which answers it, forwarding the VM's DNS requests to Docker's DNS. Elsewhere (e.g. on Docker's default bridge network, or under Podman, whose DNS server the VM can reach), the VM uses the container's DNS servers directly, and no `dnsmasq` runs.
- Adds container firewall rules (with `nft`) for the traffic between the VM and RunCVM's own services in the container: replies to `docker exec`'s connections to the VM; the VM's DNS requests (UDP and TCP) to `dnsmasq`, where `dnsmasq` is its DNS server; and, in VNC display mode, connections to QEMU's VNC server. Such traffic crosses the container's bridge addressed to the VM, or to the Docker network's gateway, so rules in the bridge's prerouting hook readdress it to the container, by its arrival interface, addresses and ports, and `nat` rules hand it to the service. The rules match the VM's traffic to RunCVM's DNS address only from TCP port 22222 (dropbear's) and to UDP and TCP port 53; the VM's other traffic passes through the bridge unchanged. An `arp` rule sends the container's own ARP requests, which would name the bridge's private address as sender, as ARP probes, with sender address `0.0.0.0`: Linux answers those without validating the sender, so strict reverse-path filtering (`rp_filter=1`) on the host's bridge does not affect the reply, and RunCVM needs no particular `rp_filter` setting on the host.
- Execs RunCVM's own `runcvm-init` init process to supervise `runcvm-ctr-qemu` to launch the VM.

The `runcvm-init` process:
- Is RunCVM's custom init process, that takes over as PID1 within the container, supervising `runcvm-ctr-qemu` to launch the VM.
- Waits for a stop signal: SIGTERM, SIGINT, SIGPWR, or SIGRTMIN+3 or SIGRTMIN+4, which images for systemd declare as their stop signal. On receiving one, it spawns `runcvm-ctr-shutdown`, which asks the VM to power off as [`RUNCVM_SHUTDOWN`](#runcvm_shutdown) specifies. It never passes these signals to QEMU, which would end it at once.
- Waits for its child (QEMU) to exit. When it does, execs `runcvm-ctr-exit`, which exits with the exit code in `/.runcvm/exitcode`, if any (the application saves an exit code there, and so does RunCVM after an error of its own: 241 or 242, see [Features and limitations](#features-and-limitations)); or else with the exit status of the VM's PID 1, from the kernel's panic when it exited, in `/.runcvm/state/kernel.log`; or else with 242 and an error, after any other kernel panic in that log; or else with the status the application gave `qemu-exit`.

The `runcvm-ctr-qemu` script:
- Prepares disk backing files as specified by `--env=RUNCVM_DISKS=<disks>`: it checks every disk spec and plans every mount (the disks, the tmpfs mounts, and the volumes and bind mounts they hide) before creating anything, then creates each new disk, populating a new whole-root disk last, and writes the fstab the VM mounts
- Prepares network configuration as saved from the container (finding each interface by the MAC address RunCVM gave the VM's NIC for it), and leaves IPv6 enabled in the VM's kernel only if a global IPv6 address was saved for any interface (or if forced with `--env=RUNCVM_IPV6=1`); otherwise it adds `ipv6.disable=1` to the kernel command line
- Launches [QEMU](https://www.qemu.org/) with the required kernel, network interfaces, disks, display, and with a root filesystem mounted via virtiofs from the container and with `runcvm-vm-init` as the VM's init process.

The `runcvm-vm-init` process:
- Runs as PID1 within the VM.
- Populates each new `xfs` or `btrfs` disk from the image, then switches the root filesystem to a whole-root disk, if `RUNCVM_DISKS` defines one, with `pivot_root`, binding onto it the mounts that must stay live, before anything else uses the root
- Retrieves the container configuration - network (IPv4, and IPv6 if present), environment, disk and tmpfs mounts - saved by `runcvm-ctr-entrypoint` to `/.runcvm`, and reproduces it within the VM
- Launches the container's pre-existing entrypoint, in one of two ways.
   1. If `RUNCVM_INIT` is `1` (i.e. the container was originally intended to be launched with Docker's own init process) then it configures and execs busybox `init`, which becomes the VM's PID1, to supervise `dropbear`, run `runcvm-vm-start` and `poweroff` the VM if signalled to do so, first ending every other process and unmounting the disks (`runcvm-vm-shutdown`).
   2. Else, it backgrounds `dropbear`, then execs (via `runcvm-init`, purely to create a controlling tty) `runcvm-vm-start`, which runs as the VM's PID1.
- In both cases, `dropbear` accepts only RunCVM's own key (used by `docker exec`), with password logins and port forwarding disabled. It ignores the image's `/etc/passwd`, `/etc/shadow`, `/etc/shells` and `authorized_keys`, and runs `runcvm-vm-exec` with RunCVM's own `bash`, so `docker exec` works whatever shell, if any, the image gives root. `dropbear` listens on port 22222 on every address of the VM, but RunCVM's nft rules in the container's network namespace drop TCP to that port in every frame bridged to the VM, on any of its networks, so other containers and hosts cannot reach it; `docker exec` connects from the container's own network namespace, which those rules do not filter. So any process in that network namespace can connect to `dropbear`, for example another container that shares it (`--network container:<name>`, or a Podman pod); `dropbear` still requires RunCVM's key. The VM's own firewall is left to the workload.

The `runcvm-vm-start` script:
- Execs the container's originally-intended entrypoint with the workload's environment variables alone, and with its `<uid>`, `<gid>`, `<additionalGids>` and `<cwd>`.

#### `runcvm-runtime` - `exec` command

The RunCVM runtime `exec` process:

- Modifies the `process.json` file to:
   - Retrieve the intended `<uid>`, `<gid>`, `<additionalGids>`, `<terminal>` and `<cwd>` for the command, as well as <hasHome> indicating the existence of a HOME environment variable.
   - Resets both the `<uid>` and `<gid>` to `0` and the `<cwd>` to `/`.
   - Prepend `runcvm-ctr-exec '<uid>:<gid>:<additionalGids>' '<cwd>' '<hasHome>' '<terminal>' '<N>'`, followed by the command's `<N>` environment variables as `NAME=VALUE` arguments, to the originally intended command.
   - Reduce the environment to RunCVM's own, as for `create`.
- Executes the standard container runtime `runc` with the modified `process.json`.

The `runcvm-ctr-exec` script:
- Uses the Dropbear `dbclient` SSH client to execute the intended command, with the intended arguments and environment variables (without RunCVM's own `RUNCVM_*` settings) within the VM, via the `runcvm-vm-exec` process, propagate the returned stdout and stderr and return the command's exit code.

## Testing

Test RunCVM using nested RunCVM: in a Container/VM, launched with RunCVM, that runs systemd and Docker and has a RunCVM of its own installed. [`tests/env/`](tests/env/README.md) builds the image for such a Container/VM, with RunCVM preinstalled from a RunCVM image chosen at build time. Its README describes the image, the build arguments, and what the Container/VM configures and why.

Build and launch it, then obtain a command prompt in it, as follows:

```sh
docker build -t runcvm-l1 tests/env
docker run -d --runtime=runcvm -m 4g --cpus=4 --stop-timeout=120 --name=runcvm-l1 runcvm-l1
docker exec -it -u runcvm runcvm-l1 bash
```

> Optionally modify this `docker run` command by:
> - adding `--rm` - to automatically remove the container after systemd shutdown
> - removing `-d` and adding `--env=RUNCVM_KERNEL_DEBUG=1` - to see kernel and systemd boot logs
> - removing `-d` and adding `-it` - to provide a console

Launch it without `--init`, so that systemd is the VM's PID 1. `docker exec runcvm-l1 runcvm-l1-check` checks that it is working.

The image preinstalls the RunCVM release named by its `RUNCVM_IMAGE` build argument. To run the integration tests below inside it, preinstall the RunCVM they were written for, e.g. one built by `./build/build.sh`: `docker build -t runcvm-l1 --build-arg RUNCVM_IMAGE=newsnowlabs/runcvm:latest tests/env`; the package's own tests, in `/opt/runcvm/tests`, always match it.

To test RunCVM's installer, run `runcvm-scripts/runcvm-install-runtime.sh` from a clone of this repository inside it.

Run `docker rm -fv runcvm-l1` to clean up after testing.

### Running the integration tests

From a host or VM with RunCVM installed (for example, the container/VM above), run:

```sh
tests/run                      # all tests
tests/run --tier core          # core tests only (extended: slower or less deterministic tests)
tests/run 10-user-workdir      # named tests (shell patterns allowed, e.g. '1*')
tests/run --list               # list tests with their tier, timeout and requirements
```

Tests are numbered by tier: `1x` core, `5x` extended.

The RunCVM package ships the integration tests that match it, in `/opt/runcvm/tests`, so a host can test the RunCVM installed on it without a clone of this repository, e.g. `/opt/runcvm/tests/run --tier core`. Run from a clone, the tests are those of the clone's checkout, which may differ from those of the installed package.

Run the tests with Container/VMs of 2 CPUs, as CI does:

```sh
tests/run --tier core --vm-cpus 2
```

Without `--vm-cpus`, each Container/VM has as many CPUs as the host. A Container/VM with many CPUs starts more slowly, and several at once overcommit the host's CPUs. Boots and `docker exec` can then time out. With `--vm-cpus 2`, the core tier runs about 10% faster, both on a nested host with 8 CPUs and on a bare-metal host with 64. `tests/22-resources` does not take `--vm-cpus`, so it checks the default CPU count whatever `--vm-cpus` gives the other tests.

On a small or nested host, such as a Linux VM on macOS with a few CPUs, also run fewer Container/VMs at once. If the host has a pool of hugepages (see [macOS on Apple Silicon](#macos-on-apple-silicon)), also use hugepages:

```sh
RUNCVM_TEST_JOBS=2 tests/run --tier core --vm-cpus 2 --vm-env RUNCVM_HUGETLB=auto
```

With these options, the core tier takes about 30 minutes in a Lima VM with 6 CPUs on an Apple M-series Mac. `--vm-cpus` and `--vm-env` are described below.

`tests/run` (Python 3, standard library only) exits `0` if every selected test passed or was skipped, `1` if any failed or timed out, and `2` on a harness error (for example, no tests selected, an unknown requirement, or the Docker daemon or runtime not available). It writes per-test logs, `results.tap`, `junit.xml`, `results.json`, `summary.txt` and `status` to a results directory (`--results DIR`, default `${TMPDIR:-/tmp}/runcvm-tests/<run-id>`), each recording the version of the RunCVM package installed at `/opt/runcvm` (from its `VERSION` file), and removes any containers, networks and volumes a test leaves behind that carry the test's labels. Use `--runtime NAME` (or `RUNTIME`) to test a runtime other than `runcvm`.

Each test is a directory under `tests/` containing an executable `test` file, in any language, which exits `0` to pass, `77` to skip (logging `SKIP: <reason>`), and any other code to fail. Optional files in the directory set its `tier` (`core`, the default, or `extended`), `timeout` (seconds; default 1800) and `requires`. The runner skips a test whose requirements are not met, without running it. The requirements are:

- `vm`: real RunCVM Container/VMs, not a standard runtime under `--mock` (see [Developing the tests without KVM](#developing-the-tests-without-kvm-stand-in-mode));
- `kvm`: VMs use KVM acceleration;
- `ipv6`: dockerd can create an IPv6-enabled network;
- `runcvm-package`: RunCVM's package is installed at `/opt/runcvm`;
- `docker`: the engine is Docker, not Podman;
- `docker>=<major>.<minor>`: dockerd's version is at least `<major>.<minor>`, e.g. `docker>=29.0`.

Each `docker exec`, and each `docker run` not detached, that a test runs through the helpers (or through `docker` in a bash test) has a deadline, `RUNCVM_TEST_EXEC_TIMEOUT` (default 60 seconds, or 300 with `--accel tcg`), after which it fails with exit status 124, so that a hung command fails its check instead of holding the test until its time limit.

Helpers for tests are in `tests/framework.sh` (bash) and `tests/framework.py` (Python), with the same names: unique per-run names (`unique`), labels that let the runner remove leftovers (`labels`), options for RunCVM Container/VMs (`vm_opts`), recorded checks (`check`, `check_cmd`, `expect_exit`), parameters (`param`), polling with deadlines (`wait_for`, `wait_for_exec`), results volumes (`volume_create`, `volume_read`), the location of RunCVM's scripts in a clone or the installed package (`scripts_dir`, `source_tree`), `skip` and `finish`. The Python helper `dns_server` starts a plain container that serves DNS with the RunCVM package's `dnsmasq`, for tests that need a DNS server of their own.

When a test fails, the helpers log what can explain the failure:
- `wait_for`, when it times out, logs the end of the last attempt's output.
- At exit, a failed test logs the state and the last 20 lines of the logs of its containers. In Python, the framework keeps these when it removes each container, and logs them only for the containers that the failed checks name (by the name given to `unique`), or for all of them if no check names one. In bash, the containers are those that `nodes` names.
- In Python, `check` takes `context`: text, or a function that returns it (e.g. a command's output). If the check fails, the framework logs its last lines.

Tests run at the same time as other tests: in CI, the AWS job runs several shards at once on one host. So a test does not use fixed names, host ports, host files or subnets that another test could use:
- Docker objects have names from `unique`, and the labels from `labels`.
- Published ports are ones that the engine chooses (e.g. `-p 127.0.0.1::80`).
- Files on the host are temporary files (`mktemp`), not fixed paths in `/tmp`.
- A subnet is random, or kept clear of the fixed subnets of other tests (`58-macvlan-bridge` uses `10.123.45.0/24` to `10.123.49.0/24`).
- A network interface that a test adds to the host has a name that starts with `rcvt`. Tests that compare the host's interfaces before and after (`28-unsupported-networks`) do not include these interfaces.

`--accel kvm|auto|tcg` (or `RUNCVM_TEST_ACCEL`) selects QEMU acceleration for the tests' RunCVM Container/VMs, which tests pass on as `RUNCVM_QEMU_ACCEL` using the `vm_opts` helper (where the RunCVM version under test supports it). With `--accel tcg`, real RunCVM Container/VMs run under software emulation where KVM is unavailable: slow, but it exercises RunCVM itself; tests that require `kvm` are skipped.

`--vm-env NAME=VALUE` (repeatable, adding to `RUNCVM_TEST_VM_ENV`, a whitespace-separated list) gives every RunCVM Container/VM the tests launch a RunCVM setting, so that the suite can run under settings other than the defaults, e.g. `--vm-env RUNCVM_VIRTIOFSD_CACHE=always`. `--vm-cpus N` and `--vm-memory SIZE` (or `RUNCVM_TEST_CPUS` and `RUNCVM_TEST_MEMORY`) give those Container/VMs `--cpus` and `--memory`, e.g. to keep the VMs that run at once within a small or nested host's CPUs and memory; without them, each VM has as many CPUs as the host and RunCVM's default memory. `vm_opts` passes all three before a test's own options, so a test that sets the same variable or option keeps its own value, and tests that check the VM's size against its defaults (`22-resources`) leave out the size. Tests made of many cases run up to `RUNCVM_TEST_JOBS` (default 3) of them at once, and most remove each case's Container/VMs as soon as the case finishes (`parallel(..., remove=True)`); a lower value also lightens the load on a small host.

Checks that launch a Container/VM explicitly under software emulation, whatever `--accel` says (such as `13-qemu-accel`'s `tcg` cases), are slow on a host with KVM, so there they run only with `--tcg-cases` (or `RUNCVM_TEST_TCG_CASES=1`) and are otherwise recorded as skipped. With `--accel tcg`, or without `/dev/kvm`, they always run. Tests guard them with the `tcg_cases` helper (`TCG_CASES` in Python).

Tests boot images by tag, and Docker pulls an image only when the host has no copy of it, so a host goes on testing the copy of each tag it first pulled, even after the tag is re-pointed upstream (e.g. to a rebuilt `alpine:3.24` or a point release of `almalinux:9`). With `--pull` (or `RUNCVM_TEST_PULL=1`), tests pull the images they boot before using them, with the `pull_images` helper (Python), recording a check for each pull, so that each tag is tested as published now. This needs network access, and a run's result can then change because an image did. `tests/25-images-kernels` also imports its OpenWrt image from OpenWrt's rootfs once per host, or again with `--pull`.

#### Developing the tests without KVM (stand-in mode)

`tests/run --mock` (or `RUNCVM_TEST_MOCK=1`) runs the tests with a standard runtime (`runc`, unless `--runtime` is given) in place of RunCVM, skipping tests that require `vm`; tests see `RUNCVM_TEST_MOCK=1`. This exercises the runner, the helpers and most test logic on any host with Docker, but proves nothing about RunCVM itself.

`tests/selftest/run-selftest` tests the runner and both sets of helpers using fake tests, without Docker; add `--docker` to also run the repository's tests and further real-Docker scenarios in stand-in mode.

## Uninstallation

1. Stop and remove all RunCVM containers.
2. Remove the `runcvm` entry from the `runtimes` property of `/etc/docker/daemon.json` (see [Registering the runtime by hand](#registering-the-runtime-by-hand)), then restart `dockerd` (e.g. `sudo systemctl restart docker`). With `jq` installed, this removes the entry:
   ```console
   sudo sh -c 'jq "del(.runtimes.runcvm)" /etc/docker/daemon.json >/etc/docker/daemon.json.new && mv /etc/docker/daemon.json.new /etc/docker/daemon.json'
   ```
   For Podman, remove `/etc/containers/containers.conf.d/runcvm.conf`. If you added the `runcvm` entry to `/etc/containers/containers.conf` by hand, remove it from that file.
3. Remove the RunCVM software package:
   ```console
   sudo rm -rf /opt/runcvm
   ```

Installation scripts from RunCVM v1.7.0 and earlier may have changed `rp_filter` settings in `/etc/sysctl.conf` or `/etc/sysctl.d/`, marking each change with `# DISABLED BY RUNCVM` (the original line, commented out) and `# ADDED BY RUNCVM` (its replacement); to undo them, uncomment the original lines and delete the replacements.

## Contributing

RunCVM is maintained by [Struan Bartlett](https://github.com/struanb) at [NewsNow Labs](https://github.com/newsnowlabs).

If you would like to contribute a feature suggestion or code, please raise an issue or submit a pull request.

## Support

**Support launching images:** If you encounter any Docker image that launches in a standard container runtime that does not launch in RunCVM, or launches but with unexpected behaviour, please [raise an issue](https://github.com/newsnowlabs/runcvm/issues) titled _Launch failure for image `<image>`_ or _Unexpected behaviour for image `<image>`_ and include log excerpts and an explanation of the failure, or expected and unexpected behaviour.

**For all other issues:** please still [raise an issue](https://github.com/newsnowlabs/runcvm/issues)

You can also reach out to us on the [NewsNow Labs Slack Workspace](https://join.slack.com/t/newsnowlabs/shared_invite/zt-wp54l05w-0DTxuc_n8uISJRtks3Xw3A).

We are typically available to respond to queries Monday-Friday, 9am-5pm UK time, and will be happy to help.

## RunCVM and Dockside

RunCVM and [Dockside](https://dockside.io/) are designed to work together in two alternative ways.

1. Dockside can be used to launch devtainers (development environments) in RunCVM VMs, allowing you to provision containerised online IDEs for developing applications like `dockerd`, Docker swarm, `systemd`, applications that require a running kernel, or kernel modules not available on the host, or specific hardware e.g. a graphics display. Follow the instructions for adding a runtime to your [Dockside profiles](https://github.com/newsnowlabs/dockside/blob/main/docs/setup.md#profiles).
2. Dockside can itself be launched inside a RunCVM VM with its own `dockerd` to provide increased security and compartmentalisation from a host. e.g.

```
docker run --rm -it --runtime=runcvm  --memory=2g --name=docksidevm -p 443:443 -p 80:80 --mount=type=volume,src=dockside-data,dst=/data --mount=type=volume,src=dockside-disks,dst=/disks --env=RUNCVM_DISKS=/disks/disk1,/var/lib/docker:/var/lib/containerd,ext4,5G newsnowlabs/dockside --run-dockerd --ssl-builtin
```

## Licence

RunCVM is free and open-source, licensed under the Apache Licence, Version 2.0. See the [LICENSE](LICENSE) file for details.

## Legals

This project (known as "RunCVM"), comprising the files in this Git repository
(but excluding files containing a conflicting copyright notice and licence),
is copyright 2022-2026 NewsNow Publishing Limited, Struan Bartlett, and contributors.

RunCVM is an open-source project licensed under the Apache License, Version 2.0
(the "License"); you may not use RunCVM or its constituent files except in
compliance with the License.

You may obtain a copy of the License at [http://www.apache.org/licenses/LICENSE-2.0](http://www.apache.org/licenses/LICENSE-2.0).

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

> N.B. In order to run, RunCVM relies upon other third-party open-source software dependencies that are separate to and independent from RunCVM and published under their own independent licences.
>
> RunCVM Docker images made available at [https://hub.docker.com/repository/docker/newsnowlabs/runcvm](https://hub.docker.com/repository/docker/newsnowlabs/runcvm) are distributions
> designed to run RunCVM that comprise: (a) the RunCVM project source and/or object code; and
> (b) third-party dependencies that RunCVM needs to run; and which are each distributed under the terms
> of their respective licences.
