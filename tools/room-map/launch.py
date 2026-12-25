"""Start an on-demand SSH session with the Pi companion already installed."""
import argparse
import json
import subprocess
import urllib.request
import webbrowser

URL = "http://127.0.0.1:13034/"


def running():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(URL + "status", timeout=2) as response:
            return "trained" in json.load(response)
    except (OSError, ValueError):
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", help="Existing SSH config alias")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not running():
        args_ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
                    "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=15",
                    "-L", "127.0.0.1:13034:127.0.0.1:13034", "--", args.profile,
                    "cd ~/.local/share/ruview-room-map && umask 077 && exec timeout 8h python3 server.py"]
        options = {}
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        child = subprocess.Popen(args_ssh, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 text=True, **options)
        if child.stdout.readline().strip() != "Room map ready" or not running():
            child.terminate()
            raise SystemExit("Map unavailable. Check SSH, the Pi installation and local port 13034.")
    print(URL)
    if not args.no_browser:
        webbrowser.open(URL)


if __name__ == "__main__":
    main()
