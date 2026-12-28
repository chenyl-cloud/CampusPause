"""Create a reproducible application-only archive from an explicit list of assets."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

from campuspause.runtime import ROOT, load_network

MODULES = """
__init__ actions agent clock context drafts facts forms guard itinerary planning
preview protocol ranking remote runtime scale schedule service state storage transport weather web
""".split()
PUBLIC = """
run.py start.bat start.command config.example
web/index.html web/app.css web/app.js web/components.js web/icon.svg
models/energy/full.json models/energy/manifest.json results/v6/holdout.json
docs/USAGE.md docs/ARCHITECTURE.md
""".split()


def build(path):
    load_network()
    files = {s: s for s in [*PUBLIC, *(f"campuspause/{name}.py" for name in MODULES)]}
    files["README.md"] = "docs/USAGE.md"
    files.pop("docs/USAGE.md")
    files["README.en.md"] = "README.en.md"
    files["NOTICE.md"] = "NOTICE.md"
    assets = {}
    pins = json.loads((ROOT / "checks/pins64.json").read_bytes())
    for dst, name in files.items():
        src = ROOT / name
        if src.resolve() != src:
            raise ValueError("Symlinks cannot be bundled")
        b = src.read_bytes()
        if name in pins and hashlib.sha256(b).hexdigest() != pins[name]:
            raise ValueError("Frozen asset changed: " + name)
        if name == "start.bat":
            b = b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        if name == "NOTICE.md":
            b = (
                b.split("## 天气与对话".encode())[0]
                + (
                    "## 天气与对话\n\n[Weather by Open-Meteo](https://open-meteo.com/) · "
                    "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。"
                    "使用选定城市中心的逐时温度、天气代码和降水概率。情景值由本机生成。\n\n"
                    "聊天使用 [DeepSeek API](https://api-docs.deepseek.com/)，密钥由用户自行提供。\n"
                ).encode()
            )
        assets[dst] = b
    assets["SHA256SUMS.txt"] = "".join(
        f"{hashlib.sha256(b).hexdigest()}  {name}\n" for name, b in sorted(assets.items())
    ).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as out:
        for name, b in sorted(assets.items()):
            info = zipfile.ZipInfo("CampusPause/" + name, (2026, 12, 28, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100755 if name == "start.command" else 0o100644) << 16
            out.writestr(info, b, compress_type=zipfile.ZIP_DEFLATED)
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", default=ROOT / "dist" / "CampusPause-7.0.zip", type=Path)
    out = parser.parse_args().path
    print(build(out), out)
