SELECT COUNT(o.user_id) AS active_buyers
FROM orders o JOIN users u ON u.user_id = o.user_id
WHERE u.is_test = 0 AND o.status = 'completed'
  AND datetime(o.created_at, '+330 minutes') >= :start
  AND datetime(o.created_at, '+330 minutes') < :end;
