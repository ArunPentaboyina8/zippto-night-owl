
import duckdb
con = duckdb.connect('data/zippto.duckdb', read_only=True)
q = lambda t, s: (print('##', t), print(con.execute(s).df().to_string(), "\n"))
q('promo by group at night', "select experiment_group, promo_code, count(*) from delivered where since_launch and is_night group by all order by all")
q('fee compliance', "select experiment_group, is_night, delivery_fee, count(*) from delivered where since_launch group by all order by all")
q('assigned users with any pre order', "select a.experiment_group, count(*) users, count(p.customer_id) with_pre from assignment a left join (select distinct customer_id from delivered where not since_launch) p using(customer_id) group by 1")
q('assigned users with any post order', "select a.experiment_group, count(*) users, count(p.customer_id) with_post from assignment a left join (select distinct customer_id from delivered where since_launch) p using(customer_id) group by 1")
q('customers with night orders in non-night city?', "select c.city, count(distinct d.customer_id) from delivered d join customers c using(customer_id) where is_night group by 1")
q('customer city vs order city mismatch', "select count(*) from delivered d join customers c using(customer_id) where c.city<>d.city")
q('weekly night orders per group', "select week, experiment_group, count(*) from delivered where is_night group by all order by all")
