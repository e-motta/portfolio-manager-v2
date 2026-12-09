from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from app.models.asset_type import AssetType
from app.models.investment import Investment
from app.models.symbol_target import SymbolTarget
from app.schemas.allocation import (
    AllocationTarget,
    ClassRebalanceItem,
    ClassRebalanceSummary,
    FundingSecurityWithdrawal,
    FundingSource,
    StockContributionSummary,
    StockSuggestionItem,
    SuggestionItem,
    SuggestionMode,
)
from app.services.securities import ConsolidatedSecurity, bucket_value_from_lots


def round_decimal(value: Decimal | int | float, places: int = 8) -> Decimal:
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    quantizer = Decimal("1").scaleb(-places)
    return value.quantize(quantizer, rounding=ROUND_HALF_UP)


def _action_from_delta(delta: Decimal) -> str:
    if delta > 0:
        return "buy"
    if delta < 0:
        return "sell"
    return "hold"


def _apply_mode(delta: Decimal, mode: SuggestionMode) -> Decimal:
    if mode == SuggestionMode.BUY_ONLY:
        return max(delta, Decimal("0"))
    return delta


def _scale_buys(
    items: list[SuggestionItem], new_cash: Decimal
) -> list[SuggestionItem]:
    if new_cash <= 0:
        return [
            item.model_copy(update={"delta": Decimal("0"), "action": "hold"})
            if item.delta > 0
            else item
            for item in items
        ]

    total_buys = sum(item.delta for item in items if item.delta > 0)
    if total_buys <= new_cash or total_buys <= 0:
        return items

    ratio = new_cash / total_buys
    scaled: list[SuggestionItem] = []
    for item in items:
        if item.delta > 0:
            scaled_delta = round_decimal(item.delta * ratio, 2)
            scaled.append(
                item.model_copy(
                    update={
                        "delta": scaled_delta,
                        "action": _action_from_delta(scaled_delta),
                    }
                )
            )
        else:
            scaled.append(item)
    return scaled


def _net_buys_to_sells(
    items: list[SuggestionItem], reduction: Decimal
) -> list[SuggestionItem]:
    if reduction <= 0:
        return items

    total_buys = sum(item.delta for item in items if item.delta > 0)
    if total_buys <= 0:
        return items

    amount = min(reduction, total_buys)
    ratio = (total_buys - amount) / total_buys
    scaled: list[SuggestionItem] = []
    for item in items:
        if item.delta > 0:
            scaled_delta = round_decimal(item.delta * ratio, 2)
            scaled.append(
                item.model_copy(
                    update={
                        "delta": scaled_delta,
                        "action": _action_from_delta(scaled_delta),
                    }
                )
            )
        else:
            scaled.append(item)
    return scaled


def has_type_target(asset_type: AssetType) -> bool:
    return asset_type.target_pct is not None


def weighted_asset_types(asset_types: list[AssetType]) -> list[AssetType]:
    return [asset_type for asset_type in asset_types if has_type_target(asset_type)]


def allocation_target_total(asset_types: list[AssetType]) -> Decimal:
    return sum(
        (
            asset_type.target_pct
            for asset_type in weighted_asset_types(asset_types)
            if asset_type.target_pct is not None
        ),
        start=Decimal("0"),
    )


def allocation_sleeve_value(
    asset_types: list[AssetType],
    values: dict[UUID, Decimal] | None = None,
) -> Decimal:
    portfolio_values = values or {
        asset_type.id: get_effective_type_value(asset_type) for asset_type in asset_types
    }
    return sum(
        (portfolio_values[asset_type.id] for asset_type in weighted_asset_types(asset_types)),
        start=Decimal("0"),
    )


def weight_of_total(value: Decimal, total: Decimal) -> Decimal:
    if total <= 0:
        return Decimal("0")
    return value / total


def weight_of_allocation_sleeve(value: Decimal, sleeve_total: Decimal) -> Decimal | None:
    if sleeve_total <= 0:
        return None
    return value / sleeve_total


def normalize_allocation_target(target: Decimal, target_total: Decimal) -> Decimal | None:
    if target_total <= 0:
        return None
    return target / target_total


def get_effective_type_value(asset_type: AssetType) -> Decimal:
    if asset_type.is_exchange_traded:
        return bucket_value_from_lots(asset_type.securities)
    investments = getattr(asset_type, "investments", None) or []
    return sum((item.current_value for item in investments), start=Decimal("0"))


def calculate_type_suggestions(
    asset_types: list[AssetType],
    mode: SuggestionMode,
    new_cash: Decimal = Decimal("0"),
) -> list[SuggestionItem]:
    portfolio_values = {
        asset_type.id: get_effective_type_value(asset_type) for asset_type in asset_types
    }
    total_portfolio = sum(portfolio_values.values(), start=Decimal("0"))
    total_value = total_portfolio + new_cash

    sleeve_value = allocation_sleeve_value(asset_types, portfolio_values)
    target_total = allocation_target_total(asset_types)

    items: list[SuggestionItem] = []
    for asset_type in weighted_asset_types(asset_types):
        current_value = portfolio_values[asset_type.id]
        target_weight = asset_type.target_pct
        assert target_weight is not None
        ideal_value = round_decimal(total_value * target_weight, 2)
        current_weight = round_decimal(
            weight_of_total(current_value, total_portfolio), 4
        )
        current_weight_allocation = weight_of_allocation_sleeve(
            current_value, sleeve_value
        )
        target_weight_allocation = normalize_allocation_target(
            target_weight, target_total
        )
        raw_delta = ideal_value - current_value
        delta = round_decimal(_apply_mode(raw_delta, mode), 2)
        items.append(
            SuggestionItem(
                id=asset_type.id,
                label=asset_type.name,
                current_value=round_decimal(current_value, 2),
                current_weight=current_weight,
                current_weight_allocation=(
                    round_decimal(current_weight_allocation, 4)
                    if current_weight_allocation is not None
                    else None
                ),
                target_weight=round_decimal(target_weight, 4),
                target_weight_allocation=(
                    round_decimal(target_weight_allocation, 4)
                    if target_weight_allocation is not None
                    else None
                ),
                ideal_value=ideal_value,
                delta=delta,
                action=_action_from_delta(delta),
            )
        )

    if mode == SuggestionMode.BUY_AND_SELL:
        unallocated = total_portfolio - sleeve_value
        if unallocated > 0:
            items = _net_buys_to_sells(items, unallocated)

    if mode == SuggestionMode.BUY_ONLY:
        items = _scale_buys(items, new_cash)
    return items


def calculate_security_suggestions(
    consolidated: list[ConsolidatedSecurity],
    mode: SuggestionMode,
    new_cash: Decimal = Decimal("0"),
) -> list[SuggestionItem]:
    bucket_value = sum(
        (item.current_value_usd for item in consolidated),
        start=Decimal("0"),
    )
    future_bucket = bucket_value + new_cash

    items: list[SuggestionItem] = []
    for item in consolidated:
        current_value = item.current_value_usd
        target_weight = item.target_pct
        ideal_value = round_decimal(future_bucket * target_weight, 2)
        current_weight = (
            round_decimal(current_value / bucket_value, 4)
            if bucket_value > 0
            else Decimal("0")
        )
        raw_delta = ideal_value - current_value
        delta = round_decimal(_apply_mode(raw_delta, mode), 2)
        items.append(
            SuggestionItem(
                id=item.symbol_target_id,
                label=item.symbol,
                current_value=round_decimal(current_value, 2),
                current_weight=current_weight,
                target_weight=round_decimal(target_weight, 4),
                ideal_value=ideal_value,
                delta=delta,
                action=_action_from_delta(delta),
            )
        )

    if mode == SuggestionMode.BUY_ONLY:
        items = _scale_buys(items, new_cash)
    return items


def validate_type_targets(
    asset_types: list[AssetType],
    exclude_id: UUID | None = None,
    new_target: Decimal | None = None,
) -> None:
    total = Decimal("0")
    for asset_type in asset_types:
        if exclude_id and asset_type.id == exclude_id:
            continue
        if asset_type.target_pct is not None:
            total += asset_type.target_pct
    if new_target is not None:
        total += new_target
    if total > Decimal("1"):
        raise ValueError("Asset class target weights cannot exceed 100%.")


def validate_symbol_targets(
    symbol_targets: list[SymbolTarget],
    exclude_id: UUID | None = None,
    new_target: Decimal | None = None,
) -> None:
    total = Decimal("0")
    for target in symbol_targets:
        if exclude_id and target.id == exclude_id:
            continue
        total += target.target_pct
    if new_target is not None:
        total += new_target
    if total > Decimal("1"):
        raise ValueError("Holding target weights cannot exceed 100% within listed securities.")


def build_funding_sources(
    asset_types: list[AssetType],
    investments: list[Investment],
    consolidated_securities: list["ConsolidatedSecurity"] | None = None,
) -> list[FundingSource]:
    """Build list of all assets that can serve as funding sources.

    Includes ALL manual investments (Other Investments of any class) AND all
    exchange-traded securities (stocks, ETFs, FIIs, etc.). Any asset with
    positive value can be a funding source.
    """
    type_map = {at.id: at for at in asset_types}

    sources: list[FundingSource] = []

    for inv in investments:
        if inv.current_value <= 0:
            continue
        at = type_map.get(inv.asset_type_id)
        if not at:
            continue
        sources.append(
            FundingSource(
                id=inv.id,
                name=inv.name,
                institution=inv.institution,
                asset_type_id=inv.asset_type_id,
                asset_type_name=at.name,
                asset_type_slug=at.slug,
                current_value=inv.current_value,
                selected=False,
                source_type="investment",
            )
        )

    if consolidated_securities:
        exchange_type = next(
            (at for at in asset_types if at.is_exchange_traded), None
        )
        if exchange_type:
            for sec in consolidated_securities:
                if sec.current_value_brl <= 0:
                    continue
                sources.append(
                    FundingSource(
                        id=sec.symbol_target_id,
                        name=sec.name,
                        institution=sec.symbol,
                        asset_type_id=exchange_type.id,
                        asset_type_name=exchange_type.name,
                        asset_type_slug=exchange_type.slug,
                        current_value=sec.current_value_brl,
                        selected=False,
                        source_type="security",
                        symbol=sec.symbol,
                    )
                )

    return sorted(sources, key=lambda x: (-x.current_value, x.asset_type_name, x.name))


def calculate_class_rebalance(
    asset_types: list[AssetType],
    investments: list[Investment],
    selected_funding: dict[UUID, Decimal] | None = None,
    consolidated_securities: list["ConsolidatedSecurity"] | None = None,
) -> ClassRebalanceSummary:
    """Calculate class-level rebalance summary.

    Shows current vs target allocation for each asset class, with over/under indication.
    When funding sources are selected with amounts, computes the post-move state and
    distributes available funds to under-target classes.

    Args:
        asset_types: All asset types in the portfolio.
        investments: All manual investments (Other Investments).
        selected_funding: Map of funding source ID to amount to withdraw.
            Amounts are validated to be 0 <= amount <= current_value.
        consolidated_securities: All exchange-traded securities for funding.

    Allocation is done largest-gap-first. Source classes can receive money back up to
    their target. Any unallocated remainder is reported separately.
    """
    type_map = {at.id: at for at in asset_types}
    portfolio_values: dict[UUID, Decimal] = {}
    for at in asset_types:
        portfolio_values[at.id] = get_effective_type_value(at)

    total_value = sum(portfolio_values.values(), start=Decimal("0"))

    funding_sources = build_funding_sources(asset_types, investments, consolidated_securities)

    withdrawals_by_type: dict[UUID, Decimal] = {}
    available_to_deploy = Decimal("0")
    funding_security_withdrawals: dict[str, Decimal] = {}

    if selected_funding:
        for fs in funding_sources:
            if fs.id in selected_funding:
                amount = selected_funding[fs.id]
                clamped = max(Decimal("0"), min(amount, fs.current_value))
                if clamped > 0:
                    fs.selected = True
                    fs.amount_to_withdraw = round_decimal(clamped, 2)
                    available_to_deploy += clamped
                    withdrawals_by_type[fs.asset_type_id] = (
                        withdrawals_by_type.get(fs.asset_type_id, Decimal("0"))
                        + clamped
                    )
                    if fs.source_type == "security" and fs.symbol:
                        funding_security_withdrawals[fs.symbol] = (
                            funding_security_withdrawals.get(fs.symbol, Decimal("0"))
                            + clamped
                        )

    post_withdrawal_values: dict[UUID, Decimal] = {}
    for at_id, current in portfolio_values.items():
        withdrawal = withdrawals_by_type.get(at_id, Decimal("0"))
        post_withdrawal_values[at_id] = current - withdrawal

    items: list[ClassRebalanceItem] = []
    total_target_pct = Decimal("0")
    total_over = Decimal("0")
    total_under = Decimal("0")
    total_current_pct = Decimal("0")

    under_target_classes: list[tuple[UUID, str, Decimal]] = []

    for at in asset_types:
        current_value = portfolio_values[at.id]
        current_pct = (
            round_decimal(current_value / total_value, 4)
            if total_value > 0
            else Decimal("0")
        )
        total_current_pct += current_pct

        target_pct = at.target_pct

        post_withdrawal_value = post_withdrawal_values[at.id]

        if target_pct is not None:
            total_target_pct += target_pct
            ideal_value = round_decimal(total_value * target_pct, 2)
            over_under = round_decimal(current_value - ideal_value, 2)
            post_withdrawal_over_under = round_decimal(post_withdrawal_value - ideal_value, 2)

            if over_under > 0:
                total_over += over_under
                status = "over"
            elif over_under < 0:
                total_under += abs(over_under)
                status = "under"
            else:
                status = "balanced"

            if post_withdrawal_over_under < 0:
                under_target_classes.append(
                    (at.id, at.name, abs(post_withdrawal_over_under))
                )
        else:
            ideal_value = None
            over_under = None
            status = "untracked"

        items.append(
            ClassRebalanceItem(
                id=at.id,
                name=at.name,
                slug=at.slug,
                current_value=round_decimal(current_value, 2),
                current_pct=current_pct,
                target_pct=target_pct,
                ideal_value=ideal_value,
                over_under=over_under,
                status=status,
            )
        )

    allocation_targets: list[AllocationTarget] = []
    allocations_by_class: dict[UUID, Decimal] = {}
    stocks_allocation = Decimal("0")
    remaining = available_to_deploy

    if remaining > 0 and under_target_classes:
        under_target_classes.sort(key=lambda x: -x[2])

        for class_id, class_name, gap in under_target_classes:
            if remaining <= 0:
                break
            alloc = min(gap, remaining)
            remaining -= alloc
            allocations_by_class[class_id] = alloc

            at = type_map.get(class_id)
            if at and at.is_exchange_traded:
                stocks_allocation += alloc

    total_allocated = sum(allocations_by_class.values(), start=Decimal("0"))
    unallocated = available_to_deploy - total_allocated

    final_values: dict[UUID, Decimal] = {}
    for at_id in portfolio_values:
        final_values[at_id] = (
            post_withdrawal_values[at_id] + allocations_by_class.get(at_id, Decimal("0"))
        )

    for item in items:
        if not selected_funding:
            continue

        at = type_map.get(item.id)
        if at is None:
            continue

        final_value = final_values[item.id]
        final_pct = (
            round_decimal(final_value / total_value, 4)
            if total_value > 0
            else Decimal("0")
        )

        if item.target_pct is not None:
            ideal = item.ideal_value or Decimal("0")
            final_over_under = round_decimal(final_value - ideal, 2)

            if final_over_under > 0:
                final_status = "over"
            elif final_over_under < 0:
                final_status = "under"
            else:
                final_status = "balanced"
        else:
            final_over_under = None
            final_status = None

        item.post_move_value = round_decimal(final_value, 2)
        item.post_move_pct = final_pct
        item.post_move_over_under = final_over_under
        item.post_move_status = final_status

        alloc = allocations_by_class.get(item.id)
        if alloc:
            item.allocation_amount = round_decimal(alloc, 2)
            allocation_targets.append(
                AllocationTarget(
                    class_id=item.id,
                    class_name=item.name,
                    amount=round_decimal(alloc, 2),
                    post_move_over_under=final_over_under or Decimal("0"),
                )
            )

    allocation_targets.sort(key=lambda x: -x.amount)

    items.sort(key=lambda x: (x.status == "untracked", -(x.over_under or 0)))

    return ClassRebalanceSummary(
        total_value=round_decimal(total_value, 2),
        total_target_pct=round_decimal(total_target_pct, 4),
        total_over=round_decimal(total_over, 2),
        total_under=round_decimal(total_under, 2),
        total_current_pct=round_decimal(total_current_pct, 4),
        items=items,
        funding_sources=funding_sources,
        available_to_deploy=round_decimal(available_to_deploy, 2),
        allocation_targets=allocation_targets,
        stocks_allocation=round_decimal(stocks_allocation, 2),
        unallocated=round_decimal(unallocated, 2),
        total_allocated=round_decimal(total_allocated, 2),
        funding_security_withdrawals=[
            FundingSecurityWithdrawal(symbol=sym, amount_brl=round_decimal(amt, 2))
            for sym, amt in sorted(funding_security_withdrawals.items())
        ],
    )


FRACTIONAL_THRESHOLD = Decimal("0.001")


def calculate_stock_contribution(
    consolidated: list[ConsolidatedSecurity],
    contribution_usd: Decimal,
    usd_brl_rate: Decimal,
    mode: SuggestionMode = SuggestionMode.BUY_ONLY,
    funding_withdrawals_brl: dict[str, Decimal] | None = None,
) -> StockContributionSummary:
    """Calculate stock contribution suggestions.

    Distributes available funds across underweight positions, suggesting fractional
    shares (up to 6 decimal places) where prices are known. Shares below 0.001 are
    treated as rounding noise and zeroed out.

    When funding securities are involved:
    - Funding securities are marked with action="funding" and excluded from buys
    - Everything is computed on the NON-funding sub-bucket:
        base = sum of non-funding holdings + contribution
        ideal_i = rescaled_target_i × base
        gap_i = ideal_i − holding_i
    - Non-funding targets are rescaled to sum to 100%
    - Funding securities show original target but are excluded from target sum
    - Displayed target sum = 100% (non-funding only)

    In buy_and_sell mode:
    - Sells overweight positions (based on rescaled targets for non-funding securities)
    - Never generates net sales larger than needed (net flow >= 0 when contributing)
    """
    funding_symbols: set[str] = set()
    if funding_withdrawals_brl:
        funding_symbols = set(funding_withdrawals_brl.keys())

    bucket_value_usd = sum(
        (item.current_value_usd for item in consolidated),
        start=Decimal("0"),
    )
    bucket_value_brl = bucket_value_usd * usd_brl_rate
    contribution_brl = contribution_usd * usd_brl_rate

    non_funding_bucket_usd = sum(
        (item.current_value_usd for item in consolidated if item.symbol not in funding_symbols),
        start=Decimal("0"),
    )
    non_funding_base_usd = non_funding_bucket_usd + contribution_usd

    non_funding_target_sum = sum(
        (item.target_pct for item in consolidated if item.symbol not in funding_symbols),
        start=Decimal("0"),
    )
    target_rescale_factor = (
        Decimal("1") / non_funding_target_sum
        if non_funding_target_sum > 0
        else Decimal("1")
    )

    target_total = sum(
        (item.target_pct for item in consolidated),
        start=Decimal("0"),
    )

    items: list[StockSuggestionItem] = []

    for item in consolidated:
        withdrawal_brl = (
            funding_withdrawals_brl.get(item.symbol, Decimal("0"))
            if funding_withdrawals_brl
            else Decimal("0")
        )
        withdrawal_usd = withdrawal_brl / usd_brl_rate if usd_brl_rate > 0 else Decimal("0")

        original_value_usd = item.current_value_usd
        original_value_brl = item.current_value_brl
        is_funding_source = item.symbol in funding_symbols

        if is_funding_source:
            adjusted_value_usd = max(Decimal("0"), original_value_usd - withdrawal_usd)
            adjusted_value_brl = max(Decimal("0"), original_value_brl - withdrawal_brl)
            effective_target = item.target_pct
            ideal_value_usd = Decimal("0")
            gap_usd = Decimal("0")
            gap_brl = Decimal("0")
            current_pct = Decimal("0")
        else:
            adjusted_value_usd = original_value_usd
            adjusted_value_brl = original_value_brl

            current_pct = (
                round_decimal(adjusted_value_usd / non_funding_bucket_usd, 4)
                if non_funding_bucket_usd > 0
                else Decimal("0")
            )

            rescaled_target = item.target_pct * target_rescale_factor if funding_symbols else item.target_pct
            effective_target = round_decimal(rescaled_target, 4)
            ideal_value_usd = round_decimal(non_funding_base_usd * rescaled_target, 2)
            gap_usd = round_decimal(ideal_value_usd - adjusted_value_usd, 2)
            gap_brl = round_decimal(gap_usd * usd_brl_rate, 2)

        price_usd = item.current_price_usd if item.current_price_usd > 0 else None

        items.append(
            StockSuggestionItem(
                id=item.symbol_target_id,
                symbol=item.symbol,
                name=item.name,
                current_value_usd=round_decimal(adjusted_value_usd, 2),
                current_value_brl=round_decimal(adjusted_value_brl, 2),
                current_pct=current_pct,
                target_pct=effective_target,
                ideal_value_usd=ideal_value_usd,
                gap_usd=gap_usd,
                gap_brl=gap_brl,
                suggested_shares=None,
                suggested_amount_usd=Decimal("0"),
                suggested_amount_brl=Decimal("0"),
                current_price_usd=price_usd,
                action="funding" if is_funding_source else "hold",
            )
        )

    if mode == SuggestionMode.BUY_AND_SELL:
        total_sell_usd = Decimal("0")
        for item in items:
            if item.action == "funding":
                continue
            if item.gap_usd < 0 and item.current_price_usd:
                shares_to_sell = round_decimal(abs(item.gap_usd) / item.current_price_usd, 6)
                if shares_to_sell >= FRACTIONAL_THRESHOLD:
                    sell_amount = round_decimal(shares_to_sell * item.current_price_usd, 2)
                    item.suggested_shares = -shares_to_sell
                    item.suggested_amount_usd = -sell_amount
                    item.suggested_amount_brl = round_decimal(-sell_amount * usd_brl_rate, 2)
                    item.action = "sell"
                    total_sell_usd += sell_amount
            elif item.gap_usd < 0 and not item.current_price_usd:
                item.suggested_amount_usd = item.gap_usd
                item.suggested_amount_brl = item.gap_brl
                item.action = "sell"
                total_sell_usd += abs(item.gap_usd)

        budget_usd = contribution_usd + total_sell_usd

        if budget_usd < 0:
            budget_usd = Decimal("0")

        buy_items = [i for i in items if i.gap_usd > 0 and i.action != "funding"]
        buy_items.sort(key=lambda x: -x.gap_usd)

        remaining_budget = budget_usd
        for item in buy_items:
            if remaining_budget <= 0:
                break
            if item.current_price_usd and item.current_price_usd > 0:
                amount_to_buy = min(item.gap_usd, remaining_budget)
                shares_to_buy = round_decimal(amount_to_buy / item.current_price_usd, 6)
                if shares_to_buy >= FRACTIONAL_THRESHOLD:
                    buy_amount = round_decimal(shares_to_buy * item.current_price_usd, 2)
                    item.suggested_shares = shares_to_buy
                    item.suggested_amount_usd = buy_amount
                    item.suggested_amount_brl = round_decimal(buy_amount * usd_brl_rate, 2)
                    item.action = "buy"
                    remaining_budget -= buy_amount
            else:
                buy_amount = round_decimal(min(item.gap_usd, remaining_budget), 2)
                if buy_amount > 0:
                    item.suggested_amount_usd = buy_amount
                    item.suggested_amount_brl = round_decimal(buy_amount * usd_brl_rate, 2)
                    item.action = "buy"
                    remaining_budget -= buy_amount

        total_buy_usd_check = sum(
            item.suggested_amount_usd for item in items if item.suggested_amount_usd > 0
        )
        net_check = total_buy_usd_check - total_sell_usd

        if contribution_usd > 0 and net_check < 0:
            scale_factor = (contribution_usd + total_buy_usd_check) / total_sell_usd if total_sell_usd > 0 else Decimal("1")
            for item in items:
                if item.action == "sell" and scale_factor < 1:
                    old_sell = abs(item.suggested_amount_usd)
                    new_sell = round_decimal(old_sell * scale_factor, 2)
                    item.suggested_amount_usd = -new_sell
                    item.suggested_amount_brl = round_decimal(-new_sell * usd_brl_rate, 2)
                    if item.suggested_shares is not None:
                        item.suggested_shares = round_decimal(item.suggested_shares * scale_factor, 6)

    elif mode == SuggestionMode.BUY_ONLY:
        non_funding_items = [i for i in items if i.action != "funding"]
        buy_items_with_gap = [(i, i.gap_usd) for i in non_funding_items if i.gap_usd > 0]
        buy_items_with_gap.sort(key=lambda x: -x[1])

        remaining_budget = contribution_usd
        allocated: list[tuple[StockSuggestionItem, Decimal, Decimal]] = []

        for item, gap in buy_items_with_gap:
            if remaining_budget <= 0:
                break
            if item.current_price_usd and item.current_price_usd > 0:
                amount_to_buy = min(gap, remaining_budget)
                shares_to_buy = round_decimal(amount_to_buy / item.current_price_usd, 6)
                if shares_to_buy >= FRACTIONAL_THRESHOLD:
                    buy_amount = round_decimal(shares_to_buy * item.current_price_usd, 2)
                    allocated.append((item, shares_to_buy, buy_amount))
                    remaining_budget -= buy_amount
            else:
                buy_amount = round_decimal(min(gap, remaining_budget), 2)
                if buy_amount > 0:
                    allocated.append((item, Decimal("0"), buy_amount))
                    remaining_budget -= buy_amount

        if remaining_budget > FRACTIONAL_THRESHOLD:
            total_target = sum(
                (i.target_pct for i in non_funding_items if i.target_pct > 0),
                start=Decimal("0"),
            )
            if total_target > 0:
                for item in non_funding_items:
                    if remaining_budget <= 0:
                        break
                    if item.target_pct <= 0:
                        continue

                    pro_rata_share = item.target_pct / total_target
                    amount_to_buy = round_decimal(remaining_budget * pro_rata_share, 2)

                    if item.current_price_usd and item.current_price_usd > 0:
                        shares_to_buy = round_decimal(amount_to_buy / item.current_price_usd, 6)
                        if shares_to_buy >= FRACTIONAL_THRESHOLD:
                            buy_amount = round_decimal(shares_to_buy * item.current_price_usd, 2)
                            existing = next((a for a in allocated if a[0] is item), None)
                            if existing:
                                idx = allocated.index(existing)
                                allocated[idx] = (item, existing[1] + shares_to_buy, existing[2] + buy_amount)
                            else:
                                allocated.append((item, shares_to_buy, buy_amount))
                    else:
                        if amount_to_buy > 0:
                            existing = next((a for a in allocated if a[0] is item), None)
                            if existing:
                                idx = allocated.index(existing)
                                allocated[idx] = (item, existing[1], existing[2] + amount_to_buy)
                            else:
                                allocated.append((item, Decimal("0"), amount_to_buy))

                remaining_budget = Decimal("0")

        for item, shares, amount in allocated:
            if shares > 0:
                item.suggested_shares = shares
            item.suggested_amount_usd = amount
            item.suggested_amount_brl = round_decimal(amount * usd_brl_rate, 2)
            item.action = "buy"

    items.sort(key=lambda x: (x.action == "funding", x.action == "hold", x.action == "sell", -x.gap_usd))

    total_buy_usd = sum(
        item.suggested_amount_usd for item in items if item.suggested_amount_usd > 0
    )
    total_sell_usd = sum(
        abs(item.suggested_amount_usd) for item in items if item.suggested_amount_usd < 0
    )
    net_usd = total_buy_usd - total_sell_usd
    leftover_usd = contribution_usd - total_buy_usd if mode == SuggestionMode.BUY_ONLY else Decimal("0")

    displayed_target_total = (
        Decimal("1") if funding_symbols else target_total
    )

    return StockContributionSummary(
        bucket_value_usd=round_decimal(bucket_value_usd, 2),
        bucket_value_brl=round_decimal(bucket_value_brl, 2),
        usd_brl_rate=round_decimal(usd_brl_rate, 4),
        contribution_usd=round_decimal(contribution_usd, 2),
        contribution_brl=round_decimal(contribution_brl, 2),
        total_buy_usd=round_decimal(total_buy_usd, 2),
        total_buy_brl=round_decimal(total_buy_usd * usd_brl_rate, 2),
        total_sell_usd=round_decimal(total_sell_usd, 2),
        total_sell_brl=round_decimal(total_sell_usd * usd_brl_rate, 2),
        net_usd=round_decimal(net_usd, 2),
        net_brl=round_decimal(net_usd * usd_brl_rate, 2),
        leftover_usd=round_decimal(leftover_usd, 2),
        leftover_brl=round_decimal(leftover_usd * usd_brl_rate, 2),
        items=items,
        target_total_pct=round_decimal(displayed_target_total, 4),
        mode=mode,
    )
