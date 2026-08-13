from batch_processor import run_batch
from backtest_gui import rsi_strategy_buy_30_sell_70

# Test with a small list of tickers
tickers = ['VEDL.NS', 'RELIANCE.NS', 'INFY.NS']

from batch_processor import run_batch
from backtest_gui import rsi_strategy_buy_30_sell_70, hull_ma_strategy, ema_crossover_9_21

# Test with a small list of tickers
tickers = ['VEDL.NS', 'RELIANCE.NS', 'INFY.NS']

print("--- Testing Batch Processor with EMA Crossover (9/21) & TSL 5% ---")
df = run_batch(tickers, ema_crossover_9_21, start_date='2024-01-01', end_date='2024-12-31', trailing_stop_pct=5.0)

print("\n--- Results ---")
print(df.to_string())
