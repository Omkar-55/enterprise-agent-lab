SELECT ROUND(1.0 * SUM(o.status = 'refunded') / COUNT(*), 4) AS refund_rate
FROM orders o JOIN users u ON u.user_id = o.user_id
WHERE u.is_test = 0
  AND datetime(o.created_at, '+330 minutes') >= :start
  AND datetime(o.created_at, '+330 minutes') < :end;
