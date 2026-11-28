"""收尾回读只交付真实胜出的具名规则，不从通知正文反推原因。"""

import asyncio
import threading
import uuid
from unittest.mock import AsyncMock

import pytest
from auto_mas_core.host.core import Notify
from auto_mas_core.host.models_task import TaskItem, TaskScriptItem, TaskUserItem
from auto_mas_core.host.task_run_flow import observe_run

from baah_adapter.config import BAAHConfig, BAAHUserConfig
from baah_adapter.expander import BAAHExpander


@pytest.mark.asyncio
async def test_report_delivers_only_named_source_matches_once(tmp_path, monkeypatch):
    root = TaskItem()
    await root.activate()
    sid = root.scripts.add(
        TaskScriptItem,
        payload={"info": {"script_id": str(uuid.uuid4()), "name": "BAAH"}},
    )
    await root.scripts.commit()
    script = root.scripts[sid]
    uid = script.users.add(
        TaskUserItem, payload={"info": {"user_id": str(uuid.uuid4()), "name": "User"}}
    )
    await script.users.commit()
    user = script.users[uid]

    exe = tmp_path / "BAAH.exe"
    exe.touch()
    config, account = BAAHConfig(Script={"BAAHPath": exe}), BAAHUserConfig()
    await config.activate()
    await account.activate()
    expander = BAAHExpander(script, config)
    proxy = expander.build_worker(user, account)
    lines = (
        "运行出错: 任务InCafe执行前条件不成立或超时\n任务Test执行前条件不成立或超时\n"
    )
    key, node = "baah.task_not_ready", "⏭ 跳过: Test"
    path = tmp_path / "current.log"
    path.touch()
    proxy._prepare_log_details(path, enabled=True, rotated_name=None)
    path.write_text(lines, encoding="utf-8")

    seen = []
    with observe_run(
        lambda owner, p: seen.append(
            (owner, p.stage, p.state, p.key, threading.get_ident())
        )
    ):
        await asyncio.gather(proxy._close_log_details(), proxy._close_log_details())
    assert seen == [(proxy, "special", "matched", key, threading.get_ident())]
    assert node in [entry.text for entry in proxy.push_log]

    expander._installation_ready = True
    expander.begin_time = "2026-11-01 12:00:00"
    published = AsyncMock()
    monkeypatch.setattr(Notify, "push_proxy_result", published)
    await user.set_state(status="异常")
    await expander.finish()
    report = published.await_args.kwargs["report"]
    assert report.completed_count == 0 and report.uncompleted_count == 1
    assert node in report.result and node in script.log
