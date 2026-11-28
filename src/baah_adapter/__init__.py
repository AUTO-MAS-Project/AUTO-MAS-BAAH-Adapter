"""BAAH 专项插件入口。"""

from auto_mas_core import PLUGIN_API_VERSION, Config

_registered = Config.ScriptConfig.entry_types.get("BAAHConfig")
if _registered is not None and _registered.__module__.startswith("app."):
    raise ImportError("当前 AUTO-MAS 仍内置 BAAH，请先更新至支持独立 BAAH 插件的宿主")

from .adapter import BAAHAdapter as PLUGIN  # noqa: E402 - 旧宿主缺少专项使用的新接口。

__all__ = ["PLUGIN", "PLUGIN_API_VERSION"]
