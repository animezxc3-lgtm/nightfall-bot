"""Synchronize the NightFall information pin in configured VK conversations."""
import logging
import re
from bot.core.config import settings
from bot.core import database as db
from bot.utils.vk_helpers import get_user_name, user_mention

log = logging.getLogger(__name__)
DIVIDER = "⋅⋆✦──── ⋆⋅☆⋅⋆ ────✦⋆⋅"

def _chat_title(vk, peer_id):
    try:
        items = vk.messages.getConversationsById(peer_ids=peer_id).get("items", [])
        if items:
            return items[0].get("chat_settings", {}).get("title") or f"Беседа {peer_id}"
    except Exception:
        log.exception("Не удалось получить название беседы %s", peer_id)
    return f"Беседа {peer_id}"

def build_pin_text(vk, peer_id):
    title = _chat_title(vk, peer_id)
    roles = {i: [] for i in range(1, 8)}
    seen = set()
    for row in db.get_all_global_roles():
        uid, level = int(row["user_id"]), int(row["level"])
        if level in (6, 7) and uid not in seen:
            roles[level].append(uid); seen.add(uid)
    if settings.creator_id not in seen:
        roles[7].append(settings.creator_id)
    for row in db.get_admins_for_chat(peer_id):
        uid, level = int(row["user_id"]), int(row["level"])
        if 1 <= level <= 5 and uid not in seen:
            roles[level].append(uid); seen.add(uid)
    lines = [f"🌙 {title} 🌙", "", "⋅⋆✦──── ⋆⋅info⋅⋆ ────✦⋆", "",
             "— 📄 Правила проекта", f"[{settings.pin_rules_link}|Ознакомиться с правилами]",
             "— 📄 Меню проекта", "[https://vk.ru/topic-241462477_69686220|Перейти в меню]",
             "— 📄 Сообщество проекта", f"[{settings.pin_community_link}|Перейти в сообщество]",
             "— 📄 Заявки на пост администрации", "«лл заявка» в ЛС бота.", "", DIVIDER, ""]
    names = {7:"👑 Лелуш ви Британия",6:"⚖ Вершитель правосудия",5:"🌟 Куратор",
             4:"📱 Администратор",3:"🎯 Рекрутеры",2:"⚡ Активисты",1:"🎓 Стажёры"}
    for level in (7,6,5,4,3,2,1):
        if level == 5 and peer_id in settings.extra_chats:
            pass
        lines.append(f"➤ {names[level]}:")
        lines.extend([user_mention(uid, get_user_name(vk, uid)) for uid in roles[level]] or ["absent"])
        lines.extend(["", DIVIDER, ""])
    if peer_id in settings.main_chats:
        lines.extend(["⋅⋆✦──── ⋆⋅Доп. Беседы⋅⋆ ────✦⋆", "",
                      "📌 NF || Casino:", settings.pin_casino_link,
                      "📌 NF || Anarchy:", settings.pin_anarchy_link])
    return "\n".join(lines)

def _get_real_pin(vk, peer_id):
    items = vk.messages.getConversationsById(peer_ids=peer_id).get("items", [])
    if not items: return None
    pin = (items[0].get("chat_settings") or {}).get("pinned_message")
    if not pin: return None
    return {"message_id":pin.get("id"), "conversation_message_id":pin.get("conversation_message_id"),
            "from_id":pin.get("from_id"), "text":pin.get("text","")}

def update_pin_in_chat(vk, peer_id, create_if_missing=True):
    try:
        pinned = _get_real_pin(vk, peer_id)
        text = build_pin_text(vk, peer_id)
        if pinned and pinned.get("from_id") == -abs(settings.group_id):
            cmid, mid = pinned.get("conversation_message_id"), pinned.get("message_id")
            args = {"peer_id":peer_id, "message":text, "disable_mentions":True}
            if cmid: args["conversation_message_id"] = cmid
            elif mid: args["message_id"] = mid
            else: return False, "missing_id"
            vk.messages.edit(**args)
            db.set_chat_pin(peer_id, cmid, mid)
            return True, "updated"
        if pinned:
            return False, "not_bot_pin"
        if not create_if_missing:
            return False, "no_pin"
        mid = vk.messages.send(peer_id=peer_id, random_id=0, message=text, disable_mentions=True)
        info = vk.messages.getById(message_ids=mid).get("items", [])
        cmid = info[0].get("conversation_message_id") if info else None
        if cmid:
            vk.messages.pin(peer_id=peer_id, conversation_message_id=cmid)
        db.set_chat_pin(peer_id, cmid, mid)
        return True, "created"
    except Exception:
        log.exception("Ошибка обновления закрепа в %s", peer_id)
        return False, "error"

def update_all_pins(vk):
    results = {}
    for peer_id in settings.main_chats + settings.extra_chats + (settings.citadel_chat,):
        db.ensure_chat(peer_id)
        results[peer_id] = update_pin_in_chat(vk, peer_id)
    return results
