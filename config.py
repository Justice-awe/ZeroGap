"""Настройки приложения «ИИ-финдиректор». Все пороги и константы — здесь."""
from pathlib import Path

# --- Компания ---
COMPANY_NAME = "Silk Road Foods"
CURRENCY = "UZS"

# --- Файлы ---
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DATA_FILE = DATA_DIR / "demo_company.xlsx"

# --- Прогноз ---
FORECAST_WEEKS = 13                 # горизонт прогноза, недель
DEFAULT_MIN_CASH_RESERVE = 100_000_000   # запас для демо-компании
MIN_CASH_RESERVE = DEFAULT_MIN_CASH_RESERVE   # минимальный запас денег; ниже — неделя «опасно» (интерфейс может менять)

# Реалистичный сценарий: если счёт уже просрочен дольше, чем клиент обычно
# задерживает, ждём оплату через его обычную задержку от сегодня, но не раньше чем через:
OVERDUE_MIN_WAIT_DAYS = 7

# Прогноз оплат по будущим (ещё не выставленным) продажам.
# Продажи в неделю = среднее за последние SALES_LOOKBACK_DAYS дней.
INCLUDE_NEW_SALES = True
SALES_LOOKBACK_DAYS = 56

# --- Дебиторка ---
LATE_GRACE_DAYS = 3                 # опоздание до 3 дней не считаем просрочкой в истории клиента
MIN_LATE_PROBABILITY = 0.10         # нижняя граница вероятности задержки
DEFAULT_LATE_PROBABILITY = 0.50     # если у клиента нет истории
DSO_PERIOD_DAYS = 90                # период для расчёта DSO
TOP_DEBTORS = 5

# --- Справочники ---
CAT_RENT = "Аренда"
CAT_SALARY = "Зарплата"
CAT_TAX = "Налоги и взносы"
CAT_UTILITIES = "Коммунальные"
CAT_FUEL = "Топливо"
CAT_SUPPLIERS = "Поставщики"
CAT_LOAN = "Кредит/лизинг"
CAT_OTHER = "Прочее"
EXPENSE_CATEGORIES = [CAT_RENT, CAT_SALARY, CAT_TAX, CAT_SUPPLIERS,
                      CAT_UTILITIES, CAT_FUEL, CAT_LOAN, CAT_OTHER]

STATUS_PAID = "оплачено"            # статус расхода: уже заплатили
STATUS_PLANNED = "запланировано"    # статус расхода: предстоит заплатить
