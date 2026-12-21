"""
Магазин имущества: кнопочный интерфейс + текстовые команды покупки.
Точка входа: `лл магазин` (алиас `shop`).
"""

from __future__ import annotations

from bot.core.router import router, CommandContext
from bot.services import shop_service
from bot.utils.vk_helpers import send_message, edit_message
from bot.keyboards.main import (
    shop_categories_keyboard,
    shop_items_keyboard,
    SHOP_PAGE_SIZE,
)

CATEGORY_WORDS = {
    "дом": "housing",
    "жильё": "housing",
    "жилье": "housing",
    "машина": "car",
    "машину": "car",
    "авто": "car",
    "телефон": "phone",
}


def _edit_or_send(ctx: CommandContext, text: str, keyboard: dict | None = None) -> None:
    cmid = ctx.payload.get("_conversation_message_id") if isinstance(ctx.payload, dict) else None
    if cmid and edit_message(ctx.vk, ctx.peer_id, int(cmid), text, keyboard=keyboard):
        return
    send_message(ctx.vk, ctx.peer_id, text, keyboard=keyboard)


def _category_text_with_page(category: str, page: int) -> str:
    text = shop_service.category_text(category)
    items = shop_service.PROPERTY_ITEMS.get(category, [])
    total = len(items)
    total_pages = max(1, (total + SHOP_PAGE_SIZE - 1) // SHOP_PAGE_SIZE)
    if total_pages > 1:
        text += f"\n\n📄 Страница {page + 1}/{total_pages}"
    return text


@router.command("магазин", aliases=["shop"])
def cmd_shop(ctx: CommandContext) -> None:
    send_message(
        ctx.vk,
        ctx.peer_id,
        "🛒 Магазин имущества\n\nВыбери категорию:",
        keyboard=shop_categories_keyboard(),
    )


@router.command("дом")
def cmd_housing(ctx: CommandContext) -> None:
    send_message(
        ctx.vk,
        ctx.peer_id,
        _category_text_with_page("housing", 0),
        keyboard=shop_items_keyboard("housing", shop_service.PROPERTY_ITEMS["housing"], page=0),
    )


@router.command("машина", aliases=["авто"])
def cmd_car(ctx: CommandContext) -> None:
    send_message(
        ctx.vk,
        ctx.peer_id,
        _category_text_with_page("car", 0),
        keyboard=shop_items_keyboard("car", shop_service.PROPERTY_ITEMS["car"], page=0),
    )


@router.command("телефон")
def cmd_phone(ctx: CommandContext) -> None:
    send_message(
        ctx.vk,
        ctx.peer_id,
        _category_text_with_page("phone", 0),
        keyboard=shop_items_keyboard("phone", shop_service.PROPERTY_ITEMS["phone"], page=0),
    )


@router.command("купить")
def cmd_buy_property(ctx: CommandContext) -> None:
    parts = ctx.args_list
    if len(parts) < 2:
        send_message(
            ctx.vk,
            ctx.peer_id,
            "Использование: `лл купить дом|машину|телефон <номер>`",
        )
        return
    category = CATEGORY_WORDS.get(parts[0].lower())
    if not category:
        send_message(
            ctx.vk,
            ctx.peer_id,
            "Категория не найдена. Доступно: дом, машину, телефон.",
        )
        return
    try:
        idx = int(parts[1])
    except ValueError:
        send_message(ctx.vk, ctx.peer_id, "Номер должен быть числом.")
        return
    send_message(ctx.vk, ctx.peer_id, shop_service.buy_by_index(ctx.user_id, category, idx))


@router.command("продать")
def cmd_sell(ctx: CommandContext) -> None:
    if not ctx.args_list:
        send_message(ctx.vk, ctx.peer_id, "Использование: `лл продать дом|машину|телефон`")
        return
    category = CATEGORY_WORDS.get(ctx.args_list[0].lower())
    if not category:
        send_message(ctx.vk, ctx.peer_id, "Можно продать: дом, машину, телефон")
        return
    send_message(ctx.vk, ctx.peer_id, shop_service.sell(ctx.user_id, category))


# ─── Кнопки магазина ─────────────────────────────────────

@router.button("shop_cat")
def btn_shop_cat(ctx: CommandContext) -> None:
    category = ctx.payload.get("category")
    if category not in shop_service.PROPERTY_ITEMS:
        _edit_or_send(ctx, "Категория не найдена.", shop_categories_keyboard())
        return
    _edit_or_send(
        ctx,
        _category_text_with_page(category, 0),
        shop_items_keyboard(category, shop_service.PROPERTY_ITEMS[category], page=0),
    )


@router.button("shop_page")
def btn_shop_page(ctx: CommandContext) -> None:
    category = ctx.payload.get("category")
    page = int(ctx.payload.get("page") or 0)
    if category not in shop_service.PROPERTY_ITEMS:
        _edit_or_send(ctx, "Категория не найдена.", shop_categories_keyboard())
        return
    _edit_or_send(
        ctx,
        _category_text_with_page(category, page),
        shop_items_keyboard(category, shop_service.PROPERTY_ITEMS[category], page=page),
    )


@router.button("shop_buy")
def btn_shop_buy(ctx: CommandContext) -> None:
    category = ctx.payload.get("category")
    index = ctx.payload.get("index")
    page = int(ctx.payload.get("page") or 0)
    if category not in shop_service.PROPERTY_ITEMS or not index:
        _edit_or_send(ctx, "Некорректный предмет.", shop_categories_keyboard())
        return
    result = shop_service.buy_by_index(ctx.user_id, category, int(index))
    _edit_or_send(
        ctx,
        result,
        shop_items_keyboard(category, shop_service.PROPERTY_ITEMS[category], page=page),
    )


@router.button("shop_back")
def btn_shop_back(ctx: CommandContext) -> None:
    _edit_or_send(
        ctx,
        "🛒 Магазин имущества\n\nВыбери категорию:",
        shop_categories_keyboard(),
    )