import decimal
from decimal import Decimal, InvalidOperation
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.core.db import SessionDep
from app.schemas.allocation import SuggestionMode
from app.services.allocation import (
    calculate_class_rebalance,
    calculate_security_suggestions,
    calculate_stock_contribution,
    calculate_type_suggestions,
)
from app.services.prices import fetch_usd_brl_rate
from app.web.helpers import get_asset_types, get_consolidated_securities, get_investments
from app.web.jsonutil import json_ok

router = APIRouter(prefix="/allocation/rebalance", tags=["suggestions"])


def _parse_decimal(value: str, field_name: str, allow_negative: bool = False) -> Decimal:
    """Parse and validate a decimal string."""
    try:
        cleaned = (value or "0").strip().replace(",", ".")
        result = Decimal(cleaned)
        if not result.is_finite():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid {field_name}: must be a finite number.",
            )
        if result.as_tuple().exponent < -10:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid {field_name}: too many decimal places.",
            )
        if abs(result) > Decimal("1e15"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid {field_name}: value too large.",
            )
        if not allow_negative and result < 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid {field_name}: must be >= 0.",
            )
        return result
    except (InvalidOperation, decimal.Overflow) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid {field_name}: not a valid number.",
        ) from exc


def _parse_uuid_list(value: str, field_name: str) -> list[UUID]:
    """Parse and validate a comma-separated list of UUIDs."""
    if not value.strip():
        return []
    result: list[UUID] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            result.append(UUID(part))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid {field_name}: '{part}' is not a valid UUID.",
            ) from exc
    return result


@router.get("")
def suggestions_meta():
    return json_ok({"usd_brl_rate": fetch_usd_brl_rate()})


@router.get("/types")
def type_suggestions(
    session: SessionDep,
    mode: Annotated[SuggestionMode, Query()] = SuggestionMode.BUY_ONLY,
    new_cash: Annotated[str, Query()] = "0",
):
    asset_types = get_asset_types(session)
    suggestions = calculate_type_suggestions(
        asset_types,
        mode=mode,
        new_cash=Decimal(new_cash or "0"),
    )
    return json_ok(
        {
            "suggestions": suggestions,
            "mode": mode,
            "new_cash": new_cash,
            "level": "types",
            "currency": "BRL",
        }
    )


@router.get("/securities")
def security_suggestions(
    session: SessionDep,
    mode: Annotated[SuggestionMode, Query()] = SuggestionMode.BUY_ONLY,
    new_cash: Annotated[str, Query()] = "0",
):
    consolidated = get_consolidated_securities(session)
    suggestions = calculate_security_suggestions(
        consolidated,
        mode=mode,
        new_cash=Decimal(new_cash or "0"),
    )
    return json_ok(
        {
            "suggestions": suggestions,
            "mode": mode,
            "new_cash": new_cash,
            "level": "securities",
            "currency": "USD",
        }
    )


def _parse_funding_amounts(value: str, field_name: str) -> dict[UUID, Decimal]:
    """Parse funding amounts in format 'uuid:amount,uuid:amount,...'."""
    if not value.strip():
        return {}
    result: dict[UUID, Decimal] = {}
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        if ":" not in part:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid {field_name}: '{part}' must be 'uuid:amount'.",
            )
        uuid_str, amount_str = part.split(":", 1)
        try:
            fund_id = UUID(uuid_str.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid {field_name}: '{uuid_str}' is not a valid UUID.",
            ) from exc
        amount = _parse_decimal(amount_str.strip(), f"{field_name} amount")
        result[fund_id] = amount
    return result


@router.get("/classes")
def class_rebalance(
    session: SessionDep,
    funding: Annotated[str, Query()] = "",
):
    """Get class-level rebalance summary with funding sources.

    Shows current vs target allocation for each asset class. All assets with
    positive value (manual investments and securities) can be funding sources.
    When funding sources are selected with amounts, shows post-move state and
    allocation targets.

    Args:
        funding: Comma-separated 'uuid:amount' pairs for selected funding sources.
            Example: "uuid1:1000.00,uuid2:500.00"
    """
    asset_types = get_asset_types(session)
    investments = get_investments(session)
    consolidated = get_consolidated_securities(session)

    selected_funding = _parse_funding_amounts(funding, "funding") or None

    summary = calculate_class_rebalance(
        asset_types=asset_types,
        investments=investments,
        selected_funding=selected_funding,
        consolidated_securities=consolidated,
    )
    return json_ok(summary.model_dump())


@router.get("/stocks")
def stock_contribution(
    session: SessionDep,
    mode: Annotated[SuggestionMode, Query()] = SuggestionMode.BUY_ONLY,
    contribution_brl: Annotated[str, Query()] = "0",
    funding_withdrawals: Annotated[str, Query()] = "",
):
    """Get stock contribution suggestions with fractional share amounts.

    Distributes available funds across underweight positions, suggesting
    fractional shares (up to 6 decimal places). Shares below 0.001 are
    treated as rounding noise.

    In buy_and_sell mode, also suggests selling overweight positions
    while respecting the net budget.

    Args:
        funding_withdrawals: Comma-separated 'symbol:amount_brl' pairs for
            securities being used as funding sources. The amount is subtracted
            from the security's current value. These securities are kept in
            the target set but are never suggested for buying (we're already
            withdrawing from them).
    """
    contribution_brl_decimal = _parse_decimal(contribution_brl, "contribution_brl")

    funding_map: dict[str, Decimal] = {}
    if funding_withdrawals.strip():
        for part in funding_withdrawals.split(","):
            part = part.strip()
            if not part or ":" not in part:
                continue
            symbol, amount_str = part.split(":", 1)
            symbol = symbol.strip().upper()
            amount = _parse_decimal(amount_str.strip(), f"funding amount for {symbol}")
            funding_map[symbol] = funding_map.get(symbol, Decimal("0")) + amount

    consolidated = get_consolidated_securities(session)
    usd_brl_rate = fetch_usd_brl_rate()

    contribution_usd = (
        contribution_brl_decimal / usd_brl_rate
        if usd_brl_rate > 0
        else Decimal("0")
    )

    summary = calculate_stock_contribution(
        consolidated=consolidated,
        contribution_usd=contribution_usd,
        usd_brl_rate=usd_brl_rate,
        mode=mode,
        funding_withdrawals_brl=funding_map if funding_map else None,
    )
    return json_ok(summary.model_dump())
