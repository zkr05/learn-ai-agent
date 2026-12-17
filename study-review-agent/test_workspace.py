"""检查 FastAPI 如何提供 Vue 页面、静态资源和原版页面。"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api_server import HERE, mount_workspace


def check_workspace(dist: Path, *, built: bool) -> None:
    app = FastAPI()
    mount_workspace(app, dist)
    with TestClient(app) as client:
        legacy = client.get("/legacy")
        assert legacy.status_code == 200
        assert legacy.content == (HERE / "web" / "index.html").read_bytes()
        home = client.get("/")
        assert home.status_code == 200
        assert home.headers["content-type"].startswith("text/html")
        assert client.get("/assets/missing.js").status_code == 404
        assert client.get("/api_server.py").status_code == 404
        if built:
            assert home.content == (dist / "index.html").read_bytes()
            assert client.get("/assets/main.js").text == "console.log(1)"
            assert client.get("/assets/main.css").text == "body {}"
        else:
            assert home.content == legacy.content


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        dist = Path(tmp) / "dist"
        check_workspace(dist, built=False)
        dist.mkdir()
        (dist / "index.html").write_text("<script src=\"/assets/main.js\"></script>", encoding="utf-8")
        check_workspace(dist, built=False)
        assets = dist / "assets"
        assets.mkdir()
        (assets / "main.js").write_text("console.log(1)", encoding="utf-8")
        (assets / "main.css").write_text("body {}", encoding="utf-8")
        check_workspace(dist, built=True)
    print("✅ 首页、原版页面、静态资源和缺少构建产物时的回退均通过")
