# -*- coding: utf-8 -*-
"""评价洞察：来自 14 万条评论的离线 ABSA 聚合结果。"""
from pathlib import Path

import pytest

from base import Config
from tests.conftest import auth


def _insight_file() -> Path:
    return Path(Config().DATA_DIR) / "review_insights.json"


def test_review_insights_requires_login(client):
    assert client.get("/api/review-insights").status_code == 401


def test_review_insights_structure(client, user_token):
    if not _insight_file().exists():
        pytest.skip("尚未生成 review_insights.json（运行 tools/build_review_insights.py）")

    r = client.get("/api/review-insights", headers=auth(user_token))
    assert r.status_code == 200
    data = r.json()

    assert data["meta"]["sample"] > 0
    assert len(data["aspects"]) == 20
    assert "positive_rate" in data["overall"]
    assert isinstance(data["top_negative"], list)

    # 每个方面都要有中文名和正负计数
    for a in data["aspects"]:
        assert a["name_cn"]
        assert a["mentioned"] >= 0
        assert 0 <= a["negative_rate"] <= 1
