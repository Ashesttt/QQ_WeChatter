import base64
import hashlib
import hmac
import time
from typing import Dict, List

from loguru import logger

from wechatter.config import config
from wechatter.utils import post_request_json


def mass_send_webhook_msg(webhook_name_list: List[str], message: str) -> None:
    """
    批量发送消息到 webhook
    :param webhook_name_list: webhook 名称列表
    :param message: 消息内容
    """
    for webhook_name in webhook_name_list:
        send_webhook_msg(webhook_name, message)


def send_webhook_msg(webhook_name: str, message: str) -> None:
    """
    发送消息到指定的 webhook
    :param webhook_name: webhook 名称（对应配置中的 webhook_list）
    :param message: 消息内容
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
            payload = _generate_feishu_payload(message, webhook_info.get("secret", ""))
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


def _generate_feishu_payload(message: str, secret: str = "") -> Dict:
    """
    构造飞书自定义机器人消息 payload
    :param message: 消息内容
    :param secret: 签名密钥（可选）
    :return: payload
    """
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
