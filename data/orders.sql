-- ShopAssist 订单表演示数据
-- 用途：让"查订单/查物流"路由有真实可查的数据；生产环境应接订单中心。

CREATE DATABASE IF NOT EXISTS shopassist DEFAULT CHARSET utf8mb4;
USE shopassist;

CREATE TABLE IF NOT EXISTS orders (
    order_id      VARCHAR(32)  NOT NULL PRIMARY KEY COMMENT '订单号',
    user_id       VARCHAR(32)  NOT NULL COMMENT '用户ID',
    status        VARCHAR(16)  NOT NULL COMMENT '状态：待发货/已发货/已签收/已退款',
    amount        DECIMAL(10,2) NOT NULL COMMENT '实付金额',
    logistics_no  VARCHAR(32)  DEFAULT NULL COMMENT '物流单号',
    carrier       VARCHAR(16)  DEFAULT NULL COMMENT '快递公司',
    created_at    DATETIME     NOT NULL COMMENT '下单时间',
    shipped_at    DATETIME     DEFAULT NULL COMMENT '发货时间',
    KEY idx_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='订单表';

INSERT INTO orders (order_id, user_id, status, amount, logistics_no, carrier, created_at, shipped_at)
VALUES
('SO20261201001', 'U1001', '已签收', 299.00, 'SF1234567890', '顺丰', '2026-12-01 10:20:00', '2026-12-01 18:00:00'),
('SO20261202002', 'U1001', '已发货', 89.90,  'YT9876543210', '圆通', '2026-12-02 09:15:00', '2026-12-02 20:10:00'),
('SO20261203003', 'U1002', '待发货', 1580.00, NULL,         NULL,   '2026-12-03 21:40:00', NULL),
('SO20261204004', 'U1003', '已退款', 45.00,  'ZTO55556666', '中通', '2026-12-04 11:05:00', '2026-12-04 16:30:00');
