import tkinter as tk
from tkinter import ttk, messagebox
import pandas as pd
from backtest_engine import Backtester
from batch_processor import run_batch
import threading
import datetime

# --- Strategies ---
# Define available strategies here for the GUI selection
def rsi_strategy_buy_30_sell_70(curr, prev, position_size):
    if position_size == 0:
        if curr['RSI'] < 30: return 'BUY'
    else:
        if curr['RSI'] > 70: return 'SELL'
    return 'HOLD'

def sma_crossover_10_50(curr, prev, position_size):
    if position_size == 0:
        if prev['SMA_10'] < prev['SMA_50'] and curr['SMA_10'] > curr['SMA_50']: return 'BUY'
    else:
        if prev['SMA_10'] > prev['SMA_50'] and curr['SMA_10'] < curr['SMA_50']: return 'SELL'
    return 'HOLD'

def bollinger_bands_bounce(curr, prev, position_size):
    # Buy if price touches lower band, Sell if touches upper
    if position_size == 0:
        if curr['Close'] < curr['BB_Lower']: return 'BUY'
    else:
        if curr['Close'] > curr['BB_Upper']: return 'SELL'
    return 'HOLD'

def stochastic_strategy(curr, prev, position_size):
    # Buy if %K < 20 and crosses above %D (Oversold reversal)
    # Sell if %K > 80 and crosses below %D (Overbought reversal)
    if position_size == 0:
        if prev['%K'] < 20 and curr['%K'] > curr['%D'] and prev['%K'] < prev['%D']:
            return 'BUY'
    else:
        if prev['%K'] > 80 and curr['%K'] < curr['%D'] and prev['%K'] > prev['%D']:
            return 'SELL'
    return 'HOLD'

def hull_ma_strategy(curr, prev, position_size):
    # Buy if Price crosses over HMA
    # Sell if Price crosses under HMA
    if position_size == 0:
        if prev['Close'] < prev['HMA_20'] and curr['Close'] > curr['HMA_20']:
            return 'BUY'
    else:
        if prev['Close'] > prev['HMA_20'] and curr['Close'] < curr['HMA_20']:
            return 'SELL'
    return 'HOLD'

def ema_crossover_9_21(curr, prev, position_size):
    # Buy if EMA 9 crosses above EMA 21
    # Sell if EMA 9 crosses below EMA 21
    if position_size == 0:
        if prev['EMA_9'] < prev['EMA_21'] and curr['EMA_9'] > curr['EMA_21']:
            return 'BUY'
    else:
        if prev['EMA_9'] > prev['EMA_21'] and curr['EMA_9'] < curr['EMA_21']:
            return 'SELL'
    return 'HOLD'

STRATEGIES = {
    "RSI (Buy < 30, Sell > 70)": rsi_strategy_buy_30_sell_70,
    "SMA Crossover (10 x 50)": sma_crossover_10_50,
    "EMA Crossover (9 x 21)": ema_crossover_9_21,
    "Bollinger Bands Bounce": bollinger_bands_bounce,
    "Stochastic (20/80 Cross)": stochastic_strategy,
    "Hull MA (Price Cross)": hull_ma_strategy
}

class BacktestApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Swing Trading Backtester")
        self.root.geometry("900x600")
        
        # --- Config & Inputs ---
        frame_top = tk.Frame(root, pady=10)
        frame_top.pack(fill="x", padx=10)
        
        # Ticker Input
        tk.Label(frame_top, text="Ticker (or 'ALL'):").grid(row=0, column=0, sticky="w")
        self.entry_ticker = tk.Entry(frame_top, width=15)
        self.entry_ticker.grid(row=0, column=1, padx=5)
        self.entry_ticker.insert(0, "VEDL.NS")
        
        # Strategy Selection
        tk.Label(frame_top, text="Strategy:").grid(row=0, column=2, sticky="w", padx=(10, 0))
        self.combo_strategy = ttk.Combobox(frame_top, values=list(STRATEGIES.keys()), width=30)
        self.combo_strategy.grid(row=0, column=3, padx=5)
        self.combo_strategy.current(0)
        
        # Date Range
        tk.Label(frame_top, text="Start Date (YYYY-MM-DD):").grid(row=1, column=0, sticky="w", pady=5)
        self.entry_start = tk.Entry(frame_top, width=15)
        self.entry_start.grid(row=1, column=1, padx=5, pady=5)
        self.entry_start.insert(0, "2023-01-01")
        
        tk.Label(frame_top, text="End Date (YYYY-MM-DD):").grid(row=1, column=2, sticky="w", padx=(10, 0), pady=5)
        self.entry_end = tk.Entry(frame_top, width=15)
        self.entry_end.grid(row=1, column=3, padx=5, pady=5)
        self.entry_end.insert(0, datetime.datetime.now().strftime('%Y-%m-%d'))
        
        # Trailing Stop
        tk.Label(frame_top, text="Trailing Stop % (Optional):").grid(row=2, column=0, sticky="w", pady=5)
        self.entry_tsl = tk.Entry(frame_top, width=15)
        self.entry_tsl.grid(row=2, column=1, padx=5, pady=5)
        
        # Run Button
        self.btn_run = tk.Button(frame_top, text="Run Backtest", command=self.run_process, bg="#007bff", fg="white", font=("Arial", 10, "bold"))
        self.btn_run.grid(row=0, column=4, rowspan=3, padx=20, sticky="ns")
        
        # --- Results Area ---
        self.text_result = tk.Text(root, height=15, width=100)
        self.text_result.pack(pady=10, padx=10, fill="both", expand=True)
        
        # Scrollbar for text
        scrollbar = tk.Scrollbar(self.text_result)
        scrollbar.pack(side="right", fill="y")
        self.text_result.config(yscrollcommand=scrollbar.set)
        scrollbar.config(command=self.text_result.yview)

    def log(self, message):
        self.text_result.insert(tk.END, message + "\n")
        self.text_result.see(tk.END)

    def run_process(self):
        ticker_input = self.entry_ticker.get().strip()
        strategy_name = self.combo_strategy.get()
        start_date = self.entry_start.get().strip()
        end_date = self.entry_end.get().strip()
        tsl_str = self.entry_tsl.get().strip()
        
        tsl = None
        if tsl_str:
            try:
                tsl = float(tsl_str)
            except ValueError:
                messagebox.showerror("Error", "Trailing Stop % must be a number.")
                return
        
        if not strategy_name or not ticker_input:
            messagebox.showerror("Error", "Please fill in Ticker and Strategy.")
            return

        strategy_func = STRATEGIES[strategy_name]
        
        # Disable button
        self.btn_run.config(state="disabled")
        self.text_result.delete(1.0, tk.END)
        self.log(f"Running {strategy_name} on {ticker_input}...")
        
        # Run in separate thread to not freeze GUI
        threading.Thread(target=self.execute_backtest, args=(ticker_input, strategy_func, start_date, end_date, tsl)).start()

    def execute_backtest(self, ticker_input, strategy_func, start_date, end_date, trailing_stop_pct):
        try:
            if ticker_input.upper() == 'ALL':
                # Batch Mode
                try:
                    # Check current dir or parent dir for tickers.txt
                    ticker_file = 'tickers.txt'
                    if not os.path.exists(ticker_file):
                        ticker_file = os.path.join('..', 'tickers.txt')
                        
                    with open(ticker_file, 'r') as f:
                        tickers = [line.strip() for line in f if line.strip()]
                except FileNotFoundError:
                    self.log("Error: tickers.txt not found in current or parent directory.")
                    self.btn_run.config(state="normal")
                    return
                    
                df_results = run_batch(tickers, strategy_func, start_date, end_date, trailing_stop_pct)
                
                if not df_results.empty:
                    self.log(f"\nBatch Results (Top 20) with TSL={trailing_stop_pct if trailing_stop_pct else 'Off'}:\n")
                    self.log(df_results.head(20).to_string())
                else:
                    self.log("No valid results from batch.")
                    
            else:
                # Single Ticker Mode
                bt = Backtester(ticker_input)
                if bt.load_data():
                    # Add all indicators needed for any strat
                    bt.add_rsi()
                    bt.add_sma(10)
                    bt.add_sma(50)
                    bt.add_bollinger_bands()
                    bt.add_stochastic()
                    bt.add_hma(20)
                    bt.add_ema(9)
                    bt.add_ema(21)
                    
                    bt.run(strategy_func, start_date=start_date, end_date=end_date, trailing_stop_pct=trailing_stop_pct)
                    
                    # Capture Report
                    total_return = bt.report() # This prints to stdout, we need to capture output or refactor report
                    
                    # Manual logging since report() prints
                    self.log(f"\n--- Result for {ticker_input} ---")
                    if trailing_stop_pct:
                        self.log(f"Trailing Stop: {trailing_stop_pct}%")
                    self.log(f"Initial: {bt.initial_capital}")
                    self.log(f"Final: {bt.equity:.2f}")
                    self.log(f"Return: {((bt.equity - bt.initial_capital)/bt.initial_capital)*100:.2f}%")
                    self.log(f"Trades: {len(bt.trades)}")
                    if bt.trades:
                        self.log("\nRecent Trades:")
                        self.log(pd.DataFrame(bt.trades).tail(10).to_string())
                else:
                    self.log(f"Could not load data for {ticker_input}")

        except Exception as e:
            self.log(f"Error: {e}")
        finally:
            self.btn_run.config(state="normal")

if __name__ == "__main__":
    root = tk.Tk()
    app = BacktestApp(root)
    root.mainloop()
