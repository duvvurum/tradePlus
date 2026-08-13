from backtest_engine import Backtester
import sys

# Define a simple strategy: RSI Crossover
# Buy when RSI < 30 (Oversold)
# Sell when RSI > 70 (Overbought)
def rsi_strategy(curr, prev, position_size):
    if position_size == 0:
        if curr['RSI'] < 30:
            return 'BUY'
    else:
        if curr['RSI'] > 70:
            return 'SELL'
    return 'HOLD'

# Define a Moving Average Crossover Strategy
# Buy when SMA 10 crosses above SMA 50
# Sell when SMA 10 crosses below SMA 50
def ma_crossover_strategy(curr, prev, position_size):
    if position_size == 0:
        # Check crossover: Prev 10 < Prev 50 AND Curr 10 > Curr 50
        if prev['SMA_10'] < prev['SMA_50'] and curr['SMA_10'] > curr['SMA_50']:
            return 'BUY'
    else:
        # Check crossover: Prev 10 > Prev 50 AND Curr 10 < Curr 50
        if prev['SMA_10'] > prev['SMA_50'] and curr['SMA_10'] < curr['SMA_50']:
            return 'SELL'
    return 'HOLD'

def main():
    ticker = "RELIANCE.NS" # Default
    if len(sys.argv) > 1:
        ticker = sys.argv[1]
        
    print(f"--- Running Backtest for {ticker} ---")
    
    # Initialize Backtester
    bt = Backtester(ticker)
    
    # Load Data
    if not bt.load_data():
        return
        
    # Add Indicators needed for strategies
    bt.add_rsi(14)
    bt.add_sma(10)
    bt.add_sma(50)
    
    # Run RSI Strategy
    print("\n>>> Strategy 1: RSI (Buy < 30, Sell > 70)")
    bt.run(rsi_strategy)
    bt.report()
    
    # Reset for next strategy (conceptually, we'd need to clear trades/cash, 
    # but simplest is to just make a new instance or reset logic. 
    # For now, let's just run one or the other. 
    # Let's re-init for the second one to be clean.)
    
    print("\n>>> Strategy 2: SMA Crossover (10 x 50)")
    bt2 = Backtester(ticker)
    if bt2.load_data():
        bt2.add_sma(10)
        bt2.add_sma(50)
        bt2.run(ma_crossover_strategy)
        bt2.report()

if __name__ == "__main__":
    main()
