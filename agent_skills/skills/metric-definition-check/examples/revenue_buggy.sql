-- First draft from the dashboard: looks right, but...
SELECT ROUND(SUM(amount_inr), 2) AS completed_revenue
FROM orders
WHERE status = 'completed'
  AND created_at >= :start
  AND created_at <  :end;
