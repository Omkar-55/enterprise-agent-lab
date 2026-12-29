-- Completed revenue in an IST period, excluding test users
select round(coalesce(sum(o.amount_inr), 0), 2) as completed_revenue
from orders as o
join users as u on u.user_id = o.user_id
where u.is_test = 0
  and o.status = 'completed'
  and datetime(o.created_at, '+330 minutes') >= :start
  and datetime(o.created_at, '+330 minutes') <  :end;
