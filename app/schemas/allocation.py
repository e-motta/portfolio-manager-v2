from decimal import Decimal
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field


class SuggestionMode(str, Enum):
    BUY_ONLY = "buy_only"
    BUY_AND_SELL = "buy_and_sell"


class SuggestionItem(BaseModel):
    id: UUID
    label: str
    current_value: Decimal
    current_weight: Decimal
    current_weight_allocation: Decimal | None = None
    target_weight: Decimal
    target_weight_allocation: Decimal | None = None
    ideal_value: Decimal
    delta: Decimal
    action: str


class TypeSuggestionRequest(BaseModel):
    mode: SuggestionMode = SuggestionMode.BUY_ONLY
    new_cash: Decimal = Field(default=Decimal("0"), ge=0)


class SecuritySuggestionRequest(BaseModel):
    mode: SuggestionMode = SuggestionMode.BUY_ONLY
    new_cash: Decimal = Field(default=Decimal("0"), ge=0)


class FundingSource(BaseModel):
    """An asset that can serve as a source of funds for rebalancing.

    Includes both manual investments (Other Investments) and exchange-traded
    securities (stocks, ETFs, FIIs, etc.).
    """
    id: UUID
    name: str
    institution: str
    asset_type_id: UUID
    asset_type_name: str
    asset_type_slug: str
    current_value: Decimal
    selected: bool = False
    amount_to_withdraw: Decimal = Decimal("0")
    source_type: str = "investment"  # "investment" or "security"
    symbol: str | None = None  # Only for securities


class ClassRebalanceItem(BaseModel):
    """A single asset class row in the class-level rebalance view."""
    id: UUID
    name: str
    slug: str
    current_value: Decimal
    current_pct: Decimal
    target_pct: Decimal | None
    ideal_value: Decimal | None
    over_under: Decimal | None
    status: str
    post_move_value: Decimal | None = None
    post_move_pct: Decimal | None = None
    post_move_over_under: Decimal | None = None
    post_move_status: str | None = None
    allocation_amount: Decimal | None = None


class AllocationTarget(BaseModel):
    """Where to allocate funds for a class."""
    class_id: UUID
    class_name: str
    amount: Decimal
    post_move_over_under: Decimal


class FundingSecurityWithdrawal(BaseModel):
    """A security being used as a funding source with its withdrawal amount."""
    symbol: str
    amount_brl: Decimal


class ClassRebalanceSummary(BaseModel):
    """Summary of asset class rebalance."""
    total_value: Decimal
    total_target_pct: Decimal
    total_over: Decimal
    total_under: Decimal
    total_current_pct: Decimal
    items: list[ClassRebalanceItem]
    funding_sources: list[FundingSource]
    available_to_deploy: Decimal
    allocation_targets: list[AllocationTarget]
    stocks_allocation: Decimal
    unallocated: Decimal = Decimal("0")
    total_allocated: Decimal = Decimal("0")
    funding_security_withdrawals: list[FundingSecurityWithdrawal] = []


class StockSuggestionItem(BaseModel):
    """A single stock row in the stocks contribution view."""
    id: UUID
    symbol: str
    name: str
    current_value_usd: Decimal
    current_value_brl: Decimal
    current_pct: Decimal
    target_pct: Decimal
    ideal_value_usd: Decimal
    gap_usd: Decimal
    gap_brl: Decimal
    suggested_shares: Decimal | None
    suggested_amount_usd: Decimal
    suggested_amount_brl: Decimal
    current_price_usd: Decimal | None
    action: str


class StockContributionSummary(BaseModel):
    """Summary of stocks contribution."""
    bucket_value_usd: Decimal
    bucket_value_brl: Decimal
    usd_brl_rate: Decimal
    contribution_usd: Decimal
    contribution_brl: Decimal
    total_buy_usd: Decimal
    total_buy_brl: Decimal
    total_sell_usd: Decimal
    total_sell_brl: Decimal
    net_usd: Decimal
    net_brl: Decimal
    leftover_usd: Decimal
    leftover_brl: Decimal
    items: list[StockSuggestionItem]
    target_total_pct: Decimal
    mode: SuggestionMode
