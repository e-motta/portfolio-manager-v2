import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { useDeferredValue, useMemo, useState, useCallback, useRef, useEffect } from "react";
import { getJson } from "../api/client";
import { ComparisonChart } from "../components/ComparisonChart";
import { EmptyState } from "../components/EmptyState";
import { Segmented } from "../components/Segmented";
import {
  asNumber,
  formatBrl,
  formatBrlInput,
  formatPct,
  formatSignedBrl,
  formatUsd,
  parseDecimalInput,
} from "../lib/format";

type FundingSource = {
  id: string;
  name: string;
  institution: string;
  asset_type_id: string;
  asset_type_name: string;
  asset_type_slug: string;
  current_value: string;
  selected: boolean;
  amount_to_withdraw: string;
  source_type: "investment" | "security";
  symbol: string | null;
};

type AllocationTarget = {
  class_id: string;
  class_name: string;
  amount: string;
  post_move_over_under: string;
};

type ClassRebalanceItem = {
  id: string;
  name: string;
  slug: string;
  current_value: string;
  current_pct: string;
  target_pct: string | null;
  ideal_value: string | null;
  over_under: string | null;
  status: string;
  post_move_value: string | null;
  post_move_pct: string | null;
  post_move_over_under: string | null;
  post_move_status: string | null;
  allocation_amount: string | null;
};

type FundingSecurityWithdrawal = {
  symbol: string;
  amount_brl: string;
};

type ClassRebalanceSummary = {
  total_value: string;
  total_target_pct: string;
  total_over: string;
  total_under: string;
  total_current_pct: string;
  items: ClassRebalanceItem[];
  funding_sources: FundingSource[];
  available_to_deploy: string;
  allocation_targets: AllocationTarget[];
  stocks_allocation: string;
  unallocated: string;
  total_allocated: string;
  funding_security_withdrawals: FundingSecurityWithdrawal[];
};

type StockSuggestionItem = {
  id: string;
  symbol: string;
  name: string;
  current_value_usd: string;
  current_value_brl: string;
  current_pct: string;
  target_pct: string;
  ideal_value_usd: string;
  gap_usd: string;
  gap_brl: string;
  suggested_shares: string | null;
  suggested_amount_usd: string;
  suggested_amount_brl: string;
  current_price_usd: string | null;
  action: string;
};

type StockContributionSummary = {
  bucket_value_usd: string;
  bucket_value_brl: string;
  usd_brl_rate: string;
  contribution_usd: string;
  contribution_brl: string;
  total_buy_usd: string;
  total_buy_brl: string;
  total_sell_usd: string;
  total_sell_brl: string;
  net_usd: string;
  net_brl: string;
  leftover_usd: string;
  leftover_brl: string;
  items: StockSuggestionItem[];
  target_total_pct: string;
  mode: string;
};

type FundingSelection = Record<string, string>;

type GroupedSources = {
  groupName: string;
  groupSlug: string;
  sources: FundingSource[];
  totalValue: number;
};

function formatShares(shares: string | null): string {
  if (shares === null) return "";
  const num = parseFloat(shares);
  if (Math.abs(num) < 0.001) return "0";
  if (Number.isInteger(num)) return num.toString();
  return num.toFixed(4).replace(/\.?0+$/, "");
}

function groupFundingSources(sources: FundingSource[]): GroupedSources[] {
  const groups: Record<string, FundingSource[]> = {};
  for (const source of sources) {
    const key = source.asset_type_slug;
    if (!groups[key]) groups[key] = [];
    groups[key].push(source);
  }

  return Object.entries(groups)
    .map(([slug, items]) => ({
      groupName: items[0].asset_type_name,
      groupSlug: slug,
      sources: items.sort((a, b) => asNumber(b.current_value) - asNumber(a.current_value)),
      totalValue: items.reduce((sum, s) => sum + asNumber(s.current_value), 0),
    }))
    .sort((a, b) => b.totalValue - a.totalValue);
}

function buildFundingParam(selection: FundingSelection): string {
  return Object.entries(selection)
    .filter(([, amount]) => asNumber(amount) > 0)
    .map(([id, amount]) => `${id}:${amount}`)
    .join(",");
}

type FundingSourcesPanelProps = {
  groups: GroupedSources[];
  selection: FundingSelection;
  collapsedGroups: Set<string>;
  searchQuery: string;
  onSearchChange: (value: string) => void;
  onToggleGroup: (slug: string) => void;
  onToggleSource: (source: FundingSource) => void;
  onUpdateAmount: (id: string, value: string) => void;
  onSelectAllInGroup: (sources: FundingSource[]) => void;
  onClearGroup: (sources: FundingSource[]) => void;
  onClearAll: () => void;
  selectedCount: number;
  selectedTotal: number;
};

type AmountInputProps = {
  sourceId: string;
  value: string;
  maxValue: number;
  onUpdate: (id: string, value: string) => void;
  onRemove: () => void;
};

function AmountInput({ sourceId, value, maxValue, onUpdate, onRemove }: AmountInputProps) {
  const [localValue, setLocalValue] = useState(() => formatBrlInput(value));
  const [hasError, setHasError] = useState(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    setLocalValue(formatBrlInput(value));
  }, [value]);

  const validateAndUpdate = useCallback(
    (newValue: string) => {
      const parsed = parseDecimalInput(newValue);
      if (parsed !== null) {
        const numValue = asNumber(parsed);
        if (numValue < 0 || numValue > maxValue) {
          setHasError(true);
          return;
        }
        setHasError(false);
        onUpdate(sourceId, parsed);
      }
    },
    [sourceId, maxValue, onUpdate]
  );

  const handleChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      const newValue = e.target.value;
      setLocalValue(newValue);

      const parsed = parseDecimalInput(newValue);
      if (parsed !== null) {
        const numValue = asNumber(parsed);
        setHasError(numValue < 0 || numValue > maxValue);
      }

      if (debounceRef.current) clearTimeout(debounceRef.current);
      debounceRef.current = setTimeout(() => {
        validateAndUpdate(newValue);
      }, 400);
    },
    [maxValue, validateAndUpdate]
  );

  const handleBlur = useCallback(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    const parsed = parseDecimalInput(localValue);
    if (parsed !== null) {
      const numValue = asNumber(parsed);
      const clamped = Math.min(Math.max(0, numValue), maxValue);
      setLocalValue(formatBrlInput(clamped));
      setHasError(false);
      onUpdate(sourceId, clamped.toFixed(2));
    } else {
      setLocalValue(formatBrlInput(value));
      setHasError(false);
    }
  }, [localValue, maxValue, sourceId, value, onUpdate]);

  const handleMax = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation();
      setLocalValue(formatBrlInput(maxValue));
      setHasError(false);
      onUpdate(sourceId, maxValue.toFixed(2));
    },
    [sourceId, maxValue, onUpdate]
  );

  const handleRemove = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation();
      onRemove();
    },
    [onRemove]
  );

  return (
    <div className="funding-row__input">
      <input
        type="text"
        inputMode="decimal"
        value={localValue}
        className={hasError ? "has-error" : ""}
        onChange={handleChange}
        onBlur={handleBlur}
        onClick={(e) => e.stopPropagation()}
        title={`Amount (max: ${formatBrl(maxValue)})`}
      />
      <button type="button" className="btn-quick" onClick={handleMax} title="Use full amount">
        Max
      </button>
      <button type="button" className="btn-quick" onClick={handleRemove} title="Remove">
        ✕
      </button>
    </div>
  );
}

function FundingSourcesPanel({
  groups,
  selection,
  collapsedGroups,
  searchQuery,
  onSearchChange,
  onToggleGroup,
  onToggleSource,
  onUpdateAmount,
  onSelectAllInGroup,
  onClearGroup,
  onClearAll,
  selectedCount,
  selectedTotal,
}: FundingSourcesPanelProps) {
  const hasSelection = selectedCount > 0;

  if (groups.length === 0 && searchQuery) {
    return (
      <section className="funding-panel" style={{ marginBottom: "1rem" }}>
        <div className="funding-search">
          <input
            type="search"
            placeholder="Search sources..."
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
          />
          {hasSelection && (
            <button type="button" className="btn btn--sm btn--ghost" onClick={onClearAll}>
              Clear ({selectedCount})
            </button>
          )}
        </div>
        <div className="funding-empty">
          <strong>No matching sources</strong>
          <span>Try a different search term</span>
        </div>
      </section>
    );
  }

  return (
    <section className="funding-panel" style={{ marginBottom: "1rem" }}>
      {hasSelection && (
        <div className="funding-summary">
          <span className="funding-summary__count">
            {selectedCount} source{selectedCount !== 1 ? "s" : ""} selected
          </span>
          <span className="funding-summary__total">{formatBrl(selectedTotal)}</span>
        </div>
      )}

      <div className="funding-search">
        <input
          type="search"
          placeholder="Search sources..."
          value={searchQuery}
          onChange={(e) => onSearchChange(e.target.value)}
        />
        {hasSelection && (
          <button type="button" className="btn btn--sm btn--ghost" onClick={onClearAll}>
            Clear ({selectedCount})
          </button>
        )}
      </div>

      <div className="funding-list">
        {groups.map((group) => {
          const isCollapsed = collapsedGroups.has(group.groupSlug);
          const groupSelectedCount = group.sources.filter(
            (s) => selection[s.id] && asNumber(selection[s.id]) > 0
          ).length;
          const groupSelectedTotal = group.sources.reduce((sum, s) => {
            const amt = selection[s.id];
            return sum + (amt ? asNumber(amt) : 0);
          }, 0);
          const allSelected = groupSelectedCount === group.sources.length;
          const someSelected = groupSelectedCount > 0 && !allSelected;

          const handleGroupCheckboxClick = (e: React.MouseEvent) => {
            e.stopPropagation();
            if (allSelected || someSelected) {
              onClearGroup(group.sources);
            } else {
              onSelectAllInGroup(group.sources);
            }
          };

          return (
            <div key={group.groupSlug} className="funding-group">
              <div
                className="funding-group__header"
                onClick={() => onToggleGroup(group.groupSlug)}
              >
                <input
                  type="checkbox"
                  className={`funding-group__checkbox${someSelected ? " indeterminate" : ""}`}
                  checked={allSelected}
                  onChange={() => {}}
                  onClick={handleGroupCheckboxClick}
                />
                <div className="funding-group__title">
                  <span className="toggle">{isCollapsed ? "▶" : "▼"}</span>
                  {group.groupName}
                  <span className="badge" style={{ fontSize: "0.7rem" }}>
                    {group.sources.length}
                  </span>
                </div>
                {groupSelectedCount > 0 && (
                  <div className="funding-group__selected">
                    <span className="funding-group__selected-count">{groupSelectedCount}</span>
                    <span className="funding-group__selected-amount">
                      {formatBrl(groupSelectedTotal)} of {formatBrl(group.totalValue)}
                    </span>
                  </div>
                )}
                {groupSelectedCount === 0 && (
                  <div className="funding-group__total">{formatBrl(group.totalValue)}</div>
                )}
              </div>

              {!isCollapsed && (
                <div className="funding-group__items">
                  {group.sources.map((source) => {
                    const isSelected = Boolean(
                      selection[source.id] && asNumber(selection[source.id]) > 0
                    );
                    const currentAmount = selection[source.id] || "";
                    const maxValue = asNumber(source.current_value);

                    return (
                      <div
                        key={source.id}
                        className={`funding-row${isSelected ? " is-selected" : ""}`}
                      >
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => onToggleSource(source)}
                        />
                        <div className="funding-row__info">
                          <div className="funding-row__name" title={source.name}>
                            {source.symbol ? (
                              <>
                                <span className="symbol">{source.symbol}</span>
                                {" · "}
                                {source.name}
                              </>
                            ) : (
                              source.name
                            )}
                          </div>
                          <div className="funding-row__sub" title={source.institution}>
                            {source.institution}
                          </div>
                        </div>
                        <div className="funding-row__value">{formatBrl(source.current_value)}</div>
                        {isSelected && (
                          <AmountInput
                            sourceId={source.id}
                            value={currentAmount}
                            maxValue={maxValue}
                            onUpdate={onUpdateAmount}
                            onRemove={() => onToggleSource(source)}
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

type ClassRebalanceViewProps = {
  onNavigateToStocks?: (amount: string, fundingWithdrawals: FundingSecurityWithdrawal[]) => void;
};

function ClassRebalanceView({ onNavigateToStocks }: ClassRebalanceViewProps) {
  const [selection, setSelection] = useState<FundingSelection>({});
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(new Set());
  const [searchQuery, setSearchQuery] = useState("");

  const fundingParam = useDeferredValue(buildFundingParam(selection));

  const query = useQuery({
    queryKey: ["rebalance-classes", fundingParam],
    queryFn: () =>
      getJson<ClassRebalanceSummary>(
        `/api/allocation/rebalance/classes${fundingParam ? `?funding=${encodeURIComponent(fundingParam)}` : ""}`
      ),
    placeholderData: keepPreviousData,
  });

  const data = query.data;

  const groupedSources = useMemo(() => {
    if (!data?.funding_sources) return [];
    return groupFundingSources(data.funding_sources);
  }, [data?.funding_sources]);

  const filteredGroups = useMemo(() => {
    if (!searchQuery.trim()) return groupedSources;
    const q = searchQuery.toLowerCase();
    return groupedSources
      .map((g) => ({
        ...g,
        sources: g.sources.filter(
          (s) =>
            s.name.toLowerCase().includes(q) ||
            s.institution.toLowerCase().includes(q) ||
            (s.symbol && s.symbol.toLowerCase().includes(q))
        ),
      }))
      .filter((g) => g.sources.length > 0);
  }, [groupedSources, searchQuery]);

  const selectedTotal = useMemo(() => {
    return Object.values(selection).reduce((sum, amt) => sum + asNumber(amt), 0);
  }, [selection]);

  const selectedCount = useMemo(() => {
    return Object.values(selection).filter((amt) => asNumber(amt) > 0).length;
  }, [selection]);

  const toggleGroup = useCallback((slug: string) => {
    setCollapsedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(slug)) next.delete(slug);
      else next.add(slug);
      return next;
    });
  }, []);

  const toggleSource = useCallback((source: FundingSource) => {
    setSelection((prev) => {
      const current = prev[source.id];
      if (current && asNumber(current) > 0) {
        const { [source.id]: _, ...rest } = prev;
        return rest;
      }
      return { ...prev, [source.id]: source.current_value };
    });
  }, []);

  const updateAmount = useCallback((id: string, value: string) => {
    setSelection((prev) => ({ ...prev, [id]: value }));
  }, []);

  const selectAllInGroup = useCallback(
    (sources: FundingSource[]) => {
      setSelection((prev) => {
        const next = { ...prev };
        for (const s of sources) {
          next[s.id] = s.current_value;
        }
        return next;
      });
    },
    []
  );

  const clearGroup = useCallback((sources: FundingSource[]) => {
    setSelection((prev) => {
      const next = { ...prev };
      for (const s of sources) {
        delete next[s.id];
      }
      return next;
    });
  }, []);

  const clearAll = useCallback(() => {
    setSelection({});
  }, []);

  const hasSelection = selectedCount > 0;
  const trackedItems = data?.items.filter((item) => item.status !== "untracked") || [];
  const untrackedItems = data?.items.filter((item) => item.status === "untracked") || [];

  const trackedTotalPct = trackedItems.reduce((sum, item) => {
    const pct = hasSelection && item.post_move_pct ? item.post_move_pct : item.current_pct;
    return sum + asNumber(pct);
  }, 0);
  const trackedTotalValue = trackedItems.reduce((sum, item) => {
    const value = hasSelection && item.post_move_value ? item.post_move_value : item.current_value;
    return sum + asNumber(value);
  }, 0);

  const hasUnallocated = data && asNumber(data.unallocated) > 0;

  return (
    <>
      <p className="page-lead">
        See how each asset class compares to its target. Select funding sources
        and amounts to simulate a move and see where to allocate.
      </p>

      {data && data.funding_sources.length > 0 && (
        <FundingSourcesPanel
          groups={filteredGroups}
          selection={selection}
          collapsedGroups={collapsedGroups}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          onToggleGroup={toggleGroup}
          onToggleSource={toggleSource}
          onUpdateAmount={updateAmount}
          onSelectAllInGroup={selectAllInGroup}
          onClearGroup={clearGroup}
          onClearAll={clearAll}
          selectedCount={selectedCount}
          selectedTotal={selectedTotal}
        />
      )}

      <dl className="stats">
        <div className="stat">
          <dt>Total Value</dt>
          <dd>{data ? formatBrl(data.total_value) : "—"}</dd>
        </div>
        <div className="stat">
          <dt>Target Sum</dt>
          <dd>{data ? formatPct(data.total_target_pct) : "—"}</dd>
        </div>
        <div className="stat is-negative">
          <dt>Over Target</dt>
          <dd>{data ? formatBrl(data.total_over) : "—"}</dd>
        </div>
        <div className="stat is-positive">
          <dt>Under Target</dt>
          <dd>{data ? formatBrl(data.total_under) : "—"}</dd>
        </div>
      </dl>

      {hasSelection && data && (data.allocation_targets.length > 0 || hasUnallocated) && (
        <section className="panel" style={{ marginBottom: "1rem" }}>
          <div className="panel-head">
            <h2>Where to Allocate</h2>
          </div>
          <div className="panel-body">
            <p className="preview-note" style={{ marginTop: 0 }}>
              Suggested distribution of available funds among under-target classes:
            </p>
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>Class</th>
                    <th className="num">Amount to Allocate</th>
                    <th className="num">Difference After</th>
                  </tr>
                </thead>
                <tbody>
                  {data.allocation_targets.map((target) => {
                    const postOver = asNumber(target.post_move_over_under);
                    return (
                      <tr key={target.class_id}>
                        <td>{target.class_name}</td>
                        <td className="num is-positive">{formatBrl(target.amount)}</td>
                        <td className={`num ${postOver > 0 ? "is-negative" : postOver < 0 ? "is-positive" : ""}`}>
                          {formatSignedBrl(target.post_move_over_under)}
                        </td>
                      </tr>
                    );
                  })}
                  {hasUnallocated && (
                    <tr style={{ color: "var(--copper)" }}>
                      <td>Unallocated</td>
                      <td className="num">{formatBrl(data.unallocated)}</td>
                      <td className="num">—</td>
                    </tr>
                  )}
                </tbody>
                <tfoot>
                  <tr style={{ fontWeight: 700, background: "var(--paper-2)" }}>
                    <td>Total</td>
                    <td className="num">{formatBrl(data.available_to_deploy)}</td>
                    <td className="num">—</td>
                  </tr>
                </tfoot>
              </table>
            </div>
            {asNumber(data.stocks_allocation) > 0 && onNavigateToStocks && (
              <div style={{ marginTop: "1rem" }}>
                <button
                  type="button"
                  className="btn"
                  onClick={() =>
                    onNavigateToStocks(data.stocks_allocation, data.funding_security_withdrawals || [])
                  }
                >
                  Go to Stocks with {formatBrl(data.stocks_allocation)}
                </button>
              </div>
            )}
          </div>
        </section>
      )}

      {trackedItems.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h2>Current vs Target</h2>
          </div>
          <div className="panel-body">
            <ComparisonChart
              rows={trackedItems.map((item) => ({
                label: item.name,
                current: hasSelection && item.post_move_pct ? item.post_move_pct : item.current_pct,
                target: item.target_pct || "0",
              }))}
            />
          </div>
        </section>
      )}

      <section className="panel">
        <div className="panel-head">
          <h2>Classes with Target</h2>
        </div>
        <div className="table-wrap">
          <table className="data cards-sm">
            <thead>
              <tr>
                <th>Asset Class</th>
                <th className="num">{hasSelection ? "Value After" : "Current Value"}</th>
                <th className="num">{hasSelection ? "% After" : "Current %"}</th>
                <th className="num">Target %</th>
                <th className="num">Ideal Value</th>
                <th className="num">{hasSelection ? "Difference After" : "Difference"}</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {!trackedItems.length && (
                <tr>
                  <td colSpan={7}>
                    <EmptyState
                      title="No classes with target"
                      body="Set targets on asset classes to see suggestions."
                    />
                  </td>
                </tr>
              )}
              {trackedItems.map((item) => {
                const displayValue = hasSelection && item.post_move_value ? item.post_move_value : item.current_value;
                const displayPct = hasSelection && item.post_move_pct ? item.post_move_pct : item.current_pct;
                const displayOverUnder = hasSelection && item.post_move_over_under !== null ? item.post_move_over_under : item.over_under;
                const displayStatus = hasSelection && item.post_move_status ? item.post_move_status : item.status;
                const overUnder = asNumber(displayOverUnder);
                return (
                  <tr key={item.id}>
                    <td className="card-primary" data-label="Class">
                      {item.name}
                      {item.allocation_amount && asNumber(item.allocation_amount) > 0 && (
                        <div className="cell-sub is-positive">+{formatBrl(item.allocation_amount)}</div>
                      )}
                    </td>
                    <td className="num" data-label={hasSelection ? "Value After" : "Current Value"}>
                      {formatBrl(displayValue)}
                    </td>
                    <td className="num hide-on-mobile" data-label={hasSelection ? "% After" : "Current %"}>
                      {formatPct(displayPct)}
                    </td>
                    <td className="num hide-on-mobile" data-label="Target %">
                      {formatPct(item.target_pct)}
                    </td>
                    <td className="num hide-on-mobile" data-label="Ideal Value">
                      {item.ideal_value ? formatBrl(item.ideal_value) : "—"}
                    </td>
                    <td
                      className={`num ${overUnder > 0 ? "is-negative" : overUnder < 0 ? "is-positive" : ""}`}
                      data-label={hasSelection ? "Difference After" : "Difference"}
                    >
                      {displayOverUnder !== null ? formatSignedBrl(displayOverUnder) : "—"}
                    </td>
                    <td data-label="Status">
                      {displayStatus === "over" && (
                        <span className="badge" style={{ background: "var(--copper-soft)", color: "var(--copper)" }} title="Over target">
                          OVER ▲
                        </span>
                      )}
                      {displayStatus === "under" && (
                        <span className="badge" style={{ background: "var(--forest-soft)", color: "var(--forest)" }} title="Under target">
                          UNDER ▼
                        </span>
                      )}
                      {displayStatus === "balanced" && (
                        <span className="badge badge--ok" title="On target">BALANCED</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
            {trackedItems.length > 0 && (
              <tfoot>
                <tr style={{ fontWeight: 700, background: "var(--paper-2)" }}>
                  <td>Total</td>
                  <td className="num">{formatBrl(trackedTotalValue)}</td>
                  <td className="num hide-on-mobile">{formatPct(trackedTotalPct)}</td>
                  <td className="num hide-on-mobile">{data ? formatPct(data.total_target_pct) : "—"}</td>
                  <td className="num hide-on-mobile">—</td>
                  <td className="num">—</td>
                  <td>—</td>
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      </section>

      {untrackedItems.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h2>Classes without Target</h2>
          </div>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Asset Class</th>
                  <th className="num">Current Value</th>
                  <th className="num">% of Total</th>
                </tr>
              </thead>
              <tbody>
                {untrackedItems.map((item) => (
                  <tr key={item.id} className="row-untracked">
                    <td>{item.name}</td>
                    <td className="num">{formatBrl(item.current_value)}</td>
                    <td className="num">{formatPct(item.current_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

type StocksContributionViewProps = {
  initialContribution?: string;
  fundingWithdrawals?: FundingSecurityWithdrawal[];
};

function StocksContributionView({ initialContribution, fundingWithdrawals = [] }: StocksContributionViewProps) {
  const [mode, setMode] = useState<"buy_only" | "buy_and_sell">("buy_only");
  const [contributionInput, setContributionInput] = useState(initialContribution || "0");

  const parsedContribution = useMemo(() => {
    const parsed = parseDecimalInput(contributionInput);
    return parsed !== null ? parsed : "0";
  }, [contributionInput]);

  const deferredContribution = useDeferredValue(parsedContribution);
  const fundingParam = fundingWithdrawals
    .map((w) => `${w.symbol}:${w.amount_brl}`)
    .join(",");

  const query = useQuery({
    queryKey: ["rebalance-stocks", mode, deferredContribution, fundingParam],
    queryFn: () =>
      getJson<StockContributionSummary>(
        `/api/allocation/rebalance/stocks?mode=${mode}&contribution_brl=${encodeURIComponent(deferredContribution)}${fundingParam ? `&funding_withdrawals=${encodeURIComponent(fundingParam)}` : ""}`
      ),
  });

  const data = query.data;

  const fundingSymbols = fundingWithdrawals.map((w) => w.symbol);
  const targetWarning = data && asNumber(data.target_total_pct) !== 1;
  const buyItems = data?.items.filter((item) => item.action === "buy") || [];
  const sellItems = data?.items.filter((item) => item.action === "sell") || [];
  const holdItems = data?.items.filter((item) => item.action === "hold") || [];
  const fundingItems = data?.items.filter((item) => item.action === "funding") || [];

  const hasLeftover = data && asNumber(data.leftover_brl) > 0;
  const hasRemainingGaps = data?.items.some(
    (item) => asNumber(item.gap_usd) > asNumber(item.suggested_amount_usd)
  ) || false;

  return (
    <>
      <p className="page-lead">
        {mode === "buy_only"
          ? "Distributes contributions only to positions below target, without selling. Suggests fractional shares when price is known."
          : "Full rebalance: suggests buys and sells to reach targets, respecting total budget."}
      </p>

      {fundingSymbols.length > 0 && (
        <p className="preview-note" style={{ color: "var(--info, #3b82f6)" }}>
          ℹ Funding securities excluded from buys: {fundingWithdrawals.map((w) => `${w.symbol} (${formatBrl(w.amount_brl)})`).join(", ")}
          <br />
          <span style={{ fontSize: "0.9em", opacity: 0.8 }}>
            Their targets are excluded and remaining securities' targets are rescaled to 100%.
            The full contribution is distributed among non-funding securities.
          </span>
        </p>
      )}

      <div className="toolbar">
        <div className="btn-row">
          <Segmented
            label="Rebalance Mode"
            value={mode}
            onChange={setMode}
            options={[
              { value: "buy_only", label: "Buy Only" },
              { value: "buy_and_sell", label: "Buy and Sell" },
            ]}
          />
        </div>
        <div className="btn-row">
          <label className="field">
            Contribution Amount (R$)
            <input
              id="contribution-input"
              inputMode="decimal"
              autoComplete="off"
              value={contributionInput}
              onChange={(e) => setContributionInput(e.target.value)}
              onBlur={() => {
                const parsed = parseDecimalInput(contributionInput);
                if (parsed !== null) {
                  setContributionInput(parsed);
                }
              }}
            />
          </label>
          {data && (
            <label className="field">
              Equivalent (USD)
              <input
                readOnly
                value={formatUsd(data.contribution_usd)}
                style={{ background: "var(--paper-2)" }}
              />
            </label>
          )}
        </div>
      </div>

      <dl className="stats">
        <div className="stat">
          <dt>Stock Portfolio (R$)</dt>
          <dd>{data ? formatBrl(data.bucket_value_brl) : "—"}</dd>
        </div>
        <div className="stat">
          <dt>Stock Portfolio (USD)</dt>
          <dd>{data ? formatUsd(data.bucket_value_usd) : "—"}</dd>
        </div>
        <div className="stat">
          <dt>{mode === "buy_and_sell" ? "Net (R$)" : "Total to Buy (R$)"}</dt>
          <dd>{data ? formatBrl(mode === "buy_and_sell" ? data.net_brl : data.total_buy_brl) : "—"}</dd>
        </div>
        <div className="stat">
          <dt>USD/BRL Rate</dt>
          <dd>{data ? asNumber(data.usd_brl_rate).toFixed(4) : "—"}</dd>
        </div>
      </dl>

      {targetWarning && (
        <p className="preview-note" style={{ color: "var(--warning)" }}>
          ⚠ Stock targets sum to {formatPct(data?.target_total_pct)} (expected: 100%)
        </p>
      )}

      {hasLeftover && mode === "buy_only" && (
        <p className="preview-note">
          Leftover: <strong>{formatBrl(data?.leftover_brl)}</strong>
          {hasRemainingGaps
            ? " (gaps remain unfilled)"
            : " (all targets reached)"}
        </p>
      )}

      {mode === "buy_and_sell" && data && (asNumber(data.total_sell_brl) > 0 || asNumber(data.total_buy_brl) > 0) && (
        <p className="preview-note">
          Buys: {formatBrl(data.total_buy_brl)} · Sells: {formatBrl(data.total_sell_brl)} · Net: {formatBrl(data.net_brl)}
        </p>
      )}

      {buyItems.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h2>Buy Suggestions</h2>
          </div>
          <div className="table-wrap">
            <table className="data cards-sm">
              <thead>
                <tr>
                  <th>Stock</th>
                  <th className="num">Current Value</th>
                  <th className="num">Current %</th>
                  <th className="num">Target %</th>
                  <th className="num">Under Target</th>
                  <th className="num">Suggestion</th>
                </tr>
              </thead>
              <tbody>
                {buyItems.map((item) => (
                  <tr key={item.id}>
                    <td className="card-primary" data-label="Stock">
                      <div>{item.symbol}</div>
                      <div className="cell-sub">{item.name}</div>
                    </td>
                    <td className="num" data-label="Current Value">
                      {formatBrl(item.current_value_brl)}
                    </td>
                    <td className="num hide-on-mobile" data-label="Current %">
                      {formatPct(item.current_pct)}
                    </td>
                    <td className="num hide-on-mobile" data-label="Target %">
                      {formatPct(item.target_pct)}
                    </td>
                    <td className="num is-positive" data-label="Under Target" title="Under target">
                      {formatSignedBrl(item.gap_brl)}
                    </td>
                    <td className="num" data-label="Suggestion">
                      <span className="badge badge--buy">
                        {item.suggested_shares !== null
                          ? `${formatShares(item.suggested_shares)} shares`
                          : formatBrl(item.suggested_amount_brl)}
                      </span>
                      {item.suggested_shares !== null && (
                        <div className="cell-sub">{formatBrl(item.suggested_amount_brl)}</div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr style={{ fontWeight: 700, background: "var(--paper-2)" }}>
                  <td>Total Buys</td>
                  <td className="num">—</td>
                  <td className="num hide-on-mobile">—</td>
                  <td className="num hide-on-mobile">—</td>
                  <td className="num">—</td>
                  <td className="num">{data ? formatBrl(data.total_buy_brl) : "—"}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </section>
      )}

      {sellItems.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h2>Sell Suggestions</h2>
          </div>
          <div className="table-wrap">
            <table className="data cards-sm">
              <thead>
                <tr>
                  <th>Stock</th>
                  <th className="num">Current Value</th>
                  <th className="num">Current %</th>
                  <th className="num">Target %</th>
                  <th className="num">Over Target</th>
                  <th className="num">Suggestion</th>
                </tr>
              </thead>
              <tbody>
                {sellItems.map((item) => (
                  <tr key={item.id}>
                    <td className="card-primary" data-label="Stock">
                      <div>{item.symbol}</div>
                      <div className="cell-sub">{item.name}</div>
                    </td>
                    <td className="num" data-label="Current Value">
                      {formatBrl(item.current_value_brl)}
                    </td>
                    <td className="num hide-on-mobile" data-label="Current %">
                      {formatPct(item.current_pct)}
                    </td>
                    <td className="num hide-on-mobile" data-label="Target %">
                      {formatPct(item.target_pct)}
                    </td>
                    <td className="num is-negative" data-label="Over Target" title="Over target">
                      {formatSignedBrl(item.gap_brl)}
                    </td>
                    <td className="num" data-label="Suggestion">
                      <span className="badge badge--sell">
                        {item.suggested_shares !== null
                          ? `${formatShares(item.suggested_shares)} shares`
                          : formatBrl(Math.abs(asNumber(item.suggested_amount_brl)))}
                      </span>
                      {item.suggested_shares !== null && (
                        <div className="cell-sub">{formatBrl(Math.abs(asNumber(item.suggested_amount_brl)))}</div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr style={{ fontWeight: 700, background: "var(--paper-2)" }}>
                  <td>Total Sells</td>
                  <td className="num">—</td>
                  <td className="num hide-on-mobile">—</td>
                  <td className="num hide-on-mobile">—</td>
                  <td className="num">—</td>
                  <td className="num">{data ? formatBrl(data.total_sell_brl) : "—"}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </section>
      )}

      {fundingItems.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h2>Used as Funding</h2>
          </div>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Stock</th>
                  <th className="num">Post-Withdrawal Value</th>
                  <th className="num">Current %</th>
                  <th className="num">Target %</th>
                  <th className="num">Gap</th>
                </tr>
              </thead>
              <tbody>
                {fundingItems.map((item) => (
                  <tr key={item.id} style={{ background: "var(--paper-3)" }}>
                    <td>
                      <div>{item.symbol}</div>
                      <div className="cell-sub">{item.name}</div>
                    </td>
                    <td className="num">{formatBrl(item.current_value_brl)}</td>
                    <td className="num">{formatPct(item.current_pct)}</td>
                    <td className="num">{formatPct(item.target_pct)}</td>
                    <td className="num" style={{ color: asNumber(item.gap_brl) > 0 ? "var(--positive)" : "var(--warning)" }}>
                      {formatSignedBrl(item.gap_brl)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {holdItems.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h2>No Adjustment Needed</h2>
          </div>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Stock</th>
                  <th className="num">Current Value</th>
                  <th className="num">Current %</th>
                  <th className="num">Target %</th>
                </tr>
              </thead>
              <tbody>
                {holdItems.map((item) => (
                  <tr key={item.id} className="row-untracked">
                    <td>
                      <div>{item.symbol}</div>
                      <div className="cell-sub">{item.name}</div>
                    </td>
                    <td className="num">{formatBrl(item.current_value_brl)}</td>
                    <td className="num">{formatPct(item.current_pct)}</td>
                    <td className="num">{formatPct(item.target_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {!buyItems.length && !sellItems.length && !holdItems.length && (
        <section className="panel">
          <EmptyState
            title="No stocks registered"
            body="Add stocks and set targets to see rebalancing suggestions."
          />
        </section>
      )}
    </>
  );
}

export function RebalancePage() {
  const [view, setView] = useState<"classes" | "stocks">("classes");
  const [stocksContribution, setStocksContribution] = useState<string | undefined>();
  const [fundingWithdrawals, setFundingWithdrawals] = useState<FundingSecurityWithdrawal[]>([]);

  function handleNavigateToStocks(amount: string, withdrawals: FundingSecurityWithdrawal[]) {
    setStocksContribution(amount);
    setFundingWithdrawals(withdrawals);
    setView("stocks");
  }

  return (
    <>
      <div className="toolbar" style={{ marginBottom: "1.5rem" }}>
        <Segmented
          label="Rebalance Type"
          value={view}
          onChange={(newView) => {
            setView(newView);
            if (newView === "classes") {
              setStocksContribution(undefined);
              setFundingWithdrawals([]);
            }
          }}
          options={[
            { value: "classes", label: "Asset Classes" },
            { value: "stocks", label: "Stocks" },
          ]}
        />
      </div>

      {view === "classes" ? (
        <ClassRebalanceView onNavigateToStocks={handleNavigateToStocks} />
      ) : (
        <StocksContributionView
          initialContribution={stocksContribution}
          fundingWithdrawals={fundingWithdrawals}
        />
      )}
    </>
  );
}
