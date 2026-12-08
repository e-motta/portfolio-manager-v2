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
      queries: { retry: false },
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
          items: [],
          funding_sources: [],
          available_to_deploy: "0.00",
        });
      }
      if (path.includes("/api/allocation/rebalance/stocks")) {
        return Promise.resolve({
          bucket_value_usd: "10000.00",
          bucket_value_brl: "50000.00",
          usd_brl_rate: "5.0000",
          contribution_usd: "0.00",
          contribution_brl: "0.00",
          total_suggested_usd: "0.00",
          total_suggested_brl: "0.00",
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
      expect(screen.getByRole("button", { name: /Classes de ativos/i })).toBeInTheDocument();
    });
  });

  it("switches to stocks view when clicking the toggle", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Ações/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByText(/Valor a aportar/i)).toBeInTheDocument();
    });
  });

  it("allows typing contribution amount in stocks view", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Ações/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByLabelText(/Valor a aportar/i)).toBeInTheDocument();
    });

    const contributionInput = screen.getByLabelText(/Valor a aportar/i);
    
    fireEvent.change(contributionInput, { target: { value: "1000" } });
    expect(contributionInput).toHaveValue("1000");
  });

  it("formats contribution value on blur", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Ações/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByLabelText(/Valor a aportar/i)).toBeInTheDocument();
    });

    const contributionInput = screen.getByLabelText(/Valor a aportar/i);
    
    fireEvent.change(contributionInput, { target: { value: "12,5" } });
    expect(contributionInput).toHaveValue("12,5");
    
    fireEvent.blur(contributionInput);
    expect(contributionInput).toHaveValue("12.50");
  });

  it("handles pt-BR thousands input: 1.234,56", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Ações/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByLabelText(/Valor a aportar/i)).toBeInTheDocument();
    });

    const contributionInput = screen.getByLabelText(/Valor a aportar/i);
    
    fireEvent.change(contributionInput, { target: { value: "1.234,56" } });
    fireEvent.blur(contributionInput);
    
    expect(contributionInput).toHaveValue("1234.56");
  });

  it("displays funding sources when available", async () => {
    mockGetJson.mockImplementation((path: string) => {
      if (path.includes("/api/allocation/rebalance/classes")) {
        return Promise.resolve({
          total_value: "100000.00",
          total_target_pct: "1.0000",
          total_over: "5000.00",
          total_under: "5000.00",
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
            },
          ],
          available_to_deploy: "0.00",
        });
      }
      return Promise.resolve({ usd_brl_rate: "5.0" });
    });

    render(<RebalancePage />, { wrapper: createWrapper() });

    await waitFor(() => {
      expect(screen.getByText(/Fontes de recursos disponíveis/i)).toBeInTheDocument();
    });

    const checkboxes = screen.getAllByRole("checkbox");
    expect(checkboxes.length).toBeGreaterThan(0);
  });

  it("toggles buy_only and buy_and_sell modes in stocks view", async () => {
    render(<RebalancePage />, { wrapper: createWrapper() });

    const stocksButton = screen.getByRole("button", { name: /Ações/i });
    fireEvent.click(stocksButton);

    await waitFor(() => {
      expect(screen.getByText(/Apenas comprar/i)).toBeInTheDocument();
    });

    const buyAndSellButton = screen.getByRole("button", { name: /Comprar e vender/i });
    fireEvent.click(buyAndSellButton);

    await waitFor(() => {
      expect(mockGetJson).toHaveBeenCalledWith(
        expect.stringContaining("mode=buy_and_sell")
      );
    });
  });
});
