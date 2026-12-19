"""验证 BAAH 原生前端产物挂载与 wheel 分发。"""

import json
import os
import re
import subprocess
from email.parser import BytesParser
from pathlib import Path
from shutil import copy2, copytree
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest
from app.api import plugin_router
from app.api._config_editors import config_editor_context
from app.config import ConfigCollection, config_manager
from app.core import Config, Plugin
from app.models.config import PluginRecord, PluginRegistryCollection
from app.models.schema import DeclarativeBlockOut, HostBlockOut, PluginBlockOut
from app.plugin.calls import CallGate
from app.plugin.frontend import MountedFrontend
from app.plugin.http import HttpRegistry
from app.plugin.types import PluginState
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

import baah_adapter
from baah_adapter.adapter import BAAHAdapter
from baah_adapter.config import BAAHConfig

NAME = "baah_adapter"
SOURCE = Path(__file__).resolve().parents[1]
PACKAGE = Path(baah_adapter.__file__).resolve().parent
UI = PACKAGE / "ui"


def test_panel_javascript():
    for path in sorted(UI.glob("*.js")):
        subprocess.run(["node", "--check", str(path)], check=True)


@pytest.mark.asyncio
async def test_native_account_panel_and_editor_blocks(monkeypatch):
    scripts = ConfigCollection.build([BAAHConfig])
    registry = PluginRegistryCollection.build()
    await scripts.activate()
    await registry.activate()
    record_id = registry.add(
        PluginRecord,
        payload={"info": {"plugin_name": NAME, "state": PluginState.ENABLED}},
    )
    await registry.commit()
    adapter = BAAHAdapter()
    record = registry[record_id]
    record._plugin_cls = BAAHAdapter
    record._plugin = adapter
    monkeypatch.setattr(Config, "ScriptConfig", scripts)
    monkeypatch.setitem(config_manager._collections, "ScriptConfig", scripts)
    monkeypatch.setattr(Config, "plugin_registry", registry)
    monkeypatch.setattr(Plugin, "script_types", {record.uid: BAAHAdapter.decl})

    gate = CallGate()
    monkeypatch.setitem(Plugin._calls, record.uid, gate)
    frontend = MountedFrontend.load(
        PACKAGE, NAME, "BAAH", None, gate, block_pages={"account"}
    )
    assert frontend is not None
    assert frontend.diagnostics == []
    assert frontend.block_pages == {"account"}

    page_info = frontend.pages["account"]["web"]
    assert page_info.panelApi == 2
    assert page_info.entry == "account.js"
    assert page_info.styles == ["account.css"]

    app = FastAPI()
    app.include_router(plugin_router)
    http = HttpRegistry()
    monkeypatch.setattr(Plugin, "http", http)
    http.bind_app(app)
    http.mount(NAME, [], router=BAAHAdapter.api_router, frontend=frontend, gate=gate)

    root = f"/api/plugin/{NAME}/ui/{frontend.revision}"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        js_resp = await client.get(f"{root}/account.js")
        assert js_resp.status_code == 200
        assert js_resp.headers["Content-Type"].startswith("text/javascript")
        assert "__AUTO_MAS_PLUGIN_MODULE__" in js_resp.text
        assert "__AUTO_MAS_HOST__" in js_resp.text

        css_resp = await client.get(f"{root}/account.css")
        assert css_resp.status_code == 200
        assert css_resp.headers["Content-Type"].startswith("text/css")

        assert (await client.get(f"{root}/account.html")).status_code == 404

    script_uid, _ = await Config.add_script("BAAH")
    _, user = await Config.add_user(str(script_uid))
    ui = config_editor_context(user)
    assert ui.blocks == [
        HostBlockOut(name="config_restore"),
        PluginBlockOut(
            pageId="account",
            fallbackGroups=["info", "Data"],
            mount=frontend.surface_mount(name=NAME, page="account"),
        ),
        DeclarativeBlockOut(groups=["notify"]),
    ]


def _check_market_metadata(archive):
    [path] = [p for p in archive.namelist() if p.endswith(".dist-info/METADATA")]
    info = BytesParser().parsebytes(archive.read(path))
    for item in info.get_all("Project-URL", []):
        _, url = item.split(",", 1)
        parsed = urlsplit(url.strip())
        assert parsed.scheme in {"https", "http"} and parsed.netloc
    body = info.get_payload(decode=True).decode("utf-8")
    match = re.match(r"^\s*<!--\s*auto-mas:i18n\s+(.*?)\s*-->", body, re.DOTALL)
    assert match, "wheel 缺少插件市场多语言展示声明"
    display = json.loads(match[1])
    for locale in ("zh_CN", "en", "ja"):
        for field in ("display_name_i18n", "description_i18n"):
            value = display[field].get(locale)
            assert isinstance(value, str) and value.strip(), (field, locale)
        tags = display["tags_i18n"].get(locale)
        assert (
            isinstance(tags, list)
            and tags
            and all(isinstance(tag, str) and tag.strip() for tag in tags)
        ), locale


def test_wheel_contains_ui_assets(monkeypatch, tmp_path):
    if os.environ.get("GITHUB_ACTIONS") == "true":
        [wheel] = (SOURCE / "dist").glob("*.whl")
        assert not PACKAGE.is_relative_to(SOURCE / "src")
    else:
        from setuptools.build_meta import build_wheel

        root = tmp_path
        sources = root / "sources"
        sources.mkdir()
        for filename in ("pyproject.toml", "README.md", "LICENSE", "CHANGELOG.md"):
            copy2(SOURCE / filename, sources)
        copytree(SOURCE / "src" / NAME, sources / "src" / NAME)
        with monkeypatch.context() as patch:
            patch.chdir(sources)
            wheel = root / build_wheel(str(root))
    with ZipFile(wheel) as archive:
        _check_market_metadata(archive)
        names = set(archive.namelist())
        assert {
            f"{NAME}/ui/manifest.json",
            f"{NAME}/ui/account.js",
            f"{NAME}/ui/account.css",
        } <= names
        assert f"{NAME}/ui/account.html" not in names
