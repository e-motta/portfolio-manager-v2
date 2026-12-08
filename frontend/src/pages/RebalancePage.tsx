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
  suggested_shares: number | null;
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
        Veja como cada classe de ativos está em relação ao alvo. Selecione fontes de recursos
        (conta corrente, caixinhas) para simular a movimentação e ver onde colocar o dinheiro.
      </p>

      {data && data.funding_sources.length > 0 && (
        <section className="panel" style={{ marginBottom: "1rem" }}>
          <div className="panel-head">
            <h2>Fontes de recursos</h2>
            <div className="btn-row">
              <button type="button" className="btn btn--sm btn--ghost" onClick={selectAllFunding}>
                Selecionar todos
              </button>
              <button type="button" className="btn btn--sm btn--ghost" onClick={clearFunding}>
                Limpar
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
                <strong>Disponível para movimentar:</strong>{" "}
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
          <dt>Valor total</dt>
          <dd>{data ? formatBrl(data.total_value) : "—"}</dd>
        </div>
        <div className="stat">
          <dt>Soma dos alvos</dt>
          <dd>{data ? formatPct(data.total_target_pct) : "—"}</dd>
        </div>
        <div className="stat is-negative">
          <dt>Acima do alvo</dt>
          <dd>{data ? formatBrl(data.total_over) : "—"}</dd>
        </div>
        <div className="stat is-positive">
          <dt>Abaixo do alvo</dt>
          <dd>{data ? formatBrl(data.total_under) : "—"}</dd>
        </div>
      </dl>

      {hasSelection && data && (data.allocation_targets.length > 0 || hasUnallocated) && (
        <section className="panel" style={{ marginBottom: "1rem" }}>
          <div className="panel-head">
            <h2>Onde colocar</h2>
          </div>
          <div className="panel-body">
            <p className="preview-note" style={{ marginTop: 0 }}>
              Distribuição sugerida do valor disponível entre classes abaixo do alvo:
            </p>
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>Classe</th>
                    <th className="num">Valor a alocar</th>
                    <th className="num">Diferença após</th>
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
                      <td>Não alocado</td>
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
                  Ir para Ações com {formatBrl(data.stocks_allocation)}
                </button>
              </div>
            )}
          </div>
        </section>
      )}

      {trackedItems.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h2>Atual vs alvo</h2>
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
          <h2>Classes com alvo definido</h2>
        </div>
        <div className="table-wrap">
          <table className="data cards-sm">
            <thead>
              <tr>
                <th>Classe de ativos</th>
                <th className="num">{hasSelection ? "Valor após" : "Valor atual"}</th>
                <th className="num">{hasSelection ? "% após" : "% atual"}</th>
                <th className="num">% alvo</th>
                <th className="num">Valor ideal</th>
                <th className="num">{hasSelection ? "Diferença após" : "Diferença"}</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {!trackedItems.length && (
                <tr>
                  <td colSpan={7}>
                    <EmptyState
                      title="Nenhuma classe com alvo"
                      body="Configure alvos nas classes de ativos para ver sugestões."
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
                    <td className="card-primary" data-label="Classe">
                      {item.name}
                      {item.allocation_amount && asNumber(item.allocation_amount) > 0 && (
                        <div className="cell-sub is-positive">+{formatBrl(item.allocation_amount)}</div>
                      )}
                    </td>
                    <td className="num" data-label={hasSelection ? "Valor após" : "Valor atual"}>
                      {formatBrl(displayValue)}
                    </td>
                    <td className="num hide-on-mobile" data-label={hasSelection ? "% após" : "% atual"}>
                      {formatPct(displayPct)}
                    </td>
                    <td className="num hide-on-mobile" data-label="% alvo">
                      {formatPct(item.target_pct)}
                    </td>
                    <td className="num hide-on-mobile" data-label="Valor ideal">
                      {item.ideal_value ? formatBrl(item.ideal_value) : "—"}
                    </td>
                    <td
                      className={`num ${overUnder > 0 ? "is-negative" : overUnder < 0 ? "is-positive" : ""}`}
                      data-label={hasSelection ? "Diferença após" : "Diferença"}
                    >
                      {displayOverUnder !== null ? formatSignedBrl(displayOverUnder) : "—"}
                    </td>
                    <td data-label="Status">
                      {displayStatus === "over" && (
                        <span className="badge" style={{ background: "var(--copper-soft)", color: "var(--copper)" }} title="Acima do alvo">
                          ACIMA ▲
                        </span>
                      )}
                      {displayStatus === "under" && (
                        <span className="badge" style={{ background: "var(--forest-soft)", color: "var(--forest)" }} title="Abaixo do alvo">
                          ABAIXO ▼
                        </span>
                      )}
                      {displayStatus === "balanced" && (
                        <span className="badge badge--ok" title="No alvo">BALANCEADO</span>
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
            <h2>Classes sem alvo</h2>
          </div>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Classe de ativos</th>
                  <th className="num">Valor atual</th>
                  <th className="num">% do total</th>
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
          ? "Distribui o aporte apenas para posições abaixo do alvo, sem vender nada. Sugestões em ações inteiras quando o preço é conhecido."
          : "Rebalanceamento completo: sugere compras e vendas para atingir os alvos, respeitando o orçamento total."}
      </p>

      <div className="toolbar">
        <div className="btn-row">
          <Segmented
            label="Modo de rebalanceamento"
            value={mode}
            onChange={setMode}
            options={[
              { value: "buy_only", label: "Apenas comprar" },
              { value: "buy_and_sell", label: "Comprar e vender" },
            ]}
          />
        </div>
        <div className="btn-row">
          <label className="field">
            Valor a aportar (R$)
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
              Equivalente (USD)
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
          <dt>Carteira de ações (R$)</dt>
          <dd>{data ? formatBrl(data.bucket_value_brl) : "—"}</dd>
        </div>
        <div className="stat">
          <dt>Carteira de ações (USD)</dt>
          <dd>{data ? formatUsd(data.bucket_value_usd) : "—"}</dd>
        </div>
        <div className="stat">
          <dt>{mode === "buy_and_sell" ? "Líquido (R$)" : "Total a comprar (R$)"}</dt>
          <dd>{data ? formatBrl(mode === "buy_and_sell" ? data.net_brl : data.total_buy_brl) : "—"}</dd>
        </div>
        <div className="stat">
          <dt>Cotação USD/BRL</dt>
          <dd>{data ? asNumber(data.usd_brl_rate).toFixed(4) : "—"}</dd>
        </div>
      </dl>

      {targetWarning && (
        <p className="preview-note" style={{ color: "var(--warning)" }}>
          ⚠ Alvos das ações somam {formatPct(data?.target_total_pct)} (esperado: 100%)
        </p>
      )}

      {hasLeftover && mode === "buy_only" && (
        <p className="preview-note">
          Sobra: <strong>{formatBrl(data?.leftover_brl)}</strong>
          {hasRemainingGaps
            ? " (não cabe mais uma ação inteira)"
            : " (todos os alvos foram atingidos)"}
        </p>
      )}

      {mode === "buy_and_sell" && data && (asNumber(data.total_sell_brl) > 0 || asNumber(data.total_buy_brl) > 0) && (
        <p className="preview-note">
          Compras: {formatBrl(data.total_buy_brl)} · Vendas: {formatBrl(data.total_sell_brl)} · Líquido: {formatBrl(data.net_brl)}
        </p>
      )}

      {buyItems.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h2>Sugestões de compra</h2>
          </div>
          <div className="table-wrap">
            <table className="data cards-sm">
              <thead>
                <tr>
                  <th>Ação</th>
                  <th className="num">Valor atual</th>
                  <th className="num">% atual</th>
                  <th className="num">% alvo</th>
                  <th className="num">Abaixo do alvo</th>
                  <th className="num">Sugestão</th>
                </tr>
              </thead>
              <tbody>
                {buyItems.map((item) => (
                  <tr key={item.id}>
                    <td className="card-primary" data-label="Ação">
                      <div>{item.symbol}</div>
                      <div className="cell-sub">{item.name}</div>
                    </td>
                    <td className="num" data-label="Valor atual">
                      {formatBrl(item.current_value_brl)}
                    </td>
                    <td className="num hide-on-mobile" data-label="% atual">
                      {formatPct(item.current_pct)}
                    </td>
                    <td className="num hide-on-mobile" data-label="% alvo">
                      {formatPct(item.target_pct)}
                    </td>
                    <td className="num is-positive" data-label="Abaixo do alvo" title="Abaixo do alvo">
                      {formatSignedBrl(item.gap_brl)}
                    </td>
                    <td className="num" data-label="Sugestão">
                      <span className="badge badge--buy">
                        {item.suggested_shares !== null
                          ? `${item.suggested_shares} ações`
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
                  <td>Total de compras</td>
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
            <h2>Sugestões de venda</h2>
          </div>
          <div className="table-wrap">
            <table className="data cards-sm">
              <thead>
                <tr>
                  <th>Ação</th>
                  <th className="num">Valor atual</th>
                  <th className="num">% atual</th>
                  <th className="num">% alvo</th>
                  <th className="num">Acima do alvo</th>
                  <th className="num">Sugestão</th>
                </tr>
              </thead>
              <tbody>
                {sellItems.map((item) => (
                  <tr key={item.id}>
                    <td className="card-primary" data-label="Ação">
                      <div>{item.symbol}</div>
                      <div className="cell-sub">{item.name}</div>
                    </td>
                    <td className="num" data-label="Valor atual">
                      {formatBrl(item.current_value_brl)}
                    </td>
                    <td className="num hide-on-mobile" data-label="% atual">
                      {formatPct(item.current_pct)}
                    </td>
                    <td className="num hide-on-mobile" data-label="% alvo">
                      {formatPct(item.target_pct)}
                    </td>
                    <td className="num is-negative" data-label="Acima do alvo" title="Acima do alvo">
                      {formatSignedBrl(item.gap_brl)}
                    </td>
                    <td className="num" data-label="Sugestão">
                      <span className="badge badge--sell">
                        {item.suggested_shares !== null
                          ? `${Math.abs(item.suggested_shares)} ações`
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
                  <td>Total de vendas</td>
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
            <h2>Sem ajuste necessário</h2>
          </div>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Ação</th>
                  <th className="num">Valor atual</th>
                  <th className="num">% atual</th>
                  <th className="num">% alvo</th>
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
            title="Nenhuma ação cadastrada"
            body="Adicione ações e configure alvos para ver sugestões de rebalanceamento."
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
          label="Tipo de rebalanceamento"
          value={view}
          onChange={(newView) => {
            setView(newView);
            if (newView === "classes") {
              setStocksContribution(undefined);
            }
          }}
          options={[
            { value: "classes", label: "Classes de ativos" },
            { value: "stocks", label: "Ações" },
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
