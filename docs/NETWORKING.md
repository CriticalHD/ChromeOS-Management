# Networking options

Pick whichever fits your setup. Tailscale is the easiest.

## Option A: Tailscale (recommended)

One command on each device:

```bash
# Chromebook (in Crostini)
./chromebook-setup/install-tailscale.sh

# Home computer
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
```

Both devices now have private `100.x.y.z` IPs that work from anywhere. Use the Chromebook's Tailscale hostname in the dashboard (e.g. `http://pixelbook.tailabc.ts.net:8766`).

## Option B: Same-Wi-Fi LAN

If your home computer and Chromebook are always on the same network, just use the Chromebook's LAN IP:

```bash
# inside Crostini:
hostname -I
```

Paste `http://<that-ip>:8766` into the dashboard.

**Gotcha:** the Crostini container's LAN IP sometimes changes on reboot. Make your router assign a DHCP reservation, or switch to Tailscale.

## Option C: SSH reverse tunnel (no Tailscale, behind NAT)

From the Chromebook, open a reverse tunnel to your home computer's public SSH endpoint:

```bash
ssh -N -R 8766:localhost:8766 you@home.example.com
```

Then the dashboard running on your home PC can reach the Chromebook as `http://127.0.0.1:8766` through the tunnel. Add an `autossh` systemd unit to keep it up. This works but is fiddlier than Tailscale.

## Option D: Cloudflare Tunnel / ngrok

For one-off demos. Do **not** leave the agent exposed to the internet long-term — the bearer token is your only protection. If you want to publish it, put a TLS-terminating reverse proxy in front (Caddy with basic-auth or mTLS is easiest).

## Firewall

Inside Crostini:

```bash
sudo apt-get install -y ufw
sudo ufw allow in on tailscale0 to any port 8766
sudo ufw enable
```

This limits port 8766 to traffic coming over the Tailnet.
