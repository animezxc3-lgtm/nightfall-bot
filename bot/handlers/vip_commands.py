from bot.core.router import router, CommandContext
from bot.core import database as db
from bot.core.config import settings
from bot.utils.vk_helpers import send_message, user_mention

VIP_PRICES = {1: 100, 2: 100, 3: 65, 4: 100, 5: 100, 6: 100}

@router.command("вип")
def cmd_vip_shop(ctx: CommandContext):
    if ctx.peer_id > 2000000000:
        return send_message(ctx.vk, ctx.peer_id, "VIP-магазин доступен только в ЛС бота.")
    
    text = (
        "💎 VIP-магазин\n\n"
        "1. GIF в профиль — 100 💎\n"
        "2. Статус — 100 💎\n"
        "3. Снять пред — 65 💎\n"
        "4. Множитель зарплаты — 100 💎\n"
        "5. Второй слот заданий — 100 💎\n"
        "6. Третий слот заданий — 100 💎\n"
        "Покупка: `лл купить <номер>`"
    )
    send_message(ctx.vk, ctx.peer_id, text)

@router.command("купить")
def cmd_buy(ctx: CommandContext):
    if ctx.peer_id > 2_000_000_000:
        return send_message(ctx.vk, ctx.peer_id, "Только в ЛС.")
    try:
        n = int(ctx.args.strip())
    except (ValueError, AttributeError):
        return send_message(ctx.vk, ctx.peer_id, "Использование: лл купить <номер>")
    price = VIP_PRICES.get(n)
    if not price:
        return send_message(ctx.vk, ctx.peer_id, "Такого товара нет.")
    user = db.get_user(ctx.user_id)
    if not user:
        db.create_user(ctx.user_id)
        user = db.get_user(ctx.user_id)
    if n == 4 and float(user["salary_multiplier"] or 1.0) >= 7.0:
        return send_message(ctx.vk, ctx.peer_id, "Максимальный множитель уже достигнут.")
    if n in (5, 6):
        from bot.services.task_service import get_extra_task_slots
        owned = get_extra_task_slots(ctx.user_id)
        required = n - 4
        if owned >= required:
            return send_message(ctx.vk, ctx.peer_id, "Этот слот уже открыт.")
        if required != owned + 1:
            return send_message(ctx.vk, ctx.peer_id, "Сначала открой предыдущий слот.")
    if not db.debit_gems(ctx.user_id, price):
        return send_message(ctx.vk, ctx.peer_id, "Недостаточно камней души.")
    if n == 1:
        db.set_application(ctx.user_id, "await_gif", 0, [])
        send_message(ctx.vk, ctx.peer_id, "GIF/видео куплено. Пришли ссылку на документ VK следующим сообщением.")
    elif n == 2:
        db.set_application(ctx.user_id, "await_status", 0, [])
        send_message(ctx.vk, ctx.peer_id, "Статус куплен. Напиши текст статуса (до 30 символов).")
    elif n == 3:
        db.clear_warnings(ctx.user_id, None, True)
        send_message(ctx.vk, ctx.peer_id, "Предупреждения сняты.")
    elif n == 4:
        current = float(user["salary_multiplier"] or 1.0)
        new_value = min(7.0, current + 0.5)
        db.update_user_field(ctx.user_id, "salary_multiplier", new_value)
        send_message(ctx.vk, ctx.peer_id, f"Множитель зарплаты повышен до ×{new_value:g}.")
    elif n in (5, 6):
        from bot.services.task_service import buy_extra_task_slot
        ok, message = buy_extra_task_slot(ctx.user_id, n - 3)
        if not ok:
            db.update_gems(ctx.user_id, price)
        send_message(ctx.vk, ctx.peer_id, message)
