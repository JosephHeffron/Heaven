# The VPN, the firewall, the name and the certificate

Heaven is for people on your VPN only. That covers the sign-in page too, and home Wi-Fi without the VPN is outside.
**Never forward ports 80, 443 or 8000 on the router, and never use a public tunnel for Heaven.** The VPN's own port is
the only one that may be open.

The addresses here are examples: `10.77.0.0/24` and `fd77:4865:6176::/64` for the VPN. Change them everywhere to yours.

## 1. Which one is yours?

| Where the VPN runs                     | Follow                                                                      |
| -------------------------------------- | --------------------------------------------------------------------------- |
| On the router (UniFi, OPNsense, …)     | **B**. Keep it as it is.                                                    |
| On the server, WireGuard as `wg0`      | **A**. If the interface has another name, change `wg0` in the firewall file and in `caddy-heaven.conf`. |
| Nowhere yet                            | Set up WireGuard on the server with [deploy/vpn](../deploy/vpn), then **A**. |

For a new VPN: `sudo apt install wireguard dnsmasq qrencode`, make a pair of keys for the server and for each device,
fill in [server-wg0.conf.example](../deploy/vpn/server-wg0.conf.example) as `/etc/wireguard/wg0.conf` and
[device.conf.example](../deploy/vpn/device.conf.example) for each device, then
`sudo systemctl enable --now wg-quick@wg0`. On the router pass UDP 51820 to the server. Every device gets its own keys, so
that a lost phone can be shut out by removing its `[Peer]`. If phones cannot connect while at home, the router does not
support reaching itself from inside ("NAT loopback").

## 2. Firewall and Caddy

Do the firewall first. Choose the pair of files for your case and look through both before you copy them.

```sh
cd /opt/heaven/deploy
kind=vpn-on-server                       # A.   For B: kind=vpn-on-router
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
cannot lock you out of SSH. If ufw is on, also let the VPN in: `sudo ufw allow in on wg0 to any port 443 proto tcp`
(for B: `sudo ufw allow from 10.77.0.0/24 to any port 443 proto tcp`). If this server has other websites, they are behind
the same ports, so the firewall makes them VPN-only as well. Talk that over before you turn it on.

**A.** Caddy listens on the VPN address only. The firewall is still needed: Linux answers for that address on every network
card, so somebody on the Wi-Fi could go around. `tools/network-test.sh` shows that.

**B.** The router must pass VPN clients on with their own addresses. If it hides them behind its own (NAT, "masquerade"),
the server cannot tell them from the Wi-Fi; turn that off for the VPN. Allow VPN clients to reach the server's port 443 in
the router's rules. If the server has an IPv6 address on the home network and your VPN carries IPv6, add it after `bind`.

## 3. The name

Every device on the VPN has to find `heaven.home.arpa` (names under `home.arpa` are set aside for home networks).

- **A:** copy [dnsmasq-heaven.conf](../deploy/vpn/dnsmasq-heaven.conf) to `/etc/dnsmasq.d/heaven.conf` and
  `sudo systemctl restart dnsmasq`. Devices use it through the `DNS =` line in their VPN settings. If ufw is on:
  `sudo ufw allow in on wg0 to any port 53`.
- **B:** add the name in the router's local DNS with the server's home address, and let VPN clients use the router for DNS.

A phone with "Private DNS" set to a fixed provider ignores this. Set it to Automatic.

## 4. The certificate

Caddy makes its own certificates, and each device has to trust it once. Get the file, which is not secret:

```sh
sudo cp /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt ~/heaven-family.crt && sudo chown $USER ~/heaven-family.crt
```

**Never** copy `root.key` beside it. Whoever has that could pretend to be any website to your family. Bring `heaven-family.crt` to
each device by AirDrop, cable or USB stick, and there:

| Device  | Steps                                                                                                                                                  |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| iPhone  | Open the file. Settings > General > VPN & Device Management: install it. **Then** Settings > General > About > Certificate Trust Settings: turn it on. |
| Android | Settings, search for "CA certificate", install it anyway, choose the file. Then use Chrome.                                                            |
| Mac     | Open it in Keychain Access, System. Double-click it, Trust: Always Trust.                                                                              |
| Windows | Open it, Install Certificate, Local Machine, "Trusted Root Certification Authorities".                                                                 |

Firefox keeps its own list: Settings, search for "certificates", View Certificates, Authorities, Import.
Never teach the family to click past a certificate warning. The lock is what says they reached the real Heaven.

**If you own a domain** you can skip all of that. A name such as `heaven.example.com` can have a real certificate without being
reachable, by proving the domain through DNS. That needs a Caddy with the plugin for your DNS provider:
[how](https://caddyserver.com/docs/automatic-https#dns-challenge). The name then appears in public certificate lists,
the server does not.
