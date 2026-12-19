"""BAAH 托管与账号配置，保留内置专项的字段名、默认值和账号索引。"""

from __future__ import annotations

from datetime import datetime, tzinfo
from pathlib import Path
from typing import Annotated, Any, Literal

from auto_mas_core import Config, Plugin, ScriptEntry, TagItem, UserEntry, ui_visibility
from auto_mas_core.host.config import (
    ConfigCollection,
    ConfigGroup,
    DeclarativeBlock,
    ExportContext,
    HostBlock,
    NodeState,
    PluginBlock,
    UiHintsMap,
    UiVisibility,
    Virtual,
    collection,
    encrypted,
    legacy,
    ui,
    virtual_field,
)
from auto_mas_core.host.config_hints import LegacyMarker
from auto_mas_core.host.config_types import (
    STANDARD_BLOCKED_DIRS,
    WindowsNameString,
    path_policy,
)
from auto_mas_core.host.models_config_queue import Webhook
from auto_mas_core.host.models_config_shared import (
    AccountRunFields,
    none_as,
)
from auto_mas_core.host.utils import UTC4
from pydantic import (
    Field,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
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
    remained_day = config.info.remained_day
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
    notes = config.info.notes
    return {
        "text": f"备注：{notes}" if len(notes) <= 20 else f"备注：{notes[:20]}...",
        "color": "default",
    }


class BAAHUserConfig(UserEntry):
    "BAAH 账号配置"

    ui_blocks = (
        HostBlock("config_restore"),
        PluginBlock("account", fallback_groups=("info", "Data")),
        DeclarativeBlock(("notify",)),
    )

    class DataFields(AccountRunFields): ...

    Data: DataFields = Field(default_factory=DataFields)

    @model_validator(mode="before")
    @classmethod
    def _prepare_input(cls, value):
        """旧版同时保存了基类默认值和专项设置，读取专项实际使用的值。"""
        if isinstance(value, dict) and ("Info" in value or "Notify" in value):
            value = dict(value)
            if isinstance(value.get("Info"), dict) and isinstance(
                value.get("info"), dict
            ):
                metadata = dict(value["info"])
                # 旧基类写入的 shared 默认值并不对应 BAAH 的原生配置。
                metadata.pop("mode", None)
                if "IfQuickConfig" in value["Info"]:
                    metadata.pop("if_quick_config", None)
                value["info"] = metadata
            if "Notify" in value:
                value.pop("notify", None)
        return super()._prepare_input(value)

    async def _activate_from_payload(self, payload, *, regenerate_uuids=False):
        await super()._activate_from_payload(
            type(self)._prepare_input(payload), regenerate_uuids=regenerate_uuids
        )

    class InfoFields(UserEntry.Info):
        config_path: Virtual[str] = None
        name: Annotated[WindowsNameString, legacy(group="Info", name="Name")] = Field(
            default_factory=lambda: "新账号", description="账号名称"
        )
        notes: Annotated[
            str, legacy(group="Info", name="Notes"), ui(widget="textarea")
        ] = Field(default_factory=lambda: "无", description="备注")
        remained_day: Annotated[
            int,
            Field(ge=-1, le=9999),
            none_as(-1),
            legacy(group="Info", name="RemainedDay"),
        ] = Field(default_factory=lambda: -1, description="剩余天数")
        enabled: Annotated[bool, legacy(group="Info", name="Status")] = Field(
            default_factory=lambda: True, description="是否启用"
        )
        activity_line_type: Annotated[
            Literal["JP", "Globle", "CN"], legacy(group="Info", name="ActivityLineType")
        ] = Field(
            default="CN",
            description="仅用于 MAS 活动日历提醒的服务器，不参与 BAAH 扫荡或任务编排",
        )
        config_name: Annotated[str, legacy(group="Info", name="ConfigName")] = Field(
            default_factory=lambda: "",
            description="默认使用的 BAAH 配置文件名（BAAH_CONFIGS 目录下的文件名，不含 .json 后缀）",
        )
        if_quick_config: Annotated[
            bool,
            legacy(group="Info", name="IfQuickConfig"),
            ui(visibility=UiVisibility.HIDE),
        ] = Field(
            default_factory=lambda: True,
            description="兼容字段；BAAH 运行不消费此开关，运行期写入仅由配置托管开关决定",
        )
        mode: Annotated[Literal["native"], ui(visibility=UiVisibility.HIDE)] = "native"

    info: InfoFields = Field(default_factory=InfoFields)

    class NotifyFields(UserEntry.Notify):
        if_send_statistic: Annotated[
            bool,
            legacy(group="Notify", name="IfSendStatistic"),
            ui(visibility=lambda entry: entry._notify_visibility()),
        ] = Field(default_factory=lambda: False, description="是否发送统计信息")

    notify: NotifyFields = Field(default_factory=NotifyFields)
    custom_webhooks: Annotated[
        ConfigCollection[Webhook], legacy(group="", name="Notify_CustomWebhooks")
    ] = collection(Webhook)

    @virtual_field("info.config_path")
    def plugin_config_path(self):
        users = self.parent
        script = users.parent if users is not None else None
        return str(Config.data_path / str(script.uid) / str(self.uid)) if script else ""

    @virtual_field("ui.hints")
    def _get_ui_hints(self) -> UiHintsMap:
        hints = super()._get_ui_hints()
        for hint in hints["Data"]:
            hint["editable"] = False
        return hints

    def getTags(self) -> list[dict[str, str]]:
        """生成账号在托管列表和编辑页使用的任务、剩余天数与备注标签。"""
        tags = [_tag_proxy(self, "任务"), _tag_remained_days(self), _tag_notes(self)]
        return tags

    @virtual_field("info.tags")
    def compute_tags(self) -> list[TagItem]:
        try:
            return [TagItem(**item) for item in self.getTags()]
        except Exception as exc:
            return [TagItem(text=str(exc), color="red")]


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

        failure_replay_enabled: Annotated[bool, ui(span=8)] = Field(
            default=False, description="OBS 失败回放"
        )

    Run: RunFields = Field(default_factory=RunFields)

    @ui_visibility("Run.failure_replay_enabled")
    def _failure_replay_visibility(self) -> UiVisibility:
        return (
            UiVisibility.SHOW
            if Plugin.services.get("obs.save_replay") is not None
            else UiVisibility.HIDE
        )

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
            # 内置版仍从 UserData 下的旧字段读取。只转换磁盘和导出副本，
            # 不在运行模型或 API 上维护两套值。
            for user in document["UserData"]["data"].values():
                for group, model, old_group in (
                    ("info", BAAHUserConfig.InfoFields, "Info"),
                    ("notify", BAAHUserConfig.NotifyFields, "Notify"),
                ):
                    values = user.get(group, {})
                    for name, field in model.model_fields.items():
                        if name not in values:
                            continue
                        for marker in field.metadata:
                            if (
                                isinstance(marker, LegacyMarker)
                                and marker.group == old_group
                                and marker.convert is None
                            ):
                                user.setdefault(old_group, {})[marker.name] = (
                                    values.pop(name)
                                )
                                break
                    if not values:
                        user.pop(group, None)
                if "custom_webhooks" in user:
                    user["Notify_CustomWebhooks"] = user.pop("custom_webhooks")
        return document
