import os
import re
from datetime import datetime
from typing import Union, List, Coroutine, Any

from mcp.server.fastmcp.server import logger

from wechatter.commands.handlers import command
from wechatter.models.wechat import SendTo
from wechatter.sender import sender
from wechatter.utils import get_abs_path, load_json, save_json
from wechatter.commands.mcp import mcp_server

# 提醒数据存储路径
REMIND_DATA_PATH = get_abs_path("data/reminds")

@command(
    command="remind",
    keys=["提醒", "remind"],
    desc="设置提醒功能。格式: /remind [内容] [时间]，直接输入/remind查看所有提醒"
)
async def remind_command_handler(to: Union[str, SendTo], message: str = "") -> None:
    """
    提醒功能处理函数
    格式: /remind [内容] [时间] 或 /remind查看所有提醒
    时间格式: 
        - 绝对时间: YYYYMMDDHHMM (如202505182159)
        - 相对时间: 今天/明天HHMM (如今天2159, 明天2200)
    """
    if not message:
        # 查看所有提醒
        result = view_reminds(to.p_id, to.p_name)
        sender.send_msg(to, result)
        return

    # 解析内容和时间
    parts = message.split(maxsplit=1)
    if len(parts) < 2:
        sender.send_msg(to, "格式错误。正确格式: /remind [内容] [时间]")
        return

    content, time_str = parts
    
    try:
        # 解析时间
        trigger_time = parse_time(time_str)
        logger.critical(f"to:{to}")
        # 保存提醒
        remind_id = save_remind(to, content, trigger_time)
        
        # 返回成功消息
        sender.send_msg(to, f"✅ 提醒设置成功！\n内容: {content}\n时间: {trigger_time.strftime('%Y-%m-%d %H:%M')}")
        logger.info(f"{to.p_id} 设置了提醒: {content}")
        
    except ValueError as e:
        sender.send_msg(to, f"❌ 设置提醒失败: {str(e)}")
        logger.error(f"{to.p_id} 设置提醒失败: {str(e)}")


def parse_time(time_str: str) -> datetime:
    """
    解析时间字符串
    """
    # 绝对时间格式: YYYYMMDDHHMM
    if re.fullmatch(r"\d{12}", time_str):
        try:
            return datetime.strptime(time_str, "%Y%m%d%H%M")
        except ValueError:
            raise ValueError("时间格式错误，请使用YYYYMMDDHHMM格式")
    
    # 相对时间格式: 今天/明天HHMM
    match = re.fullmatch(r"(今天|明天)(\d{4})", time_str)
    if match:
        day_type, time_part = match.groups()
        now = datetime.now()
        
        try:
            hour = int(time_part[:2])
            minute = int(time_part[2:])
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError
        except ValueError:
            raise ValueError("时间格式错误，请使用HHMM格式(0000-2359)")
        
        if day_type == "今天":
            return datetime(now.year, now.month, now.day, hour, minute)
        else:  # 明天
            return datetime(now.year, now.month, now.day + 1, hour, minute)
    
    raise ValueError("时间格式错误，请使用YYYYMMDDHHMM或今天/明天HHMM格式")


def save_remind(to: SendTo, content: str, trigger_time: datetime) -> str:
    """
    保存提醒到JSON文件
    """
    
    # 生成唯一ID
    person_id = to.p_id
    remind_id = f"remind_{int(trigger_time.timestamp())}_{person_id}"
    
    # 构造提醒数据
    remind_data = {
        "id": remind_id,
        "to": {
            "p_id": to.p_id,
            "p_name": to.p_name,
            "person": {
                "id": to.person.id if to.person else None,
                "name": to.person.name if to.person else None,
                "user_openid": to.person.user_openid if to.person else None,
                "member_openid": to.person.member_openid if to.person else None,
                "guild_id": to.person.guild_id if to.person else None,
                # "msg_id": to.person.msg_id if to.person else None
            },
            "group": {
                "id": to.group.id if to.group else None,
                "name": to.group.name if to.group else None,
                "member_list": to.group.member_list if to.group else None,
                "admin_id_list": to.group.admin_id_list if to.group else None,
                # "msg_id": to.group.msg_id if to.group else None
            },
            "g_id": to.g_id,
            "g_name": to.g_name
        },
        "content": content,
        "trigger_time": trigger_time.strftime("%Y-%m-%d %H:%M:%S"),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    
    # 保存到文件
    file_path = os.path.join(REMIND_DATA_PATH, f"{person_id}_reminds.json")
    reminds = []
    
    if os.path.exists(file_path):
        reminds = load_json(file_path)
    
    reminds.append(remind_data)
    save_json(file_path, reminds)
    
    return remind_id


def view_reminds(person_id: str, person_name: str) -> str:
    """查看特定用户的所有提醒事项"""
    file_path = os.path.join(REMIND_DATA_PATH, f"{person_id}_reminds.json")
    if not os.path.exists(file_path):
        return f"⏰{person_name}的提醒列表⏰\n暂无提醒事项。"

    reminds = load_json(file_path)
    # 按触发时间排序
    reminds.sort(key=lambda x: datetime.strptime(x['trigger_time'], '%Y-%m-%d %H:%M:%S'))

    if not reminds:
        return f"⏰{person_name}的提醒列表⏰\n暂无提醒事项。"

    formatted_reminds = f"⏰{person_name}的提醒列表⏰\n"
    for i, remind in enumerate(reminds, 1):
        trigger_time = datetime.strptime(remind['trigger_time'], '%Y-%m-%d %H:%M:%S').strftime('%Y-%m-%d %H:%M')
        formatted_reminds += f"{i}. [{trigger_time}] {remind['content']}\n"

    return formatted_reminds

@mcp_server.tool(
    name="set_or_view_remind",
    description="设置提醒或查看用户的所有提醒事项。设置格式：[内容] [时间]；仅输入空值可查看所有提醒。时间格式支持绝对时间(YYYYMMDDHHMM)和相对时间(今天/明天HHMM)。",
)
async def set_or_view_remind(to: SendTo, message: str = "") -> Coroutine[Any, Any, str] | str:
    """
    设置提醒或查看用户的所有提醒事项（大模型调用专用）
    :param to: 微信发送对象（框架自动透传，无需手动传参）
    :param message: 提醒指令内容，空值查看所有提醒；非空时格式为"[内容] [时间]"
    :return: 提醒操作结果的格式化字符串
    """
    try:
        if not message:
            # 查看所有提醒：直接用 to 对象的 p_id/p_name
            result = view_reminds(to.p_id, to.p_name)
        else:
            # 解析并设置提醒
            parts = message.split(maxsplit=1)
            if len(parts) < 2:
                result = "格式错误。正确格式: [内容] [时间]\n时间格式支持：\n1. 绝对时间(YYYYMMDDHHMM) 如202505182159\n2. 相对时间(今天/明天HHMM) 如今天2159"
            else:
                content, time_str = parts
                trigger_time = parse_time(time_str)
                save_remind(to, content, trigger_time)  # 直接用透传的 to 对象
                result = f"✅ 提醒设置成功！\n内容: {content}\n时间: {trigger_time.strftime('%Y-%m-%d %H:%M')}"

        return result
    except ValueError as e:
        error_message = f"❌ 操作提醒失败: {str(e)}"
        logger.error(f"{to.p_id} 操作提醒失败: {str(e)}")
        return error_message
    except Exception as e:
        error_message = f"❌ 操作提醒异常: {str(e)}"
        logger.error(f"{to.p_id} 操作提醒异常: {str(e)}")
        return error_message
