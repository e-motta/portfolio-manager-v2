from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from app.models.asset_type import AssetType
from app.models.investment import Investment
from app.models.symbol_target import SymbolTarget
from app.schemas.allocation import (
    ClassRebalanceItem,
    ClassRebalanceSummary,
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
    funding_slugs: tuple[str, ...] = ("cash", "bonds"),
) -> list[FundingSource]:
    """Build list of investments that can serve as funding sources.

    By default, includes positions from Cash and Bonds (Renda Fixa) asset types.
    """
    type_map = {at.id: at for at in asset_types}
    fundable_type_ids = {
        at.id for at in asset_types
        if at.slug in funding_slugs and not at.is_exchange_traded
    }

    sources: list[FundingSource] = []
    for inv in investments:
        if inv.asset_type_id not in fundable_type_ids:
            continue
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
            )
        )
    return sorted(sources, key=lambda x: (-x.current_value, x.institution, x.name))


def calculate_class_rebalance(
    asset_types: list[AssetType],
    investments: list[Investment],
    selected_funding_ids: list[UUID] | None = None,
) -> ClassRebalanceSummary:
    """Calculate class-level rebalance summary.

    Shows current vs target allocation for each asset class, with over/under indication.
    Identifies available funding sources from Cash and Renda Fixa positions.
    """
    portfolio_values: dict[UUID, Decimal] = {}
    for at in asset_types:
        portfolio_values[at.id] = get_effective_type_value(at)

    total_value = sum(portfolio_values.values(), start=Decimal("0"))

    funding_sources = build_funding_sources(asset_types, investments)

    if selected_funding_ids:
        selected_set = set(selected_funding_ids)
        for fs in funding_sources:
            fs.selected = fs.id in selected_set

    available_to_deploy = sum(
        fs.current_value for fs in funding_sources if fs.selected
    )

    items: list[ClassRebalanceItem] = []
    total_target_pct = Decimal("0")
    total_over = Decimal("0")
    total_under = Decimal("0")

    for at in asset_types:
        current_value = portfolio_values[at.id]
        current_pct = (
            round_decimal(current_value / total_value, 4)
            if total_value > 0
            else Decimal("0")
        )

        target_pct = at.target_pct
        if target_pct is not None:
            total_target_pct += target_pct
            ideal_value = round_decimal(total_value * target_pct, 2)
            over_under = round_decimal(current_value - ideal_value, 2)
            if over_under > 0:
                total_over += over_under
                status = "over"
            elif over_under < 0:
                total_under += abs(over_under)
                status = "under"
            else:
                status = "balanced"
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

    items.sort(key=lambda x: (x.status == "untracked", -(x.over_under or 0)))

    return ClassRebalanceSummary(
        total_value=round_decimal(total_value, 2),
        total_target_pct=round_decimal(total_target_pct, 4),
        total_over=round_decimal(total_over, 2),
        total_under=round_decimal(total_under, 2),
        items=items,
        funding_sources=funding_sources,
        available_to_deploy=round_decimal(available_to_deploy, 2),
    )


def calculate_stock_contribution(
    consolidated: list[ConsolidatedSecurity],
    contribution_usd: Decimal,
    usd_brl_rate: Decimal,
    mode: SuggestionMode = SuggestionMode.BUY_ONLY,
) -> StockContributionSummary:
    """Calculate stock contribution suggestions.

    Distributes available funds across underweight positions, suggesting whole shares
    where prices are known. In buy_and_sell mode, also suggests selling overweight positions.
    """
    bucket_value_usd = sum(
        (item.current_value_usd for item in consolidated),
        start=Decimal("0"),
    )
    bucket_value_brl = bucket_value_usd * usd_brl_rate

    future_bucket_usd = bucket_value_usd + contribution_usd
    contribution_brl = contribution_usd * usd_brl_rate

    target_total = sum(
        (item.target_pct for item in consolidated),
        start=Decimal("0"),
    )

    items: list[StockSuggestionItem] = []

    for item in consolidated:
        current_value_usd = item.current_value_usd
        current_value_brl = item.current_value_brl
        current_pct = (
            round_decimal(current_value_usd / bucket_value_usd, 4)
            if bucket_value_usd > 0
            else Decimal("0")
        )

        ideal_value_usd = round_decimal(future_bucket_usd * item.target_pct, 2)
        gap_usd = round_decimal(ideal_value_usd - current_value_usd, 2)
        gap_brl = round_decimal(gap_usd * usd_brl_rate, 2)

        if mode == SuggestionMode.BUY_ONLY:
            raw_suggested = max(gap_usd, Decimal("0"))
        else:
            raw_suggested = gap_usd

        price_usd = item.current_price_usd if item.current_price_usd > 0 else None

        if price_usd and raw_suggested > 0:
            suggested_shares = int(raw_suggested / price_usd)
            suggested_amount_usd = round_decimal(Decimal(suggested_shares) * price_usd, 2)
        elif price_usd and raw_suggested < 0:
            suggested_shares = -int(abs(raw_suggested) / price_usd)
            suggested_amount_usd = round_decimal(Decimal(suggested_shares) * price_usd, 2)
        else:
            suggested_shares = None
            suggested_amount_usd = round_decimal(raw_suggested, 2)

        suggested_amount_brl = round_decimal(suggested_amount_usd * usd_brl_rate, 2)

        if suggested_amount_usd > 0:
            action = "buy"
        elif suggested_amount_usd < 0:
            action = "sell"
        else:
            action = "hold"

        items.append(
            StockSuggestionItem(
                id=item.symbol_target_id,
                symbol=item.symbol,
                name=item.name,
                current_value_usd=round_decimal(current_value_usd, 2),
                current_value_brl=round_decimal(current_value_brl, 2),
                current_pct=current_pct,
                target_pct=round_decimal(item.target_pct, 4),
                ideal_value_usd=ideal_value_usd,
                gap_usd=gap_usd,
                gap_brl=gap_brl,
                suggested_shares=suggested_shares,
                suggested_amount_usd=suggested_amount_usd,
                suggested_amount_brl=suggested_amount_brl,
                current_price_usd=price_usd,
                action=action,
            )
        )

    if mode == SuggestionMode.BUY_ONLY and contribution_usd > 0:
        total_suggested = sum(
            item.suggested_amount_usd for item in items if item.suggested_amount_usd > 0
        )
        if total_suggested > contribution_usd:
            ratio = contribution_usd / total_suggested
            for item in items:
                if item.suggested_amount_usd > 0:
                    scaled = round_decimal(item.suggested_amount_usd * ratio, 2)
                    if item.current_price_usd and item.current_price_usd > 0:
                        shares = int(scaled / item.current_price_usd)
                        item.suggested_shares = shares
                        item.suggested_amount_usd = round_decimal(
                            Decimal(shares) * item.current_price_usd, 2
                        )
                    else:
                        item.suggested_amount_usd = scaled
                    item.suggested_amount_brl = round_decimal(
                        item.suggested_amount_usd * usd_brl_rate, 2
                    )
                    if item.suggested_amount_usd == 0:
                        item.action = "hold"

    items.sort(key=lambda x: (x.action != "buy", -x.gap_usd))

    total_suggested_usd = sum(
        item.suggested_amount_usd for item in items if item.suggested_amount_usd > 0
    )
    total_suggested_brl = round_decimal(total_suggested_usd * usd_brl_rate, 2)

    return StockContributionSummary(
        bucket_value_usd=round_decimal(bucket_value_usd, 2),
        bucket_value_brl=round_decimal(bucket_value_brl, 2),
        usd_brl_rate=round_decimal(usd_brl_rate, 4),
        contribution_usd=round_decimal(contribution_usd, 2),
        contribution_brl=round_decimal(contribution_brl, 2),
        total_suggested_usd=round_decimal(total_suggested_usd, 2),
        total_suggested_brl=round_decimal(total_suggested_brl, 2),
        items=items,
        target_total_pct=round_decimal(target_total, 4),
        mode=mode,
    )
