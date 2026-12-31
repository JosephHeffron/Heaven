#!/bin/bash
# Tries deploy/firewall and deploy/caddy in a made-up network: a server, a phone on the VPN, and
# somebody on the home Wi-Fi. Changes nothing on the real one. As root, on a machine for testing:
#   CADDY=caddy WIREGUARD=wireguard-go tools/network-test.sh
# WIREGUARD is only needed where the kernel has no WireGuard.
set -eu
cd "$(dirname "$0")/.."
CADDY=${CADDY:-caddy}
work=$(mktemp -d)
bad=0
six=yes; [ -e /proc/net/if_inet6 ] || six=
[ -n "$six" ] || echo 'NOTE: this machine has no IPv6, so the IPv6 checks are left out.'
cleanup() {
  for ns in h-server h-phone h-lan; do
    ip netns pids "$ns" 2>/dev/null | xargs -r kill 2>/dev/null || true
    ip netns del "$ns" 2>/dev/null || true
  done
  rm -rf "$work"
}
trap cleanup EXIT
for ns in h-server h-phone h-lan; do ip netns add "$ns"; ip -n "$ns" link set lo up; done
server() { ip netns exec h-server "$@"; }

# The home network, and the internet that the phone comes in from.
ip link add h-eth0 netns h-server type veth peer name h-eth0 netns h-lan
ip link add h-wan netns h-server type veth peer name h-wan netns h-phone
ip -n h-server addr add 192.168.1.20/24 dev h-eth0; ip -n h-lan addr add 192.168.1.50/24 dev h-eth0
if [ -n "$six" ]; then ip -n h-server addr add fd00:1::20/64 dev h-eth0 nodad; ip -n h-lan addr add fd00:1::50/64 dev h-eth0 nodad; fi
ip -n h-server addr add 203.0.113.1/24 dev h-wan; ip -n h-phone addr add 203.0.113.2/24 dev h-wan
for ns in h-server h-lan; do ip -n $ns link set h-eth0 up; done
for ns in h-server h-phone; do ip -n $ns link set h-wan up; done

# The VPN between the phone and the server.
for one in server phone; do wg genkey >"$work/$one.key"; wg pubkey <"$work/$one.key" >"$work/$one.pub"; done
tunnel() { # namespace, interface
  ip -n "$1" link add "$2" type wireguard 2>/dev/null || ip netns exec "$1" "$WIREGUARD" "$2" >/dev/null 2>&1
}
tunnel h-server wg0; tunnel h-phone wg-phone
server wg set wg0 private-key "$work/server.key" listen-port 51820 peer "$(cat "$work/phone.pub")" \
  allowed-ips 10.77.0.11/32,fd77:4865:6176::11/128
ip netns exec h-phone wg set wg-phone private-key "$work/phone.key" peer "$(cat "$work/server.pub")" \
  endpoint 203.0.113.1:51820 allowed-ips 10.77.0.1/32,fd77:4865:6176::1/128
ip -n h-server addr add 10.77.0.1/24 dev wg0
if [ -n "$six" ]; then ip -n h-server addr add fd77:4865:6176::1/64 dev wg0 nodad; fi
ip -n h-phone addr add 10.77.0.11/32 dev wg-phone
if [ -n "$six" ]; then ip -n h-phone addr add fd77:4865:6176::11/128 dev wg-phone nodad; fi
ip -n h-server link set wg0 up; ip -n h-phone link set wg-phone up
ip -n h-phone route add 10.77.0.1 dev wg-phone
if [ -n "$six" ]; then ip -n h-phone route add fd77:4865:6176::1 dev wg-phone; fi
# Somebody on the Wi-Fi who knows the server's VPN address and tries to go around.
ip -n h-lan route add 10.77.0.1 via 192.168.1.20
if [ -n "$six" ]; then ip -n h-lan route add fd77:4865:6176::1 via fd00:1::20; fi

mkdir "$work/web"; echo Heaven >"$work/web/index.html"
server python3 -m http.server 8000 --bind 127.0.0.1 --directory "$work/web" >/dev/null 2>&1 &
web() { # Caddyfile, the address it listens on
  server env HOME="$work" XDG_DATA_HOME="$work" "$CADDY" run --adapter caddyfile --config "$1" >"$work/log" 2>&1 &
  caddy=$!
  # A finished TLS handshake is enough: on the router's Caddyfile the server itself is refused after it.
  answers "$2" || { echo "  FAILED  Caddy did not start. What it said:"; cat "$work/log"; exit 1; }
}
answers() { # address. Until then nobody gets in, and every "does not" below would pass for nothing.
  local end=$((SECONDS + 30)) tls
  while [ $SECONDS -lt $end ] && kill -0 $caddy 2>/dev/null; do
    tls=$(server curl -sk --noproxy '*' --max-time 2 --resolve "heaven.home.arpa:443:$1" \
      -o /dev/null -w '%{time_appconnect}' https://heaven.home.arpa/) || true
    if [[ $tls == *[1-9]* ]] && server curl -s --noproxy '*' --max-time 2 -o /dev/null http://127.0.0.1:8000/; then
      return 0
    fi
    sleep 0.2
  done
  return 1
}
reach() { # from, address, and more for curl
  local ns=$1 to=$2; shift 2
  ip netns exec "$ns" curl -sk --noproxy heaven.home.arpa --max-time 2 --resolve "heaven.home.arpa:443:$to" "$@" https://heaven.home.arpa/
}
yes() { if [ "$(reach "${@:2}")" = Heaven ]; then echo "  ok  $1"; else echo "  FAILED  $1"; bad=1; fi; }
no() { if reach "${@:2}" >/dev/null; then echo "  FAILED  $1"; bad=1; else echo "  ok  $1"; fi; }
closed() { # words, from, address, port
  if ip netns exec "$2" timeout 2 bash -c "exec 3<>/dev/tcp/$3/$4" 2>/dev/null; then echo "  FAILED  $1"; bad=1; else echo "  ok  $1"; fi
}
V6=[fd77:4865:6176::1]

echo "The VPN runs on the server"
cp deploy/caddy/vpn-on-server.Caddyfile "$work/Caddyfile"
[ -n "$six" ] || sed -i 's/ fd77:4865:6176::1$//' "$work/Caddyfile"
web "$work/Caddyfile" 10.77.0.1
if [ "$(reach h-lan 10.77.0.1)" = Heaven ]; then echo "      (without the firewall the Wi-Fi gets in by going around, so it is needed)"; fi
server nft -f deploy/firewall/vpn-on-server.nft
yes "the phone on the VPN gets in, IPv4" h-phone 10.77.0.1
if [ -n "$six" ]; then yes "the phone on the VPN gets in, IPv6" h-phone "$V6"; fi
no "the same phone off the VPN does not" h-phone 203.0.113.1
no "home Wi-Fi does not, IPv4" h-lan 192.168.1.20
if [ -n "$six" ]; then no "home Wi-Fi does not, IPv6" h-lan '[fd00:1::20]'; fi
no "home Wi-Fi going around does not, IPv4" h-lan 10.77.0.1
if [ -n "$six" ]; then no "home Wi-Fi going around does not, IPv6" h-lan "$V6"; fi
closed "port 80 is closed to the Wi-Fi" h-lan 10.77.0.1 80
closed "the app's own port is closed to the VPN" h-phone 10.77.0.1 8000
closed "and to the Wi-Fi" h-lan 192.168.1.20 8000
kill $caddy; wait $caddy 2>/dev/null || true

echo "The VPN runs on the router"
# The router passes VPN clients on with their own addresses, over the home network.
ip -n h-server link del wg0
ip -n h-lan addr add 10.77.0.11/32 dev h-eth0
if [ -n "$six" ]; then ip -n h-lan addr add fd77:4865:6176::11/128 dev h-eth0 nodad; fi
ip -n h-server route add 10.77.0.0/24 via 192.168.1.50
if [ -n "$six" ]; then ip -n h-server route add fd77:4865:6176::/64 via fd00:1::50; fi
cp deploy/caddy/vpn-on-router.Caddyfile "$work/Caddyfile"
[ -z "$six" ] || sed -i 's/bind 192.168.1.20/bind 192.168.1.20 fd00:1::20/' "$work/Caddyfile"
server nft delete table inet heaven
web "$work/Caddyfile" 192.168.1.20
yes "a VPN client gets in, before the firewall" h-lan 192.168.1.20 --interface 10.77.0.11
no "home Wi-Fi is refused by Caddy alone" h-lan 192.168.1.20 --interface 192.168.1.50
server nft -f deploy/firewall/vpn-on-router.nft
yes "a VPN client gets in, IPv4" h-lan 192.168.1.20 --interface 10.77.0.11
if [ -n "$six" ]; then yes "a VPN client gets in, IPv6" h-lan '[fd00:1::20]' --interface fd77:4865:6176::11; fi
no "home Wi-Fi does not, IPv4" h-lan 192.168.1.20 --interface 192.168.1.50
if [ -n "$six" ]; then no "home Wi-Fi does not, IPv6" h-lan '[fd00:1::20]' --interface fd00:1::50; fi
closed "the app's own port is closed" h-lan 192.168.1.20 8000
[ $bad = 0 ] && echo "All good."
exit $bad
