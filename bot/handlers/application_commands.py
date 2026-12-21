import json
from bot.core.router import router, CommandContext
from bot.core import database as db
from bot.core.config import settings
from bot.utils.vk_helpers import send_message, user_mention, parse_target_id, get_user_name
from bot.keyboards import (
    application_chat_select_keyboard,
    application_role_select_keyboard,
    application_review_keyboard,
)

QUESTIONS = [
    "Ваше имя и фамилия? (2–80 символов)",
    "Ваш возраст?",
    "Сколько времени в день вы готовы уделять администрированию и в какие часы обычно онлайн?",
    "Почему вы хотите стать администратором?",
    "Был ли у вас опыт администрирования? Если да, расскажите о нём.",
    "Что означает предупреждение 1/3 и какое последствие наступает после третьего предупреждения?",
    "Какие правила вы бы применили к публикации контента 18+ в беседе?",
    "В чём различие между флудом и спамом?",
    "Разрешено ли распространять персональные данные участников? Почему?",
]


def _can_review_applications(user_id: int) -> bool:
    from bot.services.admin_service import AdminService
    admin = AdminService()
    peers = settings.main_chats + settings.extra_chats + (settings.citadel_chat, settings.control_chat, settings.applications_peer_id)
    return any(admin.get_level(user_id, peer) >= 5 for peer in peers)


def _application_answer_valid(step: int, answer: str):
    answer = (answer or "").strip()
    if not answer:
        return False, "Ответ не может быть пустым."
    if step == 0:
        if not (2 <= len(answer) <= 80) or not all(ch.isalpha() or ch in "- " for ch in answer):
            return False, "Имя и фамилия должны содержать 2–80 символов: буквы, пробелы или дефисы."
    return True, ""

def handle_application_dm(ctx: CommandContext) -> bool:
    app = db.get_application(ctx.user_id)
    if not app:
        return False
    answer = (ctx.text or "").strip()
    if app.get("state") == "await_status":
        status = answer[:30].strip()
        if not status:
            send_message(ctx.vk, ctx.user_id, "Статус не может быть пустым.")
            return True
        db.set_status(ctx.user_id, status)
        db.delete_application(ctx.user_id)
        send_message(ctx.vk, ctx.user_id, f"Статус установлен: {status}")
        return True
    if app.get("state") == "await_gif":
        import re
        if not re.match(r"^https?://vk\\.(?:com|ru)/doc-?\\d+_\\d+", answer):
            send_message(ctx.vk, ctx.user_id, "Пришли ссылку на документ VK или напиши `лл отмена`.")
            return True
        db.set_gif_link(ctx.user_id, answer)
        db.delete_application(ctx.user_id)
        send_message(ctx.vk, ctx.user_id, "Ссылка на GIF/видео принята и передана администрации.")
        send_message(ctx.vk, settings.applications_peer_id, f"VIP: ссылка на GIF/видео от {user_mention(ctx.user_id, get_user_name(ctx.vk, ctx.user_id))}\\n{answer}")
        return True
    if app.get("state") != "in_progress":
        return False
    if not answer:
        return True
    step = int(app.get("current_step") or 0)
    answers = list(app.get("answers") or [])
    valid, error = _application_answer_valid(step, answer)
    if not valid:
        return send_message(ctx.vk, ctx.user_id, f"{error}\\n\\n{step + 1}. {QUESTIONS[step]}") is not None
    answers.append(answer)
    step += 1
    if step < len(QUESTIONS):
        db.set_application(ctx.user_id, "in_progress", step, answers)
        send_message(ctx.vk, ctx.user_id, f"Ответ принят.\\n\\n{step + 1}. {QUESTIONS[step]}")
        return True
    peer_id = settings.applications_peer_id
    name = get_user_name(ctx.vk, ctx.user_id)
    target_peer = int(answers[0])
    role_id = int(answers[1])
    role_name = {2: "Активист", 3: "Рекрутер", 4: "Администратор"}.get(role_id, "Неизвестная роль")
    chat_name = next((f"NightFall {i}" for i, pid in enumerate(settings.main_chats, 1) if pid == target_peer), str(target_peer))
    lines = [
        "📩 Новая заявка на администратора",
        f"👤 {user_mention(ctx.user_id, name)}",
        f"🏠 Беседа: {chat_name}",
        f"⚙️ Роль: {role_name}",
        "━━━━━━━━━━━━━━━",
    ]
    for i, (question, response) in enumerate(zip(QUESTIONS, answers[2:]), 1):
        lines.extend([f"{i}. {question}", f"▸ {response}", ""])
    message_id = send_message(ctx.vk, peer_id, "\\n".join(lines), keyboard=application_review_keyboard(ctx.user_id))
    cmid = None
    if message_id:
        try:
            items = ctx.vk.messages.getById(message_ids=message_id).get("items", [])
            if items:
                cmid = items[0].get("conversation_message_id")
        except Exception:
            pass
    db.set_application(ctx.user_id, "sent", step, answers, peer_id, cmid)
    send_message(ctx.vk, ctx.user_id, "Заявка отправлена на рассмотрение. Ответ придёт в личные сообщения.")
    return True

@router.command("отмена")
def cmd_application_cancel(ctx: CommandContext):
    app = db.get_application(ctx.user_id)
    if not app or app.get("state") not in ("await_chat", "await_role", "in_progress", "await_gif", "await_status"):
        return send_message(ctx.vk, ctx.peer_id, "Нет активной заявки.")
    db.delete_application(ctx.user_id)
    send_message(ctx.vk, ctx.peer_id, "Заявка отменена.")


@router.command("заявка")
def cmd_apply(ctx: CommandContext):
    if ctx.peer_id > 2_000_000_000:
        return send_message(ctx.vk, ctx.peer_id, "Заявки подаются в ЛС бота.")
    app = db.get_application(ctx.user_id)
    if app and app["state"] not in ("declined", "closed"):
        return send_message(ctx.vk, ctx.peer_id, "У вас уже есть активная заявка. Напишите `лл отмена`.")
    if db.is_in_admin_blacklist(ctx.user_id):
        return send_message(ctx.vk, ctx.peer_id, "Подача заявки недоступна.")
    cooldown = db.get_application_cooldown(ctx.user_id)
    from datetime import datetime
    if cooldown and cooldown > datetime.now():
        remaining = cooldown - datetime.now()
        return send_message(ctx.vk, ctx.peer_id, f"Повторная подача будет доступна через {remaining.days} д. {remaining.seconds // 3600} ч.")
    from bot.services.admin_service import AdminService
    if any(AdminService().get_level(ctx.user_id, peer) > 0 for peer in settings.main_chats + settings.extra_chats):
        return send_message(ctx.vk, ctx.peer_id, "Вы уже состоите в администрации проекта.")
    db.set_application(ctx.user_id, "await_chat", 0, [])
    send_message(ctx.vk, ctx.peer_id, "Шаг 1: Выбери беседу:", keyboard=application_chat_select_keyboard())


@router.button("app_chat_select")
def btn_app_chat(ctx: CommandContext):
    target_peer = int(ctx.payload.get("peer_id") or 0)
    app = db.get_application(ctx.user_id)
    if not app or app.get("state") != "await_chat" or target_peer not in settings.main_chats:
        return send_message(ctx.vk, ctx.peer_id, "Выбор беседы недействителен. Начни заявку заново.")
    db.set_application(ctx.user_id, "await_role", 1, [str(target_peer)])
    send_message(ctx.vk, ctx.peer_id, "Шаг 2: Выбери роль:", keyboard=application_role_select_keyboard(target_peer))


@router.button("app_role_select")
def btn_app_role(ctx: CommandContext):
    target_peer = int(ctx.payload.get("peer_id") or 0)
    role = int(ctx.payload.get("role") or 0)
    app = db.get_application(ctx.user_id)
    answers = list(app.get("answers") or []) if app else []
    if not app or app.get("state") != "await_role" or not answers or int(answers[0]) != target_peer or role not in (2, 3, 4):
        return send_message(ctx.vk, ctx.peer_id, "Выбор роли недействителен. Начни заявку заново.")
    db.set_application(ctx.user_id, "in_progress", 0, answers + [str(role)])
    send_message(ctx.vk, ctx.peer_id, f"Начинаем анкету. Ответь на вопросы по порядку.\n\n1. {QUESTIONS[0]}")


@router.button("app_accept")
def btn_app_accept(ctx: CommandContext):
    applicant = ctx.payload.get("applicant")
    if not applicant or not _can_review_applications(ctx.user_id):
        return send_message(ctx.vk, ctx.peer_id, "Недостаточно прав.")
    app = db.get_application(int(applicant))
    if not app or app.get("state") != "sent":
        return send_message(ctx.vk, ctx.peer_id, "Заявка уже обработана.")
    db.set_application(int(applicant), "accepted", app.get("current_step", 0), app.get("answers", []), ctx.peer_id, ctx.payload.get("_conversation_message_id"))
    send_message(ctx.vk, applicant, "✅ Ваша заявка одобрена!")
    # Редактируем сообщение в заявках
    cmid = ctx.payload.get("_conversation_message_id")
    if cmid: send_message(ctx.vk, ctx.peer_id, "✅ Заявка одобрена.", keyboard=None)

@router.button("app_decline")
def btn_app_decline(ctx: CommandContext):
    applicant = ctx.payload.get("applicant")
    if not applicant or not _can_review_applications(ctx.user_id):
        return send_message(ctx.vk, ctx.peer_id, "Недостаточно прав.")
    app = db.get_application(int(applicant))
    if not app or app.get("state") != "sent":
        return send_message(ctx.vk, ctx.peer_id, "Заявка уже обработана.")
    db.set_application(int(applicant), "declined", app.get("current_step", 0), app.get("answers", []), ctx.peer_id, ctx.payload.get("_conversation_message_id"))
    db.set_application_cooldown(int(applicant), 3)
    send_message(ctx.vk, applicant, "❌ Ваша заявка отклонена. Повторно подать заявку можно через 3 дня.")