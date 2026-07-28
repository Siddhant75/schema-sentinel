{{ config(materialized='view') }}

-- Control: this compiles, but it incorrectly treats a platform shopper ID as a CRM customer ID.
select
  orders.order_id,
  cast(orders.shopper_id as varchar) as customer_id,
  orders.order_total
from {{ source('northstar', 'raw_orders') }} as orders
