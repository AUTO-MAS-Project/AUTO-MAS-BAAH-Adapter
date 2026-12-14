"""内置 BAAH 账号跨版本读写及旧宿主回退的文件契约。"""

from uuid import uuid4

import pytest
from auto_mas_core import Config, ConfigCollection

from baah_adapter.config import BAAHConfig


@pytest.mark.asyncio
async def test_legacy_users_survive_save_reload_and_export():
    accounts = [uuid4(), uuid4()]
    users = {
        "order": [{"uid": str(uid), "type": "BAAHUserConfig"} for uid in accounts],
        "data": {
            str(uid): {
                "info": {"mode": "shared"},
                "Info": {
                    "Name": f"账号{index}",
                    "ConfigName": "共享文件",
                    "ActivityLineType": "Globle",
                },
                "Data": {"LastProxyDate": "2026-11-04T21:00:00Z", "ProxyTimes": 3},
                "Notify": {
                    "Enabled": True,
                    "IfSendMail": True,
                    "ToAddress": "baah@example.invalid",
                },
            }
            for index, uid in enumerate(accounts)
        },
    }
    script_id = uuid4()
    scripts = ConfigCollection.build(
        [BAAHConfig],
        payload={
            "order": [{"uid": str(script_id), "type": "BAAHConfig"}],
            "data": {str(script_id): {"Info": {"Name": "旧托管"}, "UserData": users}},
        },
    )
    await scripts.activate()
    script = scripts[script_id]
    assert script.info.name == "旧托管"
    assert list(script.users.keys()) == accounts
    first = script.users[accounts[0]]
    assert first.info.mode == "native"
    assert first.info.enabled and first.info.name == "账号0"
    assert first.info.config_path == str(
        Config.data_path / str(script_id) / str(accounts[0])
    )
    assert (
        first.info.config_name == "共享文件"
        and first.info.activity_line_type == "Globle"
    )
    assert (
        first.Data.ProxyTimes == 3 and first.notify.to_address == "baah@example.invalid"
    )
    assert first.Data.LastProxyDate.isoformat() == "2026-11-05T01:00:00+04:00"
    first.info.config_name = "另一份配置"
    await first.commit()

    assert (
        first.model_dump(context={"audience": "api"})["info"]["config_name"]
        == "另一份配置"
    )
    assert "users" in script.model_dump(context={"audience": "api"})
    document = scripts.model_dump(context={"audience": "persist"})
    stored = document["data"][str(script_id)]["UserData"]
    assert stored["order"] == users["order"]
    assert stored["data"][str(accounts[0])]["Info"]["ConfigName"] == "另一份配置"
    restored = ConfigCollection.build([BAAHConfig], payload=document)
    await restored.activate()
    assert restored[script_id].users[accounts[1]].info.config_name == "共享文件"
