# The Replica serves the Dashboard on the tailnet

Status: superseded by ADR 0005 (the Dashboard runs on the Master copy). Kept for the reasons it gives.

The Dashboard runs on Homebot (the Replica), not on the Master copy. Homebot is always on, and the Master copy laptop sleeps. The Dashboard reads Homebot's Brain and logs directly. It reads Master-only data (WSL `sync.log`, Claude transcripts) over SSH from Homebot to WSL.

The Dashboard binds to Homebot's Tailscale IP on port 8787 with plain HTTP (`http://homebot:8787`). It has no login: the tailnet is the only access control, and only the owner's devices are on it. It runs as a systemd user service with linger on, the same as `hermes-dashboard`, so it starts at boot with no manual command.

This replaces the location part of ADR 0003 ("runs on the Master copy, reads the Replica over SSH"). The read-only rule of ADR 0003 still applies.

We considered public internet access through Tailscale Funnel or Cloudflare. We rejected it: the Brain holds personal data, and it would need a login page. We considered `tailscale serve` for HTTPS. We rejected it: Tailscale already encrypts the traffic, and the bind-to-Tailscale-IP pattern already works on Homebot.

## Consequences

- When the Master copy is offline, the Dashboard shows it as Offline with a "last seen" time from the newest `sync ok` line in Homebot's sync log. Metrics that need Master-only data show "Master offline" and no value. Homebot-side metrics continue to work.
- If any other person or shared device joins the tailnet, the no-login decision must be revisited.
- A device that is not on the tailnet cannot open the Dashboard.
