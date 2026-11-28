from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from auto_mas_core.host.models_task import TaskItem, TaskScriptItem, TaskUserItem

from baah_adapter.config import BAAHConfig, BAAHUserConfig
from baah_adapter.expander import BAAHExpander


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("selection", "expected"),
    [
        (["off", "expired", "active", "unlimited"], ["unlimited", "active"]),
        (["expired", "unlimited"], ["unlimited"]),
        (["off", "expired"], []),
    ],
)
async def test_prepare_keeps_only_selected_runnable_accounts(
    selection, expected, monkeypatch
):
    root = TaskItem()
    await root.activate()
    config = BAAHConfig()
    await config.activate()
    sid = root.scripts.add(
        TaskScriptItem, payload={"info": {"script_id": str(config.uid)}}
    )
    await root.scripts.commit()
    script = root.scripts[sid]
    runtime_ids = {}
    for name, enabled, days in [
        ("off", False, -1),
        ("expired", True, 0),
        ("active", True, 2),
        ("unlimited", True, -1),
    ]:
        uid = config.users.add(
            BAAHUserConfig,
            payload={"Info": {"Name": name, "Status": enabled, "RemainedDay": days}},
        )
        if name in selection:
            runtime_ids[name] = script.users.add(
                TaskUserItem,
                payload={
                    "info": {
                        "user_id": str(uid),
                        "name": name,
                        "params": {"config_uid": str(uid)},
                    }
                },
            )
    await config.users.commit()
    await script.users.commit()
    # 任务排队期间用户调整了托管中的账号顺序。
    config.users.set_order(list(reversed(list(config.users.keys()))))
    await config.users.commit()
    expander = BAAHExpander(script, config)
    install = AsyncMock()
    monkeypatch.setattr(expander, "_prepare_script_update", install)
    await expander.prepare()
    assert list(script.users.keys()) == [runtime_ids[name] for name in expected]
    assert all(
        user.info.params["config_uid"] == user.info.user_id
        for user in script.users.values()
    )
    install.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancel_preserves_last_account_state_after_cleanup(tmp_path, monkeypatch):
    exe = tmp_path / "BAAH.exe"
    exe.touch()
    config = BAAHConfig(Script={"BAAHPath": exe})
    await config.activate()
    root = TaskItem()
    await root.activate()
    sid = root.scripts.add(
        TaskScriptItem, payload={"info": {"script_id": str(config.uid)}}
    )
    await root.scripts.commit()
    script = root.scripts[sid]
    uid = script.users.add(
        TaskUserItem, payload={"info": {"user_id": str(uuid4()), "status": "运行"}}
    )
    await script.users.commit()
    user = script.users[uid]
    account = BAAHUserConfig()
    await account.activate()
    worker = BAAHExpander(script, config).build_worker(user, account)
    finish = AsyncMock()
    monkeypatch.setattr(worker, "finish", finish)
    worker._entered = True
    worker.cancelled = True
    await root.set_state(status="cancelled")
    await worker.final_task()
    finish.assert_awaited_once()
    assert user.status == "运行" and root.info.status == "cancelled"
