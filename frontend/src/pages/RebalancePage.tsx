import { useQuery } from "@tanstack/react-query";
import { useDeferredValue, useMemo, useState } from "react";
import { getJson } from "../api/client";
import { ComparisonChart } from "../components/ComparisonChart";
import { EmptyState } from "../components/EmptyState";
import { Segmented } from "../components/Segmented";
import {
  asNumber,
  formatBrl,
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

type ClassRebalanceViewProps = {
  onNavigateToStocks?: (amount: string) => void;
};

function formatShares(shares: string | null): string {
  if (shares === null) return "";
  const num = parseFloat(shares);
  if (Number.isInteger(num)) {
    return num.toString();
  }
  return num.toFixed(4).replace(/\.?0+$/, "");
}

function ClassRebalanceView({ onNavigateToStocks }: ClassRebalanceViewProps) {
  const [selectedFunding, setSelectedFunding] = useState<string[]>([]);
  const fundingParam = useDeferredValue(selectedFunding.join(","));

  const query = useQuery({
    queryKey: ["rebalance-classes", fundingParam],
    queryFn: () =>
      getJson<ClassRebalanceSummary>(
        `/api/allocation/rebalance/classes${fundingParam ? `?funding_ids=${encodeURIComponent(fundingParam)}` : ""}`
      ),
  });

  const data = query.data;
  const hasSelection = selectedFunding.length > 0;

  function toggleFunding(id: string) {
    setSelectedFunding((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  function selectAllFunding() {
    if (data?.funding_sources) {
      setSelectedFunding(data.funding_sources.map((fs) => fs.id));
    }
  }

  function clearFunding() {
    setSelectedFunding([]);
  }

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
        (checking accounts, savings) to simulate a move and see where to allocate.
      </p>

      {data && data.funding_sources.length > 0 && (
        <section className="panel" style={{ marginBottom: "1rem" }}>
          <div className="panel-head">
            <h2>Funding Sources</h2>
            <div className="btn-row">
              <button type="button" className="btn btn--sm btn--ghost" onClick={selectAllFunding}>
                Select All
              </button>
              <button type="button" className="btn btn--sm btn--ghost" onClick={clearFunding}>
                Clear
              </button>
            </div>
          </div>
          <div className="panel-body">
            <div style={{ display: "grid", gap: "0.5rem" }}>
              {data.funding_sources.map((fs) => (
                <label
                  key={fs.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "0.75rem",
                    padding: "0.5rem 0.75rem",
                    background: selectedFunding.includes(fs.id) ? "var(--forest-soft)" : "var(--paper)",
                    borderRadius: "6px",
                    cursor: "pointer",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={selectedFunding.includes(fs.id)}
                    onChange={() => toggleFunding(fs.id)}
                  />
                  <span style={{ flex: 1 }}>
                    <strong>{fs.name}</strong>
                    <span className="cell-sub" style={{ marginLeft: "0.5rem" }}>
                      {fs.institution} · {fs.asset_type_name}
                    </span>
                  </span>
                  <span style={{ fontWeight: 600 }}>{formatBrl(fs.current_value)}</span>
                </label>
              ))}
            </div>
            {hasSelection && (
              <div style={{ marginTop: "1rem", padding: "0.75rem", background: "var(--forest-soft)", borderRadius: "6px" }}>
                <strong>Available to deploy:</strong>{" "}
                <span style={{ fontSize: "1.1rem", fontWeight: 700 }}>
                  {formatBrl(data.available_to_deploy)}
                </span>
              </div>
            )}
          </div>
        </section>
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
                  onClick={() => onNavigateToStocks(data.stocks_allocation)}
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
};

function StocksContributionView({ initialContribution }: StocksContributionViewProps) {
  const [mode, setMode] = useState<"buy_only" | "buy_and_sell">("buy_only");
  const [contributionInput, setContributionInput] = useState(initialContribution || "0");

  const parsedContribution = useMemo(() => {
    const parsed = parseDecimalInput(contributionInput);
    return parsed !== null ? parsed : "0";
  }, [contributionInput]);

  const deferredContribution = useDeferredValue(parsedContribution);

  const query = useQuery({
    queryKey: ["rebalance-stocks", mode, deferredContribution],
    queryFn: () =>
      getJson<StockContributionSummary>(
        `/api/allocation/rebalance/stocks?mode=${mode}&contribution_brl=${encodeURIComponent(deferredContribution)}`
      ),
  });

  const data = query.data;

  const targetWarning = data && asNumber(data.target_total_pct) !== 1;
  const buyItems = data?.items.filter((item) => item.action === "buy") || [];
  const sellItems = data?.items.filter((item) => item.action === "sell") || [];
  const holdItems = data?.items.filter((item) => item.action === "hold") || [];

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

  function handleNavigateToStocks(amount: string) {
    setStocksContribution(amount);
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
        <StocksContributionView initialContribution={stocksContribution} />
      )}
    </>
  );
}
