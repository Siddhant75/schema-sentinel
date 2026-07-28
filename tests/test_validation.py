from schema_sentinel.validation import validate_northstar_migrations


def test_safe_compatibility_migration_preserves_customer_identity() -> None:
    result = validate_northstar_migrations()

    assert result.safe.passed is True
    assert result.safe.row_count == 3
    assert result.safe.missing_customer_ids == 0


def test_unsafe_direct_replacement_is_rejected() -> None:
    result = validate_northstar_migrations()

    assert result.unsafe.passed is False
    assert result.unsafe.missing_customer_ids == 3
    assert "customer identity" in result.unsafe.reason.lower()
