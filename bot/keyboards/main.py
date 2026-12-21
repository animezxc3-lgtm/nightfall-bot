"""
Все inline-клавиатуры бота.
"""

from __future__ import annotations
import json
from typing import Any

def _btn(label: str, cmd: str, **extra: Any) -> dict:
    payload = {"cmd": cmd, **extra}
    return {
        "action": {
            "type": "callback",
            "label": label,
            "payload": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        }
    }

def menu_keyboard(is_admin: bool = False, is_creator: bool = False) -> dict:
    rows = [
        [_btn("📋 Основные", "menu_basic")],
        [_btn("❤️ Отношения", "menu_relationships"), _btn("🎭 RP", "menu_rp")],
        [_btn("💼 Работа", "menu_work"), _btn("🎭 Развлечение", "menu_entertainment")],
    ]
    if is_admin: rows[2].append(_btn("👑 Администрирование", "menu_admin"))
    if is_creator: rows.append([_btn("♛ Создатель", "menu_creator")])
    return {"inline": True, "buttons": rows}

def back_to_menu_keyboard() -> dict:
    return {"inline": True, "buttons": [[_btn("⬅️ В меню", "menu_main")]]}

def duel_keyboard() -> dict:
    return {"inline": True, "buttons": [[_btn("✅ Принять", "duel_accept"), _btn("❌ Отказаться", "duel_decline")]]}

def application_review_keyboard(applicant_id: int) -> dict:
    return {"inline": True, "buttons": [[_btn("✅ Принять", "app_accept", applicant=applicant_id), _btn("❌ Отклонить", "app_decline", applicant=applicant_id)]]}

def marriage_proposal_keyboard() -> dict:
    return {"inline": True, "buttons": [[_btn("💍 Согласиться", "marriage_accept"), _btn("❌ Отказаться", "marriage_reject")]]}

def relationship_proposal_keyboard() -> dict:
    return {"inline": True, "buttons": [[_btn("❤️ Согласиться", "relationship_accept"), _btn("❌ Отказаться", "relationship_reject")]]}

def family_proposal_keyboard() -> dict:
    return {"inline": True, "buttons": [[_btn("👪 Принять", "family_accept"), _btn("❌ Отказаться", "family_reject")]]}

def norm_review_keyboard(report_id: int) -> dict:
    return {"inline": True, "buttons": [[_btn("✅ Одобрить", "norm_accept", report_id=report_id), _btn("❌ Отклонить", "norm_decline", report_id=report_id)]]}

def norm_skip_photos_keyboard() -> dict:
    return {"inline": True, "buttons": [[_btn("Пропустить", "norm_skip_photos")]]}

def application_chat_select_keyboard() -> dict:
    from bot.core.config import settings
    buttons = []
    for i, pid in enumerate(settings.main_chats, 1):
        buttons.append([_btn(f"NightFall {i}", "app_chat_select", peer_id=pid)])
    return {"inline": True, "buttons": buttons}

def application_role_select_keyboard(peer_id: int) -> dict:
    return {"inline": True, "buttons": [
        [_btn("⚡ Активист", "app_role_select", peer_id=peer_id, role=2)],
        [_btn("🎯 Рекрутер", "app_role_select", peer_id=peer_id, role=3)],
        [_btn("📱 Админ", "app_role_select", peer_id=peer_id, role=4)]
    ]}

# VK inline-лимит: максимум 6 рядов и не более 10 кнопок суммарно.
SHOP_PAGE_SIZE = 6  # 3 ряда × 2 + навигация (до 2) + "К категориям" (1) = 9 кнопок, 5 рядов

def shop_categories_keyboard() -> dict:
    """Кнопки выбора категории магазина."""
    return {"inline": True, "buttons": [
        [_btn("🏠 Жильё", "shop_cat", category="housing")],
        [_btn("🚗 Автомобили", "shop_cat", category="car")],
        [_btn("📱 Телефоны", "shop_cat", category="phone")],
    ]}

def shop_items_keyboard(category: str, items: list[tuple[str, int, str]], page: int = 0) -> dict:
    """
    Постраничные кнопки предметов категории.
    items — список (name, price, emoji).
    Укладывается в inline-лимит VK: ≤6 рядов, ≤10 кнопок.
    """
    total = len(items)
    total_pages = max(1, (total + SHOP_PAGE_SIZE - 1) // SHOP_PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    start = page * SHOP_PAGE_SIZE
    chunk = items[start:start + SHOP_PAGE_SIZE]

    buttons: list[list[dict]] = []
    row: list[dict] = []
    for offset, (name, price, emoji) in enumerate(chunk):
        idx = start + offset + 1
        label = f"{emoji} {name} — {price:,}".replace(",", " ") + " 🪙"
        row.append(_btn(label, "shop_buy", category=category, index=idx, page=page))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    nav_row: list[dict] = []
    if page > 0:
        nav_row.append(_btn("⬅️ Пред.", "shop_page", category=category, page=page - 1))
    if page < total_pages - 1:
        nav_row.append(_btn("След. ➡️", "shop_page", category=category, page=page + 1))
    if nav_row:
        buttons.append(nav_row)

    buttons.append([_btn("⬅️ К категориям", "shop_back")])
    return {"inline": True, "buttons": buttons}