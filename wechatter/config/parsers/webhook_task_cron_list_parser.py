from typing import Dict, List

from apscheduler.triggers.cron import CronTrigger
from loguru import logger

from wechatter.commands import commands as COMMANDS
from wechatter.models.scheduler import CronTask
from wechatter.webhook_sender import mass_send_webhook_msg

# 一般来说，与数据库有交互的命令都不支持定时任务
UNSUPPORTED_COMMANDS = [
    "gpt4-chats",
    "gpt4-continue",
    "gpt4-record",
]

# 发送文件的命令，文件路径不适合直接推送到 webhook
SEND_FILE_COMMANDS = ["qrcode"]


def parse_webhook_task_cron_list(
    webhook_task_cron_list: List, webhook_list: Dict
) -> List:
    """
    解析 webhook 定时任务规则列表
    :param webhook_task_cron_list: webhook 定时任务规则列表
    :param webhook_list: webhook 目标定义列表
    :return cron_tasks: webhook 定时任务列表
    """

    cron_tasks = []
    if not webhook_task_cron_list:
        return cron_tasks
    for task_cron in webhook_task_cron_list:
        # 用[]获取的字段表示该字段必填
        desc = task_cron["task"]
        enabled = task_cron.get("enabled", True)
        cron = task_cron["cron"]
        # 安全检查
        second = cron["second"]
        if not _safety_check_second(second):
            second = "*/5"
            logger.warning(
                f"为了保护帐号的安全，WeChatter 不允许低于每5秒级的定时任务，已将秒级定时任务转换为每5秒级定时任务: {desc}"
            )
        cron_trigger = CronTrigger(
            # 用get方法获取的字段表示该字段可以不写
            year=cron.get("year", "*"),
            month=cron.get("month", "*"),
            day=cron.get("day", "*"),
            week=cron.get("week", "*"),
            day_of_week=cron.get("day_of_week", "*"),
            hour=cron["hour"],
            minute=cron["minute"],
            second=second,
            start_date=cron.get("start_date", None),
            end_date=cron.get("end_date", None),
            timezone=cron.get("timezone", "Asia/Shanghai"),
        )
        to_webhook_list = task_cron["to_webhook_list"]
        # 校验 webhook 名称是否已在 webhook_list 中定义
        for webhook_name in to_webhook_list:
            if webhook_name not in (webhook_list or {}):
                error_msg = f"[{desc}] 任务的 webhook 未在 webhook_list 中定义: {webhook_name}"
                logger.error(error_msg)
                raise ValueError(error_msg)

        funcs = []
        commands = task_cron["commands"]
        for command in commands:
            cmd = command["cmd"]
            # 不支持的定时任务的命令
            if cmd in UNSUPPORTED_COMMANDS:
                logger.error(f"[{desc}] 任务的命令不支持定时任务: {cmd}")
                raise ValueError(f"[{desc}] 任务的命令不支持定时任务: {cmd}")
            # 发送文件的命令，文件路径不适合直接推送到 webhook
            if cmd in SEND_FILE_COMMANDS:
                logger.error(f"[{desc}] 任务的命令不支持 webhook 推送: {cmd}")
                raise ValueError(f"[{desc}] 任务的命令不支持 webhook 推送: {cmd}")
            args = tuple(command.get("args", []))

            # 用户配置的命令名错误
            if not COMMANDS.get(cmd):
                logger.error(f"[{desc}] 任务的命令不存在: {cmd}")
                raise ValueError(f"[{desc}] 任务的命令不存在: {cmd}")

            def func(_cmd: str, _to_webhook_list: List, _desc: str, *_args):
                # 如果命令支持引用回复，mainfunc 返回 Tuple[str, str]，取第一个元素
                if "mainfunc" in COMMANDS[_cmd]:
                    try:
                        message = COMMANDS[_cmd]["mainfunc"](*_args)
                    except TypeError as e:
                        # 如果用户配置的参数不正确
                        logger.error(f"[{_desc}] 任务的命令参数不正确: {str(e)}")
                        raise TypeError(f"[{_desc}] 任务的命令参数不正确: {str(e)}")
                    if isinstance(message, tuple):
                        message = message[0]
                else:
                    message = f"Command:{_cmd} function not found."
                # 发送消息到 webhook
                mass_send_webhook_msg(_to_webhook_list, message)
                logger.info(f"[{_desc}] 任务的命令执行成功: {_cmd}")

            funcs.append((func, (cmd, to_webhook_list, desc, *args)))
        cron_task = CronTask(
            desc=desc,
            enabled=enabled,
            cron_trigger=cron_trigger,
            funcs=funcs,
        )
        cron_tasks.append(cron_task)

    return cron_tasks


def _safety_check_second(second: str) -> bool:
    """
    安全检查定时任务的秒级规则
    """
    if second == "*":
        return False
    dangerous_suffixes = ["/0", "/1", "/2", "/3", "/4"]
    for suffix in dangerous_suffixes:
        if second.endswith(suffix):
            return False
    return True
