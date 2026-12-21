"""
Простой, но мощный роутер команд.

Использование:

    from bot.core.router import router

    @router.command("профиль", aliases=["profile", "я"])
    def cmd_profile(ctx: CommandContext) -> None:
        ...

    @router.command("баланс")
    def cmd_balance(ctx: CommandContext) -> None:
        ...
"""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


def _rnd_id() -> int:
    """Случайный random_id — защита от дублей сообщений (ошибка 14 VK API)."""
    return random.randint(1, 2**31 - 1)


@dataclass(slots=True)
class CommandContext:
    """Контекст выполнения команды."""
    user_id: int
    peer_id: int
    text: str                    # полный текст сообщения
    command: str                 # распознанная команда (без префикса)
    args: str                    # всё, что после команды
    args_list: list[str]         # args.split()
    vk: Any                      # vk_api
    is_chat: bool
    event: Any = None            # сырой event (опционально)
    payload: dict = field(default_factory=dict)  # для кнопок


CommandHandler = Callable[[CommandContext], Any]

# Команды (и их алиасы), которые в ЛС бота работают БЕЗ префикса «лл».
# Все остальные команды в ЛС доступны только с префиксом («лл меню» и т.д.).
DM_ALLOWED_COMMANDS: set[str] = {
    "заявка",
    "сдать исп",
    "отчет",
    "отчёт",
}


class Router:
    def __init__(
        self,
        prefixes: tuple[str, ...] = ("лл",),
        dm_allowed: set[str] | None = None,
    ):
        self.prefixes = prefixes
        # Разрешённые команды для ЛС без префикса
        self.dm_allowed = DM_ALLOWED_COMMANDS if dm_allowed is None else dm_allowed
        self._commands: dict[str, CommandHandler] = {}
        self._aliases: dict[str, str] = {}
        self._dm_only: set[str] = set()
        self._button_handlers: dict[str, CommandHandler] = {}

    # ------------------------------------------------------------------
    # Регистрация текстовых команд
    # ------------------------------------------------------------------

    def command(
        self,
        name: str,
        *,
        aliases: Optional[list[str]] = None,
        admin_level: int = 0,
        creator_only: bool = False,
        dm_only: bool = False,
    ) -> Callable[[CommandHandler], CommandHandler]:
        """
        Декоратор регистрации команды.

        admin_level — минимальный уровень админки (0 = все)
        creator_only — только создатель
        dm_only — команда доступна только в ЛС бота
        """
        def decorator(func: CommandHandler) -> CommandHandler:
            key = name.lower().strip()
            if key in self._commands:
                logger.warning("Команда %r перезаписана", key)
            self._commands[key] = func

            # Метаданные для middleware
            func._admin_level = admin_level  # type: ignore[attr-defined]
            func._creator_only = creator_only  # type: ignore[attr-defined]
            if dm_only:
                self._dm_only.add(key)

            for alias in aliases or []:
                alias_key = alias.lower().strip()
                self._aliases[alias_key] = key
                if dm_only:
                    self._dm_only.add(alias_key)
            return func
        return decorator

    def button(self, cmd: str) -> Callable[[CommandHandler], CommandHandler]:
        """Регистрация обработчика callback-кнопки."""
        def decorator(func: CommandHandler) -> CommandHandler:
            self._button_handlers[cmd] = func
            return func
        return decorator

    # ------------------------------------------------------------------
    # Диспетчеризация
    # ------------------------------------------------------------------

    def _match_known(self, rest: str) -> Optional[tuple[str, str]]:
        """Ищет известную команду (самый длинный матч) в тексте после префикса."""
        if not rest:
            return None
        rest_lower = rest.lower()
        candidates = list(self._commands.keys()) + list(self._aliases.keys())
        candidates.sort(key=len, reverse=True)
        for cand in candidates:
            if rest_lower == cand or rest_lower.startswith(cand + " "):
                args = rest[len(cand):].strip()
                return cand, args
        return None

    def extract_command(
        self,
        text: str,
        is_chat: bool = False,
    ) -> tuple[Optional[str], str]:
        """
        Возвращает (command, args) или (None, "") если это не команда.
        Поддерживает многословные команды (самый длинный матч).

        В беседе команды распознаются только с префиксом (например «лл»),
        чтобы не перехватывать обычное общение.
        В ЛС бота без префикса работают ТОЛЬКО разрешённые команды:
        «заявка», «сдать исп», «отчет» (см. DM_ALLOWED_COMMANDS).
        Остальные команды в ЛС — только с префиксом «лл».
        """
        if not text:
            return None, ""

        stripped = text.strip()
        lowered = stripped.lower()

        # --- Префиксная ветка (одинакова для беседы и ЛС) ---
        for prefix in self.prefixes:
            p = prefix.lower()
            if not lowered.startswith(p):
                continue
            rest = stripped[len(prefix):].strip()
            if not rest:
                return None, ""
            known = self._match_known(rest)
            if known:
                return known
            parts = rest.split(maxsplit=1)
            return parts[0].lower(), (parts[1] if len(parts) > 1 else "")

        if is_chat:
            # Беседа: строго с префиксом
            return None, ""

        # ЛС без префикса: только разрешённые команды
        known = self._match_known(stripped)
        if known:
            key = known[0]
            resolved = self._aliases.get(key, key)
            if resolved in self.dm_allowed or key in self.dm_allowed:
                return known
        return None, ""

    def resolve(self, raw_command: str) -> Optional[CommandHandler]:
        cmd = raw_command.lower().strip()
        if cmd in self._commands:
            return self._commands[cmd]
        if cmd in self._aliases:
            return self._commands[self._aliases[cmd]]
        return None

    def dispatch_text(
        self,
        text: str,
        user_id: int,
        peer_id: int,
        vk: Any,
        event: Any = None,
    ) -> bool:
        """
        Пытается обработать сообщение как команду.
        Возвращает True, если команда была найдена и вызвана.
        """
        cmd_name, args = self.extract_command(text, is_chat=peer_id > 2_000_000_000)
        if cmd_name is None:
            return False

        handler = self.resolve(cmd_name)
        if handler is None:
            # В ЛС подсказываем, что команда неизвестна (в беседе — молчим,
            # чтобы не мешать обычному общению).
            # Если это известная команда, но без префикса в ЛС — подсказываем
            # про префикс «лл» (в ЛС без префикса работают только
            # «заявка», «сдать исп», «отчет»).
            is_chat = peer_id > 2_000_000_000
            if not is_chat:
                try:
                    if self._match_known(text.strip()) is not None:
                        hint = (
                            f"Команда «{cmd_name}» в личных сообщениях доступна "
                            f"только с префиксом: «лл {cmd_name} {args}».".strip()
                            + "\n\n"
                            "Без префикса в ЛС работают: заявка, сдать исп, отчет."
                        )
                    else:
                        hint = (
                            f"Неизвестная команда: {cmd_name}.\n"
                            "Напиши «лл меню» или «лл помощь», чтобы увидеть список команд.\n\n"
                            "Без префикса в ЛС работают: заявка, сдать исп, отчет."
                        )
                    vk.messages.send(
                        peer_id=peer_id,
                        random_id=_rnd_id(),
                        message=hint,
                        disable_mentions=True,
                    )
                except Exception:
                    pass
            return False

        # Команды, доступные только в ЛС (заявка, сдать исп, отчет и т.д.)
        resolved_key = cmd_name if cmd_name in self._commands else self._aliases.get(cmd_name, cmd_name)
        if resolved_key in self._dm_only and peer_id > 2_000_000_000:
            try:
                vk.messages.send(
                    peer_id=peer_id,
                    random_id=_rnd_id(),
                    message="⛔ Эта команда доступна только в личных сообщениях бота.",
                    disable_mentions=True,
                )
            except Exception:
                pass
            return True

        # Проверка прав доступа
        admin_level = getattr(handler, "_admin_level", 0)
        creator_only = getattr(handler, "_creator_only", False)
        if admin_level > 0 or creator_only:
            from bot.services.admin_service import AdminService
            admin = AdminService()
            if creator_only and not admin.is_creator(user_id):
                try:
                    vk.messages.send(
                        peer_id=peer_id,
                        random_id=_rnd_id(),
                        message="⛔ Команда доступна только создателю.",
                        disable_mentions=True,
                    )
                except Exception:
                    pass
                return True
            if admin_level > 0 and not admin.is_admin(user_id, peer_id, min_level=admin_level):
                try:
                    vk.messages.send(
                        peer_id=peer_id,
                        random_id=_rnd_id(),
                        message="⛔ Недостаточно прав для этой команды.",
                        disable_mentions=True,
                    )
                except Exception:
                    pass
                return True

        ctx = CommandContext(
            user_id=user_id,
            peer_id=peer_id,
            text=text,
            command=cmd_name,
            args=args,
            args_list=args.split() if args else [],
            vk=vk,
            is_chat=peer_id > 2_000_000_000,
            event=event,
        )

        try:
            handler(ctx)
        except Exception:
            logger.exception(
                "Ошибка в команде %r (user=%s, peer=%s)",
                cmd_name, user_id, peer_id,
            )
            try:
                vk.messages.send(
                    peer_id=peer_id,
                    random_id=_rnd_id(),
                    message="⚠️ Произошла ошибка при выполнении команды. Администраторы уже уведомлены.",
                    disable_mentions=True,
                )
            except Exception:
                pass
        return True

    def dispatch_button(
        self,
        cmd: str,
        user_id: int,
        peer_id: int,
        vk: Any,
        payload: dict,
        conversation_message_id: int | None = None,
        event: Any = None,
    ) -> bool:
        handler = self._button_handlers.get(cmd)
        if handler is None:
            return False

        ctx = CommandContext(
            user_id=user_id,
            peer_id=peer_id,
            text="",
            command=cmd,
            args="",
            args_list=[],
            vk=vk,
            is_chat=peer_id > 2_000_000_000,
            event=event,
            payload=payload,
        )
        # Для удобства кладём conversation_message_id в payload
        if conversation_message_id is not None:
            ctx.payload["_conversation_message_id"] = conversation_message_id

        try:
            handler(ctx)
        except Exception:
            logger.exception(
                "Ошибка в кнопке %r (user=%s, peer=%s)",
                cmd, user_id, peer_id,
            )
        return True

    def list_commands(self) -> list[str]:
        return sorted(self._commands.keys())


# Глобальный роутер — префикс только «лл»
router = Router(prefixes=("лл",))
