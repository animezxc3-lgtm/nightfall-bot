from bot.core import database as db
from bot.core.config import settings

class AdminService:
    def get_level(self, user_id: int, peer_id: int | None = None) -> int:
        if user_id == settings.creator_id: return 100
        g = db.get_global_role(user_id)
        l = db.get_admin_level_for_chat(peer_id, user_id) if peer_id and peer_id > 2000000000 else 0
        return max(g, l)
    
    def is_admin(self, user_id: int, peer_id: int | None = None, min_level: int = 1) -> bool:
        return self.get_level(user_id, peer_id) >= min_level
    
    def is_creator(self, user_id: int) -> bool:
        return user_id == settings.creator_id

    def remove_rights(self, target_id: int) -> tuple[bool, str]:
        if target_id == settings.creator_id: return False, "Нельзя снять права с создателя."
        if db.get_global_role(target_id) > 0:
            db.set_global_role(target_id, 0)
            return True, "Глобальная роль снята."
        with db.db_cursor() as (_, cur):
            cur.execute("SELECT peer_id FROM admin_chat_rights WHERE user_id=? AND level>0", (target_id,))
            rows = cur.fetchall()
        if not rows: return False, "Нет прав."
        for row in rows: db.set_admin_level(row["peer_id"], target_id, 0)
        return True, f"Сняты права в {len(rows)} беседах."

def repair_legacy_local_role_peer_ids(vk) -> int:
    """Safely remap stale peer IDs only when a unique configured chat matches the suffix."""
    from bot.core.config import settings
    registered = set(settings.all_bot_chats)
    try:
        with db.db_cursor() as (_, cur):
            rows = cur.execute(
                "SELECT peer_id, user_id, level FROM admin_chat_rights WHERE level BETWEEN 1 AND 5"
            ).fetchall()
        candidates = {}
        ids = ",".join(str(pid) for pid in settings.all_bot_chats)
        response = vk.messages.getConversationsById(peer_ids=ids).get("items", [])
        for item in response:
            peer = item.get("peer", {}).get("id")
            title = (item.get("chat_settings", {}).get("title") or "").strip()
            if peer:
                candidates[int(peer)] = title
        moved = 0
        for row in rows:
            old_peer, uid, level = int(row["peer_id"]), int(row["user_id"]), int(row["level"])
            if old_peer in registered or old_peer <= 2_000_000_000:
                continue
            suffix = str(old_peer - 2_000_000_000)
            matches = [
                peer for peer, title in candidates.items()
                if title and title.split() and title.split()[-1].strip() == suffix
            ]
            if len(matches) != 1:
                continue
            real_peer = matches[0]
            with db.db_cursor(commit=True) as (_, cur):
                current = cur.execute(
                    "SELECT level FROM admin_chat_rights WHERE peer_id=? AND user_id=?",
                    (real_peer, uid),
                ).fetchone()
                merged = max(level, int(current["level"]) if current else 0)
                cur.execute(
                    "INSERT INTO admin_chat_rights(peer_id,user_id,level) VALUES(?,?,?) "
                    "ON CONFLICT(peer_id,user_id) DO UPDATE SET level=excluded.level",
                    (real_peer, uid, merged),
                )
                cur.execute(
                    "DELETE FROM admin_chat_rights WHERE peer_id=? AND user_id=?",
                    (old_peer, uid),
                )
            moved += 1
        return moved
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Ошибка исправления устаревших ID ролей")
        return 0
