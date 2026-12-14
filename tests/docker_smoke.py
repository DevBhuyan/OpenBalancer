"""Exercise a disposable Compose project with synthetic credentials only."""

import argparse
import json
import os
import re
import secrets
import subprocess
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", help="Test an already loaded image without building or pulling")
    image = parser.parse_args().image
    project = "ob-test-" + secrets.token_hex(6)
    env = dict(os.environ, OPENBALANCER_PORT="0")
    root = Path(__file__).resolve().parents[1]

    files = ["-f", "compose.yaml"]
    override = None
    if image:
        # Keep the runtime settings from Compose, replacing only the image.
        files.extend(["-f", "-"])
        override = json.dumps({"services": {"openbalancer": {
            "image": image, "pull_policy": "never",
        }}})
        subprocess.run([
            "docker", "run", "--rm", "--pull=never", "--network=none",
            "--read-only", "--entrypoint", "python", image, "-c",
            "from pathlib import Path; assert not any(Path('/state').iterdir())",
        ], check=True)

    def compose(*args, capture=False):
        result = subprocess.run(
            ["docker", "compose", "--env-file", os.devnull, *files,
             "-p", project, *args],
            cwd=root, env=env, text=True, check=True, input=override,
            stdout=subprocess.PIPE if capture else None,
        )
        if capture:
            return result.stdout.strip()

    browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def request(path, form=None):
        data = urlencode(form).encode() if form is not None else None
        req = Request(origin + path, data, {"Origin": origin, "X-OpenBalancer": "console"})
        with browser.open(req, timeout=10) as response:
            return response.read().decode()

    try:
        for first_start in (True, False):
            mode = ["--no-build"] if image else ["--build"]
            if not first_start:
                mode = ["--no-build", "--force-recreate"]
            compose("up", "-d", *mode, "--wait", "--wait-timeout", "90")
            address = compose("port", "openbalancer", "8000", capture=True)
            assert address.startswith("127.0.0.1:")
            origin = "http://" + address
            assert "providers" in json.loads(request("/health"))
            if first_start:
                compose("exec", "-T", "openbalancer", "python", "-c", """
import os
from pathlib import Path
assert os.getuid() != 0
assert os.statvfs("/").f_flag & os.ST_RDONLY
assert Path("/state").stat().st_mode & 0o077 == 0
status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
assert int(status["NoNewPrivs"]) == 1 and int(status["CapEff"], 16) == 0
""")
                login = request("/dashboard")
                assets = re.findall('(?:src|href)="(/static/console/[^"]+)"', login)
                assert assets and all(request(asset) for asset in assets)
                account = {"email": "docker@example.org", "password": secrets.token_hex(16)}
                request("/register", account)
                request("/dashboard/provider-keys", {"groq_api_key": "synthetic-test-value"})
                key = json.loads(request("/dashboard/access", {}))["key"]
                assert key
            else:
                # The old cookie and the encrypted key must survive replacement.
                assert json.loads(request("/dashboard/access", {}))["key"] == key
                request("/logout", {})
                request("/login", account)
                assert json.loads(request("/dashboard/access", {}))["key"] == key
        assert "obk_" not in compose("logs", "--no-color", capture=True)
        print("Docker dashboard, login, session and API key persistence passed")
    finally:
        cleanup = [] if image else ["--rmi", "local"]
        compose("down", "--volumes", *cleanup)


if __name__ == "__main__":
    main()
