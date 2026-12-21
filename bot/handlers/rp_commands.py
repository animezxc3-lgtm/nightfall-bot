from bot.core.router import router, CommandContext
from bot.services.rp_service import ALL_RP_COMMANDS, handle_rp
from bot.services.relationship_service import get_partner_id, get_display_name
from bot.utils.vk_helpers import send_message, user_mention

def _register():
    for cmd in ALL_RP_COMMANDS:
        def make(c):
            def h(ctx: CommandContext):
                body, photo = handle_rp(c, ctx.user_id, ctx.args or ctx.text, get_partner_id, get_display_name)
                if body:
                    send_message(ctx.vk, ctx.peer_id, f"{user_mention(ctx.user_id, get_display_name(ctx.user_id) or 'Пользователь')} {body}", attachment=photo)
                    try:
                        from bot.services.task_service import event as task_event, notify_task_rewards
                        awarded = task_event(ctx.user_id, "rp", amount=1, peer_id=ctx.peer_id)
                        notify_task_rewards(ctx.vk, ctx.peer_id, ctx.user_id, awarded)
                    except Exception:
                        pass
            return h
        router.command(cmd)(make(cmd))

_register()