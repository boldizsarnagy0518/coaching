"""Which host names the development server accepts.

By default only this computer. For trying the app on a phone in the same Wi-Fi network, private
LAN addresses can be added with COACHING_LAN_HOSTS (comma separated), and only in debug mode.
"""
import ipaddress

LOCAL_HOSTS = ["localhost", "127.0.0.1", "[::1]"]


def allowed_hosts(lan_hosts, debug):
    extra = [host.strip() for host in (lan_hosts or "").split(",") if host.strip()]
    if not extra:
        return list(LOCAL_HOSTS)
    if not debug:
        raise RuntimeError("COACHING_LAN_HOSTS is only for local development (DJANGO_DEBUG=true).")
    for host in extra:
        try:
            address = ipaddress.ip_address(host)
        except ValueError as exc:
            raise RuntimeError(f"COACHING_LAN_HOSTS accepts IP addresses only, not {host!r}.") from exc
        # Public addresses would mean exposing the development server to the internet.
        if not address.is_private or address.is_loopback:
            raise RuntimeError(f"{host} is not a private LAN address.")
    return LOCAL_HOSTS + extra
