from datetime import datetime, timedelta, date
from bot.core.router import router, CommandContext
from bot.core import database as db
from bot.core.config import settings
from bot.utils.vk_helpers import send_message, user_mention, edit_message, get_user_name
from bot.keyboards import norm_review_keyboard


# ─── Вспомогательные функции (используются также в internship_commands) ───

def _display_level(user_id: int, peer_id: int | None = None) -> str:
    """Человекочитаемый уровень прав пользователя."""
    from bot.services.admin_service import AdminService
    names = {
        1: "Стажёр",
        2: "Активист",
        3: "Рекрутер",
        4: "Администратор",
        5: "Куратор",
        6: "Вершитель правосудия",
        7: "Лелуш ви Британия",
    }
    level = AdminService().get_level(user_id, peer_id)
    if user_id == settings.creator_id:
        level = 7
    return names.get(level, "Участник")


def _user_link(user_id: int) -> str:
    """Упоминание пользователя (без обращения к VK API)."""
    from bot.services.relationship_service import get_display_name
    name = get_display_name(user_id) or f"id{user_id}"
    return user_mention(user_id, name)


def _chat_title(vk, peer_id: int) -> str:
    """Название беседы через VK API (с fallback)."""
    try:
        items = vk.messages.getConversationsById(peer_ids=peer_id).get("items", [])
        if items:
            title = items[0].get("chat_settings", {}).get("title")
            if title:
                return title
    except Exception:
        pass
    return f"Беседа {peer_id}"


def _week_start() -> str:
    """Дата понедельника текущей недели в ISO-формате."""
    today = date.today()
    return (today - timedelta(days=today.weekday())).isoformat()


def _extract_photos_from_message(msg) -> list[str]:
    """Достаёт attachment-строки фото из сообщения VK (dict или объект)."""
    attachments = None
    if isinstance(msg, dict):
        attachments = msg.get("attachments")
    else:
        attachments = getattr(msg, "attachments", None)
    if not attachments:
        return []
    result: list[str] = []
    for att in attachments:
        try:
            att_type = att.get("type") if isinstance(att, dict) else getattr(att, "type", None)
            if att_type != "photo":
                continue
            photo = att.get("photo") if isinstance(att, dict) else getattr(att, "photo", None)
            if not photo:
                continue
            owner_id = photo.get("owner_id") if isinstance(photo, dict) else getattr(photo, "owner_id", None)
            photo_id = photo.get("id") if isinstance(photo, dict) else getattr(photo, "id", None)
            if owner_id is not None and photo_id is not None:
                result.append(f"photo{owner_id}_{photo_id}")
        except Exception:
            continue
    return result


# ─── Команды отчёта ───

@router.command("отчет")
def cmd_report(ctx: CommandContext):
    if ctx.peer_id > 2000000000:
        return send_message(ctx.vk, ctx.peer_id, "Отчет сдается только в ЛС.")
    send_message(ctx.vk, ctx.peer_id, "Пришли фото проделанной работы (до 10) или напиши 'Пропустить'.", keyboard=norm_skip_photos_keyboard())


@router.button("norm_skip_photos")
def btn_norm_skip(ctx: CommandContext):
    user_id = ctx.user_id
    week_start = _week_start()
    msg_stats = db.get_messages_stats(user_id)
    week_msgs = msg_stats.get("week", 0)

    with db.db_cursor() as (_, cur):
        cur.execute(
            "SELECT COUNT(*) FROM chat_members WHERE invited_by=? AND substr(first_join_at,1,10)>=?",
            (user_id, week_start),
        )
        week_invites = cur.fetchone()[0] or 0

    DIVIDER = '⋅⋆✦──── ⋆⋅☆⋅⋆ ────✦⋆⋅'
    lines = [
        f'Отчёт от {user_mention(user_id)}',
        f'Активность: {week_msgs} сообщений.',
        f'Добавления: {week_invites}',
        DIVIDER,
        'Проверяют: ...'
    ]
    text = '\n'.join(lines)

    report_id = db.create_norm_report(user_id, text)
    send_message(ctx.vk, settings.control_chat, text, keyboard=norm_review_keyboard(report_id))
    send_message(ctx.vk, ctx.peer_id, "✅ Отчет отправлен в Контроль.")


@router.button("norm_accept")
def btn_norm_accept(ctx: CommandContext):
    report_id = ctx.payload.get("report_id")
    if not report_id:
        return
    db.update_norm_status(int(report_id), "accepted", ctx.user_id)
    send_message(ctx.vk, ctx.peer_id, "✅ Отчет одобрен.")


@router.button("norm_decline")
def btn_norm_decline(ctx: CommandContext):
    report_id = ctx.payload.get("report_id")
    if not report_id:
        return
    db.update_norm_status(int(report_id), "declined", ctx.user_id)
    send_message(ctx.vk, ctx.peer_id, "❌ Отчет отклонен.")