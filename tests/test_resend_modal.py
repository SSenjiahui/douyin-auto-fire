"""Regression tests for the residual '重发该消息' modal (Run 49423272487).

Real-send bug: a text bubble was visibly delivered (text + fire emoji) but a
stale red retry marker mounted; clicking it popped a confirm modal that was
never closed, so the modal overlay blocked every subsequent click and caused a
cascade of 30s timeouts (0/9 targets sent).
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.douyin import PageOperationError
from app.sender import (
    _click_retry_on_latest_failed_message,
    dismiss_residual_dialogs,
    send_text,
)
import app.sender as sender_module


@pytest.mark.asyncio
async def test_dismiss_residual_dialogs_clicks_cancel_not_resend() -> None:
    """The residual '重发该消息' modal must close via 取消, never 重发."""
    cancel_first = MagicMock()
    cancel_first.is_visible = AsyncMock(return_value=True)
    cancel_first.click = AsyncMock()
    cancel = MagicMock()
    cancel.count = AsyncMock(return_value=1)
    cancel.first = cancel_first

    dialog = MagicMock()
    dialog.count = AsyncMock(return_value=1)
    dialog.is_visible = AsyncMock(return_value=True)
    dialog.get_by_role = MagicMock(return_value=cancel)
    # page.locator(...).filter(...).first must resolve to our dialog
    dialog.filter = MagicMock(return_value=dialog)
    dialog.first = dialog

    no_dialog = MagicMock()
    no_dialog.count = AsyncMock(return_value=0)
    no_dialog.is_visible = AsyncMock(return_value=False)
    no_dialog.filter = MagicMock(return_value=no_dialog)
    no_dialog.first = no_dialog

    page = MagicMock()
    # 1st text: locator -> dialog. 2nd/3rd text: locator -> no_dialog,
    # then get_by_text -> no_dialog (count 0).
    page.locator = MagicMock(side_effect=[dialog, no_dialog, no_dialog])
    page.get_by_text = MagicMock(side_effect=[no_dialog, no_dialog])
    page.keyboard.press = AsyncMock()

    dismissed = await dismiss_residual_dialogs(page)

    assert dismissed is True
    cancel_first.click.assert_awaited_once()
    # Never press Escape path when a 取消 button exists; never resend.
    page.keyboard.press.assert_not_awaited()


@pytest.mark.asyncio
async def test_dismiss_residual_dialogs_no_dialog_returns_false() -> None:
    page = MagicMock()
    no_dialog = MagicMock()
    no_dialog.count = AsyncMock(return_value=0)
    page.locator = MagicMock(return_value=no_dialog)
    page.get_by_text = MagicMock(return_value=no_dialog)

    assert await dismiss_residual_dialogs(page) is False


@pytest.mark.asyncio
async def test_click_retry_dismisses_confirm_dialog(monkeypatch) -> None:
    """Clicking the retry marker dismisses the confirm modal it opens."""
    marker_first = MagicMock()
    marker_first.count = AsyncMock(return_value=1)
    marker_first.is_visible = AsyncMock(return_value=True)
    marker_first.click = AsyncMock()

    marker = MagicMock()
    marker.first = marker_first

    latest = MagicMock()
    latest.locator = MagicMock(return_value=marker)

    # main page .locator(LATEST_OUTGOING_MESSAGE).first -> latest
    latest_outer = MagicMock()
    latest_outer.first = latest

    page = MagicMock()
    page.locator = MagicMock(return_value=latest_outer)

    dismiss = AsyncMock(return_value=True)
    monkeypatch.setattr(sender_module, "dismiss_residual_dialogs", dismiss)

    result = await _click_retry_on_latest_failed_message(page)

    assert result is True
    marker_first.click.assert_awaited_once()
    dismiss.assert_awaited_once_with(page)


@pytest.mark.asyncio
async def test_send_text_treats_stale_retry_marker_as_success(monkeypatch) -> None:
    """A delivered bubble with a stale retry marker counts as success: no raise,
    no duplicate resend, and no terminal-state recheck that would re-raise."""
    page = MagicMock()
    page.keyboard.insert_text = AsyncMock()
    page.wait_for_function = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    editor = MagicMock()
    editor.click = AsyncMock()
    editor.page = page
    chat = MagicMock()
    chat.message_input = AsyncMock(return_value=editor)

    monkeypatch.setattr(
        sender_module, "_mark_latest_outgoing_message",
        AsyncMock(return_value=("anchor", "old")),
    )
    monkeypatch.setattr(sender_module, "_trigger_send", AsyncMock())

    async def fail_retry(_page, *_a, **_k):
        raise PageOperationError("文字发送失败，页面提示可以重试")

    monkeypatch.setattr(sender_module, "_confirm_outgoing_message", fail_retry)
    monkeypatch.setattr(
        sender_module, "_click_retry_on_latest_failed_message",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        sender_module, "dismiss_residual_dialogs", AsyncMock(return_value=True)
    )
    recheck = AsyncMock()
    monkeypatch.setattr(sender_module, "_await_send_terminal_state", recheck)

    await send_text(chat, "你好")  # must not raise

    recheck.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_text_reraises_when_no_retry_marker(monkeypatch) -> None:
    """A genuine failure without a dismissible retry marker still raises."""
    page = MagicMock()
    page.keyboard.insert_text = AsyncMock()
    page.wait_for_function = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    editor = MagicMock()
    editor.click = AsyncMock()
    editor.page = page
    chat = MagicMock()
    chat.message_input = AsyncMock(return_value=editor)

    monkeypatch.setattr(
        sender_module, "_mark_latest_outgoing_message",
        AsyncMock(return_value=("anchor", "old")),
    )
    monkeypatch.setattr(sender_module, "_trigger_send", AsyncMock())

    async def fail_retry(_page, *_a, **_k):
        raise PageOperationError("文字发送失败，页面提示可以重试")

    monkeypatch.setattr(sender_module, "_confirm_outgoing_message", fail_retry)
    monkeypatch.setattr(
        sender_module, "_click_retry_on_latest_failed_message",
        AsyncMock(return_value=False),
    )

    with pytest.raises(PageOperationError, match="页面提示可以重试"):
        await send_text(chat, "你好")
