import pandas as pd
from backtest_engine import Backtester
import concurrent.futures
import time

def run_single_backtest(ticker, strategy_func, start_date=None, end_date=None, initial_capital=100000, trailing_stop_pct=None):
    try:
        bt = Backtester(ticker, initial_capital)
        if not bt.load_data():
            return None
            
        # Add all standard indicators (can be optimized to only add what's needed)
        bt.add_sma(10)
        bt.add_sma(20)
        bt.add_sma(50)
        bt.add_rsi(14)
        bt.add_macd()
        bt.add_bollinger_bands()
        bt.add_atr()
        bt.add_stochastic()
        bt.add_hma(20)
        bt.add_ema(9)
        bt.add_ema(21)
        
        bt.run(strategy_func, start_date=start_date, end_date=end_date, trailing_stop_pct=trailing_stop_pct)
        
        # Calculate Win Rate
        wins = [t for t in bt.trades if (t['Type'] == 'SELL' or 'TSL' in t['Type']) and t['Value'] > (t['Shares'] * bt.trades[bt.trades.index(t)-1]['Price'])]
        win_rate = (len(wins) / (len(bt.trades) / 2)) * 100 if len(bt.trades) > 0 else 0
        
        total_return = ((bt.equity - initial_capital) / initial_capital) * 100
        
        return {
            'Ticker': ticker,
            'Total Return %': round(total_return, 2),
            'Final Equity': round(bt.equity, 2),
            'Trades': len(bt.trades),
            'Win Rate %': round(win_rate, 2)
        }
    except Exception as e:
        # print(f"Error processing {ticker}: {e}")
        return None

def run_batch(tickers, strategy_func, start_date=None, end_date=None, trailing_stop_pct=None):
    """
    Runs strategy on list of tickers in parallel.
    """
    results = []
    print(f"Starting Batch Process for {len(tickers)} tickers...")
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        # Submit tasks
        future_to_ticker = {executor.submit(run_single_backtest, t, strategy_func, start_date, end_date, 100000, trailing_stop_pct): t for t in tickers}
        
        limit = len(tickers)
        count = 0
        for future in concurrent.futures.as_completed(future_to_ticker):
            count += 1
            print(f"Processed {count}/{limit}", end='\r')
            res = future.result()
            if res:
                results.append(res)
                
    print("\nBatch Processing Complete.")
    if results:
        df = pd.DataFrame(results)
        df.sort_values(by='Total Return %', ascending=False, inplace=True)
        return df
    return pd.DataFrame()
