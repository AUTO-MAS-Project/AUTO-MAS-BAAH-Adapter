"""验证 BAAH 原生前端产物挂载与 wheel 分发。"""

import subprocess
from pathlib import Path
from shutil import copy2, copytree
from tempfile import TemporaryDirectory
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
            fallbackGroups=["Info", "Data"],
            mount=frontend.surface_mount(name=NAME, page="account"),
        ),
        DeclarativeBlockOut(groups=["Notify"]),
    ]


def test_wheel_contains_ui_assets(monkeypatch):
    from setuptools.build_meta import build_wheel

    with TemporaryDirectory() as directory:
        root = Path(directory)
        sources = root / "sources"
        sources.mkdir()
        for filename in ("pyproject.toml", "README.md", "LICENSE", "CHANGELOG.md"):
            copy2(SOURCE / filename, sources)
        copytree(SOURCE / "src" / NAME, sources / "src" / NAME)
        with monkeypatch.context() as patch:
            patch.chdir(sources)
            wheel = root / build_wheel(str(root))
        with ZipFile(wheel) as archive:
            names = set(archive.namelist())
            assert {
                f"{NAME}/ui/manifest.json",
                f"{NAME}/ui/account.js",
                f"{NAME}/ui/account.css",
            } <= names
            assert f"{NAME}/ui/account.html" not in names
