import pandas as pd
import numpy as np
import sys
import os

# Add parent directory to path to find database_manager
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from database_manager import StockDatabase
import datetime

class Backtester:
    def __init__(self, ticker, initial_capital=100000):
        self.ticker = ticker
        self.initial_capital = initial_capital
        self.equity = initial_capital
        self.cash = initial_capital
        self.position_size = 0 # Number of shares
        self.trades = []
        self.data = pd.DataFrame()
        # Initialize DB with path to parent's data folder
        parent_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        data_dir = os.path.join(parent_dir, 'data_strategy_db')
        self.db = StockDatabase(data_dir=data_dir)
        
    def load_data(self):
        """Loads data from the database."""
        self.data = self.db.get_data(self.ticker)
        if self.data is None or self.data.empty:
            print(f"No data found for {self.ticker}")
            return False
        return True

    def add_sma(self, period):
        """Adds Simple Moving Average."""
        self.data[f'SMA_{period}'] = self.data['Close'].rolling(window=period).mean()

    def add_ema(self, period):
        """Adds Exponential Moving Average."""
        self.data[f'EMA_{period}'] = self.data['Close'].ewm(span=period, adjust=False).mean()

    def add_rsi(self, period=14):
        """Adds RSI."""
        delta = self.data['Close'].diff()
        gain = (delta.where(delta > 0, 0)).fillna(0)
        loss = (-delta.where(delta < 0, 0)).fillna(0)
        avg_gain = gain.rolling(window=period).mean()
        avg_loss = loss.rolling(window=period).mean()
        rs = avg_gain / avg_loss
        self.data['RSI'] = 100 - (100 / (1 + rs))

    def add_macd(self, fast=12, slow=26, signal=9):
        """Adds MACD."""
        exp1 = self.data['Close'].ewm(span=fast, adjust=False).mean()
        exp2 = self.data['Close'].ewm(span=slow, adjust=False).mean()
        self.data['MACD'] = exp1 - exp2
        self.data['Signal_Line'] = self.data['MACD'].ewm(span=signal, adjust=False).mean()

    def add_bollinger_bands(self, period=20, std_dev=2):
        """Adds Bollinger Bands."""
        self.data['BB_Middle'] = self.data['Close'].rolling(window=period).mean()
        self.data['BB_Std'] = self.data['Close'].rolling(window=period).std()
        self.data['BB_Upper'] = self.data['BB_Middle'] + (self.data['BB_Std'] * std_dev)
        self.data['BB_Lower'] = self.data['BB_Middle'] - (self.data['BB_Std'] * std_dev)

    def add_atr(self, period=14):
        """Adds Average True Range."""
        high_low = self.data['High'] - self.data['Low']
        high_close = np.abs(self.data['High'] - self.data['Close'].shift())
        low_close = np.abs(self.data['Low'] - self.data['Close'].shift())
        ranges = pd.concat([high_low, high_close, low_close], axis=1)
        true_range = np.max(ranges, axis=1)
        self.data['ATR'] = true_range.rolling(window=period).mean()

    def add_stochastic(self, k_period=14, d_period=3):
        """Adds Stochastic Oscillator."""
        low_min = self.data['Low'].rolling(window=k_period).min()
        high_max = self.data['High'].rolling(window=k_period).max()
        self.data['%K'] = 100 * ((self.data['Close'] - low_min) / (high_max - low_min))
        self.data['%D'] = self.data['%K'].rolling(window=d_period).mean()

    def add_wma(self, period, col_name=None):
        """Adds Weighted Moving Average."""
        weights = np.arange(1, period + 1)
        wma = self.data['Close'].rolling(period).apply(lambda x: np.dot(x, weights) / weights.sum(), raw=True)
        if col_name:
            self.data[col_name] = wma
        else:
            self.data[f'WMA_{period}'] = wma
        return wma

    def add_hma(self, period=14):
        """Adds Hull Moving Average."""
        # HMA = WMA(2*WMA(n/2) – WMA(n)), sqrt(n))
        half_length = int(period / 2)
        sqrt_length = int(np.sqrt(period))
        
        # Calculate WMA(n/2) and WMA(n)
        wma_half = self.add_wma(half_length, col_name=f'WMA_{half_length}')
        wma_full = self.add_wma(period, col_name=f'WMA_{period}')
        
        # 2 * WMA(n/2) - WMA(n)
        raw_hma_series = (2 * wma_half) - wma_full
        
        # We need WMA of this raw series with period sqrt(n)
        # Since add_wma works on 'Close', we strictly need a generic WMA function, 
        # or we temporarily put this series in the dataframe to use rolling.
        
        self.data['__temp_hma_raw'] = raw_hma_series
        weights = np.arange(1, sqrt_length + 1)
        
        self.data[f'HMA_{period}'] = self.data['__temp_hma_raw'].rolling(sqrt_length).apply(lambda x: np.dot(x, weights) / weights.sum(), raw=True)
        
        # Cleanup
        self.data.drop(columns=['__temp_hma_raw', f'WMA_{half_length}', f'WMA_{period}'], inplace=True)

    def run(self, strategy_func, start_date=None, end_date=None, trailing_stop_pct=None):
        """
        Runs the backtest.
        strategy_func: A function that takes (current_row, previous_row, position_size) 
                       and returns a signal ('BUY', 'SELL', 'HOLD', or 'EXIT').
        start_date: 'YYYY-MM-DD' string (optional)
        end_date: 'YYYY-MM-DD' string (optional)
        trailing_stop_pct: float (optional), e.g. 5.0 for 5% trailing stop
        """
        if self.data.empty:
            print("Data not loaded. Call load_data() first.")
            return

        # Filter Data by Date
        sim_data = self.data.copy()
        try:
            if start_date:
                sim_data = sim_data[sim_data.index >= pd.Timestamp(start_date)]
            if end_date:
                sim_data = sim_data[sim_data.index <= pd.Timestamp(end_date)]
        except Exception as e:
            print(f"Error filtering dates: {e}")
            return

        if sim_data.empty:
            print("No data in selected date range.")
            return

        # Ensure we have enough data (drop NaNs from indicators)
        sim_data.dropna(inplace=True)
        
        if sim_data.empty:
            print("Not enough data after calculating indicators (too many NaNs).")
            return

        print(f"Starting Backtest for {self.ticker} from {sim_data.index[0].date()} to {sim_data.index[-1].date()}")
        
        # Reset state for run
        self.equity = self.initial_capital
        self.cash = self.initial_capital
        self.position_size = 0
        self.trades = []
        
        highest_price_in_trade = 0

        for i in range(1, len(sim_data)):
            curr_row = sim_data.iloc[i]
            prev_row = sim_data.iloc[i-1]
            date = sim_data.index[i]
            price = curr_row['Close']
            
            # Trailing Stop Check
            triggered_sl = False
            if self.position_size > 0 and trailing_stop_pct:
                # Update Highest Price
                if curr_row['High'] > highest_price_in_trade:
                    highest_price_in_trade = curr_row['High']
                
                # Check for Stop Hit
                stop_price = highest_price_in_trade * (1 - trailing_stop_pct / 100)
                
                # If Low dropped below stop price, we exit
                # We assume execution at stop price (slippage ignored for simplicity)
                if curr_row['Low'] <= stop_price:
                    triggered_sl = True
                    # Execute Sell at Stop Price or Open if Open < Stop (Gap Down)
                    # To be realistic: if Open < Stop, we sell at Open. If Open > Stop, we sell at Stop.
                    exit_price = stop_price
                    if curr_row['Open'] < stop_price:
                        exit_price = curr_row['Open']
                        
                    revenue = self.position_size * exit_price
                    self.cash += revenue
                    self.trades.append({
                        'Date': date,
                        'Type': 'SELL (TSL)',
                        'Price': exit_price,
                        'Shares': self.position_size,
                        'Value': revenue,
                        'Balance': self.cash
                    })
                    self.position_size = 0
                    highest_price_in_trade = 0
            
            if not triggered_sl:
                # Execute Strategy Logic check only if we haven't just sold via SL
                signal = strategy_func(curr_row, prev_row, self.position_size)
                
                if signal == 'BUY' and self.cash > 0:
                    # Buy as much as possible
                    shares_to_buy = int(self.cash // price)
                    if shares_to_buy > 0:
                        cost = shares_to_buy * price
                        self.cash -= cost
                        self.position_size += shares_to_buy
                        highest_price_in_trade = price # Reset stats
                        self.trades.append({
                            'Date': date,
                            'Type': 'BUY',
                            'Price': price,
                            'Shares': shares_to_buy,
                            'Value': cost,
                            'Balance': self.cash + (self.position_size * price)
                        })

                elif signal == 'SELL' and self.position_size > 0:
                    # Sell all
                    revenue = self.position_size * price
                    self.cash += revenue
                    self.trades.append({
                        'Date': date,
                        'Type': 'SELL',
                        'Price': price,
                        'Shares': self.position_size,
                        'Value': revenue,
                        'Balance': self.cash
                    })
                    self.position_size = 0
                    highest_price_in_trade = 0
                
        # Mark to market at the end
        final_value = self.cash + (self.position_size * sim_data.iloc[-1]['Close'])
        self.equity = final_value
        
    def report(self):
        """Generates a performance report."""
        total_return = ((self.equity - self.initial_capital) / self.initial_capital) * 100
        
        print("\n--- Backtest Report ---")
        print(f"Ticker: {self.ticker}")
        print(f"Initial Capital: {self.initial_capital}")
        print(f"Final Equity:    {self.equity:.2f}")
        print(f"Total Return:    {total_return:.2f}%")
        print(f"Total Trades:    {len(self.trades)}")
        
        if self.trades:
            df_trades = pd.DataFrame(self.trades)
            # Calculate Win Rate if possible (needs pairing buys and sells, keeping it simple for now)
            print("\nLast 5 Trades:")
            print(df_trades.tail(5).to_string(index=False))
        else:
            print("No trades executed.")
            
        return total_return
