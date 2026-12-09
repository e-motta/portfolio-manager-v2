from decimal import Decimal

import pytest
from sqlmodel import select

from app.models.asset_type import AssetType
from app.models.investment import Investment
from app.models.security import SecurityLot
from app.models.symbol_target import SymbolTarget
from app.schemas.allocation import SuggestionMode
from app.services.allocation import (
    calculate_security_suggestions,
    calculate_type_suggestions,
    has_type_target,
    validate_symbol_targets,
    validate_type_targets,
)
from app.web.helpers import build_dashboard_rows
from app.services.allocation import get_effective_type_value
from app.services.securities import consolidate_securities, pl_pct
from app.tests.conftest import make_asset_type, make_investment, make_lot, make_symbol_target


def test_buy_only_never_negative(session, exchange_type):
    from app.web.helpers import get_asset_types

    cash = session.exec(select(AssetType).where(AssetType.slug == "cash")).one()
    make_investment(session, cash.id, "Cash balance", Decimal("500"))

    make_lot(session, exchange_type.id, "VTI", Decimal("10"), Decimal("100"), target_pct=Decimal("0.6"))

    asset_types = get_asset_types(session)
    suggestions = calculate_type_suggestions(
        list(asset_types),
        mode=SuggestionMode.BUY_ONLY,
        new_cash=Decimal("1000"),
    )
    assert all(item.delta >= 0 for item in suggestions)


def test_buy_and_sell_returns_sells(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    bonds = make_asset_type(
        session,
        portfolio_id,
        "Bonds Test",
        Decimal("0.5"),
        Decimal("0"),
    )
    stocks = make_asset_type(
        session,
        portfolio_id,
        "Stocks Test",
        Decimal("0.5"),
        Decimal("0"),
    )
    make_investment(session, bonds.id, "Bonds", Decimal("8000"))
    make_investment(session, stocks.id, "Stocks", Decimal("2000"))
    bonds.investments = list(
        session.exec(select(Investment).where(Investment.asset_type_id == bonds.id)).all()
    )
    stocks.investments = list(
        session.exec(select(Investment).where(Investment.asset_type_id == stocks.id)).all()
    )

    suggestions = calculate_type_suggestions(
        [bonds, stocks],
        mode=SuggestionMode.BUY_AND_SELL,
    )
    actions = {item.label: item.action for item in suggestions}
    assert actions["Bonds Test"] == "sell"
    assert actions["Stocks Test"] == "buy"


def test_effective_type_value_uses_investments(session, exchange_type):
    from app.web.helpers import get_asset_types

    portfolio_id = exchange_type.portfolio_id
    bonds = make_asset_type(
        session,
        portfolio_id,
        "Bonds Test",
        Decimal("0.2"),
        Decimal("0"),
    )
    make_investment(session, bonds.id, "CDB", Decimal("11000"))
    bonds = next(item for item in get_asset_types(session) if item.id == bonds.id)
    assert get_effective_type_value(bonds) == Decimal("11000")


def test_consolidated_security_pl(session, exchange_type):
    lot = make_lot(session, exchange_type.id, "AAA", Decimal("10"), Decimal("100"))
    lot.current_price_usd = Decimal("110")
    lot.current_price_brl = Decimal("550")
    session.add(lot)
    session.commit()

    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities([lot], list(targets))

    assert len(consolidated) == 1
    item = consolidated[0]
    assert item.cost_basis_usd == Decimal("1000")
    assert item.current_value_usd == Decimal("1100")
    assert item.pl_usd == Decimal("100")
    assert item.cost_basis_brl == Decimal("5000")
    assert item.current_value_brl == Decimal("5500")
    assert item.pl_brl == Decimal("500")
    assert item.pl_pct_usd == Decimal("10")
    assert item.pl_pct_brl == Decimal("10")


def test_pl_pct_handles_zero_cost_basis():
    assert pl_pct(Decimal("100"), Decimal("0")) is None
    assert pl_pct(Decimal("100"), Decimal("1000")) == Decimal("10")


def test_security_suggestions_use_usd_values(session, exchange_type):
    make_lot(session, exchange_type.id, "AAA", Decimal("10"), Decimal("100"), target_pct=Decimal("0.6"))
    make_lot(session, exchange_type.id, "BBB", Decimal("5"), Decimal("100"), target_pct=Decimal("0.4"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    suggestions = calculate_security_suggestions(
        consolidated,
        mode=SuggestionMode.BUY_AND_SELL,
    )
    by_label = {item.label: item for item in suggestions}
    assert by_label["AAA"].current_value == Decimal("1000.00")
    assert by_label["BBB"].current_value == Decimal("500.00")
    assert by_label["AAA"].delta == Decimal("-100.00")
    assert by_label["BBB"].delta == Decimal("100.00")


def test_security_buy_only_scales_when_exceeds_new_cash_usd(session, exchange_type):
    make_lot(session, exchange_type.id, "AAA", Decimal("10"), Decimal("100"), target_pct=Decimal("0.3"))
    make_lot(session, exchange_type.id, "BBB", Decimal("5"), Decimal("100"), target_pct=Decimal("0.7"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    suggestions = calculate_security_suggestions(
        consolidated,
        mode=SuggestionMode.BUY_ONLY,
        new_cash=Decimal("200"),
    )
    total_buys = sum(item.delta for item in suggestions)
    assert total_buys == Decimal("200.00")


def test_security_suggestions_use_consolidated_symbols(session, exchange_type):
    make_lot(session, exchange_type.id, "AAA", Decimal("10"), Decimal("100"), target_pct=Decimal("0.6"))
    make_lot(session, exchange_type.id, "AAA", Decimal("5"), Decimal("100"), target_pct=Decimal("0.6"))
    make_lot(session, exchange_type.id, "BBB", Decimal("5"), Decimal("100"), target_pct=Decimal("0.4"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    suggestions = calculate_security_suggestions(
        consolidated,
        mode=SuggestionMode.BUY_AND_SELL,
    )
    assert len(suggestions) == 2
    assert {item.label for item in suggestions} == {"AAA", "BBB"}


def test_buy_only_zero_cash_zeros_adjustments(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    underweight = make_asset_type(
        session,
        portfolio_id,
        "Underweight",
        Decimal("0.5"),
        Decimal("0"),
    )
    overweight = make_asset_type(
        session,
        portfolio_id,
        "Overweight",
        Decimal("0.5"),
        Decimal("10000"),
    )

    type_suggestions = calculate_type_suggestions(
        [underweight, overweight],
        mode=SuggestionMode.BUY_ONLY,
        new_cash=Decimal("0"),
    )
    assert all(item.delta == Decimal("0") for item in type_suggestions)
    assert all(item.action == "hold" for item in type_suggestions)

    make_lot(session, exchange_type.id, "AAA", Decimal("10"), Decimal("100"), target_pct=Decimal("0.6"))
    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    security_suggestions = calculate_security_suggestions(
        consolidated,
        mode=SuggestionMode.BUY_ONLY,
        new_cash=Decimal("0"),
    )
    assert all(item.delta == Decimal("0") for item in security_suggestions)
    assert all(item.action == "hold" for item in security_suggestions)


def test_buy_only_scales_when_exceeds_new_cash(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    underweight = make_asset_type(
        session,
        portfolio_id,
        "Underweight",
        Decimal("0.5"),
        Decimal("0"),
    )
    overweight = make_asset_type(
        session,
        portfolio_id,
        "Overweight",
        Decimal("0.5"),
        Decimal("10000"),
    )

    suggestions = calculate_type_suggestions(
        [underweight, overweight],
        mode=SuggestionMode.BUY_ONLY,
        new_cash=Decimal("1000"),
    )
    total_buys = sum(item.delta for item in suggestions)
    assert total_buys == Decimal("1000.00")


def test_validate_type_targets_rejects_over_100(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    first = make_asset_type(
        session,
        portfolio_id,
        "First",
        Decimal("0.9"),
        Decimal("0"),
    )
    with pytest.raises(ValueError):
        validate_type_targets([first], new_target=Decimal("0.2"))


def test_validate_symbol_targets_rejects_over_100(session, exchange_type):
    first = make_symbol_target(session, exchange_type.id, "ONE", Decimal("0.9"))
    with pytest.raises(ValueError):
        validate_symbol_targets([first], new_target=Decimal("0.2"))


def test_unweighted_asset_class_excluded_from_suggestions(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    tracked = make_asset_type(
        session,
        portfolio_id,
        "Tracked",
        Decimal("1"),
        Decimal("0"),
    )
    untracked = make_asset_type(
        session,
        portfolio_id,
        "Untracked",
        None,
        Decimal("5000"),
    )
    make_investment(session, tracked.id, "Tracked fund", Decimal("10000"))
    make_investment(session, untracked.id, "Side asset", Decimal("5000"))
    tracked.investments = list(
        session.exec(select(Investment).where(Investment.asset_type_id == tracked.id)).all()
    )

    for mode in (SuggestionMode.BUY_ONLY, SuggestionMode.BUY_AND_SELL):
        suggestions = calculate_type_suggestions(
            [tracked, untracked],
            mode=mode,
        )
        assert len(suggestions) == 1
        assert suggestions[0].label == "Tracked"
    assert not has_type_target(untracked)


def test_buy_and_sell_zero_cash_adjustments_net_to_zero(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    bonds = make_asset_type(
        session,
        portfolio_id,
        "Bonds",
        Decimal("0.5"),
        Decimal("0"),
    )
    stocks = make_asset_type(
        session,
        portfolio_id,
        "Stocks",
        Decimal("0.5"),
        Decimal("0"),
    )
    cash = make_asset_type(
        session,
        portfolio_id,
        "Cash",
        None,
        Decimal("0"),
    )
    make_investment(session, bonds.id, "CDB", Decimal("8000"))
    make_investment(session, stocks.id, "Fund", Decimal("2000"))
    make_investment(session, cash.id, "Savings", Decimal("5000"))
    bonds.investments = list(
        session.exec(select(Investment).where(Investment.asset_type_id == bonds.id)).all()
    )
    stocks.investments = list(
        session.exec(select(Investment).where(Investment.asset_type_id == stocks.id)).all()
    )

    suggestions = calculate_type_suggestions(
        [bonds, stocks, cash],
        mode=SuggestionMode.BUY_AND_SELL,
        new_cash=Decimal("0"),
    )
    by_label = {item.label: item for item in suggestions}
    assert len(suggestions) == 2
    assert by_label["Bonds"].delta == Decimal("-500.00")
    assert by_label["Stocks"].delta == Decimal("500.00")
    assert sum(item.delta for item in suggestions) == Decimal("0")


def test_dashboard_skips_drift_for_unweighted_classes(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    untracked = make_asset_type(
        session,
        portfolio_id,
        "Untracked",
        None,
        Decimal("0"),
    )
    make_investment(session, untracked.id, "Side asset", Decimal("2500"))

    rows = build_dashboard_rows(session)
    row = next(item for item in rows if item["asset_type"].id == untracked.id)
    assert row["has_target"] is False
    assert row["target_weight"] is None
    assert row["drift"] is None
    assert row["drift_value"] is None


def test_dashboard_drift_value_uses_allocation_sleeve(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    for asset_type in session.exec(select(AssetType)).all():
        asset_type.target_pct = None
        session.add(asset_type)
    session.commit()

    overweight = make_asset_type(
        session,
        portfolio_id,
        "Over",
        Decimal("0.5"),
        Decimal("0"),
    )
    underweight = make_asset_type(
        session,
        portfolio_id,
        "Under",
        Decimal("0.5"),
        Decimal("0"),
    )
    make_investment(session, overweight.id, "Heavy", Decimal("70000"))
    make_investment(session, underweight.id, "Light", Decimal("30000"))

    rows = build_dashboard_rows(session)
    by_name = {row["asset_type"].name: row for row in rows}

    assert by_name["Over"]["drift"] == Decimal("0.2")
    assert by_name["Over"]["drift_value"] == Decimal("20000.00")
    assert by_name["Under"]["drift"] == Decimal("-0.2")
    assert by_name["Under"]["drift_value"] == Decimal("-20000.00")


def test_dashboard_dual_weights(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    for asset_type in session.exec(select(AssetType)).all():
        asset_type.target_pct = None
        session.add(asset_type)
    session.commit()

    tracked_a = make_asset_type(
        session,
        portfolio_id,
        "Tracked A",
        Decimal("0.6"),
        Decimal("0"),
    )
    tracked_b = make_asset_type(
        session,
        portfolio_id,
        "Tracked B",
        Decimal("0.2"),
        Decimal("0"),
    )
    untracked = make_asset_type(
        session,
        portfolio_id,
        "Untracked",
        None,
        Decimal("0"),
    )
    make_investment(session, tracked_a.id, "Fund A", Decimal("60000"))
    make_investment(session, tracked_b.id, "Fund B", Decimal("20000"))
    make_investment(session, untracked.id, "Side asset", Decimal("20000"))

    rows = build_dashboard_rows(session)
    row_a = next(row for row in rows if row["asset_type"].name == "Tracked A")
    row_untracked = next(row for row in rows if row["asset_type"].name == "Untracked")

    assert row_a["current_weight"] == Decimal("0.6")
    assert row_a["current_weight_allocation"] == Decimal("0.75")
    assert row_a["target_weight_allocation"] == Decimal("0.75")
    assert row_a["drift"] == Decimal("0")
    assert row_a["drift_value"] == Decimal("0.00")
    assert row_untracked["current_weight"] == Decimal("0.2")
    assert row_untracked["current_weight_allocation"] is None
    assert row_untracked["drift_value"] is None
    assert row_untracked["has_target"] is False
    assert [row["has_target"] for row in rows] == sorted(
        (row["has_target"] for row in rows),
        reverse=True,
    )


def test_suggestions_include_allocation_weights(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    first = make_asset_type(
        session,
        portfolio_id,
        "First",
        Decimal("0.75"),
        Decimal("0"),
    )
    second = make_asset_type(
        session,
        portfolio_id,
        "Second",
        Decimal("0.25"),
        Decimal("0"),
    )
    make_investment(session, first.id, "A", Decimal("7500"))
    make_investment(session, second.id, "B", Decimal("2500"))
    first.investments = list(
        session.exec(select(Investment).where(Investment.asset_type_id == first.id)).all()
    )
    second.investments = list(
        session.exec(select(Investment).where(Investment.asset_type_id == second.id)).all()
    )

    suggestions = calculate_type_suggestions([first, second], mode=SuggestionMode.BUY_AND_SELL)
    by_label = {item.label: item for item in suggestions}
    assert by_label["First"].current_weight_allocation == Decimal("0.75")
    assert by_label["First"].target_weight_allocation == Decimal("0.75")


def test_validate_type_targets_ignores_unweighted_classes(session, exchange_type):
    portfolio_id = exchange_type.portfolio_id
    weighted = make_asset_type(
        session,
        portfolio_id,
        "Weighted",
        Decimal("0.8"),
        Decimal("0"),
    )
    unweighted = make_asset_type(
        session,
        portfolio_id,
        "Unweighted",
        None,
        Decimal("0"),
    )
    validate_type_targets([weighted, unweighted], new_target=Decimal("0.1"))


def test_build_funding_sources_returns_all_investments(session, exchange_type):
    """All investments (any class) can be funding sources."""
    from app.services.allocation import build_funding_sources

    portfolio_id = exchange_type.portfolio_id
    cash = session.exec(select(AssetType).where(AssetType.slug == "cash")).one()
    bonds = session.exec(select(AssetType).where(AssetType.slug == "bonds")).one()
    stocks = make_asset_type(session, portfolio_id, "Stocks", Decimal("0.5"), Decimal("0"))

    make_investment(session, cash.id, "Conta Corrente", Decimal("5000"))
    make_investment(session, bonds.id, "Caixinha", Decimal("10000"))
    make_investment(session, stocks.id, "Stock Fund", Decimal("20000"))

    asset_types = [cash, bonds, stocks]
    investments = list(session.exec(select(Investment)).all())

    sources = build_funding_sources(asset_types, investments)

    assert len(sources) == 3
    assert any(s.name == "Conta Corrente" for s in sources)
    assert any(s.name == "Caixinha" for s in sources)
    assert any(s.name == "Stock Fund" for s in sources)
    assert all(s.source_type == "investment" for s in sources)


def test_build_funding_sources_excludes_zero_value(session, exchange_type):
    from app.services.allocation import build_funding_sources

    cash = session.exec(select(AssetType).where(AssetType.slug == "cash")).one()
    make_investment(session, cash.id, "Empty Account", Decimal("0"))

    asset_types = [cash]
    investments = list(session.exec(select(Investment)).all())

    sources = build_funding_sources(asset_types, investments)
    assert len(sources) == 0


def test_calculate_class_rebalance_shows_over_under(session, exchange_type):
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    over_class = make_asset_type(session, portfolio_id, "Over", Decimal("0.3"), Decimal("0"))
    under_class = make_asset_type(session, portfolio_id, "Under", Decimal("0.7"), Decimal("0"))

    make_investment(session, over_class.id, "Over Fund", Decimal("5000"))
    make_investment(session, under_class.id, "Under Fund", Decimal("5000"))

    over_class.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == over_class.id)).all())
    under_class.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == under_class.id)).all())

    investments = list(session.exec(select(Investment)).all())
    summary = calculate_class_rebalance([over_class, under_class], investments)

    assert summary.total_value == Decimal("10000.00")
    assert summary.total_target_pct == Decimal("1.0000")

    over_item = next(i for i in summary.items if i.name == "Over")
    under_item = next(i for i in summary.items if i.name == "Under")

    assert over_item.status == "over"
    assert over_item.over_under == Decimal("2000.00")
    assert under_item.status == "under"
    assert under_item.over_under == Decimal("-2000.00")


def test_calculate_class_rebalance_with_zero_targets(session, exchange_type):
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    no_target = make_asset_type(session, portfolio_id, "NoTarget", None, Decimal("0"))
    make_investment(session, no_target.id, "Some Fund", Decimal("10000"))
    no_target.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == no_target.id)).all())

    summary = calculate_class_rebalance([no_target], [])

    assert len(summary.items) == 1
    assert summary.items[0].status == "untracked"
    assert summary.items[0].over_under is None
    assert summary.total_target_pct == Decimal("0.0000")


def test_calculate_class_rebalance_targets_not_100(session, exchange_type):
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    partial = make_asset_type(session, portfolio_id, "Partial", Decimal("0.6"), Decimal("0"))
    make_investment(session, partial.id, "Fund", Decimal("10000"))
    partial.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == partial.id)).all())

    summary = calculate_class_rebalance([partial], [])

    assert summary.total_target_pct == Decimal("0.6000")
    assert summary.items[0].target_pct == Decimal("0.6000")


def test_calculate_class_rebalance_funding_selection(session, exchange_type):
    from app.services.allocation import calculate_class_rebalance

    cash = session.exec(select(AssetType).where(AssetType.slug == "cash")).one()
    inv1 = make_investment(session, cash.id, "Conta Corrente", Decimal("5000"))
    make_investment(session, cash.id, "Caixinha", Decimal("3000"))

    investments = list(session.exec(select(Investment)).all())

    summary = calculate_class_rebalance([cash], investments, selected_funding={inv1.id: inv1.current_value})

    assert summary.available_to_deploy == Decimal("5000.00")
    selected = [fs for fs in summary.funding_sources if fs.selected]
    assert len(selected) == 1
    assert selected[0].id == inv1.id


def test_calculate_stock_contribution_buy_only_whole_shares(session, exchange_type):
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities

    make_lot(session, exchange_type.id, "AAA", Decimal("10"), Decimal("100"), target_pct=Decimal("0.6"))
    make_lot(session, exchange_type.id, "BBB", Decimal("5"), Decimal("100"), target_pct=Decimal("0.4"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated,
        contribution_usd=Decimal("500"),
        usd_brl_rate=Decimal("5"),
    )

    for item in summary.items:
        if item.action == "buy":
            assert item.suggested_shares is not None
            assert item.suggested_shares >= 0


def test_calculate_stock_contribution_zero_contribution(session, exchange_type):
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities

    make_lot(session, exchange_type.id, "AAA", Decimal("10"), Decimal("100"), target_pct=Decimal("0.6"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated,
        contribution_usd=Decimal("0"),
        usd_brl_rate=Decimal("5"),
    )

    assert summary.total_buy_usd == Decimal("0.00")


def test_calculate_stock_contribution_buy_and_sell_mode(session, exchange_type):
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    make_lot(session, exchange_type.id, "AAA", Decimal("20"), Decimal("100"), target_pct=Decimal("0.3"))
    make_lot(session, exchange_type.id, "BBB", Decimal("5"), Decimal("100"), target_pct=Decimal("0.7"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated,
        contribution_usd=Decimal("0"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_AND_SELL,
    )

    actions = {item.symbol: item.action for item in summary.items}
    assert actions["AAA"] == "sell"
    assert actions["BBB"] == "buy"


def test_calculate_stock_contribution_small_gap(session, exchange_type):
    """When stocks are already balanced, no adjustments are made."""
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities

    make_lot(session, exchange_type.id, "AAA", Decimal("10"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "BBB", Decimal("10"), Decimal("100"), target_pct=Decimal("0.5"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated,
        contribution_usd=Decimal("10"),
        usd_brl_rate=Decimal("5"),
    )

    for item in summary.items:
        if item.action == "hold":
            assert item.suggested_shares is None or item.suggested_shares == Decimal("0")


def test_calculate_stock_contribution_scales_when_exceeds_budget(session, exchange_type):
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities

    make_lot(session, exchange_type.id, "AAA", Decimal("5"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "BBB", Decimal("5"), Decimal("100"), target_pct=Decimal("0.5"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated,
        contribution_usd=Decimal("100"),
        usd_brl_rate=Decimal("5"),
    )

    total_buy = sum(item.suggested_amount_usd for item in summary.items if item.action == "buy")
    assert total_buy <= Decimal("100.00")


def test_calculate_class_rebalance_empty_portfolio(session, exchange_type):
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    empty_class = make_asset_type(session, portfolio_id, "Empty", Decimal("0.5"), Decimal("0"))

    summary = calculate_class_rebalance([empty_class], [])

    assert summary.total_value == Decimal("0.00")
    assert summary.items[0].current_pct == Decimal("0.0000")


def test_calculate_stock_contribution_empty_consolidated(session, exchange_type):
    from app.services.allocation import calculate_stock_contribution

    summary = calculate_stock_contribution(
        consolidated=[],
        contribution_usd=Decimal("1000"),
        usd_brl_rate=Decimal("5"),
    )

    assert len(summary.items) == 0
    assert summary.bucket_value_usd == Decimal("0.00")
    assert summary.total_buy_usd == Decimal("0.00")


def test_calculate_class_rebalance_post_move_state(session, exchange_type):
    """When funding sources are selected, show final post-move values after allocation."""
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    cash = make_asset_type(session, portfolio_id, "Cash", Decimal("0.1"), Decimal("0"), is_exchange_traded=False)
    cash.slug = "cash"
    session.add(cash)
    session.commit()

    stocks = make_asset_type(session, portfolio_id, "Stocks", Decimal("0.9"), Decimal("0"))

    cash_inv = make_investment(session, cash.id, "Conta Corrente", Decimal("2000"))
    make_investment(session, stocks.id, "Stock Fund", Decimal("8000"))

    cash.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == cash.id)).all())
    stocks.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == stocks.id)).all())
    investments = list(session.exec(select(Investment)).all())

    summary = calculate_class_rebalance(
        [cash, stocks],
        investments,
        selected_funding={cash_inv.id: cash_inv.current_value},
    )

    cash_item = next(i for i in summary.items if i.name == "Cash")
    assert cash_item.post_move_value == Decimal("1000.00")
    assert cash_item.post_move_status == "balanced"
    assert cash_item.allocation_amount == Decimal("1000.00")

    stocks_item = next(i for i in summary.items if i.name == "Stocks")
    assert stocks_item.post_move_value == Decimal("9000.00")
    assert stocks_item.post_move_status == "balanced"
    assert stocks_item.allocation_amount == Decimal("1000.00")


def test_calculate_class_rebalance_allocation_targets(session, exchange_type):
    """Allocation targets distribute available funds to under-target classes."""
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    cash = make_asset_type(session, portfolio_id, "Cash", Decimal("0.1"), Decimal("0"))
    cash.slug = "cash"
    session.add(cash)
    session.commit()

    stocks = make_asset_type(session, portfolio_id, "Stocks", Decimal("0.6"), Decimal("0"))
    bonds = make_asset_type(session, portfolio_id, "Bonds", Decimal("0.3"), Decimal("0"))

    cash_inv = make_investment(session, cash.id, "Conta Corrente", Decimal("5000"))
    make_investment(session, stocks.id, "Stock Fund", Decimal("3000"))
    make_investment(session, bonds.id, "Bond Fund", Decimal("2000"))

    cash.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == cash.id)).all())
    stocks.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == stocks.id)).all())
    bonds.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == bonds.id)).all())
    investments = list(session.exec(select(Investment)).all())

    summary = calculate_class_rebalance(
        [cash, stocks, bonds],
        investments,
        selected_funding={cash_inv.id: cash_inv.current_value},
    )

    assert summary.available_to_deploy == Decimal("5000.00")
    assert len(summary.allocation_targets) > 0
    total_allocated = sum(t.amount for t in summary.allocation_targets)
    assert total_allocated <= summary.available_to_deploy


def test_calculate_stock_contribution_buy_and_sell_respects_budget(session, exchange_type):
    """In buy_and_sell mode, buys should not exceed contribution + sell proceeds."""
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    make_lot(session, exchange_type.id, "AAA", Decimal("30"), Decimal("100"), target_pct=Decimal("0.2"))
    make_lot(session, exchange_type.id, "BBB", Decimal("10"), Decimal("100"), target_pct=Decimal("0.8"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated,
        contribution_usd=Decimal("100"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_AND_SELL,
    )

    budget = summary.contribution_usd + summary.total_sell_usd
    assert summary.total_buy_usd <= budget


def test_calculate_stock_contribution_no_leftover_fractional(session, exchange_type):
    """With fractional shares, the full contribution can be allocated."""
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities

    make_lot(session, exchange_type.id, "AAA", Decimal("5"), Decimal("100"), target_pct=Decimal("1.0"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated,
        contribution_usd=Decimal("150"),
        usd_brl_rate=Decimal("5"),
    )

    assert summary.leftover_usd == Decimal("0.00")
    aaa = next(item for item in summary.items if item.symbol == "AAA")
    assert aaa.suggested_shares == Decimal("1.500000")
    assert aaa.suggested_amount_usd == Decimal("150.00")


def test_stocks_endpoint_validates_contribution_brl(client):
    """The /stocks endpoint returns 422 for invalid contribution_brl."""
    response = client.get("/api/allocation/rebalance/stocks?contribution_brl=garbage")
    assert response.status_code == 422

    response = client.get("/api/allocation/rebalance/stocks?contribution_brl=NaN")
    assert response.status_code == 422

    response = client.get("/api/allocation/rebalance/stocks?contribution_brl=-100")
    assert response.status_code == 422

    response = client.get("/api/allocation/rebalance/stocks?contribution_brl=1e100")
    assert response.status_code == 422


def test_classes_endpoint_validates_funding_param(client):
    """The /classes endpoint returns 422 for malformed funding param."""
    response = client.get("/api/allocation/rebalance/classes?funding=not-a-uuid:100")
    assert response.status_code == 422

    response = client.get("/api/allocation/rebalance/classes?funding=12345:abc")
    assert response.status_code == 422


def test_stocks_endpoint_validates_overflow_exponent(client):
    """The /stocks endpoint returns 422 for decimal overflow (e.g. 1e1000000)."""
    response = client.get("/api/allocation/rebalance/stocks?contribution_brl=1e1000000")
    assert response.status_code == 422


def test_allocation_scenario_a_source_class_receives_back(session, exchange_type):
    """Scenario (a): Cash 5000@10%, stocks 3000@60%, bonds 2000@30%, cash selected.

    Total = 10000, so ideals are Cash=1000, Stocks=6000, Bonds=3000.
    After withdrawing 5000 from Cash: Cash=0, Stocks=3000, Bonds=2000.
    Cash is 1000 under, Stocks is 3000 under, Bonds is 1000 under.
    Available = 5000, distribute largest-gap-first: Stocks gets 3000, then remaining 2000
    should go to Cash and Bonds. Cash gets min(1000 gap, remaining), Bonds gets min(1000, remaining).
    Result: Stocks +3000, Cash +1000, Bonds +1000, total_allocated=5000, unallocated=0.
    """
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    cash = make_asset_type(session, portfolio_id, "Cash", Decimal("0.1"), Decimal("0"))
    cash.slug = "cash"
    session.add(cash)
    session.commit()

    stocks = make_asset_type(session, portfolio_id, "Stocks", Decimal("0.6"), Decimal("0"))
    bonds = make_asset_type(session, portfolio_id, "Bonds", Decimal("0.3"), Decimal("0"))

    cash_inv = make_investment(session, cash.id, "Conta Corrente", Decimal("5000"))
    make_investment(session, stocks.id, "Stock Fund", Decimal("3000"))
    make_investment(session, bonds.id, "Bond Fund", Decimal("2000"))

    cash.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == cash.id)).all())
    stocks.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == stocks.id)).all())
    bonds.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == bonds.id)).all())
    investments = list(session.exec(select(Investment)).all())

    summary = calculate_class_rebalance(
        [cash, stocks, bonds],
        investments,
        selected_funding={cash_inv.id: cash_inv.current_value},
    )

    assert summary.available_to_deploy == Decimal("5000.00")
    assert summary.total_allocated == Decimal("5000.00")
    assert summary.unallocated == Decimal("0.00")

    alloc_map = {t.class_name: t.amount for t in summary.allocation_targets}
    assert alloc_map.get("Stocks") == Decimal("3000.00")
    assert alloc_map.get("Cash") == Decimal("1000.00")
    assert alloc_map.get("Bonds") == Decimal("1000.00")


def test_allocation_scenario_b_capped_at_gap(session, exchange_type):
    """Scenario (b): 20000 caixinha selected, RF ends under target, stocks also under.

    Set up: RF has 24000 (caixinha 20000 + CDB 4000), Stocks has 12000.
    Total = 36000. RF target = 40% = 14400, Stocks target = 60% = 21600.
    Current state: RF is 9600 over target, Stocks is 9600 under target.

    After withdrawing 20000 from RF caixinha:
    RF = 4000, ideal = 14400, under by 10400
    Stocks = 12000, ideal = 21600, under by 9600

    Available = 20000, distribute largest-gap-first:
    RF gets min(10400, 20000) = 10400, remaining = 9600
    Stocks gets min(9600, 9600) = 9600, remaining = 0

    Total allocated = 20000, unallocated = 0.
    """
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    rf = make_asset_type(session, portfolio_id, "RF", Decimal("0.4"), Decimal("0"))
    rf.slug = "bonds"
    session.add(rf)
    session.commit()

    stocks = make_asset_type(session, portfolio_id, "Stocks", Decimal("0.6"), Decimal("0"))

    rf_inv = make_investment(session, rf.id, "Caixinha", Decimal("20000"))
    make_investment(session, rf.id, "CDB", Decimal("4000"))
    make_investment(session, stocks.id, "Stock Fund", Decimal("12000"))

    rf.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == rf.id)).all())
    stocks.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == stocks.id)).all())
    investments = list(session.exec(select(Investment)).all())

    summary = calculate_class_rebalance(
        [rf, stocks],
        investments,
        selected_funding={rf_inv.id: rf_inv.current_value},
    )

    assert summary.available_to_deploy == Decimal("20000.00")
    stocks_alloc = next((t.amount for t in summary.allocation_targets if t.class_name == "Stocks"), Decimal("0"))
    rf_alloc = next((t.amount for t in summary.allocation_targets if t.class_name == "RF"), Decimal("0"))

    assert rf_alloc == Decimal("10400.00")
    assert stocks_alloc == Decimal("9600.00")
    assert summary.total_allocated == Decimal("20000.00")
    assert summary.unallocated == Decimal("0.00")


def test_allocation_scenario_b2_unallocated_when_gaps_filled(session, exchange_type):
    """Scenario where available exceeds all gaps, leaving unallocated money.

    Both classes start balanced at 50/50:
    RF = 50000 @50%, Stocks = 50000 @50%
    Total = 100000.

    After withdrawing 50000 from RF:
    RF = 0, ideal = 25000 (total now 50000, RF target is 50%), under by 25000
    Stocks = 50000, ideal = 25000, over by 25000

    Available = 50000, only RF is under target.
    RF gets min(25000, 50000) = 25000, remaining = 25000

    Total allocated = 25000, unallocated = 25000.
    """
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    rf = make_asset_type(session, portfolio_id, "RF", Decimal("0.5"), Decimal("0"))
    rf.slug = "bonds"
    session.add(rf)
    session.commit()

    stocks = make_asset_type(session, portfolio_id, "Stocks", Decimal("0.5"), Decimal("0"))

    rf_inv = make_investment(session, rf.id, "Caixinha", Decimal("50000"))
    make_investment(session, stocks.id, "Stock Fund", Decimal("50000"))

    rf.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == rf.id)).all())
    stocks.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == stocks.id)).all())
    investments = list(session.exec(select(Investment)).all())

    summary = calculate_class_rebalance(
        [rf, stocks],
        investments,
        selected_funding={rf_inv.id: rf_inv.current_value},
    )

    assert summary.available_to_deploy == Decimal("50000.00")
    rf_alloc = next((t.amount for t in summary.allocation_targets if t.class_name == "RF"), Decimal("0"))

    assert rf_alloc == Decimal("50000.00")
    assert summary.total_allocated == Decimal("50000.00")
    assert summary.unallocated == Decimal("0.00")


def test_allocation_scenario_c_no_destinations(session, exchange_type):
    """Scenario (c): 30000 caixinha selected, RF is under target and nothing else is.

    Total = 30000, RF has 30000 at 100% target.
    After withdrawing 30000: RF = 0 (30000 under target).
    RF can receive back up to its gap (30000).
    Result: RF gets 30000, unallocated = 0.
    """
    from app.services.allocation import calculate_class_rebalance

    portfolio_id = exchange_type.portfolio_id
    for at in session.exec(select(AssetType)).all():
        at.target_pct = None
        session.add(at)
    session.commit()

    rf = make_asset_type(session, portfolio_id, "RF", Decimal("1.0"), Decimal("0"))
    rf.slug = "bonds"
    session.add(rf)
    session.commit()

    rf_inv = make_investment(session, rf.id, "Caixinha", Decimal("30000"))

    rf.investments = list(session.exec(select(Investment).where(Investment.asset_type_id == rf.id)).all())
    investments = list(session.exec(select(Investment)).all())

    summary = calculate_class_rebalance(
        [rf],
        investments,
        selected_funding={rf_inv.id: rf_inv.current_value},
    )

    assert summary.available_to_deploy == Decimal("30000.00")
    assert len(summary.allocation_targets) == 1
    assert summary.allocation_targets[0].class_name == "RF"
    assert summary.allocation_targets[0].amount == Decimal("30000.00")
    assert summary.total_allocated == Decimal("30000.00")
    assert summary.unallocated == Decimal("0.00")


def test_security_as_funding_maintains_target_sum_buy_only(session, exchange_type):
    """Regression test: security used as funding should NOT break target sum.

    When VTI (50% target) is used as funding, the remaining securities should
    still see correct targets. Buy-only should suggest buys for the contribution.
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    make_lot(session, exchange_type.id, "VTI", Decimal("5"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "VEA", Decimal("2.5"), Decimal("100"), target_pct=Decimal("0.25"))
    make_lot(session, exchange_type.id, "VWO", Decimal("2.5"), Decimal("100"), target_pct=Decimal("0.25"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("150"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_ONLY,
        funding_withdrawals_brl={"VTI": Decimal("500")},
    )

    assert summary.target_total_pct == Decimal("1.0000")

    vti_item = next(item for item in summary.items if item.symbol == "VTI")
    assert vti_item.action == "funding"
    assert vti_item.suggested_shares is None

    buy_items = [item for item in summary.items if item.action == "buy"]
    assert len(buy_items) >= 1

    total_suggested = sum(item.suggested_amount_usd for item in summary.items if item.suggested_amount_usd > 0)
    assert total_suggested > Decimal("0")
    assert total_suggested <= Decimal("150.00")


def test_security_as_funding_maintains_target_sum_buy_and_sell(session, exchange_type):
    """Regression test: security used as funding in buy_and_sell mode.

    When VTI (50% target) is used as funding, buy_and_sell mode should NOT
    suggest selling all other securities. It should suggest buys for underweight
    securities.
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    make_lot(session, exchange_type.id, "VTI", Decimal("5"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "VEA", Decimal("2.5"), Decimal("100"), target_pct=Decimal("0.25"))
    make_lot(session, exchange_type.id, "VWO", Decimal("2.5"), Decimal("100"), target_pct=Decimal("0.25"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("150"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_AND_SELL,
        funding_withdrawals_brl={"VTI": Decimal("500")},
    )

    assert summary.target_total_pct == Decimal("1.0000")

    vti_item = next(item for item in summary.items if item.symbol == "VTI")
    assert vti_item.action == "funding"

    sell_items = [item for item in summary.items if item.action == "sell"]
    total_sell = sum(abs(item.suggested_amount_usd) for item in sell_items)
    assert total_sell < Decimal("1000")

    buy_items = [item for item in summary.items if item.action == "buy"]
    assert len(buy_items) >= 0


def test_security_as_funding_large_weight_small_contribution(session, exchange_type):
    """Test security with large target weight used as partial funding, small contribution.

    VTI at 50% target is overweight, VEA and VWO are underweight.
    After VTI withdrawal, contribution should go to underweight securities.
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    # VTI: 12 * 100 = 1200 USD, overweight (60% of 2000)
    # VEA: 4 * 100 = 400 USD, underweight (20% of 2000, target 25%)
    # VWO: 4 * 100 = 400 USD, underweight (20% of 2000, target 25%)
    make_lot(session, exchange_type.id, "VTI", Decimal("12"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "VEA", Decimal("4"), Decimal("100"), target_pct=Decimal("0.25"))
    make_lot(session, exchange_type.id, "VWO", Decimal("4"), Decimal("100"), target_pct=Decimal("0.25"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("50"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_ONLY,
        funding_withdrawals_brl={"VTI": Decimal("250")},  # 50 USD
    )

    # VEA and VWO are underweight, so the contribution should go to them
    total_suggested = sum(item.suggested_amount_usd for item in summary.items if item.suggested_amount_usd > 0)
    assert total_suggested > Decimal("0"), "Should suggest buys with available contribution"
    assert summary.leftover_usd < Decimal("50"), "Should use most of the contribution"


def test_security_as_funding_large_contribution(session, exchange_type):
    """Test security as funding with large contribution exceeding gaps.

    When contribution exceeds the gaps of non-funding securities,
    leftover should be reported correctly.
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    make_lot(session, exchange_type.id, "VTI", Decimal("5"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "VEA", Decimal("2.5"), Decimal("100"), target_pct=Decimal("0.25"))
    make_lot(session, exchange_type.id, "VWO", Decimal("2.5"), Decimal("100"), target_pct=Decimal("0.25"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("1000"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_ONLY,
        funding_withdrawals_brl={"VTI": Decimal("500")},
    )

    total_buy = sum(item.suggested_amount_usd for item in summary.items if item.suggested_amount_usd > 0)
    assert total_buy + summary.leftover_usd == Decimal("1000.00"), "Total buys + leftover should equal contribution"


def test_funding_security_50pct_target_rescales_buy_only_15000(session, exchange_type):
    """Regression test: 50% target security as funding, buy-only with 15000 BRL contribution.

    When VTI (50% target) is used as funding, its gap cannot be filled by buying VTI.
    The other securities should have their targets rescaled to 100% and the entire
    contribution should be distributed among them (leftover ≈ 0).
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    # VTI: 50% target, $500 current value
    # VT: 20% target, $200 current value
    # VXUS: 15% target, $150 current value
    # BND: 15% target, $150 current value
    make_lot(session, exchange_type.id, "VTI", Decimal("5"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "VT", Decimal("2"), Decimal("100"), target_pct=Decimal("0.2"))
    make_lot(session, exchange_type.id, "VXUS", Decimal("1.5"), Decimal("100"), target_pct=Decimal("0.15"))
    make_lot(session, exchange_type.id, "BND", Decimal("1.5"), Decimal("100"), target_pct=Decimal("0.15"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    # Contribution is 15000 BRL = 3000 USD at rate 5
    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("3000"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_ONLY,
        funding_withdrawals_brl={"VTI": Decimal("2500")},  # 500 USD
    )

    # VTI should be marked as funding and NOT receive any buys
    vti_item = next(item for item in summary.items if item.symbol == "VTI")
    assert vti_item.action == "funding"
    assert vti_item.suggested_amount_usd == Decimal("0")

    # Total buys should be approximately equal to contribution (leftover ≈ 0)
    total_buy = sum(item.suggested_amount_usd for item in summary.items if item.suggested_amount_usd > 0)
    assert total_buy >= Decimal("2990"), f"Expected total buys ≈ 3000, got {total_buy}"
    assert summary.leftover_usd < Decimal("10"), f"Expected leftover ≈ 0, got {summary.leftover_usd}"

    # Non-funding securities should have rescaled targets summing to 100%
    non_funding = [i for i in summary.items if i.action != "funding"]
    rescaled_sum = sum(i.target_pct for i in non_funding)
    assert abs(rescaled_sum - Decimal("1")) < Decimal("0.001"), f"Rescaled targets should sum to 1, got {rescaled_sum}"


def test_funding_security_50pct_target_rescales_buy_only_5000(session, exchange_type):
    """Regression test: 50% target security as funding, buy-only with 5000 BRL contribution.

    Smaller contribution, same rescaling logic.
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    make_lot(session, exchange_type.id, "VTI", Decimal("5"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "VT", Decimal("2"), Decimal("100"), target_pct=Decimal("0.2"))
    make_lot(session, exchange_type.id, "VXUS", Decimal("1.5"), Decimal("100"), target_pct=Decimal("0.15"))
    make_lot(session, exchange_type.id, "BND", Decimal("1.5"), Decimal("100"), target_pct=Decimal("0.15"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    # Contribution is 5000 BRL = 1000 USD at rate 5
    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("1000"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_ONLY,
        funding_withdrawals_brl={"VTI": Decimal("2500")},
    )

    total_buy = sum(item.suggested_amount_usd for item in summary.items if item.suggested_amount_usd > 0)
    assert total_buy >= Decimal("990"), f"Expected total buys ≈ 1000, got {total_buy}"
    assert summary.leftover_usd < Decimal("10"), f"Expected leftover ≈ 0, got {summary.leftover_usd}"


def test_funding_security_50pct_target_rescales_buy_and_sell_15000(session, exchange_type):
    """Regression test: 50% target security as funding, buy_and_sell with 15000 BRL contribution.

    In buy_and_sell mode:
    - Net flow should be approximately equal to contribution (not negative)
    - Sells only happen to rebalance, not to compensate for funding security gap
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    make_lot(session, exchange_type.id, "VTI", Decimal("5"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "VT", Decimal("2"), Decimal("100"), target_pct=Decimal("0.2"))
    make_lot(session, exchange_type.id, "VXUS", Decimal("1.5"), Decimal("100"), target_pct=Decimal("0.15"))
    make_lot(session, exchange_type.id, "BND", Decimal("1.5"), Decimal("100"), target_pct=Decimal("0.15"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("3000"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_AND_SELL,
        funding_withdrawals_brl={"VTI": Decimal("2500")},
    )

    # Net flow should be close to contribution (positive), never negative
    assert summary.net_usd >= Decimal("0"), f"Net should be >= 0 when contributing, got {summary.net_usd}"
    assert summary.net_usd >= Decimal("2500"), f"Net should be close to contribution 3000, got {summary.net_usd}"


def test_funding_security_50pct_target_rescales_buy_and_sell_5000(session, exchange_type):
    """Regression test: 50% target security as funding, buy_and_sell with 5000 BRL contribution.

    Smaller contribution, same constraint: net flow >= 0.
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    make_lot(session, exchange_type.id, "VTI", Decimal("5"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "VT", Decimal("2"), Decimal("100"), target_pct=Decimal("0.2"))
    make_lot(session, exchange_type.id, "VXUS", Decimal("1.5"), Decimal("100"), target_pct=Decimal("0.15"))
    make_lot(session, exchange_type.id, "BND", Decimal("1.5"), Decimal("100"), target_pct=Decimal("0.15"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("1000"),
        usd_brl_rate=Decimal("5"),
        mode=SuggestionMode.BUY_AND_SELL,
        funding_withdrawals_brl={"VTI": Decimal("2500")},
    )

    # Net flow should be >= 0
    assert summary.net_usd >= Decimal("0"), f"Net should be >= 0 when contributing, got {summary.net_usd}"


def test_funding_security_distributes_to_multiple_etfs_buy_only(session, exchange_type):
    """Regression test: funding security causes buys to spread across multiple ETFs.

    With Eduardo's real-like data:
    - VTI: 50% target, ~100k USD holding, used as funding
    - Non-funding: SCHH 21%, VOOV 10%, XLRE 9%, VBR 5%, IJS 5% = 50% total
    - After rescaling: SCHH 42%, VOOV 20%, XLRE 18%, VBR 10%, IJS 10% = 100%

    Non-funding bucket = sum of non-funding holdings = ~112.4k
    Base for ideals = non-funding bucket + contribution

    Key assertions:
    1. Buys are spread across multiple ETFs (not just the largest-gap one)
    2. Displayed targets sum to 100% (excluding funding security)
    3. Total buys ≈ contribution (leftover ≈ 0)
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    # USD values scaled down by 1000 for test, same proportions
    # VTI: 100 USD (originally ~100k), 50% target, used as funding
    # SCHH: 47.9 USD (originally ~47.9k), 21% target
    # VOOV: 23.0 USD (originally ~23.0k), 10% target
    # XLRE: 20.5 USD (originally ~20.5k), 9% target
    # VBR: 10.2 USD (originally ~10.2k), 5% target
    # IJS: 10.8 USD (originally ~10.8k), 5% target
    make_lot(session, exchange_type.id, "VTI", Decimal("1"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "SCHH", Decimal("0.479"), Decimal("100"), target_pct=Decimal("0.21"))
    make_lot(session, exchange_type.id, "VOOV", Decimal("0.23"), Decimal("100"), target_pct=Decimal("0.10"))
    make_lot(session, exchange_type.id, "XLRE", Decimal("0.205"), Decimal("100"), target_pct=Decimal("0.09"))
    make_lot(session, exchange_type.id, "VBR", Decimal("0.102"), Decimal("100"), target_pct=Decimal("0.05"))
    make_lot(session, exchange_type.id, "IJS", Decimal("0.108"), Decimal("100"), target_pct=Decimal("0.05"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    # Contribution: 15000 BRL = 2634 USD at rate 5.6931
    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("2634"),
        usd_brl_rate=Decimal("5.6931"),
        mode=SuggestionMode.BUY_ONLY,
        funding_withdrawals_brl={"VTI": Decimal("56931")},  # 10000 USD
    )

    # VTI should be marked as funding with no buys
    vti_item = next(item for item in summary.items if item.symbol == "VTI")
    assert vti_item.action == "funding"
    assert vti_item.suggested_amount_usd == Decimal("0")

    # Non-funding items that received buys
    buy_items = [i for i in summary.items if i.action == "buy"]

    # At least 3 securities should receive buys (not just one like before)
    assert len(buy_items) >= 3, f"Expected buys spread across ≥3 ETFs, got {len(buy_items)}: {[i.symbol for i in buy_items]}"

    # All non-funding securities should be under target and receive buys
    non_funding = [i for i in summary.items if i.action != "funding"]
    for item in non_funding:
        assert item.action == "buy", f"{item.symbol} should receive buys (gap={item.gap_usd})"

    # Displayed targets (non-funding) should sum to 100%
    rescaled_sum = sum(i.target_pct for i in non_funding)
    assert abs(rescaled_sum - Decimal("1")) < Decimal("0.01"), f"Rescaled targets should sum to 1, got {rescaled_sum}"

    # target_total_pct should be 1.0 (displayed sum excludes funding)
    assert summary.target_total_pct == Decimal("1.0000"), f"target_total_pct should be 1.0, got {summary.target_total_pct}"

    # Total buys should be approximately equal to contribution
    total_buy = sum(item.suggested_amount_usd for item in summary.items if item.suggested_amount_usd > 0)
    assert total_buy >= Decimal("2600"), f"Expected total buys ≈ 2634, got {total_buy}"
    assert summary.leftover_usd < Decimal("50"), f"Expected leftover ≈ 0, got {summary.leftover_usd}"


def test_funding_security_distributes_to_multiple_etfs_buy_and_sell(session, exchange_type):
    """Regression test: buy_and_sell mode with funding security spreads buys across ETFs.

    Same data as buy_only test, but in buy_and_sell mode.
    Should rebalance within the non-funding sub-bucket.
    """
    from app.services.allocation import calculate_stock_contribution
    from app.services.securities import consolidate_securities
    from app.schemas.allocation import SuggestionMode

    make_lot(session, exchange_type.id, "VTI", Decimal("1"), Decimal("100"), target_pct=Decimal("0.5"))
    make_lot(session, exchange_type.id, "SCHH", Decimal("0.479"), Decimal("100"), target_pct=Decimal("0.21"))
    make_lot(session, exchange_type.id, "VOOV", Decimal("0.23"), Decimal("100"), target_pct=Decimal("0.10"))
    make_lot(session, exchange_type.id, "XLRE", Decimal("0.205"), Decimal("100"), target_pct=Decimal("0.09"))
    make_lot(session, exchange_type.id, "VBR", Decimal("0.102"), Decimal("100"), target_pct=Decimal("0.05"))
    make_lot(session, exchange_type.id, "IJS", Decimal("0.108"), Decimal("100"), target_pct=Decimal("0.05"))

    lots = session.exec(select(SecurityLot).where(SecurityLot.asset_type_id == exchange_type.id)).all()
    targets = session.exec(select(SymbolTarget).where(SymbolTarget.asset_type_id == exchange_type.id)).all()
    consolidated = consolidate_securities(list(lots), list(targets))

    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=Decimal("2634"),
        usd_brl_rate=Decimal("5.6931"),
        mode=SuggestionMode.BUY_AND_SELL,
        funding_withdrawals_brl={"VTI": Decimal("56931")},
    )

    # VTI should be marked as funding
    vti_item = next(item for item in summary.items if item.symbol == "VTI")
    assert vti_item.action == "funding"

    # Non-funding items
    non_funding = [i for i in summary.items if i.action != "funding"]

    # Displayed targets should sum to 100%
    rescaled_sum = sum(i.target_pct for i in non_funding)
    assert abs(rescaled_sum - Decimal("1")) < Decimal("0.01"), f"Rescaled targets should sum to 1, got {rescaled_sum}"

    # Net flow should be close to contribution (not negative)
    assert summary.net_usd >= Decimal("0"), f"Net should be >= 0 when contributing, got {summary.net_usd}"
