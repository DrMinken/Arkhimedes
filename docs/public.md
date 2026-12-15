# Public access and HTTPS

The dashboard can show player names, positions, tribes, server activity and other information. Keep
it LAN-only unless everyone who can reach the public page is allowed to see that information.
Arkhimedes defaults to `public: false`.

With `public: true`, visitors can read the dashboard. Agent uploads still require both a client IP
inside `allow` and the shared key. Editing pins and kiosk settings is possible from public pages
only with that key. Treat the key as an administrator secret: do not paste it into a public chat,
commit it, or put it in a shared URL.

Do not expose the plain HTTP port directly to the internet. Use HTTPS through a reverse proxy or
configure the built-in TLS listener.

## Reverse proxy (recommended)

For example, Caddy can obtain and renew a certificate for a public DNS name. Configure the Arkhimedes
service to listen only on loopback by setting `"host": "127.0.0.1"` and leave the normal web port as
`8791`. In `server.json`, set `"public": true` and add the proxy's loopback address to
`trusted_proxies`:

```json
{
  "host": "127.0.0.1",
  "port": 8791,
  "public": true,
  "trusted_proxies": ["127.0.0.1/32", "::1/128"],
  "key": "your-long-random-secret",
  "allow": ["127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
}
```

Replace the example key; preserve the allow-list entries needed for your agent machines. Example
Caddy site:

```caddyfile
stats.example.com {
    reverse_proxy 127.0.0.1:8791
}
```

Point the DNS name to your public IP and forward TCP port 443 to the machine running Caddy. Do not
forward port 8791 to the internet. Restrict access to the proxy host and keep
`trusted_proxies` limited to proxies you control.

If agents run on another machine, ensure their source IP is permitted by `allow`; set their
`server_url` to the HTTPS URL if they connect through the public proxy.

## Built-in TLS

Provide certificate and private-key files readable by the Arkhimedes service account:

```json
{
  "host": "0.0.0.0",
  "port": 0,
  "public": true,
  "key": "your-long-random-secret",
  "allow": ["127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"],
  "tls_cert": "/path/to/fullchain.pem",
  "tls_key": "/path/to/privkey.pem",
  "tls_port": 8443
}
```

Set `port` to `0` to disable plain HTTP. If using a reverse proxy, do not enable a second public
listener unless needed. For internet access, forward the external HTTPS port to `tls_port` and keep
the certificate renewed. Arkhimedes reloads changed certificates periodically.

After changing `server.json`, restart:

```bash
systemctl --user restart arkhimedes-server
```
