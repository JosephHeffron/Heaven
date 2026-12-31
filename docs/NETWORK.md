# The network: router, firewall, name and certificate

Heaven is for people on your VPN only. That covers the sign-in page too, and home Wi-Fi without the VPN is outside.
**Never forward ports 80, 443 or 8000 on the router, and never use a public tunnel for Heaven.** The VPN's own port is
the only one that may be open.

This page is for a VPN that runs on the router. ([The VPN runs on the server?](NETWORK_VPN_ON_SERVER.md))

## 1. On the router

Write these down first. The examples are what the files in `deploy/` hold now, and you change them to yours in step 2.

| What                                   | Example                  | Where to find it                              |
| -------------------------------------- | ------------------------ | --------------------------------------------- |
| The server's address at home           | `192.168.1.20`           | `ip -4 addr` on the server                    |
| Addresses the router gives VPN clients | `10.77.0.0/24`           | The router's VPN page                         |
| The same for IPv6, if the VPN has it   | `fd77:4865:6176::/64`    | The router's VPN page                         |
| The name for Heaven                    | `heaven.home.arpa`       | Yours to choose; `home.arpa` is for homes     |

Then, on the router:

1. Give the server a fixed address ("DHCP reservation").
2. Let VPN clients reach the server's address on TCP port 443. Many routers allow that already.
3. **Turn off NAT ("masquerade") from the VPN to the home network,** if it is on. Otherwise every VPN client looks like the
   router itself, and the server cannot tell it from the Wi-Fi. Step 3 shows how to check.
4. Add the name to the router's local DNS, with the server's address, and let VPN clients use the router for DNS.
   **Many home routers cannot do that.** Then use no name at all: see below.
5. Look at port forwards and UPnP. Nothing may lead to the server.

**Without a name:** the server's address works in its place, with a proper certificate and nothing to set up on the devices.
Install with `deploy/install.sh 192.168.1.20 …`, put `https://192.168.1.20 {` where the Caddyfile says
`heaven.home.arpa {`, and wherever these pages say `heaven.home.arpa`, use the address. The family opens it once and
keeps it on the home screen. The server's address must then never change, so the reservation in 1 matters more.

In each device's VPN settings, the server has to be reached through the tunnel **at home too**. For WireGuard, put the
server's own address in `AllowedIPs`, such as `192.168.1.20/32`. With only the whole home network there
(`192.168.1.0/24`), a phone on the Wi-Fi may go straight to the server, and is refused.

## 2. On the server: firewall and Caddy

The firewall comes first. Look through both files before you copy them.

```sh
cd /opt/heaven/deploy
sudo cp firewall/vpn-on-router.nft /etc/heaven/firewall.nft
sudo cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before
sudo cp caddy/vpn-on-router.Caddyfile /etc/caddy/Caddyfile
sudoedit /etc/heaven/firewall.nft        # the VPN's addresses, IPv4 and IPv6
sudoedit /etc/caddy/Caddyfile            # the name, the server's address, the VPN's addresses

sudo cp systemd/heaven-firewall.service /etc/systemd/system/
sudo mkdir -p /etc/systemd/system/caddy.service.d
sudo cp systemd/caddy-heaven.conf /etc/systemd/system/caddy.service.d/heaven.conf
sudo systemctl daemon-reload
sudo nft -c -f /etc/heaven/firewall.nft && sudo systemctl enable --now heaven-firewall
sudo caddy validate --config /etc/caddy/Caddyfile && sudo systemctl enable caddy && sudo systemctl restart caddy
```

If your VPN has no IPv6, take out the `ip6 saddr` line and the IPv6 range in the Caddyfile. Everything over IPv6 is then
refused, which is right.

The firewall file only speaks of ports 80, 443 and 8000, for IPv4 and IPv6. It stands beside ufw or whatever you have, and
cannot lock you out of SSH. If ufw is on, also let the VPN in:
`sudo ufw allow from 10.77.0.0/24 to any port 443 proto tcp`. If this server has other websites, they are behind the same
ports, so the firewall makes them VPN-only as well. Decide about that before you turn it on.

## 3. Does the server see the VPN's addresses?

Run this on the server and open Heaven on a phone that is on cellular with the VPN on:

```sh
sudo apt install tcpdump
sudo tcpdump -c 5 -ni any 'tcp dst port 443'
```

- The first address on each line is one of the VPN's, such as `10.77.0.11`: good.
- It is the router's, such as `192.168.1.1`: NAT is still on for the VPN. Turn it off. Do **not** allow the router's
  address in the firewall instead: other devices can come in under it. If the router has no such setting, let it only pass
  the VPN on, and run WireGuard on the server: [NETWORK_VPN_ON_SERVER.md](NETWORK_VPN_ON_SERVER.md).
- Nothing shows: the router is not letting the VPN through, or the phone did not find the name.

A phone with "Private DNS" set to a fixed provider does not find the name. Set it to Automatic.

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
