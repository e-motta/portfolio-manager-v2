import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mockGetJson = vi.fn();

vi.mock("../api/client", () => ({
  getJson: (path: string) => mockGetJson(path),
}));

vi.mock("../components/ComparisonChart", () => ({
  ComparisonChart: () => null,
}));

import { RebalancePage } from "./RebalancePage";

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 0, gcTime: 0 },
    },
  });
  return function Wrapper({ children }: { children: React.ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
  };
}

describe("RebalancePage", () => {
  beforeEach(() => {
    mockGetJson.mockReset();
    mockGetJson.mockImplementation((path: string) => {
      if (path.includes("/api/allocation/rebalance/classes")) {
        return Promise.resolve({
          total_value: "100000.00",
          total_target_pct: "1.0000",
          total_over: "5000.00",
          total_under: "5000.00",
          total_current_pct: "1.0000",
          items: [],
          funding_sources: [],
          available_to_deploy: "0.00",
          allocation_targets: [],
          stocks_allocation: "0.00",
        });
      }
      if (path.includes("/api/allocation/rebalance/stocks")) {
        return Promise.resolve({
          bucket_value_usd: "10000.00",
          bucket_value_brl: "50000.00",
          usd_brl_rate: "5.0000",
          contribution_usd: "0.00",
          contribution_brl: "0.00",
          total_buy_usd: "0.00",
          total_buy_brl: "0.00",
          total_sell_usd: "0.00",
          total_sell_brl: "0.00",
          net_usd: "0.00",
          net_brl: "0.00",
          leftover_usd: "0.00",
          leftover_brl: "0.00",
          items: [],
          target_total_pct: "1.0000",
          mode: "buy_only",
        });
      }
      return Promise.resolve({ usd_brl_rate: "5.0" });
    });
  });

  it("renders class rebalance view by default", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Asset Classes/i })).toBeInTheDocument();
    });
  });

  it("switches to stocks view when clicking the toggle", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Stocks/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByText(/Contribution Amount/i)).toBeInTheDocument();
    });
  });

  it("allows typing contribution amount in stocks view", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Stocks/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByLabelText(/Contribution Amount/i)).toBeInTheDocument();
    });

    const contributionInput = screen.getByLabelText(/Contribution Amount/i);
    
    fireEvent.change(contributionInput, { target: { value: "1000" } });
    expect(contributionInput).toHaveValue("1000");
  });

  it("formats contribution value on blur", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Stocks/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByLabelText(/Contribution Amount/i)).toBeInTheDocument();
    });

    const contributionInput = screen.getByLabelText(/Contribution Amount/i);
    
    fireEvent.change(contributionInput, { target: { value: "12,5" } });
    expect(contributionInput).toHaveValue("12,5");
    
    fireEvent.blur(contributionInput);
    expect(contributionInput).toHaveValue("12.50");
  });

  it("handles pt-BR thousands input: 1.234,56", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Stocks/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByLabelText(/Contribution Amount/i)).toBeInTheDocument();
    });

    const contributionInput = screen.getByLabelText(/Contribution Amount/i);
    
    fireEvent.change(contributionInput, { target: { value: "1.234,56" } });
    fireEvent.blur(contributionInput);
    
    expect(contributionInput).toHaveValue("1234.56");
  });

  it("displays funding sources when available", async () => {
    const mockClassesData = {
      total_value: "100000.00",
      total_target_pct: "1.0000",
      total_over: "5000.00",
      total_under: "5000.00",
      total_current_pct: "1.0000",
      items: [],
      funding_sources: [
        {
          id: "uuid-1",
          name: "Conta Corrente",
          institution: "Nubank",
          asset_type_id: "uuid-cash",
          asset_type_name: "Cash",
          asset_type_slug: "cash",
          current_value: "5000.00",
          selected: false,
          amount_to_withdraw: "0.00",
          source_type: "investment",
          symbol: null,
        },
      ],
      available_to_deploy: "0.00",
      allocation_targets: [],
      stocks_allocation: "0.00",
      funding_security_symbols: [],
    };

    mockGetJson.mockImplementation((path: string) => {
      if (path.includes("/api/allocation/rebalance/classes")) {
        return Promise.resolve(mockClassesData);
      }
      if (path.includes("/api/allocation/rebalance/stocks")) {
        return Promise.resolve({
          bucket_value_usd: "10000.00",
          bucket_value_brl: "50000.00",
          usd_brl_rate: "5.0000",
          contribution_usd: "0.00",
          contribution_brl: "0.00",
          total_buy_usd: "0.00",
          total_buy_brl: "0.00",
          total_sell_usd: "0.00",
          total_sell_brl: "0.00",
          net_usd: "0.00",
          net_brl: "0.00",
          leftover_usd: "0.00",
          leftover_brl: "0.00",
          items: [],
          target_total_pct: "1.0000",
          mode: "buy_only",
        });
      }
      return Promise.resolve({ usd_brl_rate: "5.0" });
    });

    render(<RebalancePage />, { wrapper: createWrapper() });

    await waitFor(() => {
      expect(screen.getByText("Conta Corrente")).toBeInTheDocument();
    }, { timeout: 3000 });

    const checkboxes = screen.getAllByRole("checkbox");
    expect(checkboxes.length).toBeGreaterThan(0);
  });

  it("toggles buy_only and buy_and_sell modes in stocks view", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Stocks/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByText(/Buy Only/i)).toBeInTheDocument();
    });

    const buyAndSellButton = screen.getByRole("button", { name: /Buy and Sell/i });
    fireEvent.click(buyAndSellButton);

    await waitFor(() => {
      expect(mockGetJson).toHaveBeenCalledWith(
        expect.stringContaining("mode=buy_and_sell")
      );
    });
  });

  it("shows allocation targets when funding sources are selected", async () => {
    const baseClassesData = {
      total_value: "100000.00",
      total_target_pct: "1.0000",
      total_over: "5000.00",
      total_under: "5000.00",
      total_current_pct: "1.0000",
      items: [],
      funding_sources: [
        {
          id: "uuid-1",
          name: "Conta Corrente",
          institution: "Nubank",
          asset_type_id: "uuid-cash",
          asset_type_name: "Cash",
          asset_type_slug: "cash",
          current_value: "5000.00",
          selected: false,
          amount_to_withdraw: "0.00",
          source_type: "investment",
          symbol: null,
        },
      ],
      available_to_deploy: "0.00",
      allocation_targets: [],
      stocks_allocation: "0.00",
      funding_security_symbols: [],
    };

    const selectedClassesData = {
      total_value: "100000.00",
      total_target_pct: "1.0000",
      total_over: "5000.00",
      total_under: "5000.00",
      total_current_pct: "1.0000",
      items: [
        {
          id: "uuid-stocks",
          name: "Stocks",
          slug: "stocks",
          current_value: "50000.00",
          current_pct: "0.5000",
          target_pct: "0.6000",
          ideal_value: "60000.00",
          over_under: "-10000.00",
          status: "under",
          post_move_value: "50000.00",
          post_move_pct: "0.5000",
          post_move_over_under: "-10000.00",
          post_move_status: "under",
          allocation_amount: "5000.00",
        },
      ],
      funding_sources: [
        {
          id: "uuid-1",
          name: "Conta Corrente",
          institution: "Nubank",
          asset_type_id: "uuid-cash",
          asset_type_name: "Cash",
          asset_type_slug: "cash",
          current_value: "5000.00",
          selected: true,
          amount_to_withdraw: "5000.00",
          source_type: "investment",
          symbol: null,
        },
      ],
      available_to_deploy: "5000.00",
      allocation_targets: [
        {
          class_id: "uuid-stocks",
          class_name: "Stocks",
          amount: "5000.00",
          post_move_over_under: "-5000.00",
        },
      ],
      stocks_allocation: "5000.00",
      funding_security_symbols: [],
    };

    mockGetJson.mockImplementation((path: string) => {
      if (path.includes("/api/allocation/rebalance/classes") && path.includes("funding=")) {
        return Promise.resolve(selectedClassesData);
      }
      if (path.includes("/api/allocation/rebalance/classes")) {
        return Promise.resolve(baseClassesData);
      }
      if (path.includes("/api/allocation/rebalance/stocks")) {
        return Promise.resolve({
          bucket_value_usd: "10000.00",
          bucket_value_brl: "50000.00",
          usd_brl_rate: "5.0000",
          contribution_usd: "0.00",
          contribution_brl: "0.00",
          total_buy_usd: "0.00",
          total_buy_brl: "0.00",
          total_sell_usd: "0.00",
          total_sell_brl: "0.00",
          net_usd: "0.00",
          net_brl: "0.00",
          leftover_usd: "0.00",
          leftover_brl: "0.00",
          items: [],
          target_total_pct: "1.0000",
          mode: "buy_only",
        });
      }
      return Promise.resolve({ usd_brl_rate: "5.0" });
    });

    render(<RebalancePage />, { wrapper: createWrapper() });

    await waitFor(() => {
      expect(screen.getByText("Conta Corrente")).toBeInTheDocument();
    }, { timeout: 3000 });

    // Find the checkbox within the funding row containing "Conta Corrente"
    const contaCorrenteRow = screen.getByText("Conta Corrente").closest(".funding-row");
    expect(contaCorrenteRow).toBeInTheDocument();
    const checkbox = contaCorrenteRow!.querySelector('input[type="checkbox"]');
    expect(checkbox).toBeInTheDocument();
    fireEvent.click(checkbox!);

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /Where to Allocate/i })).toBeInTheDocument();
    }, { timeout: 3000 });
  });

  it("displays leftover in buy_only mode", async () => {
    mockGetJson.mockImplementation((path: string) => {
      if (path.includes("/api/allocation/rebalance/stocks")) {
        return Promise.resolve({
          bucket_value_usd: "10000.00",
          bucket_value_brl: "50000.00",
          usd_brl_rate: "5.0000",
          contribution_usd: "200.00",
          contribution_brl: "1000.00",
          total_buy_usd: "150.00",
          total_buy_brl: "750.00",
          total_sell_usd: "0.00",
          total_sell_brl: "0.00",
          net_usd: "150.00",
          net_brl: "750.00",
          leftover_usd: "50.00",
          leftover_brl: "250.00",
          items: [],
          target_total_pct: "1.0000",
          mode: "buy_only",
        });
      }
      return Promise.resolve({ usd_brl_rate: "5.0" });
    });

    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Stocks/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByText(/Leftover:/i)).toBeInTheDocument();
    });
  });
});
