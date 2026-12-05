"""Grounded RoboMaster TT Wi-Fi setup. Uses only Python's standard library."""
import argparse
from getpass import getpass
from ipaddress import IPv4Address
import socket


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=IPv4Address, default=IPv4Address("192.168.10.1"))
    parser.add_argument("--join-router", action="store_true", help="configure the TT while on its direct Wi-Fi")
    parser.add_argument("--show-password", action="store_true", help="show the router password as you type or paste it")
    args = parser.parse_args()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(7)
        sock.connect((str(args.host), 8889))

        def exchange(message):
            sock.send(message.encode())
            return sock.recv(1024).decode(errors="replace").strip("\x00\r\n ")

        if exchange("command").lower() != "ok":
            raise SystemExit("SDK handshake declined. Check the network and drone IP.")
        battery = exchange("battery?")
        if not battery.isdigit() or not 0 <= int(battery) <= 100:
            raise SystemExit("No valid battery reading. Check the connection.")
        print(f"Connected to {args.host}. Battery {battery}%.")
        if args.join_router:
            ssid = input("Router Wi-Fi name: ")
            if args.show_password:
                password = input("Router Wi-Fi password (visible): ")
            else:
                password = getpass("Router Wi-Fi password (typing is hidden): ")
            if not ssid or not password or any(c.isspace() for c in ssid + password):
                raise SystemExit("Use a Wi-Fi name and password without spaces for this SDK setup.")
            try:
                reply = exchange(f"ap {ssid} {password}")
            except socket.timeout:
                raise SystemExit("The Wi-Fi link dropped before confirmation. Check the router client list before retrying.")
            if not reply.lower().startswith("ok"):
                raise SystemExit("The drone did not acknowledge the router command. The password could not be verified.")
            print("Router settings accepted. Set the extension switch to router mode and rejoin your router.")


if __name__ == "__main__":
    try:
        main()
    except OSError:
        raise SystemExit("No reply from the TT. Check its power, switch position, Wi-Fi and IP.") from None
