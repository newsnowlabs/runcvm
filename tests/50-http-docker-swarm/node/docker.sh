#!/bin/bash

log() {
  echo "$1"
}

node_state() {
  NodeState=$(docker info --format '{{.Swarm.LocalNodeState}}')
  IsManager=$(docker info --format '{{.Swarm.ControlAvailable}}')
}

detect_ingress_ip() {
  local FILE="$1"
  local IP
  
  for i in $(seq 1 30 | sort -nr)
  do
    IP=$(docker network inspect ingress --format '{{index (split (index .Containers "ingress-sbox").IPv4Address "/") 0}}' 2>/dev/null)
    [ -n "$IP" ] && break
    [ $i -eq 1 ] && log "Ingress IP detection for this node failed!" && exit 1
    sleep 0.5
  done
  
  # Write to a temporary file and rename it into place, so that other nodes, which read $FILE as
  # soon as it exists, never see it empty or partly written.
  echo -n "$IP" >/swarm/.$NODE.tmp && mv /swarm/.$NODE.tmp "$FILE"
}

ulimit -u unlimited

modprobe ip_vs


log "Checking network ..."
# shellcheck disable=SC2046 # bash does not split a here-string
read -r DOCKER_IF DOCKER_IF_GW \
  <<< $(ip -json route show | jq -j '.[] | select(.dst == "default") | .dev, " ", .gateway')

# shellcheck disable=SC2046 # bash does not split a here-string
read -r DOCKER_IF_IP DOCKER_IF_MTU <<< \
  $(ip -json addr show eth0 | jq -j '.[0] | .addr_info[0].local, " ", .mtu')

log "- DOCKER_IF=$DOCKER_IF DOCKER_IF_IP=$DOCKER_IF_IP DOCKER_IF_GW=$DOCKER_IF_GW DOCKER_IF_MTU=$DOCKER_IF_MTU"

# Start dockerd and keep it running
DOCKER_OPTS=("--mtu=$DOCKER_IF_MTU")
DOCKER_OPTS+=(--add-runtime runcvm=/opt/runcvm/scripts/runcvm-runtime)

if [ -n "$REGISTRY_MIRROR" ]; then
  # Replace localhost with custom network gateway, if desired to reach registry running on host network
  DOCKER_OPTS+=("--registry-mirror=$(sed "s|/localhost\b|/$DOCKER_IF_GW|" <<< "$REGISTRY_MIRROR")")
fi

log "Launching 'dockerd ${DOCKER_OPTS[*]}' ..."
while true; do dockerd "${DOCKER_OPTS[@]}" >>/var/log/dockerd.log 2>&1; done &

for i in $(seq 1 10 | sort -nr)
do
  log "Waiting for dockerd to start (#$i) ..."
  docker ps >/dev/null 2>&1 && break
  [ $i -eq 1 ] && exit 1
  sleep 0.5
done

log "dockerd started"

docker info

node_state
log "docker swarm: node state = $NodeState; manager=$IsManager"

# No fixed subnet: dockerd chooses one that overlaps none of the node's routes, so docker_gwbridge
# never takes the subnet (or the gateway address) of the node's own network.
log "Creating docker_gwbridge network with MTU $DOCKER_IF_MTU"
docker network create -d bridge \
   --opt com.docker.network.bridge.name=docker_gwbridge \
   --opt com.docker.network.bridge.enable_icc=false \
   --opt com.docker.network.bridge.enable_ip_masquerade=true \
   --opt com.docker.network.driver.mtu=$DOCKER_IF_MTU \
   docker_gwbridge

if [ "$NodeState" = "inactive" ] || [ "$NodeState" = "pending" ]; then

  if [ "$NODE" != "1" ]; then

    for i in $(seq 1 20 | sort -nr)
    do
      log "Waiting for swarm manager startup (#$i) ..."
      [ -s /swarm/worker ] && break
      [ $i -eq 1 ] && exit 1
      sleep 1
    done
  
    log "Swarm manager has started up."
    for i in $(seq 1 20 | sort -nr)
    do
      log "Joining swarm (#$i) ..."
      . /swarm/worker && break
      [ $i -eq 1 ] && exit 1
      sleep 0.5
    done
    
    log "Joined swarm!"
    
  else
  
    log "Initialising swarm ..."
    if ! docker swarm init >/dev/null; then
      log "Swarm initialisation FAILED!"
      exit 1
    fi

    log "Swarm initialised!"
    
    if [ -n "$MTU" ] && [ "$MTU" -gt 0 ]; then
    
      log "Removing default ingress ..."
      echo y | docker network rm ingress

      # The swarm finishes removing the old ingress in the background, after 'docker network
      # inspect' already reports it gone; until it has, creating the new one fails with "network
      # with name ingress already exists". So retry the creation itself.
      for i in $(seq 1 60 | sort -nr)
      do
        log "Creating new ingress with MTU $DOCKER_IF_MTU (#$i) ..."
        docker network create \
          --driver=overlay \
          --ingress \
          --subnet=10.0.0.0/24 \
          --gateway=10.0.0.1 \
          --opt com.docker.network.driver.mtu=$DOCKER_IF_MTU \
          ingress && break
        [ $i -eq 1 ] && log "Ingress creation FAILED!" && exit 1
        sleep 0.5
      done
    fi

    log "Writing swarm 'join token' to shared storage and waiting for other nodes ..."
    # Write the join command to a temporary file and rename it into place, so that the other
    # nodes, which source /swarm/worker as soon as it is non-empty, never source it empty or
    # partly written.
    mkdir -p /swarm/nodes && docker swarm join-token worker | grep docker >/swarm/worker.tmp && mv /swarm/worker.tmp /swarm/worker

    for i in $(seq 1 30 | sort -nr)
    do
      nodes=$(docker node ls --format '{{json .}}' | wc -l)
      log "Waiting for remaining $((NODES-nodes)) of $NODES nodes to join swarm (#$i) ..."
      [ $nodes -eq $NODES ] && break
      [ $i -eq 1 ] && log "Swarm failed!" && exit 1
      sleep 1
    done

    log "Swarm nodes started:"
    docker node ls
    echo
    
  fi

  log "Log memory consumption ..."
  free -m

  # Log this trigger line last BUT before (optionally) running DIRD.
  # This is because the test script waits for this line to appear before proceeding to launch the service.
  # Log it several times, as the test script can miss a single occurrence.
  for i in $(seq 1 5); do log "Swarm complete!"; sleep 0.25; done
  
  # Optionally run DIRD.
  # Do this after logging "Swarm complete" so that test script proceeds to launch the service;
  # as, until the service is launched, the nodes' ingress network IPs will not yet be defined.
  if [ "$DIRD" = "1" ]; then

    log "Detecting node ingress network IP ..."
    detect_ingress_ip /swarm/nodes/$NODE
    log "Detected node ingress network IP '$(cat /swarm/nodes/$NODE)'"

    log "Waiting for all nodes' ingress network IPs ..."
    for i in $(seq 1 60 | sort -nr)
    do
      ls /swarm/nodes
      [ "$(ls /swarm/nodes/ | wc -l)" -eq "$NODES" ] && break
      [ $i -eq 1 ] && log "Ingress IP detection for all nodes failed!" && exit 1
      sleep 0.5
    done

    for f in /swarm/nodes/*
    do
      n=${f##*/}
      IPs+="$(cat "$f"),"
      echo "$n: '$(cat "$f")'"
    done
  
    IPs=$(echo $IPs | sed 's/,$//')

    log "Running docker-ingress-routing-daemon --preexisting --ingress-gateway-ips $IPs --install ..."
    ( sleep 1; while true; do /usr/local/bin/docker-ingress-routing-daemon --preexisting --iptables-wait-seconds 3 --ingress-gateway-ips "$IPs" --install; sleep 1; done ) &
  
  fi
    
fi

node_state
if [ "$NodeState" = "active" ] && [ "$IsManager" = "true" ]; then
  log "Manager ready"
fi

log "Looping indefinitely ..."
while true; do sleep infinity; done
