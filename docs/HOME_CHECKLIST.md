# Checks at home

These need your real network and phones, so nobody has done them yet. Do them before the family puts real files in. Write
down the date. Anything that does not match: `sudo systemctl stop caddy`, then look again at [NETWORK.md](NETWORK.md).

You need an iPhone, an Android phone, a laptop, and two test accounts, Alice and Bob, neither of them an admin.
**HOME** below is the server's address on the home network, **VPN** its address on the VPN, **PUBLIC** your address on the
internet (`curl -4 https://ifconfig.me`; `-6` for IPv6).

## A. Nobody gets in without the VPN

| #   | Where                                    | Do                                                                                         | Must happen                          |
| --- | ---------------------------------------- | ------------------------------------------------------------------------------------------ | ------------------------------------ |
| 1   | Phone, **cellular, VPN off**             | Open `https://heaven.home.arpa`                                                            | Does not open                        |
| 2   | Phone, cellular, VPN off                 | Open `https://PUBLIC` and `http://PUBLIC`                                                  | Does not open, or the router's own page |
| 3   | Phone, **home Wi-Fi, VPN off**           | Open `https://heaven.home.arpa` and `https://HOME`                                         | Does not open                        |
| 4   | Laptop, home Wi-Fi, VPN off              | `for p in 80 443 8000; do nc -vz -w3 HOME $p; done` The same for the server's IPv6 address, from `ip -6 addr` there | Each one times out                   |
| 5   | The same, VPN on the server only         | `sudo ip route add VPN via HOME; curl -vk -m5 --resolve heaven.home.arpa:443:VPN https://heaven.home.arpa/; sudo ip route del VPN via HOME` (Mac: `sudo route -n add VPN HOME`, later `delete`) | Times out                            |
| 6   | A network that is not yours              | `nmap -Pn -p 80,443,8000 PUBLIC`, and `-6` with the server's public IPv6 address, if it has one | `filtered` or `closed`               |
| 7   | The router                               | Look at port forwards, UPnP and IPv6 firewall rules                                        | Only the VPN's port                  |

## B. It works with the VPN

| #   | Where                                      | Do                                         | Must happen                               |
| --- | ------------------------------------------ | ------------------------------------------ | ----------------------------------------- |
| 8   | iPhone, cellular, VPN on                   | Open `https://heaven.home.arpa` in Safari  | Sign-in page, a lock, no warning          |
| 9   | Android, cellular, VPN on                  | The same in Chrome                         | The same                                  |
| 10  | Both, home Wi-Fi, VPN on                   | The same                                   | The same                                  |
| 11  | Server                                     | `sudo ss -ltnp \| grep -E ':(80\|443\|8000) '` | 8000 on 127.0.0.1 only. 80 and 443 on the VPN address (server) or HOME (router) |

## C. Alice and Bob

| #   | Who                                     | Do                                                                                      | Must happen                                                                  |
| --- | --------------------------------------- | --------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| 12  | Alice, iPhone, cellular                 | New folder "Christmas". Upload one photo and one video of 1 GB or more                  | Progress for each, then "Uploaded"                                           |
| 13  | Bob, laptop                             | Download both. Compare with the originals from Alice's phone, brought over by cable: `shasum -a 256 FILE` (Windows: `certutil -hashfile FILE SHA256`) | The same. If not, see below                                                  |
| 14  | Alice, during a new large upload        | Airplane mode for 20 seconds, then off and the VPN back on                              | "Connection lost", then it goes on from where it was, or after Retry         |
| 15  | Alice, during a new large upload        | Lock the phone for a minute, unlock                                                     | It goes on, or after Retry                                                   |
| 16  | Alice                                   | Upload the same photo again                                                             | Asked to keep both. Both are there                                           |
| 17  | Bob                                     | Paste the address of Alice's private file from her phone                                | "Nothing here"                                                               |
| 18  | Bob, Android                            | Steps 12, 14 and 16 from there                                                          | The same                                                                     |
| 19  | An iPhone                               | Download a photo, find it in Files > Downloads, Share > Save Image                      | It is in Photos                                                              |

**13 on an iPhone:** Heaven keeps exactly what the phone hands over, but the phone may convert a photo or video when it
is picked. If the bytes differ, look for **Options** in the photo picker, choose the current or original format and try again,
or save the item to Files first and upload it from there.

## D. The server

| #   | Do                                                                                    | Must happen                                       |
| --- | ------------------------------------------------------------------------------------- | ------------------------------------------------- |
| 20  | Restart the server. Repeat 3, 4 and 8                                                 | The same, without you doing anything              |
| 21  | Start with the data disk not connected                                                | Heaven does not start. It never shows an empty one |
| 22  | `sudo systemctl start heaven-backup`, then "Try a restore" in the README              | Every file comes back                             |
| 23  | Disable Bob while he is signed in                                                     | His next tap shows the sign-in page               |
