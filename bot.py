import time
import hmac
import hashlib
import requests
from datetime import datetime
import json
import os

class MEXCRangeBot:
    def __init__(self, api_key, api_secret, symbol, lower_bound, upper_bound, stop_loss, trade_amount):
        """
        Инициализация бота для торговли в диапазоне
        
        Args:
            api_key: API ключ MEXC
            api_secret: API секрет MEXC
            symbol: Торговая пара (например, 'AZENUSDT')
            lower_bound: Нижняя граница диапазона (цена покупки)
            upper_bound: Верхняя граница диапазона (цена продажи)
            stop_loss: Процент стоп-лосса (например, 5 для 5%)
            trade_amount: Количество USDT для каждой сделки
        """
        self.api_key = api_key
        self.api_secret = api_secret
        self.symbol = symbol
        self.lower_bound = float(lower_bound)
        self.upper_bound = float(upper_bound)
        self.stop_loss_percent = float(stop_loss)
        self.trade_amount = float(trade_amount)
        
        self.base_url = "https://api.mexc.com"
        self.position = None  # Текущая позиция: None, или {'price': X, 'quantity': Y}
        self.last_check_time = 0
        
        print(f"🤖 Бот инициализирован:")
        print(f"   Пара: {self.symbol}")
        print(f"   Диапазон: {self.lower_bound} - {self.upper_bound}")
        print(f"   Стоп-лосс: {self.stop_loss_percent}%")
        print(f"   Размер сделки: {self.trade_amount} USDT")
    
    def _generate_signature(self, params):
        """Генерация подписи для MEXC API"""
        query_string = '&'.join([f"{k}={v}" for k, v in sorted(params.items())])
        signature = hmac.new(
            self.api_secret.encode('utf-8'),
            query_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        return signature
    
    def get_current_price(self):
        """Получение текущей цены"""
        try:
            url = f"{self.base_url}/api/v3/ticker/price"
            params = {'symbol': self.symbol}
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            return float(data['price'])
        except Exception as e:
            print(f"❌ Ошибка получения цены: {e}")
            return None
    
    def get_symbol_info(self):
        """Получение информации о торговой паре"""
        try:
            url = f"{self.base_url}/api/v3/exchangeInfo"
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            for symbol_info in data['symbols']:
                if symbol_info['symbol'] == self.symbol:
                    return symbol_info
            return None
        except Exception as e:
            print(f"❌ Ошибка получения информации о символе: {e}")
            return None
    
    def get_balance(self, asset):
        """Получение баланса для конкретной монеты"""
        try:
            timestamp = int(time.time() * 1000)
            params = {
                'timestamp': timestamp,
                'recvWindow': 5000
            }
            params['signature'] = self._generate_signature(params)
            
            url = f"{self.base_url}/api/v3/account"
            headers = {'X-MEXC-APIKEY': self.api_key}
            
            response = requests.get(url, headers=headers, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            for balance in data['balances']:
                if balance['asset'] == asset:
                    return float(balance['free'])
            return 0.0
        except Exception as e:
            print(f"❌ Ошибка получения баланса: {e}")
            return None
    
    def place_order(self, side, quantity, price=None):
        """
        Размещение ордера
        
        Args:
            side: 'BUY' или 'SELL'
            quantity: Количество базовой валюты
            price: Цена (None для рыночного ордера)
        """
        try:
            timestamp = int(time.time() * 1000)
            params = {
                'symbol': self.symbol,
                'side': side,
                'type': 'LIMIT' if price else 'MARKET',
                'quantity': quantity,
                'timestamp': timestamp,
                'recvWindow': 5000
            }
            
            if price:
                params['price'] = price
                params['timeInForce'] = 'GTC'
            
            params['signature'] = self._generate_signature(params)
            
            url = f"{self.base_url}/api/v3/order"
            headers = {'X-MEXC-APIKEY': self.api_key}
            
            response = requests.post(url, headers=headers, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            print(f"✅ Ордер размещен: {side} {quantity} по цене {price if price else 'рыночной'}")
            return data
        except Exception as e:
            print(f"❌ Ошибка размещения ордера: {e}")
            if hasattr(e, 'response') and e.response:
                print(f"   Детали: {e.response.text}")
            return None
    
    def calculate_quantity(self, price, usdt_amount):
        """Расчет количества монет для покупки"""
        symbol_info = self.get_symbol_info()
        if not symbol_info:
            return None
        
        # Находим фильтры для LOT_SIZE
        lot_size_filter = None
        for f in symbol_info['filters']:
            if f['filterType'] == 'LOT_SIZE':
                lot_size_filter = f
                break
        
        if not lot_size_filter:
            return None
        
        min_qty = float(lot_size_filter['minQty'])
        step_size = float(lot_size_filter['stepSize'])
        
        # Рассчитываем количество
        quantity = usdt_amount / price
        
        # Округляем до step_size
        precision = len(str(step_size).rstrip('0').split('.')[-1])
        quantity = round(quantity - (quantity % step_size), precision)
        
        if quantity < min_qty:
            print(f"⚠️ Количество {quantity} меньше минимального {min_qty}")
            return None
        
        return quantity
    
    def check_stop_loss(self, current_price):
        """Проверка стоп-лосса"""
        if not self.position:
            return False
        
        buy_price = self.position['price']
        loss_percent = ((current_price - buy_price) / buy_price) * 100
        
        if loss_percent <= -self.stop_loss_percent:
            print(f"🛑 Сработал стоп-лосс! Убыток: {loss_percent:.2f}%")
            return True
        
        return False
    
    def run(self):
        """Основной цикл работы бота"""
        print("\n" + "="*50)
        print("🚀 БОТ ЗАПУЩЕН!")
        print("="*50 + "\n")
        
        # Проверка информации о символе
        symbol_info = self.get_symbol_info()
        if not symbol_info:
            print("❌ Не удалось получить информацию о торговой паре. Проверьте символ.")
            return
        
        print(f"✅ Торговая пара {self.symbol} найдена и активна\n")
        
        while True:
            try:
                current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                current_price = self.get_current_price()
                
                if current_price is None:
                    print(f"⏳ [{current_time}] Не удалось получить цену, повтор через 10 сек...")
                    time.sleep(10)
                    continue
                
                # Проверяем стоп-лосс
                if self.check_stop_loss(current_price):
                    quantity = self.position['quantity']
                    result = self.place_order('SELL', quantity)
                    if result:
                        print(f"💰 Продано по стоп-лоссу: {quantity} по ~{current_price}")
                        self.position = None
                    time.sleep(5)
                    continue
                
                # Логика покупки (в нижней границе)
                if current_price <= self.lower_bound and self.position is None:
                    print(f"\n💵 [{current_time}] Цена {current_price} достигла нижней границы {self.lower_bound}")
                    
                    quantity = self.calculate_quantity(current_price, self.trade_amount)
                    if quantity:
                        result = self.place_order('BUY', quantity, current_price)
                        if result:
                            self.position = {
                                'price': current_price,
                                'quantity': quantity,
                                'time': current_time
                            }
                            print(f"✅ Куплено: {quantity} по цене {current_price}")
                            print(f"📊 Позиция открыта, ждем роста до {self.upper_bound}\n")
                
                # Логика продажи (в верхней половине диапазона)
                elif self.position is not None:
                    mid_point = (self.lower_bound + self.upper_bound) / 2
                    
                    if current_price >= mid_point:
                        profit_percent = ((current_price - self.position['price']) / self.position['price']) * 100
                        
                        print(f"\n💰 [{current_time}] Цена {current_price} в верхней половине диапазона")
                        print(f"📈 Потенциальная прибыль: {profit_percent:.2f}%")
                        
                        quantity = self.position['quantity']
                        result = self.place_order('SELL', quantity, current_price)
                        if result:
                            print(f"✅ Продано: {quantity} по цене {current_price}")
                            print(f"💵 Прибыль: {profit_percent:.2f}%\n")
                            self.position = None
                
                # Статус каждые 30 секунд
                if time.time() - self.last_check_time > 30:
                    status = "📍 ПОЗИЦИЯ ОТКРЫТА" if self.position else "⭕ НЕТ ПОЗИЦИИ"
                    print(f"[{current_time}] {status} | Цена: {current_price} | Диапазон: {self.lower_bound}-{self.upper_bound}")
                    self.last_check_time = time.time()
                
                time.sleep(5)  # Проверка каждые 5 секунд
                
            except KeyboardInterrupt:
                print("\n\n⏸️  Бот остановлен пользователем")
                break
            except Exception as e:
                print(f"❌ Ошибка в главном цикле: {e}")
                time.sleep(10)


if __name__ == "__main__":
    # Загрузка конфигурации из переменных окружения
    API_KEY = os.getenv('MEXC_API_KEY')
    API_SECRET = os.getenv('MEXC_API_SECRET')
    SYMBOL = os.getenv('SYMBOL', 'AZENUSDT')
    LOWER_BOUND = os.getenv('LOWER_BOUND', '0.10')  # Укажите вашу нижнюю границу
    UPPER_BOUND = os.getenv('UPPER_BOUND', '0.15')  # Укажите вашу верхнюю границу
    STOP_LOSS = os.getenv('STOP_LOSS', '5')  # Стоп-лосс в процентах
    TRADE_AMOUNT = os.getenv('TRADE_AMOUNT', '10')  # Сумма в USDT на сделку
    
    if not API_KEY or not API_SECRET:
        print("❌ Ошибка: Не установлены MEXC_API_KEY или MEXC_API_SECRET")
        print("Установите переменные окружения перед запуском бота")
        exit(1)
    
    bot = MEXCRangeBot(
        api_key=API_KEY,
        api_secret=API_SECRET,
        symbol=SYMBOL,
        lower_bound=LOWER_BOUND,
        upper_bound=UPPER_BOUND,
        stop_loss=STOP_LOSS,
        trade_amount=TRADE_AMOUNT
    )
    
    bot.run()
