"""托管运行与备份恢复保留原生配置归属。"""

import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from auto_mas_core import Config, ConfigCollection
from auto_mas_core.host.utils_common_config.restore import (
    RestoreContext,
    build_restore_service,
)

from baah_adapter.adapter import BAAHAdapter
from baah_adapter.auto_proxy import AutoProxyTask
from baah_adapter.config import BAAHConfig, BAAHUserConfig
from baah_adapter.tools.config_manager import read_json, write_json


@pytest.mark.asyncio
@pytest.mark.parametrize("managed", [True, False])
@pytest.mark.parametrize("outcome", ["success", "failure", "cancel"])
async def test_native_tasks_and_rotation_survive_managed_run(
    tmp_path, monkeypatch, managed, outcome
):
    monkeypatch.chdir(tmp_path)
    task = object.__new__(AutoProxyTask)
    task.wait_event = asyncio.Event()
    task.config_dir = tmp_path / "baah" / "BAAH_CONFIGS"
    task.user_config_path = task.config_dir / "native.json"
    task.software_config_path = (
        tmp_path / "baah" / "DATA" / "CONFIGS" / "software_config.json"
    )
    task.cur_user_uid = uuid4()
    task.if_manage_config = managed
    task.managed_backup = None
    task.emulator_adb_address = "127.0.0.1:5555"
    task._ensure_emulator_online = AsyncMock(return_value=True)
    task._close_log_collect = AsyncMock()
    native = {
        "HARD": [[[1, 1, -1]], [[2, 1, -1]]],
        "EVENT_QUEST_LEVEL": [[[9, -1]]],
        "CLOSE_BAAH_FINISH": False,
        "TASK_ORDER_GROUP": {
            "ACTIVATE_IND": 0,
            "ALL_PIPELINES": [
                {
                    "TASK_PIPELINE": [
                        "活动关卡",
                        "每日任务",
                        "邮件",
                        "活动关卡",
                        "普通关卡",
                    ],
                    "TASK_ONOFF": [True, True, True, True, True],
                }
            ],
        },
    }
    software = {"SAVE_LOG_TO_FILE": False, "unrelated": "keep"}
    write_json(task.user_config_path, native)
    write_json(task.software_config_path, software)

    async def launch():
        running = read_json(task.user_config_path)
        for key in ("HARD", "EVENT_QUEST_LEVEL", "TASK_ORDER_GROUP"):
            assert running[key] == native[key]
        assert running["CLOSE_BAAH_FINISH"] is managed
        assert read_json(task.software_config_path)["SAVE_LOG_TO_FILE"] is managed
        if outcome == "failure":
            raise RuntimeError("script failed")
        if outcome == "cancel":
            raise asyncio.CancelledError

    task._run_launched = launch
    if outcome == "success":
        await task.run_once()
    else:
        error = RuntimeError if outcome == "failure" else asyncio.CancelledError
        with pytest.raises(error):
            await task.run_once()

    assert read_json(task.user_config_path) == native
    assert read_json(task.software_config_path) == software


@pytest.mark.asyncio
async def test_restore_native_snapshot_uses_current_binding(tmp_path, monkeypatch):
    profile = tmp_path / "mas"
    profile.mkdir()
    monkeypatch.chdir(profile)
    install = tmp_path / "baah"
    install.mkdir()
    exe = install / "BAAH.exe"
    exe.touch()
    native = install / "BAAH_CONFIGS"
    native.mkdir()
    original = native / "original.json"
    current = native / "current.json"
    snapshot_contents = b'{"profile":"archive"}'
    original_edit = b'{"profile":"original edited after archive"}'
    current_contents = b'{"profile":"current before restore"}'
    original.write_bytes(snapshot_contents)
    current.write_bytes(current_contents)

    scripts = ConfigCollection.build([BAAHConfig])
    await scripts.activate()
    script_id = scripts.add(BAAHConfig, payload={"Script": {"BAAHPath": str(exe)}})
    await scripts.commit()
    script = scripts[script_id]
    user_id = script.users.add(
        BAAHUserConfig, payload={"Info": {"ConfigName": "original"}}
    )
    await script.users.commit()
    user = script.users[user_id]
    service = build_restore_service(
        RestoreContext(
            config=Config,
            script_config=script,
            script_id=str(script_id),
            user_id=str(user_id),
        ),
        list(BAAHAdapter.decl.restore_pools),
    )
    snapshot = await service.ensure("native")
    assert snapshot["created"]

    original.write_bytes(original_edit)
    user.info.config_name = "current"
    await user.commit()
    await service.restore("native", snapshot["time"])

    assert original.read_bytes() == original_edit
    assert current.read_bytes() == snapshot_contents
    assert user.info.config_name == "current"

    newest = (await service.list("native"))[0]["time"]
    assert newest != snapshot["time"]
    await service.restore("native", newest)
    assert current.read_bytes() == current_contents
