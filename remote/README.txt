Alter Remote - use your Strata from your phone or another laptop (built 2026-12-19)

How it works
  Phone / laptop  --Tailscale (private, encrypted)-->  tailscale serve (HTTPS)  -->  gateway.py 127.0.0.1:8095
  gateway.py checks the Tailscale login (allowed.json) and passes requests on as if they came from this PC:
     /            -> Strata 127.0.0.1:8080 (chat page, /v1, metrics)
     /th/...      -> terminal host 127.0.0.1:8092 (terminal, approvals, Code mode, frontier, integrations, chats, notifications)
     /switcher/   -> model switcher 127.0.0.1:8090
     /_app/...    -> home-screen app files in app\ (manifest, icons, service worker, offline page)
  Nothing listens on your network or the internet; only devices signed in to YOUR Tailscale account reach it.

Turn on / off: the Devices panel (📱) in Strata. On = writes allowed.json with your Tailscale login, starts the gateway,
  runs `tailscale serve --bg --https=443 http://127.0.0.1:8095`, creates the file "enabled". Turbo then keeps the gateway
  running. Off = `tailscale serve --https=443 off` and removes "enabled".
Chats (R2): <Alter>\chats (one file per chat + index.json), mirrored by ui-patch\richtext-sync.js.
Phone layout (R3): ui-patch\richtext-mobile.js (+ CSS in richtext.css), home-screen app via app\.
Notifications (R4): shell-tool\notify.py (events: approval, task, answer) + ui-patch\richtext-notify.js.
  Real push with the app closed needs the Python package `cryptography`; push-subs.json holds the subscribed devices,
  vapid.json the PC's private push signing key. Notifications never approve anything.
Testing on this PC only: python -I gateway.py --test  (port 8096, a fixed test login; never published by Tailscale).
Logs: gateway.log
Push encryption installed 2026-12-19: cryptography 51.0.1 + cffi 2.1.1 + pycparser in <Alter>\shell-tool\pylib
  (the host runs on Strata's bundled Python 3.12, so pylib holds _cffi_backend for both cp312 and cp314).
