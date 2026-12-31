# If the VPN runs on the server instead

Heaven is for people on your VPN only. That covers the sign-in page too, and home Wi-Fi without the VPN is outside.
**Never forward ports 80, 443 or 8000 on the router, and never use a public tunnel for Heaven.** The VPN's own port is
the only one that may be open.

The addresses here are examples: `10.77.0.0/24` and `fd77:4865:6176::/64` for the VPN. Change them everywhere to yours.

This page is for WireGuard running on the server itself, as `wg0`. With the VPN on the router, follow
[NETWORK.md](NETWORK.md) instead.

## 1. The VPN

Skip this if it runs already. If its interface has another name, change `wg0` in the firewall file and in `caddy-heaven.conf`.

For a new VPN: `sudo apt install wireguard dnsmasq qrencode`, make a pair of keys for the server and for each device,
fill in [server-wg0.conf.example](../deploy/vpn/server-wg0.conf.example) as `/etc/wireguard/wg0.conf` and
[device.conf.example](../deploy/vpn/device.conf.example) for each device, then
`sudo systemctl enable --now wg-quick@wg0`. On the router pass UDP 51820 to the server. Every device gets its own keys, so
that a lost phone can be shut out by removing its `[Peer]`. If phones cannot connect while at home, the router does not
support reaching itself from inside ("NAT loopback").

## 2. Firewall and Caddy

Do the firewall first. Look through both files before you copy them.

```sh
cd /opt/heaven/deploy
kind=vpn-on-server
sudo cp firewall/$kind.nft /etc/heaven/firewall.nft
sudo cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before
sudo cp caddy/$kind.Caddyfile /etc/caddy/Caddyfile
sudoedit /etc/heaven/firewall.nft        # addresses, or the interface
sudoedit /etc/caddy/Caddyfile            # name and addresses

sudo cp systemd/heaven-firewall.service /etc/systemd/system/
sudo mkdir -p /etc/systemd/system/caddy.service.d
sudo cp systemd/caddy-heaven.conf /etc/systemd/system/caddy.service.d/heaven.conf
sudo systemctl daemon-reload
sudo nft -c -f /etc/heaven/firewall.nft && sudo systemctl enable --now heaven-firewall
sudo caddy validate --config /etc/caddy/Caddyfile && sudo systemctl enable caddy && sudo systemctl restart caddy
```

The firewall file only speaks of ports 80, 443 and 8000, for IPv4 and IPv6. It stands beside ufw or whatever you have, and
cannot lock you out of SSH. If ufw is on, also let the VPN in: `sudo ufw allow in on wg0 to any port 443 proto tcp`. If this server has other websites, they are behind
the same ports, so the firewall makes them VPN-only as well. Talk that over before you turn it on.

Caddy listens on the VPN address only. The firewall is still needed: Linux answers for that address on every network
card, so somebody on the Wi-Fi could go around. `tools/network-test.sh` shows that.

## 3. The name

Every device on the VPN has to find `heaven.home.arpa` (names under `home.arpa` are set aside for home networks).

Copy [dnsmasq-heaven.conf](../deploy/vpn/dnsmasq-heaven.conf) to `/etc/dnsmasq.d/heaven.conf` and
`sudo systemctl restart dnsmasq`. Devices use it through the `DNS =` line in their VPN settings. If ufw is on:
`sudo ufw allow in on wg0 to any port 53`.

A phone with "Private DNS" set to a fixed provider ignores this. Set it to Automatic.

## 4. The certificate

The same as in [NETWORK.md](NETWORK.md#4-the-certificate).
