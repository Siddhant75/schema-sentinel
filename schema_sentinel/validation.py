from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from schema_sentinel.models import (
    CounterfactualSimulation,
    MetricSnapshot,
    SimulationOutcome,
)


@dataclass(frozen=True)
class MigrationValidation:
    passed: bool
    row_count: int
    missing_customer_ids: int
    reason: str


@dataclass(frozen=True)
class NorthstarMigrationValidation:
    safe: MigrationValidation
    unsafe: MigrationValidation


SAFE_COMPATIBILITY_SQL = """
select
  orders.order_id,
  identity_map.customer_id,
  orders.order_total
from raw_orders as orders
join customer_identity_map as identity_map
  on orders.shopper_id = identity_map.shopper_id
"""

UNSAFE_DIRECT_REPLACEMENT_SQL = """
select
  orders.order_id,
  cast(orders.shopper_id as varchar) as customer_id,
  orders.order_total
from raw_orders as orders
"""


def validate_northstar_migrations() -> NorthstarMigrationValidation:
    """Run the safe and unsafe fixture migrations against an in-memory DuckDB."""
    import duckdb

    connection = duckdb.connect(":memory:")
    try:
        _load_northstar_fixture(connection)
        return NorthstarMigrationValidation(
            safe=_evaluate(connection, SAFE_COMPATIBILITY_SQL, expected_safe=True),
            unsafe=_evaluate(connection, UNSAFE_DIRECT_REPLACEMENT_SQL, expected_safe=False),
        )
    finally:
        connection.close()


def simulate_northstar_migrations() -> CounterfactualSimulation:
    """Compare the source contract, generated bridge, and unsafe substitution.

    This simulation is intentionally limited to the synthetic Northstar fixture.
    It is never used to manufacture numeric claims for a live DataHub catalog.
    """
    import duckdb

    connection = duckdb.connect(":memory:")
    try:
        _load_northstar_fixture(connection)
        baseline = _simulate(connection, "Baseline CRM identity", SAFE_COMPATIBILITY_SQL, True)
        generated = _simulate(connection, "Generated compatibility bridge", SAFE_COMPATIBILITY_SQL, True)
        unsafe = _simulate(connection, "Unsafe direct substitution", UNSAFE_DIRECT_REPLACEMENT_SQL, False)
        return CounterfactualSimulation(baseline=baseline, generated=generated, unsafe=unsafe)
    finally:
        connection.close()


def _load_northstar_fixture(connection: object) -> None:
    connection.execute(
        "create table raw_orders (order_id integer, shopper_id bigint, order_total decimal(10, 2))"
    )
    connection.execute(
        "create table customer_identity_map (shopper_id bigint, customer_id varchar)"
    )
    connection.executemany(
        "insert into raw_orders values (?, ?, ?)",
        [(1, 101, 49.99), (2, 102, 125.00), (3, 103, 19.50)],
    )
    connection.executemany(
        "insert into customer_identity_map values (?, ?)",
        [(101, "crm-7f1"), (102, "crm-8a2"), (103, "crm-7f1")],
    )


def _evaluate(connection: object, migration_sql: str, expected_safe: bool) -> MigrationValidation:
    row_count = connection.execute(
        f"select count(*) from ({migration_sql}) as migration"
    ).fetchone()[0]
    missing_customer_ids = connection.execute(
        f"""
        select count(*)
        from ({migration_sql}) as migration
        left join customer_identity_map as identity_map
          on migration.customer_id = identity_map.customer_id
        where identity_map.customer_id is null
        """
    ).fetchone()[0]
    passed = expected_safe and row_count == 3 and missing_customer_ids == 0
    reason = (
        "Compatibility migration preserves customer identity through customer_identity_map."
        if passed
        else "Direct shopper_id replacement does not preserve customer identity."
    )
    return MigrationValidation(
        passed=passed,
        row_count=row_count,
        missing_customer_ids=missing_customer_ids,
        reason=reason,
    )


def _simulate(
    connection: object,
    name: str,
    migration_sql: str,
    expected_safe: bool,
) -> SimulationOutcome:
    metrics = _metric_snapshot(connection, migration_sql)
    passes = (
        expected_safe
        and metrics.crm_identity_coverage == metrics.row_count
        and metrics.distinct_customers == 2
    )
    explanation = (
        "CRM coverage and customer-level metrics match the source contract."
        if passes
        else "Direct substitution loses CRM coverage and changes customer-level dashboard metrics."
    )
    return SimulationOutcome(
        name=name,
        metrics=metrics,
        passes_identity_invariants=passes,
        explanation=explanation,
    )


def _metric_snapshot(connection: object, migration_sql: str) -> MetricSnapshot:
    row_count = connection.execute(
        f"select count(*) from ({migration_sql}) as migration"
    ).fetchone()[0]
    coverage = connection.execute(
        f"""
        select count(*)
        from ({migration_sql}) as migration
        where exists (
          select 1
          from customer_identity_map as identity_map
          where migration.customer_id = identity_map.customer_id
        )
        """
    ).fetchone()[0]
    distinct_customers = connection.execute(
        f"select count(distinct customer_id) from ({migration_sql}) as migration"
    ).fetchone()[0]
    gross_revenue = connection.execute(
        f"select coalesce(sum(order_total), 0) from ({migration_sql}) as migration"
    ).fetchone()[0]
    average = Decimal(str(gross_revenue)) / Decimal(distinct_customers)
    return MetricSnapshot(
        row_count=int(row_count),
        crm_identity_coverage=int(coverage),
        distinct_customers=int(distinct_customers),
        gross_revenue=_money(gross_revenue),
        average_customer_ltv=_money(average),
    )


def _money(value: object) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
