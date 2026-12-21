from bot.core.router import router, CommandContext
from bot.services.task_service import format_assigned_task, format_tasks
from bot.utils.vk_helpers import send_message

@router.command("задание")
def cmd_task(ctx: CommandContext):
    send_message(ctx.vk, ctx.peer_id, format_assigned_task(ctx.user_id, ctx.peer_id))

@router.command("задания")
def cmd_tasks(ctx: CommandContext):
    send_message(ctx.vk, ctx.peer_id, format_tasks(ctx.user_id, ctx.peer_id))
