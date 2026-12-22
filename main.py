import json
import logging
import re
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import vk_api
from vk_api.bot_longpoll import VkBotEventType, VkBotLongPoll

from bot.core.config import settings
from bot.core.database import (
    migrate_database,
    ensure_chat,
    add_message_count,
    is_banned,
    user_exists,
    create_user,
    get_welcome_data,
    record_chat_join,
    grant_one_time_coins,
    coin_grant_chat_scanned,
    mark_coin_grant_chat_scanned,
)
from bot.core.logging_setup import setup_logging
from bot.core.router import router, CommandContext
from bot.utils.vk_helpers import get_user_name, send_message, user_mention
import bot.handlers  # noqa: F401 — регистрация команд

logger = logging.getLogger("main")
_processed = set()
MAX_PROCESSED = 2000


def grant_starting_coins_to_chat_members(vk, peer_id: int) -> None:
    """Однократно начисляет стартовые монеты существующим участникам сети."""
    if peer_id <= 2_000_000_000 or coin_grant_chat_scanned(peer_id):
        return
    try:
        response = vk.messages.getConversationMembers(peer_id=peer_id)
        items = response.get("items", [])
        profiles = response.get("profiles", [])
        names = {
            int(profile["id"]): f"{profile.get('first_name', '')} {profile.get('last_name', '')}".strip()
            for profile in profiles if profile.get("id")
        }
        for item in items:
            uid = int(item.get("member_id", item.get("id", 0)))
            if uid <= 0:
                continue
            if not user_exists(uid):
                create_user(uid, names.get(uid) or get_user_name(vk, uid))
            grant_one_time_coins(uid, 100_000)
        mark_coin_grant_chat_scanned(peer_id)
    except Exception:
        logger.exception("Не удалось начислить стартовые монеты в беседе %s", peer_id)


def send_welcome(vk, peer_id: int, user_id: int) -> None:
    """Приветствие при входе в беседу."""
    try:
        info = vk.users.get(user_ids=user_id)[0]
        name = f"{info.get('first_name', '')} {info.get('last_name', '')}".strip() or "Участник"
    except Exception:
        name = "Участник"
    mention = user_mention(user_id, name)
    text, photo = get_welcome_data(peer_id)
    if not text:
        text = f"Добро пожаловать, {mention}!"
    else:
        text = (
            text.replace("{name}", name)
            .replace("{id}", str(user_id))
            .replace("{profile}", f"https://vk.com/id{user_id}")
        )
        text = re.sub(r"\(user\)", lambda _m: mention, text, flags=re.IGNORECASE)
    args = {"peer_id": peer_id, "random_id": 0, "message": text}
    if photo:
        args["attachment"] = photo
    try:
        vk.messages.send(**args)
    except Exception as e:
        logger.warning("Приветствие %s: %s", peer_id, e)


def _make_ctx(user_id: int, peer_id: int, text: str, vk, event=None, payload: dict | None = None) -> CommandContext:
    return CommandContext(
        user_id=user_id,
        peer_id=peer_id,
        text=text,
        command="",
        args="",
        args_list=[],
        vk=vk,
        is_chat=peer_id > 2_000_000_000,
        event=event,
        payload=payload or {},
    )


def main():
    setup_logging()
    migrate_database()
    logger.info("Бот запущен.")

    vk_session = vk_api.VkApi(token=settings.token)
    vk = vk_session.get_api()
    lp = VkBotLongPoll(vk_session, settings.group_id)

    logger.info("Зарегистрировано команд: %s", len(router.list_commands()))

    try:
        from bot.services.admin_service import repair_legacy_local_role_peer_ids
        moved = repair_legacy_local_role_peer_ids(vk)
        if moved:
            logger.info("Исправлено устаревших привязок ролей: %s", moved)
    except Exception:
        logger.exception("Не удалось проверить устаревшие ID ролей")

    try:
        from bot.services.pin_service import update_all_pins
        update_all_pins(vk)
    except Exception:
        logger.exception("Не удалось синхронизировать закрепы при запуске")

    for event in lp.listen():
        try:
            event_id = getattr(event, "event_id", None)
            if event_id is not None:
                if event_id in _processed:
                    continue
                _processed.add(event_id)
                if len(_processed) > MAX_PROCESSED:
                    _processed.clear()

            if event.type == VkBotEventType.MESSAGE_EVENT:
                obj = event.object
                payload = (
                    json.loads(obj.payload)
                    if isinstance(obj.payload, str)
                    else (obj.payload or {})
                )
                cmd = payload.get("cmd") if isinstance(payload, dict) else None
                if cmd:
                    try:
                        vk.messages.sendMessageEventAnswer(
                            event_id=obj.event_id,
                            user_id=obj.user_id,
                            peer_id=obj.peer_id,
                        )
                    except Exception:
                        pass
                    cmid = getattr(obj, "conversation_message_id", None)
                    router.dispatch_button(
                        cmd,
                        int(obj.user_id),
                        int(obj.peer_id),
                        vk,
                        payload,
                        conversation_message_id=int(cmid) if cmid else None,
                        event=event,
                    )
                continue

            if event.type != VkBotEventType.MESSAGE_NEW:
                continue

            msg = event.object.message
            if not msg:
                continue

            action = msg.get("action") if isinstance(msg, dict) else getattr(msg, "action", None)
            if action:
                action_type = action.get("type") if isinstance(action, dict) else getattr(action, "type", None)
                if action_type in ("chat_invite_user", "chat_invite_user_by_link"):
                    member_id = (
                        action.get("member_id")
                        if isinstance(action, dict)
                        else getattr(action, "member_id", None)
                    )
                    peer = int(msg.get("peer_id") if isinstance(msg, dict) else msg.peer_id)
                    if peer > 2_000_000_000 and peer not in settings.all_bot_chats:
                        continue
                    if member_id and int(member_id) > 0 and peer > 2_000_000_000:
                        uid = int(member_id)
                        if not user_exists(uid):
                            create_user(uid, get_user_name(vk, uid))
                        ensure_chat(peer)
                        inviter_id = int(msg.get("from_id", 0) if isinstance(msg, dict) else getattr(msg, "from_id", 0))
                        record_chat_join(peer, uid, invited_by=inviter_id or None)
                        send_welcome(vk, peer, uid)
                        if inviter_id > 0:
                            try:
                                from bot.services.task_service import event as task_event, notify_task_rewards
                                awarded = task_event(inviter_id, "invite", amount=1, peer_id=peer)
                                notify_task_rewards(vk, peer, inviter_id, awarded)
                            except Exception:
                                logger.exception("Не удалось обновить задание за приглашение")
                    continue

            uid = int(msg["from_id"] if isinstance(msg, dict) else msg.from_id)
            peer = int(msg["peer_id"] if isinstance(msg, dict) else msg.peer_id)
            if peer > 2_000_000_000 and peer not in settings.all_bot_chats:
                continue
            text = (msg.get("text") if isinstance(msg, dict) else (msg.text or "") or "").strip()

            if uid <= 0 or is_banned(uid):
                continue

            is_dm = peer <= 2_000_000_000
            logger.info(
                "Входящее: uid=%s peer=%s dm=%s text=%r",
                uid, peer, is_dm, text[:80],
            )

            if not user_exists(uid):
                create_user(uid, get_user_name(vk, uid))

            if peer > 2_000_000_000:
                ensure_chat(peer)
                grant_starting_coins_to_chat_members(vk, peer)
                add_message_count(uid, peer)
                try:
                    from bot.services.task_service import event as task_event, notify_task_rewards
                    awarded = task_event(uid, "messages", amount=1, peer_id=peer)
                    notify_task_rewards(vk, peer, uid, awarded)
                except Exception:
                    logger.exception("Не удалось обновить задания за сообщение")

            if text:
                handled = router.dispatch_text(text, uid, peer, vk, event)
                logger.info("dispatch_text handled=%s text=%r", handled, text[:80])

                if is_dm and not handled and not text.lower().startswith("лл"):
                    try:
                        from bot.handlers.application_commands import handle_application_dm
                        ctx = _make_ctx(uid, peer, text, vk, event=event)
                        if handle_application_dm(ctx):
                            continue
                    except Exception:
                        logger.exception("Ошибка обработки ответа на заявку")

                if not is_dm and not text.lower().startswith("лл"):
                    try:
                        from bot.services.reaction_service import maybe_react
                        maybe_react(text, peer, vk)
                    except Exception:
                        logger.exception("Ошибка автоматической реакции")

        except Exception:
            logger.exception("Ошибка в цикле")


if __name__ == "__main__":
    main()