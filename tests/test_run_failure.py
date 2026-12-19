from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from auto_mas_core.host.core import Notify
from auto_mas_core.host.models_task import TaskItem, TaskScriptItem, TaskUserItem

from baah_adapter.config import BAAHConfig, BAAHUserConfig
from baah_adapter.expander import BAAHExpander

UPDATE = "检测到新版本，未开启游戏包体更新，请手动更新"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("lines", "tries", "first_message"),
    [
        (
            [f"2.5.16 - 03:00 - ERROR : 运行出错: {UPDATE}\n"],
            1,
            f"BAAH 运行出错：{UPDATE}",
        ),
        (
            ["2.5.16 - 03:00 - ERROR : 运行出错: 临时连接失败 token=secret\n"],
            2,
            "BAAH 运行出错",
        ),
        (
            [
                f"2.5.16 - 03:00 - INFO : 上一次运行出错: {UPDATE}\n",
                "2.5.16 - 03:01 - ERROR : 运行出错: 超时\n",
            ],
            2,
            "BAAH 运行出错",
        ),
    ],
)
async def test_failure_history_and_retry(
    monkeypatch, tmp_path, lines, tries, first_message
):
    root = TaskItem()
    await root.activate()
    sid = root.scripts.add(
        TaskScriptItem, payload={"info": {"script_id": str(uuid4())}}
    )
    await root.scripts.commit()
    script = root.scripts[sid]
    uid = script.users.add(
        TaskUserItem, payload={"info": {"user_id": str(uuid4()), "name": "测试"}}
    )
    await script.users.commit()
    exe = tmp_path / "BAAH.exe"
    exe.touch()
    config = BAAHConfig(Script={"BAAHPath": exe}, Run={"RunTimesLimit": 2})
    account = BAAHUserConfig()
    await config.activate()
    await account.activate()
    expander = BAAHExpander(script, config)
    run = expander.build_worker(script.users[uid], account)
    run._check_installation = AsyncMock(return_value="Pass")
    run._prepare_run = AsyncMock()
    run.wait_event = asyncio.Event()
    samples = iter((lines, ["2.5.16 - 03:02 - INFO : 所有任务结束\n"]))

    async def run_once():
        await run.check_log(next(samples), datetime.now().astimezone())

    run.run_once = AsyncMock(side_effect=run_once)
    run.kill_managed_process = AsyncMock()
    saved = AsyncMock()
    published = AsyncMock()
    expander.history = SimpleNamespace(
        begin_user_history_capture=Mock(), save_user_history=saved
    )
    monkeypatch.setattr(Notify, "push_statistics_report", published)

    await run.main_logic()
    await run.finish()

    assert run.run_once.await_count == tries
    assert run.run_complete == (tries == 2)
    run.kill_managed_process.assert_awaited_once()
    records = saved.await_args.args[0]
    assert records[0].status == "error"
    assert records[0].message == first_message
    payload = str(published.await_args.kwargs["payload"])
    if tries == 1:
        assert UPDATE in payload
    else:
        assert records[1].status == "success" and UPDATE not in payload
    assert "secret" not in payload
