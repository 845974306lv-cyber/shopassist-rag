# -*- coding: utf-8 -*-
"""大模型 Key 缺失时的降级：不应抛 ascii 编码错误，而应给友好提示。"""
from qa.generator import Generator


def test_placeholder_key_is_not_ready():
    g = Generator()
    assert g._key_ready() is False


def test_stream_returns_friendly_message():
    g = Generator()
    text = "".join(g.stream("退款多久到账", "context"))
    assert "未配置大模型 API Key" in text


def test_answer_returns_friendly_message():
    g = Generator()
    text = g.answer("退款多久到账", "context")
    assert "未配置大模型 API Key" in text
