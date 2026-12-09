# -*- coding: utf-8 -*-
"""P4：工单自动分派、知识库版本与回滚、A/B 统计。"""
from tests.conftest import auth


def _order(client, token):
    r = client.get("/api/orders", headers=auth(token))
    return [o for o in r.json() if o["status"] != "已退款"][0]


def test_auto_assign_by_type(client, user_token, agent_token):
    order = _order(client, user_token)
    t = client.post("/api/tickets", json={
        "order_no": order["order_no"], "type": "物流", "description": "物流分派测试",
    }, headers=auth(user_token)).json()
    assert t["assignee"].startswith("物流组"), t["assignee"]

    detail = client.get(f"/api/tickets/{t['ticket_no']}", headers=auth(agent_token)).json()
    assert "自动分派" in detail["events"][0]["note"]


def test_kb_versions_and_rollback(client, admin_token):
    body_v1 = "# 版本测试\n\n## 第一节\n\n第一版内容。\n"
    body_v2 = "# 版本测试\n\n## 第一节\n\n第二版内容。\n"

    r = client.post("/api/kb/upload",
                    files={"file": ("ver-test.md", body_v1.encode(), "text/markdown")},
                    headers=auth(admin_token))
    assert r.status_code == 200
    assert r.json()["version"] == 1

    r = client.post("/api/kb/upload",
                    files={"file": ("ver-test.md", body_v2.encode(), "text/markdown")},
                    headers=auth(admin_token))
    assert r.status_code == 200
    assert r.json()["version"] == 2

    versions = client.get("/api/kb/docs/ver-test.md/versions", headers=auth(admin_token)).json()
    assert len(versions) >= 2

    r = client.post("/api/kb/docs/ver-test.md/rollback", json={"version": 1},
                    headers=auth(admin_token))
    assert r.status_code == 200
    assert r.json()["rolled_back_to"] == 1

    # 清理
    client.delete("/api/kb/docs/ver-test.md", headers=auth(admin_token))


def test_rollback_forbidden_for_agent(client, agent_token):
    r = client.post("/api/kb/docs/refund.md/rollback", json={"version": 1},
                    headers=auth(agent_token))
    assert r.status_code == 403


def test_ab_metrics(client, agent_token, db):
    from backend.models import Conversation

    db.add(Conversation(session_id="ab1", question="q1", answer="a", route="policy",
                        quality="ok", latency_ms=500, retrieval_mode="hybrid",
                        variant="A"))
    db.add(Conversation(session_id="ab2", question="q2", answer="a", route="policy",
                        quality="bad", latency_ms=1500, retrieval_mode="hybrid_rerank",
                        variant="B"))
    db.commit()

    r = client.get("/api/metrics/ab", headers=auth(agent_token))
    assert r.status_code == 200
    data = r.json()
    modes = {g["mode"] for g in data["groups"]}
    assert "hybrid" in modes and "hybrid_rerank" in modes
    assert isinstance(data["experiment_enabled"], bool)


def test_ab_forbidden_for_user(client, user_token):
    assert client.get("/api/metrics/ab", headers=auth(user_token)).status_code == 403
