# -*- coding: utf-8 -*-
"""生活服务意图：餐厅问题不走售后政策库。"""
from qa import life


def test_life_intent_detection():
    assert life.is_life_query("这家店怎么样")
    assert life.is_life_query("帮我推荐一家停车方便的餐厅")
    assert life.is_life_query("退款多久到账") is False


def test_find_restaurant_by_name():
    name = life.load_restaurants()[0]["name"]
    r = life.find_restaurant(f"帮我分析一下「{name}」适不适合带家人去")
    assert r is not None
    assert r["name"] == name


def test_context_has_key_fields():
    r = life.load_restaurants()[0]
    ctx = life.context(r)
    assert "【餐厅】" in ctx
    assert "停车" in ctx
    assert "推荐菜" in ctx


def test_recommend_returns_items():
    recs = life.recommend(["停车方便"], 3)
    assert len(recs) == 3
    assert all("name" in r for r in recs)


def test_refers_to_this_shop():
    assert life.refers_to_this("这家店怎么样")
    assert life.refers_to_this("哪家店停车方便") is False


def test_prefs_from_query():
    assert "停车方便" in life.prefs_from("停车方便又好吃")
    assert "口感" in life.prefs_from("停车方便又好吃")
