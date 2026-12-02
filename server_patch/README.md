# UP-Desk relay server patch (hbbs)

Modified source of the RustDesk relay server (rustdesk/rustdesk-server, AGPL-3.0) used by UP-Desk.
`updesk_server_patch.py` copies `updesk_gate.rs` into a checkout of rustdesk-server (rev in `Dockerfile.hbbs`)
and adds an approval check before punch-hole and relay requests are forwarded to a device.
