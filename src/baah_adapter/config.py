"""BAAH 托管与账号配置，保留内置专项的字段名、默认值和账号索引。"""

from __future__ import annotations

import json
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal

from auto_mas_core import Config, ScriptEntry, UserEntry
from auto_mas_core.host.config import (
    ConfigCollection,
    ConfigGroup,
    DeclarativeBlock,
    ExportContext,
    HostBlock,
    NodeState,
    PluginBlock,
    UiHintsMap,
    Virtual,
    collection,
    encrypted,
    ui,
    virtual_field,
)
from auto_mas_core.host.config_types import STANDARD_BLOCKED_DIRS, path_policy
from auto_mas_core.host.models_config_queue import Webhook
from auto_mas_core.host.models_config_shared import (
    AccountNameFields,
    AccountNotifyFields,
    AccountRunFields,
    none_as,
)
from auto_mas_core.host.utils import UTC4
from pydantic import (
    Field,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    model_serializer,
)

BAAHInstallPath = Annotated[
    Path | None,
    path_policy(kind="file", extensions=(".exe",), blocked_dirs=STANDARD_BLOCKED_DIRS),
]


def _tag_proxy(config: Any, label: str = "日常", tz: tzinfo = UTC4) -> dict[str, str]:
    if (
        config.Data.LastProxyDate.astimezone(tz).date() == datetime.now(tz=tz).date()
        and config.Data.ProxyTimes > 0
    ):
        return {"text": f"{label}：已代理{config.Data.ProxyTimes}次", "color": "green"}
    return {"text": f"{label}：未代理", "color": "orange"}


def _tag_remained_days(config: Any) -> dict[str, str]:
    remained_day = config.Info.RemainedDay
    if remained_day == -1:
        tag_color = "default"
    elif remained_day == 0:
        tag_color = "red"
    elif remained_day <= 3:
        tag_color = "orange"
    elif remained_day <= 7:
        tag_color = "yellow"
    elif remained_day <= 30:
        tag_color = "blue"
    else:
        tag_color = "green"
    return {
        "text": (
            f"剩余天数：{remained_day}天" if remained_day >= 0 else "剩余天数：无期限"
        ),
        "color": tag_color,
    }


def _tag_notes(config: Any) -> dict[str, str]:
    notes = config.Info.Notes
    return {
        "text": f"备注：{notes}" if len(notes) <= 20 else f"备注：{notes[:20]}...",
        "color": "default",
    }


class BAAHUserConfig(UserEntry):
    "BAAH 账号配置"

    ui_auto_save: ClassVar[bool] = True
    ui_blocks = (
        HostBlock("config_restore"),
        PluginBlock("account", fallback_groups=("Info", "Data")),
        DeclarativeBlock(("Notify",)),
    )

    class DataFields(AccountRunFields): ...

    Data: DataFields = Field(default_factory=DataFields)

    class InfoFields(AccountNameFields):
        ActivityLineType: Literal["JP", "Globle", "CN"] = Field(
            default="CN",
            description="仅用于 MAS 活动日历提醒的服务器，不参与 BAAH 扫荡或任务编排",
        )

        ConfigName: str = Field(
            default_factory=lambda: "",
            description="默认使用的 BAAH 配置文件名（BAAH_CONFIGS 目录下的文件名，不含 .json 后缀）",
        )

        IfQuickConfig: bool = Field(
            default_factory=lambda: True,
            description="兼容字段；BAAH 运行不消费此开关，运行期写入仅由配置托管开关决定",
        )

    Info: InfoFields = Field(default_factory=InfoFields)

    class NotifyFields(AccountNotifyFields):
        ServerChanKey: Annotated[str, ui(secret=True)] = Field(
            default="", description="Server 酱密钥"
        )

    Notify: NotifyFields = Field(default_factory=NotifyFields)
    Notify_CustomWebhooks: ConfigCollection[Webhook] = collection(Webhook)

    class Metadata(UserEntry.Info):
        name: Virtual[str] = None
        enabled: Virtual[bool] = None
        config_path: Virtual[str] = None

    info: Metadata = Field(default_factory=Metadata)

    @virtual_field("info.name")
    def plugin_name(self):
        return self.Info.Name

    @virtual_field("info.enabled")
    def plugin_enabled(self):
        return self.Info.Status

    @virtual_field("info.config_path")
    def plugin_config_path(self):
        users = self.parent
        script = users.parent if users is not None else None
        return str(Config.data_path / str(script.uid) / str(self.uid)) if script else ""

    @virtual_field("ui.hints")
    def _get_ui_hints(self) -> UiHintsMap:
        hints = super()._get_ui_hints()
        hints["Info"] = [
            hint for hint in hints["Info"] if hint["field"] != "IfQuickConfig"
        ]
        for hint in hints["Data"]:
            hint["editable"] = False
        notify = self.Notify
        controls = {
            "ToAddress": notify.IfSendMail,
            "ServerChanKey": notify.IfServerChan,
        }
        hints["Notify"] = [
            hint for hint in hints["Notify"] if controls.get(hint["field"], True)
        ]
        for hint in hints["Notify"]:
            hint.pop("description", None)
            if hint["field"] != "Enabled" and not notify.Enabled:
                hint["editable"] = False
        return hints

    def getTags(self) -> str:
        """生成账号在托管列表和编辑页使用的任务、剩余天数与备注标签。"""
        tags = [_tag_proxy(self, "任务"), _tag_remained_days(self), _tag_notes(self)]
        return json.dumps(tags, ensure_ascii=False)

    @virtual_field("Info.Tag")
    def compute_Info_Tag(self):
        try:
            return self.getTags()
        except Exception as exc:
            return str(exc)


class BAAHConfig(ScriptEntry):
    "BAAH 配置"

    class UpdateFields(ConfigGroup):
        TakeoverEnabled: bool = Field(
            default=False,
            description="运行前由 MAS 下载校验并安装 BAAH 官方更新包，普通下载失败后沿用当前安装",
        )
        Channel: Literal["stable", "beta"] = Field(
            default="stable", description="BAAH 更新通道"
        )
        MirrorChyanCDK: Annotated[str, encrypted()] = Field(
            default="",
            description="BAAH Mirror 酱 CDK，留空使用全局 CDK，无 CDK 使用 GitHub",
        )

    Update: UpdateFields = Field(default_factory=UpdateFields)

    ui_auto_save: ClassVar[bool] = True
    ui_blocks = (
        DeclarativeBlock(("Info",)),
        HostBlock("game_binding"),
        DeclarativeBlock(("Script", "Run", "Update")),
    )

    class InfoFields(ConfigGroup):
        Name: str = Field(
            default_factory=lambda: "新 BAAH 托管", description="托管名称"
        )

    Info: InfoFields = Field(default_factory=InfoFields)

    class RunFields(ConfigGroup):
        HardTimeLimit: Annotated[int, Field(ge=1, le=9999), none_as(1)] = Field(
            default_factory=lambda: 120,
            description="单账号运行总时限（分钟），包含等待和全部重试",
        )

        RunTimeLimit: Annotated[int, Field(ge=1, le=9999), none_as(1)] = Field(
            default_factory=lambda: 60,
            description="运行时间限制（分钟）",
        )

        RunTimesLimit: Annotated[int, Field(ge=1, le=9999), none_as(1)] = Field(
            default_factory=lambda: 2, description="运行次数限制"
        )

    Run: RunFields = Field(default_factory=RunFields)

    class ScriptFields(ConfigGroup):
        BAAHPath: BAAHInstallPath = Field(
            default_factory=lambda: None,
            description="BAAH 主程序路径；程序目录、配置目录与日志目录都从它派生",
        )

        IfManageConfig: bool = Field(
            default_factory=lambda: True,
            description="是否由本软件托管运行所需的关键配置项",
        )

        PushLogEnabled: bool = Field(
            default_factory=lambda: True,
            description="是否在任务报告中展示 BAAH 的任务节点详情",
        )

    Script: ScriptFields = Field(default_factory=ScriptFields)
    users: ConfigCollection[BAAHUserConfig] = collection(BAAHUserConfig)

    class Metadata(ScriptEntry.Info):
        name: Virtual[str] = None

    info: Metadata = Field(default_factory=Metadata)

    @virtual_field("info.name")
    def plugin_name(self):
        return self.Info.Name

    @virtual_field("ui.hints")
    def _get_ui_hints(self) -> UiHintsMap:
        hints = super()._get_ui_hints()
        for hint in hints["Info"]:
            hint.pop("description", None)
        for hint in hints["Update"]:
            if hint["field"] == "Channel":
                hint.pop("description", None)
            if hint["field"] == "MirrorChyanCDK" and not self.Update.TakeoverEnabled:
                hint["editable"] = False
        return hints

    @classmethod
    def normalize_payload(cls, document: dict[str, Any]) -> dict[str, Any]:
        """接手内置托管的账号集合与旧版子集合索引。"""
        data = dict(document)
        if "UserData" in data:
            data.setdefault("users", data.pop("UserData"))
        sub = data.get("SubConfigsInfo")
        if isinstance(sub, dict) and "UserData" in sub:
            sub = dict(sub)
            sub.setdefault("users", sub.pop("UserData"))
            data["SubConfigsInfo"] = sub
        return data

    async def _activate_from_payload(self, payload, *, regenerate_uuids=False):
        await super()._activate_from_payload(
            self.normalize_payload(payload), regenerate_uuids=regenerate_uuids
        )

    @model_serializer(mode="wrap")
    def _serialize(
        self, handler: SerializerFunctionWrapHandler, info: SerializationInfo
    ):
        document = super()._serialize(handler, info)
        if (
            info.mode == "json"
            and ExportContext.from_dump(info.context).audience in ("persist", "export")
            and self.activation_state == NodeState.ACTIVE
        ):
            # 旧宿主仍按 UserData 加载账号；只在框架已经展开集合后写回旧键。
            document["UserData"] = document.pop("users")
        return document
