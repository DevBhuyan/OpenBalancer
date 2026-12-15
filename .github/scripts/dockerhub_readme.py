"""Publish the main README to Docker Hub without changing the repository copy."""

import json
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SHORT = "OpenAI-compatible LLM gateway with multi-provider routing, automatic failover and OpenTelemetry."
GITHUB = "https://github.com/DevBhuyan/OpenBalancer"
RAW = "https://raw.githubusercontent.com/DevBhuyan/OpenBalancer/main"


def render(readme, namespace):
    # Docker Hub does not resolve relative paths against the GitHub checkout.
    readme = re.sub(r'<img [^>]*alt="([^"]*)" src="([^"]+)"\s*/>', r'![\1](\2)', readme)
    readme = readme.replace("](docs/", f"]({RAW}/docs/")
    readme = readme.replace("](.github/", f"]({GITHUB}/blob/main/.github/")
    readme = readme.replace("](#", f"]({GITHUB}#")
    readme = readme.replace("**🐳", f"**[GitHub]({GITHUB})** · **🐳", 1)

    # Reuse the tested run command, including its volume and hardening flags.
    start = "### Run a published image without cloning"
    if start in readme and "### Publishing releases" in readme and "# Dashboard\n" in readme:
        before, rest = readme.split(start, 1)
        section, after = rest.split("### Publishing releases", 1)
        command = re.search(r"```bash\ndocker pull .*?```", section, re.S)
        if command:
            quickstart = section[command.start():].replace(
                "ghcr.io/devbhuyan/openbalancer:", f"{namespace}/openbalancer:"
            )
            readme = before + "### Publishing releases" + after
            readme = readme.replace("# Dashboard\n", "## Run on Linux AMD64\n\n" + quickstart + "# Dashboard\n", 1)

    if not readme.strip() or len(readme.encode()) > 25000 or len(SHORT.encode()) > 100:
        raise SystemExit("Check Docker Hub description lengths before syncing.")
    return {"description": SHORT, "full_description": readme.strip()}


def hub(path, method="GET", body=None, token=None):
    headers = {"Content-Type": "application/json", "Cache-Control": "no-cache"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body else None
    request = Request("https://hub.docker.com/v2/" + path, data, headers, method=method)
    try:
        with urlopen(request, timeout=20) as response:
            if method != "PATCH":
                return json.load(response)
    except HTTPError as exc:
        raise SystemExit(f"Docker Hub {method} failed (HTTP {exc.code}). Check repository permissions.") from None


def main():
    username = os.environ["DOCKERHUB_USERNAME"]
    secret = os.environ["DOCKERHUB_TOKEN"]
    if not username or not secret:
        raise SystemExit("Configure DOCKERHUB_USERNAME and DOCKERHUB_TOKEN.")
    repo = f"repositories/{username}/openbalancer/"
    public = hub(repo)
    desired = render(Path("README.md").read_text(encoding="utf-8"), public["namespace"])
    if all(public.get(k) == v for k, v in desired.items()):
        print("Docker Hub descriptions are already current.")
        return
    auth = hub("auth/token", "POST", {"identifier": username, "secret": secret})
    hub(repo, "PATCH", desired, auth["access_token"])
    for delay in (0, 3, 10, 20):
        time.sleep(delay)
        public = hub(repo)
        if all(public.get(k) == v for k, v in desired.items()):
            print("Verified short description and complete README through the public Docker Hub API.")
            return
    raise SystemExit("Docker Hub accepted the update but the public descriptions do not match.")


if __name__ == "__main__":
    main()
