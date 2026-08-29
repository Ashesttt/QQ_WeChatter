import base64
import hashlib
import hmac
import time
from typing import Dict, List

from loguru import logger

from wechatter.config import config
from wechatter.utils import post_request_json


def mass_send_webhook_msg(
    webhook_name_list: List[str], message: str, card_style: str = "", title: str = ""
) -> None:
    """
    批量发送消息到 webhook
    :param webhook_name_list: webhook 名称列表
    :param message: 消息内容
    :param card_style: 卡片风格（cute=可爱 / tech=科技感，空字符串=纯文本）
    :param title: 卡片标题（仅卡片消息时使用）
    """
    for webhook_name in webhook_name_list:
        send_webhook_msg(webhook_name, message, card_style, title)


def send_webhook_msg(
    webhook_name: str, message: str, card_style: str = "", title: str = ""
) -> None:
    """
    发送消息到指定的 webhook
    :param webhook_name: webhook 名称（对应配置中的 webhook_list）
    :param message: 消息内容
    :param card_style: 卡片风格（cute=可爱 / tech=科技感，空字符串=纯文本）
    :param title: 卡片标题（仅卡片消息时使用）
    """
    webhook_dict: Dict = config.get("webhook_list", {}) or {}
    webhook_info = webhook_dict.get(webhook_name)
    if not webhook_info:
        logger.error(f"webhook 不存在，请检查配置文件中的 webhook_list: {webhook_name}")
        return

    webhook_type = webhook_info.get("type", "")
    url = webhook_info.get("url", "")
    if not url:
        logger.error(f"webhook 的 url 为空，请检查配置文件: {webhook_name}")
        return

    try:
        if webhook_type == "feishu":
            payload = _generate_feishu_payload(
                message, webhook_info.get("secret", ""), card_style, title
            )
        else:
            logger.error(f"不支持的 webhook 类型，第一期仅支持 feishu: {webhook_type}")
            return
    except Exception as e:
        logger.error(f"构造 webhook 消息失败: {webhook_name}，错误信息：{str(e)}")
        return

    try:
        response = post_request_json(url=url, json=payload)
        # 飞书返回 {"code": 0, "msg": "success"}（新）或 {"StatusCode": 0, ...}（旧）
        code = response.get("code", response.get("StatusCode", -1))
        if code == 0:
            logger.info(f"webhook 消息发送成功: {webhook_name}")
        else:
            logger.error(
                f"webhook 消息发送失败: {webhook_name}，返回信息：{response}"
            )
    except Exception as e:
        logger.error(f"webhook 消息发送失败: {webhook_name}，错误信息：{str(e)}")


def _generate_feishu_payload(
    message: str, secret: str = "", card_style: str = "", title: str = ""
) -> Dict:
    """
    构造飞书自定义机器人消息 payload
    :param message: 消息内容
    :param secret: 签名密钥（可选）
    :param card_style: 卡片风格（cute=可爱 / tech=科技感，空字符串=纯文本）
    :param title: 卡片标题（仅卡片消息时使用）
    :return: payload
    """
    payload = None
    if card_style:
        try:
            payload = _generate_feishu_card_payload(message, card_style, title)
        except Exception as e:
            # 卡片构造失败时回退为纯文本，保证消息不丢
            logger.warning(f"构造飞书卡片消息失败，回退为纯文本: {str(e)}")
    if payload is None:
        payload = {
            "msg_type": "text",
            "content": {
                "text": message,
            },
        }
    if secret:
        timestamp = str(int(time.time()))
        payload["timestamp"] = timestamp
        payload["sign"] = _generate_feishu_sign(timestamp, secret)
    return payload


# 卡片风格注册表：header 颜色模板、标题装饰、脚注文案、脚注时间格式
CARD_STYLES = {
    "cute": {
        "template": "wathet",
        "header_fmt": "🌸 {title} 🌸",
        "footer_fmt": "🎀 薯仔给哥哥姐姐们准时送达 · {time}",
        "time_fmt": "%H:%M",
    },
    "tech": {
        "template": "indigo",
        "header_fmt": "▍{title}",
        "footer_fmt": "⌁ WeChatter · {time}",
        "time_fmt": "%Y-%m-%d %H:%M",
    },
}


def _generate_feishu_card_payload(message: str, card_style: str, title: str) -> Dict:
    """
    构造飞书卡片消息 payload（msg_type: interactive）
    :param message: 消息内容（作为 lark_md 正文）
    :param card_style: 卡片风格（cute=可爱 / tech=科技感）
    :param title: 卡片标题
    :return: payload
    """
    style = CARD_STYLES.get(card_style)
    if not style:
        raise ValueError(
            f"不支持的卡片风格: {card_style}，可选值: {list(CARD_STYLES.keys())}"
        )
    header_title = style["header_fmt"].format(title=title or "定时推送")
    footer = style["footer_fmt"].format(time=time.strftime(style["time_fmt"]))
    return {
        "msg_type": "interactive",
        "card": {
            "config": {
                "wide_screen_mode": True,
            },
            "header": {
                "template": style["template"],
                "title": {
                    "tag": "plain_text",
                    "content": header_title,
                },
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": message,
                    },
                },
                {
                    "tag": "hr",
                },
                {
                    "tag": "note",
                    "elements": [
                        {
                            "tag": "plain_text",
                            "content": footer,
                        },
                    ],
                },
            ],
        },
    }


def _generate_feishu_sign(timestamp: str, secret: str) -> str:
    """
    生成飞书自定义机器人签名（HMAC-SHA256，key 为 timestamp\\nsecret，内容为空）
    :param timestamp: 秒级时间戳字符串
    :param secret: 签名密钥
    :return: base64 编码后的签名
    """
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(
        string_to_sign.encode("utf-8"), digestmod=hashlib.sha256
    ).digest()
    sign = base64.b64encode(hmac_code).decode("utf-8")
    return sign
