/* owner: finance analytics
   reviewed */
-- Completed revenue in an IST period, excluding test users
SELECT ROUND(COALESCE(SUM(o.amount_inr), 0), 2) AS completed_revenue
FROM orders AS o
JOIN users AS u ON u.user_id = o.user_id
WHERE u.is_test = 0
	AND o.status = 'completed'
	AND datetime(o.created_at, '+330 minutes') >= :start
	AND datetime(o.created_at, '+330 minutes') <	:end;
