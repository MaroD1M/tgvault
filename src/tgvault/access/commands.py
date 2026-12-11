"""管理员 bot 命令解析与执行（/allow /deny /pending /rules /mode）。

这里只包含纯逻辑：不依赖 aiogram，不直接发送消息，便于单元测试。
bot_ingest 负责鉴权、调用本模块并把 ``CommandResult.text`` 发回私聊。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from tgvault.access import pending as pending_mod
from tgvault.ingest.link_parser import parse as parse_link

APPROVE_PREFIX = "approve:"
DENY_PREFIX = "deny:"

_MAX_ITEMS = 20
_MAX_TITLE = 40
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,64}$")


@dataclass(slots=True)
class AdminCommand:
    action: str
    arg: str | None = None


@dataclass(slots=True)
class CommandResult:
    action: str
    ok: bool
    text: str
    pending_id: int | None = None
    rule_id: int | None = None
    mode: str | None = None


def parse_admin_command(text: str) -> AdminCommand | None:
    text = text.strip()
    if not text.startswith("/"):
        return None
    parts = text[1:].split(maxsplit=1)
    name = parts[0].split("@", 1)[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else None
    if name in ("allow", "deny", "mode", "pending", "rules"):
        return AdminCommand(action=name, arg=arg)
    return None


def parse_approval_callback(data: str) -> tuple[str, int] | None:
    """解析 ``approve:<id>`` / ``deny:<id>`` 内联回调。"""
    action, sep, raw = (data or "").partition(":")
    if not sep or action not in ("approve", "deny"):
        return None
    try:
        pending_id = int(raw)
    except (TypeError, ValueError):
        return None
    if pending_id <= 0:
        return None
    return action, pending_id


def resolve_target(arg: str) -> tuple[str, int | None, str | None]:
    """把 '@user' / 'chat_id' / 't.me 链接' 解析为 (kind, tg_id, username)。"""
    if arg.startswith("@"):
        return "user", None, arg[1:]
    if arg.startswith("http") or arg.startswith("t.me"):
        t = parse_link(arg if arg.startswith("http") else f"https://{arg}")
        if t.kind == "public" and t.user:
            return "channel", None, t.user
    try:
        return "chat", int(arg), None
    except ValueError:
        return "user", None, arg


def _t(lang: str, zh: str, en: str) -> str:
    return zh if lang == "zh" else en


def _rule_kind(kind: str, tg_id: int | None) -> str:
    """把 ``resolve_target`` 的通用 chat 类型细化为入库判定使用的类型。"""
    if kind != "chat" or tg_id is None:
        return kind
    if tg_id >= 0:
        return "user"
    if str(tg_id).startswith("-100"):
        return "channel"
    return "group"


def _describe(kind: str, tg_id: int | None, username: str | None, title: str | None) -> str:
    if tg_id is not None:
        label = f"{kind}:{tg_id}"
    elif username:
        label = f"{kind}:@{username}"
    else:
        label = kind
    if title:
        text = title if len(title) <= _MAX_TITLE else title[: _MAX_TITLE - 1] + "…"
        label += f" ({text})"
    return label


def _label(kind: str, tg_id: int | None, username: str | None) -> str:
    if username:
        return f"@{username}"
    if tg_id is not None:
        return str(tg_id)
    return kind


def _apply_rule(action: str, arg: str, *, actor: str | None, lang: str) -> CommandResult:
    try:
        kind, tg_id, username = resolve_target(arg)
    except (TypeError, ValueError):
        return CommandResult(
            action,
            False,
            _t(lang, f"参数无效。用法：/{action} <@user|chat_id|t.me链接>",
               f"Invalid argument. Usage: /{action} <@user|chat_id|t.me link>"),
        )
    kind = _rule_kind(kind, tg_id)
    if tg_id is None and (not username or not _USERNAME_RE.match(username)):
        return CommandResult(
            action,
            False,
            _t(lang, f"参数无效。用法：/{action} <@user|chat_id|t.me链接>",
               f"Invalid argument. Usage: /{action} <@user|chat_id|t.me link>"),
        )
    rule_id = pending_mod.add_rule(kind, tg_id, action, username=username, actor=actor)
    label = _label(kind, tg_id, username)
    if action == "allow":
        text = _t(lang, f"已允许 {label}。", f"Allowed {label}.")
    else:
        text = _t(lang, f"已拒绝 {label}。", f"Denied {label}.")
    return CommandResult(action, True, text, rule_id=rule_id)


def _pending_summary(lang: str) -> CommandResult:
    rows = pending_mod.list_pending(limit=_MAX_ITEMS)
    if not rows:
        return CommandResult(
            "pending", True, _t(lang, "暂无待审批。", "No pending requests.")
        )
    lines = [_t(lang, "待审批：", "Pending:")]
    for row in rows:
        lines.append(f"#{row.id} {_describe(row.kind, row.tg_id, row.username, row.title)}")
    return CommandResult("pending", True, "\n".join(lines))


def _rules_summary(lang: str) -> CommandResult:
    rows = pending_mod.list_rules()[:_MAX_ITEMS]
    if not rows:
        return CommandResult("rules", True, _t(lang, "暂无规则。", "No rules."))
    lines = [_t(lang, "规则：", "Rules:")]
    for row in rows:
        lines.append(
            f"#{row.id} {row.action} {_describe(row.kind, row.tg_id, row.username, row.title)}"
        )
    return CommandResult("rules", True, "\n".join(lines))


def _set_mode(mode: str | None, *, actor: str | None, lang: str) -> CommandResult:
    from tgvault.settings.service import ACCESS_MODES, get_settings_service

    if mode not in ACCESS_MODES:
        return CommandResult(
            "mode", False,
            _t(lang, "用法：/mode personal|allowlist|open",
               "Usage: /mode personal|allowlist|open"),
        )
    get_settings_service().set_access_mode(mode)
    pending_mod.audit("access.mode", actor=actor, detail=mode)
    return CommandResult(
        "mode", True,
        _t(lang, f"访问模式已设为 {mode}。", f"Access mode set to {mode}."),
        mode=mode,
    )


def execute_admin_command(
    text: str,
    *,
    actor: str | int | None = None,
    is_admin: bool = True,
    lang: str | None = None,
) -> CommandResult | None:
    """执行一条管理员命令；未识别命令返回 None。

    ``is_admin=False`` 时只返回拒绝结果，不产生任何规则/设置写入。
    """
    command = parse_admin_command(text)
    if command is None:
        return None

    if lang is None:
        from tgvault.settings.service import get_settings_service

        lang = get_settings_service().get_language()
    actor_str = None if actor is None else str(actor)

    if not is_admin:
        return CommandResult(
            command.action,
            False,
            _t(lang, "仅管理员可执行该命令。", "This command is admin-only."),
        )

    if command.action in ("allow", "deny"):
        arg = (command.arg or "").strip()
        if not arg:
            return CommandResult(
                command.action,
                False,
                _t(lang, f"用法：/{command.action} <@user|chat_id|t.me链接>",
                   f"Usage: /{command.action} <@user|chat_id|t.me link>"),
            )
        return _apply_rule(command.action, arg, actor=actor_str, lang=lang)

    if command.action == "pending":
        return _pending_summary(lang)

    if command.action == "rules":
        return _rules_summary(lang)

    return _set_mode((command.arg or "").strip().lower() or None, actor=actor_str, lang=lang)
