"""管理员命令：解析、执行、鉴权与非法参数。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from tgvault.access import commands, pending
from tgvault.ingest import bot_ingest
from tgvault.settings.service import get_settings_service


def _admin_message(text: str, *, uid: int = 7, chat_type: str = "private") -> SimpleNamespace:
    answers: list[str] = []

    async def _answer(value: str) -> None:
        answers.append(value)

    msg = SimpleNamespace(
        chat=SimpleNamespace(id=uid, type=chat_type),
        message_id=1,
        from_user=SimpleNamespace(id=uid, full_name="Admin", username="admin"),
        text=text,
        answer=_answer,
    )
    msg.answers = answers  # type: ignore[attr-defined]
    return msg


def test_parse_admin_command_and_callback():
    assert commands.parse_admin_command("/allow @bob").action == "allow"
    assert commands.parse_admin_command("/mode@mybot open").arg == "open"
    assert commands.parse_admin_command("/unknown x") is None
    assert commands.parse_admin_command("hello") is None
    assert commands.parse_approval_callback("approve:3") == ("approve", 3)
    assert commands.parse_approval_callback("deny:12") == ("deny", 12)
    assert commands.parse_approval_callback("approve:x") is None
    assert commands.parse_approval_callback("delete:1") is None


def test_allow_by_id_creates_rule():
    result = commands.execute_admin_command("/allow 12345", actor=7, lang="zh")
    assert result is not None and result.ok
    rules = pending.list_rules()
    assert len(rules) == 1
    assert rules[0].kind == "user"
    assert rules[0].tg_id == 12345
    assert rules[0].action == "allow"


def test_deny_by_username_creates_rule():
    result = commands.execute_admin_command("/deny @bob", actor=7, lang="en")
    assert result is not None and result.ok
    rule = pending.list_rules()[0]
    assert rule.kind == "user"
    assert rule.username == "bob"
    assert rule.action == "deny"
    assert "Denied" in result.text


def test_allow_by_link_uses_channel():
    result = commands.execute_admin_command(
        "/allow https://t.me/some_channel", actor=7, lang="zh"
    )
    assert result is not None and result.ok
    rule = pending.list_rules()[0]
    assert rule.kind == "channel"
    assert rule.username == "some_channel"
    assert rule.action == "allow"


def test_pending_and_rules_summary():
    pid = pending.observe("channel", 500, username="chan", title="A Channel")
    pending.add_rule("channel", 500, "allow", username="chan", title="A Channel")

    pending_result = commands.execute_admin_command("/pending", actor=7, lang="zh")
    assert pending_result is not None and pending_result.ok
    assert f"#{pid}" in pending_result.text
    assert "500" in pending_result.text

    rules_result = commands.execute_admin_command("/rules", actor=7, lang="zh")
    assert rules_result is not None and rules_result.ok
    assert "allow" in rules_result.text
    assert "500" in rules_result.text


def test_empty_pending_and_rules():
    assert "暂无" in commands.execute_admin_command("/pending", lang="zh").text
    assert "No rules" in commands.execute_admin_command("/rules", lang="en").text


def test_mode_valid_and_invalid():
    svc = get_settings_service()
    result = commands.execute_admin_command("/mode allowlist", actor=7, lang="zh")
    assert result is not None and result.ok
    assert result.mode == "allowlist"
    assert svc.get_access_mode() == "allowlist"

    bad = commands.execute_admin_command("/mode everything", actor=7, lang="zh")
    assert bad is not None and not bad.ok
    assert svc.get_access_mode() == "allowlist"
    assert any(a.action == "access.mode" for a in pending.list_audit(limit=10))


def test_invalid_or_missing_arguments():
    assert commands.execute_admin_command("/allow", actor=7).ok is False
    assert commands.execute_admin_command("/deny", actor=7).ok is False
    assert commands.execute_admin_command("/allow https://evil.example/x", actor=7).ok is False
    assert commands.execute_admin_command("/allow ??", actor=7).ok is False
    assert pending.list_rules() == []


def test_non_admin_is_rejected_without_writes():
    result = commands.execute_admin_command(
        "/allow 123", actor=99, is_admin=False, lang="zh"
    )
    assert result is not None and not result.ok
    assert "仅管理员" in result.text
    assert pending.list_rules() == []

    mode = commands.execute_admin_command(
        "/mode open", actor=99, is_admin=False, lang="en"
    )
    assert mode is not None and not mode.ok
    assert get_settings_service().get_access_mode() == "personal"


def test_handle_command_group_is_silent_and_non_admin_rejected():
    group_msg = _admin_message("/allow 1", chat_type="group")
    asyncio.run(bot_ingest._handle_command(group_msg))
    assert group_msg.answers == []
    assert pending.list_rules() == []

    svc = get_settings_service()
    svc.set_access_mode("personal")
    svc.set_admin_tg_id(7)
    outsider = _admin_message("/allow 1", uid=99)
    asyncio.run(bot_ingest._handle_command(outsider))
    assert outsider.answers and "仅管理员" in outsider.answers[0]
    assert pending.list_rules() == []


def test_handle_command_admin_allow_wired():
    svc = get_settings_service()
    svc.set_admin_tg_id(7)
    msg = _admin_message("/allow 555", uid=7)
    asyncio.run(bot_ingest._handle_command(msg))
    assert msg.answers and "已允许" in msg.answers[0]
    assert pending.list_rules()[0].tg_id == 555


class _FakeCallbackMessage:
    def __init__(self) -> None:
        self.text = "pending notification"
        self.edited = False

    async def edit_text(self, text: str, reply_markup=None) -> None:
        self.text = text
        self.edited = True

    async def edit_reply_markup(self, reply_markup=None) -> None:
        self.edited = True


class _FakeCallback:
    def __init__(self, data: str, uid: int) -> None:
        self.data = data
        self.from_user = SimpleNamespace(id=uid)
        self.message = _FakeCallbackMessage()
        self.answers: list[str | None] = []

    async def answer(self, text: str | None = None) -> None:
        self.answers.append(text)


def test_inline_callback_applies_only_for_admin():
    svc = get_settings_service()
    svc.set_admin_tg_id(7)
    pid = pending.observe("user", 88, username="user88")

    outsider = _FakeCallback(f"approve:{pid}", uid=99)
    asyncio.run(bot_ingest._on_callback(outsider))
    assert pending.list_pending()
    assert outsider.message.edited is False

    admin = _FakeCallback(f"approve:{pid}", uid=7)
    asyncio.run(bot_ingest._on_callback(admin))
    assert not pending.list_pending()
    assert admin.answers == ["已允许。"]
    assert admin.message.edited is True
    assert "已允许" in admin.message.text
    rule = pending.list_rules()[0]
    assert rule.action == "allow" and rule.tg_id == 88
