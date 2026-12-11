# -*- coding: utf-8 -*-
"""查询类目识别：先判类目，再在 Milvus 里按 doc_title 前缀过滤，减少跨类干扰。"""
from __future__ import annotations

# 类目 -> 关键词（命中任意一个即归到该类目）
RULES = {
    "退款": ["退款", "退钱", "钱什么时候", "到账", "仅退款"],
    "退货换货": ["退货", "换货", "寄回", "七天无理由", "无理由"],
    "物流": ["物流", "快递", "发货", "签收", "派送", "运单", "丢件", "破损"],
    "发票": ["发票", "开票", "抬头", "税号", "专票", "红冲"],
    "价保": ["价保", "降价", "差价", "保价"],
    "会员": ["会员", "积分", "成长值", "黑卡", "等级", "权益"],
    "优惠": ["优惠券", "满减", "秒杀", "活动", "折扣", "红包", "新人"],
    "特殊品类": ["生鲜", "数码", "美妆", "服饰", "定制", "大件", "冷链"],
    "支付": ["支付", "扣款", "分期", "花呗", "银行卡", "对公", "重复扣"],
    "平台规则": ["纠纷", "投诉", "申诉", "隐私", "评价", "虚假交易", "保障"],
}


def infer_category(query: str) -> str | None:
    """返回类目名；识别不出返回 None（不过滤，全库检索）。"""
    q = query or ""
    best, best_hits = None, 0
    for cat, words in RULES.items():
        hits = sum(1 for w in words if w in q)
        if hits > best_hits:
            best, best_hits = cat, hits
    return best if best_hits > 0 else None


# 类目对应的标题前缀（人工文档与合成文档标题不完全一致，用 OR 兼容）
PREFIXES = {
    "退款": ["退款"],
    "退货换货": ["退货", "换货"],
    "物流": ["物流", "配送", "运费", "延误"],
    "发票": ["发票"],
    "价保": ["价保"],
    "会员": ["会员", "积分"],
    "优惠": ["优惠", "券", "活动", "秒杀"],
    "特殊品类": ["特殊品类", "生鲜", "数码", "服饰", "美妆", "冷链", "大件"],
    "支付": ["支付", "结算"],
    "平台规则": ["平台", "纠纷", "隐私", "评价", "交易"],
}


def expr_for(category: str | None) -> str | None:
    """生成 Milvus 过滤表达式：doc_title like 'A%' or doc_title like 'B%'。"""
    if not category:
        return None
    prefixes = PREFIXES.get(category) or [category]
    return " or ".join(f'doc_title like "{p}%"' for p in prefixes)
