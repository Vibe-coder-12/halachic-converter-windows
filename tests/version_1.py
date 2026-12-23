import os
import json
import requests
import certifi
import webbrowser
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
import tkinter as tk
from tkinter import font, ttk, messagebox
import customtkinter as ctk
from pathlib import Path
import ast
from fractions import Fraction
from decimal import Decimal, ROUND_HALF_UP
import threading
import subprocess
import sys
from types import SimpleNamespace
import math
import re
import logging
from logging.handlers import RotatingFileHandler
import ssl
from requests.adapters import HTTPAdapter
import pytz
import shutil
import ctypes

os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

# DPI awareness for Windows to fix scaling issues
if os.name == 'nt':
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI awareness
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # System DPI awareness fallback
        except Exception:
            pass

# Configure logging
# Create a per-user folder under %APPDATA%\JewishMeasurements
APPDIR = Path(os.getenv('APPDATA', os.getcwd())) / 'JewishMeasurements'
APPDIR.mkdir(exist_ok=True)

# Configure logging (AFTER the folder is created)
# Log file: %APPDATA%\JewishMeasurements\app.log (kept under ~1 MB, one old copy as app.log.1).
# Every price check is written here with a timestamp, so you can see what happened.
log_file = APPDIR / 'app.log'
_log_handler = RotatingFileHandler(str(log_file), maxBytes=1_000_000, backupCount=1, encoding='utf-8')
_log_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s', '%d/%m/%Y %H:%M:%S'))
logging.basicConfig(level=logging.INFO, handlers=[_log_handler])
logging.getLogger('urllib3').setLevel(logging.WARNING)  # keep the network library quiet

ctk.set_appearance_mode("system")
ctk.set_default_color_theme("green")

# ── Configuration ─────────────────────────────────────────────────────────────
def resource_path(relative_path: str) -> str:
    """Resolve path to bundled files (works in dev and in PyInstaller exe)."""
    base = getattr(sys, "_MEIPASS", os.path.abspath("."))
    return os.path.join(base, relative_path)

def load_private_font(ttf_path: str) -> bool:
    """
    Make the bundled font available to this app if it isn't installed already.
    Supports Windows and Linux. Returns True if the font is available.
    """
    if "Inter" in font.families():
        return True
    try:
        if os.name == "nt":  # Windows: load it for this program only
            FR_PRIVATE = 0x10
            added = ctypes.windll.gdi32.AddFontResourceExW(ttf_path, FR_PRIVATE, 0)
            if added > 0:
                return True
            logging.warning("Failed to load font on Windows.")
            return False
        elif os.name == "posix":  # Linux
            user_fonts_dir = Path.home() / '.local' / 'share' / 'fonts'
            user_fonts_dir.mkdir(parents=True, exist_ok=True)
            target_path = user_fonts_dir / Path(ttf_path).name
            if not target_path.exists():
                shutil.copy(ttf_path, target_path)
            subprocess.run(["fc-cache", "-f"], check=False)
            return "Inter" in font.families()
        else:
            logging.warning(f"Font loading not supported on {os.name}.")
            return False
    except Exception as e:
        logging.warning(f"Error loading font: {e}")
        return False

CACHE_FILE = str(APPDIR / 'silver_cache.json')
CONFIG_FILE = str(APPDIR / 'config.json')
TROY_OUNCE_IN_GRAMS = 31.1034768

XML_API_URL = 'https://www.bullionvault.com/view_market_xml.do'

# === Measurement Data ===
etzba_shittos = {
    "Rambam - R' Beinish": 1.92,
    "R' Chaim Noeh": 2.0,
    "Igros Moishe": 2.25,
    "Noda Beyehuda": 2.343,
    "Chazon Ish": 2.4,
    "Chasam Sofer": 2.7,
}
hierarchy = ["R' Chaim Noeh", "Chazon Ish"] + sorted(
    [k for k in etzba_shittos if k not in ["R' Chaim Noeh", "Chazon Ish"]],
    key=lambda x: etzba_shittos[x]
)
unit_conversion = {
    'Etzba': 1,
    'Tefach': 4,
    'Tefach Shoichek': 49/12,
    'Zeres': 12,
    'Amah': 24,
    'Amah Shoichek': 24.5,
    'Kaneh': 6 * 24,
    'Ris': 1600 * 4,
    'Mil': 2000 * 24,
    'Parsa': 4 * 2000 * 24,
}

volume_shittos = {
    "Rambam - R' Beinish": 305.6,
    "R' Chaim Noeh": 346,
    "Igros Moishe": 492,
    "Noda Beyehuda": 556,
    "Chazon Ish": 597.2,
    "Chasam Sofer": 850.4
}
volume_unit_factors = {
    'Kurtuv': 1/64, 'Meshuroh': 1/36,
    'Beitzoh': 1/6, 'Reviis': 1/4, 'Log': 1, 'Kav': 4, 'Omer/Isaron': 7.2,
    'Hin': 12, 'Seoh/Grav': 24, 'Eifoh/Bas': 72, 'Lesech': 360, 'Cur/Chomer': 720
}

# weight_shittos (grams per Dinnar/Zuz) is worked out from perutah_weights below,
# so the Weight and Coins tabs always agree.
weight_unit_factors = {
    'Dinnar/Zuz': 1,
    'Tartimar': 50,
    'Moneh': 100,
    'Kikar': 100 * 60,
    'Kanter': 100 * 100
}

# Modern unit conversion factors to base units (cm, ml, cm², g)
modern_units = {
    'Length': {
        'mm': 0.1, 'cm': 1, 'm': 100, 'km': 100000,
        'in': 2.54, 'ft': 30.48, 'yd': 91.44, 'mi': 160934.4
    },
    'Volume': {
        'ml': 1, 'L': 1000,
        'fl oz (US)': 29.5735295625, 'fl oz (UK)': 28.4130625, 'pt (US)': 473.176473, 'pt (UK)': 568.26125,
        'qt (US)': 946.352946, 'qt (UK)': 1136.5225, 'gal (US)': 3785.411784, 'gal (UK)': 4546.09
    },
    'Area': {
        'cm²': 1, 'm²': 10000, 'ha': 100000000,
        'in²': 6.4516, 'ft²': 929.0304, 'yd²': 8361.2736, 'acre': 40468564.224
    },
    'Weight': {
        'g': 1, 'kg': 1000, 'metric tonne': 1000000,
        'oz': 28.349523125, 'lb': 453.59237
    }
}

# === Coin Definitions for Perutah Tab ===
coin_units = {
    'Perutah': 1,
    'Issar': 8,
    'Pundyon': 16,
    'Gerah': 19.2,
    'Meoh': 32,
    'Dinnar/Zuz': 192,
    'Shekel': 384,
    'Selah': 768,
    'Dinnar Zohov': 4800,
    'Moneh': 19200,
    'Moneh Shel Kodesh': 38400,
    'Kikar': 1152000,
    'Kikar Shel Kodesh': 2304000
}
perutah_weights = {'Rashi': 0.018, 'Rif': 0.022, 'Accepted Shiur': 0.025}  # grams of silver per perutah

# Grams per Dinnar/Zuz = perutah weight x 192 (Rashi 3.456, Rif 4.224, Accepted Shiur 4.8)
weight_shittos = {name: grams * coin_units['Dinnar/Zuz'] for name, grams in perutah_weights.items()}

# === Area Unit Factors ===
area_unit_factors = {
    'Amah²': Fraction(1, Fraction(625, 6)),
    'Beis Rova': 1,
    'Beis Kav': 4,
    'Beis Seoh': 24,
    'Beis Seasayim': 48,
    'Beis Lesech': 360,
    'Beis Cur': 720
}

class _TrustWindowsCertsAdapter(HTTPAdapter):
    """Secure connection that also trusts certificates installed in Windows.
    Needed for filtered internet, which re-signs secure sites with
    its own certificate. Python's own list (certifi) doesn't know that certificate,
    and Python 3.13's extra-strict check rejects it, so we add Windows' trusted
    certificates and turn off just that strict check. Certificates are still
    verified: an invalid or expired one is still refused."""
    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context(cafile=certifi.where())
        ctx.load_default_certs()
        if hasattr(ssl, 'VERIFY_X509_STRICT'):
            ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
        kwargs['ssl_context'] = ctx
        return super().init_poolmanager(*args, **kwargs)

_price_session = requests.Session()
_price_session.mount("https://", _TrustWindowsCertsAdapter())

# Only one thread may fetch prices / touch the cache file at a time
# (the start-up prefetch and a Calculate click could otherwise overlap).
_price_lock = threading.Lock()

def fetch_silver_price(currency='GBP'):
    """
    Returns (price_per_oz, timestamp, price_currency).
    price_currency is the currency the price is really in: it is 'GBP' when the
    requested currency could not be fetched and the GBP price was used instead.
    Returns (None, None, None) if no price is available at all.
    """
    with _price_lock:
        return _fetch_silver_price_locked(currency)

def _fetch_silver_price_locked(currency):
    """Fetches all three currencies from BullionVault’s XML API and caches them."""
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    now = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
    cache = {}
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r') as f:
                cache = json.load(f)
        except (json.JSONDecodeError, OSError):
            logging.warning("Failed to read silver price cache.")

    ts = None
    if 'timestamp' in cache:
        try:
            ts = datetime.fromisoformat(cache['timestamp']).replace(tzinfo=None)
        except ValueError:
            logging.warning("Invalid timestamp in silver price cache.")

    cache_key = f'{currency.lower()}_per_oz'
    if ts and now - ts < timedelta(minutes=10) and cache_key in cache:
        logging.info(f"Price check {currency}: using saved price from {ts:%H:%M:%S} UTC (less than 10 min old)")
        return cache[cache_key], ts, currency

    logging.info(f"Price check {currency}: saved price is {'from ' + ts.isoformat() + ' UTC' if ts else 'missing'}, downloading new prices")
    new_prices = {}
    for cur in ['USD', 'EUR', 'GBP']:
        try:
            params = {'securityId': 'AGXLN', 'considerationCurrency': cur, 'quantity': '1'}
            headers = {'User-Agent': 'Mozilla/5.0'}
            response = _price_session.get(XML_API_URL, params=params, headers=headers, timeout=10)
            response.raise_for_status()
            xml_data = ET.fromstring(response.text)
            price_elem = xml_data.find(".//pitch/sellPrices/price")
            if price_elem is not None and 'limit' in price_elem.attrib:
                price_per_kg = float(price_elem.attrib['limit'])
                price_per_oz = price_per_kg / 32.1507466
                new_prices[f'{cur.lower()}_per_oz'] = price_per_oz
                logging.info(f"  downloaded {cur}: {price_per_kg} per kg = {price_per_oz:.2f} per oz")
            else:
                logging.warning(f"No price data found for {cur}.")
        except Exception as e:
            logging.warning(f"Failed to fetch silver price for {cur}: {e}")

    if not new_prices:
        logging.warning(f"  all downloads failed, falling back to saved price ({ts.isoformat() + ' UTC' if ts else 'none saved'})")
    if new_prices:
        cache.update(new_prices)
        cache['timestamp'] = now.isoformat()
        try:
            with open(CACHE_FILE, 'w') as f:
                json.dump(cache, f)
        except OSError:
            logging.warning("Failed to write silver price cache.")
        if cache_key in new_prices:
            return new_prices[cache_key], now, currency
        elif 'gbp_per_oz' in new_prices:
            return new_prices['gbp_per_oz'], now, 'GBP'

    if ts and cache_key in cache:
        return cache[cache_key], ts, currency
    elif ts and 'gbp_per_oz' in cache:
        return cache['gbp_per_oz'], ts, 'GBP'
    return None, None, None

# Pre-fetch prices in a separate thread
def prefetch_prices():
    for currency in ['USD', 'EUR', 'GBP']:
        fetch_silver_price(currency)

# === Number formatting for modern units and money ===
# Units made of 1000 smaller ones get 3 decimals; everything else gets 2.
THREE_DECIMAL_UNITS = {'kg', 'L', 'km', 'metric tonne'}
MAX_DECIMALS = 9                     # tiny values get extra decimals, up to this many
TINY_TEXT = "less than 0.000000001"  # shown when a non-zero value is smaller than that

def _round_half_up(value, decimals):
    """Normal school rounding (2.345 -> 2.35), avoiding float quirks."""
    return Decimal(repr(value)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)

def _format_decimals(value, decimals, keep_zeros):
    """Round to `decimals` places. Tiny values that would show as 0 get extra
    decimals instead (0.004 stays 0.004). Trailing zeros are dropped unless
    keep_zeros is True."""
    if value == 0:
        return f"{0:.{decimals}f}" if keep_zeros else "0"
    d = decimals
    while _round_half_up(value, d) == 0 and d < MAX_DECIMALS:
        d += 1
    if _round_half_up(value, d) == 0:   # too small even for 9 decimals: don't pretend it's 0
        return TINY_TEXT
    text = f"{_round_half_up(value, d):,.{d}f}"
    if not keep_zeros or d > decimals:
        text = text.rstrip('0').rstrip('.')
    return text

def format_measure(value, unit, decimals=None):
    """e.g. format_measure(2.4, 'cm') -> '2.4 cm', format_measure(1.25, 'kg') -> '1.25 kg'.
    Pass `decimals` to override the normal 2-or-3 rule."""
    if decimals is None:
        decimals = 3 if unit in THREE_DECIMAL_UNITS else 2
    return f"{_format_decimals(value, decimals, keep_zeros=False)} {unit}"

def format_money(value, symbol):
    """Always 2 decimals, zeros kept: £3.10. Amounts under 1p show more decimals: £0.004."""
    text = _format_decimals(value, 2, keep_zeros=True)
    if text == TINY_TEXT:
        return f"less than {symbol}0.000000001"
    return f"{symbol}{text}"

# === Conversion Functions ===
def convert_length(amount, unit, shitto, imperial=False):
    total_cm = amount * unit_conversion[unit] * etzba_shittos[shitto]
    if not imperial:
        if total_cm >= 100000:
            return format_measure(total_cm / 100000, 'km')
        elif total_cm >= 100:
            return format_measure(total_cm / 100, 'm')
        elif total_cm >= 1:
            return format_measure(total_cm, 'cm')
        else:
            return format_measure(total_cm * 10, 'mm')
    else:
        total_in = total_cm / 2.54
        if total_in >= 63360:
            return format_measure(total_in / 63360, 'mi')
        elif total_in >= 36:
            return format_measure(total_in / 36, 'yd')
        elif total_in >= 12:
            return format_measure(total_in / 12, 'ft')
        else:
            return format_measure(total_in, 'in')

def convert_volume(amount, unit, shitto, imperial=False):
    ml = amount * volume_unit_factors[unit] * volume_shittos[shitto]
    if not imperial:
        if ml >= 1000:
            return format_measure(ml / 1000, 'L')
        else:
            return format_measure(ml, 'ml')
    else:
        us = _imperial_volume(ml / 29.5735295625, fl_oz_per_pint=16, system='US')
        uk = _imperial_volume(ml / 28.4130625, fl_oz_per_pint=20, system='UK')
        return f"{us}\n{uk}"

def _imperial_volume(fl_oz, fl_oz_per_pint, system):
    """Pick the unit that reads best for this system (US and UK pints differ in size)."""
    pints = fl_oz / fl_oz_per_pint
    if pints < 1:
        value, unit = fl_oz, 'fl oz'
    elif pints < 2:
        value, unit = pints, 'pt'
    elif pints < 8:
        value, unit = pints / 2, 'qt'
    else:
        value, unit = pints / 8, 'gal'
    return format_measure(value, f"{unit} ({system})")

def convert_weight(amount, unit, shitto, imperial=False):
    grams = amount * weight_unit_factors[unit] * weight_shittos[shitto]
    if not imperial:
        if grams >= 1000000:
            return format_measure(grams / 1000000, 'metric tonne')
        elif grams >= 1000:
            return format_measure(grams / 1000, 'kg')
        else:
            return format_measure(grams, 'g')
    else:
        return _format_imperial_weight(grams)

def _format_imperial_weight(grams):
    oz = grams / 28.349523125
    if oz < 16:
        return format_measure(oz, 'oz')
    elif oz < 32000:
        return format_measure(oz / 16, 'lb')
    else:
        return format_measure(oz / 32000, 'US ton')

def convert_perutah(amount, unit, shitto, imperial=False):
    grams = amount * coin_units[unit] * perutah_weights[shitto]
    if not imperial:
        if grams >= 1000:
            return format_measure(grams / 1000, 'kg')
        else:
            # Coin weights are small (a perutah is 0.025 g), so grams get 3 decimals here.
            return format_measure(grams, 'g', decimals=3)
    else:
        return _format_imperial_weight(grams)

def convert_area(amount, unit, shitto, imperial=False):
    amot2 = amount * float(area_unit_factors[unit]) * float(Fraction(625, 6))
    cm2 = amot2 * (etzba_shittos[shitto] * 24) ** 2
    if imperial:
        ft2 = cm2 / 929.0304
        if ft2 >= 43560:
            return format_measure(ft2 / 43560, 'acre')
        elif ft2 >= 9:
            return format_measure(ft2 / 9, 'yd²')
        elif ft2 >= 1:
            return format_measure(ft2, 'ft²')
        else:
            return format_measure(ft2 * 144, 'in²')
    else:
        if cm2 >= 1e8:
            return format_measure(cm2 / 1e8, 'ha')
        elif cm2 >= 1e4:
            return format_measure(cm2 / 1e4, 'm²')
        else:
            return format_measure(cm2, 'cm²')

# === Tab definitions ===
# Every halachic measurement tab is built from one of these entries, so adding a
# unit or opinion only means editing the data tables above.
MEASURE_TABS = {
    'coins':  dict(title="Coins",  unit_label="Coin:", units=coin_units, opinions=list(perutah_weights),
                   default_unit='Perutah', default_opinion='Accepted Shiur', convert=convert_perutah, priced=True),
    'length': dict(title="Length", unit_label="Unit:", units=unit_conversion, opinions=hierarchy,
                   default_unit='Etzba', default_opinion=hierarchy[0], convert=convert_length),
    'volume': dict(title="Volume", unit_label="Unit:", units=volume_unit_factors, opinions=hierarchy,
                   default_unit='Kurtuv', default_opinion=hierarchy[0], convert=convert_volume),
    'area':   dict(title="Area",   unit_label="Unit:", units=area_unit_factors, opinions=hierarchy,
                   default_unit='Beis Rova', default_opinion=hierarchy[0], convert=convert_area),
    'weight': dict(title="Weight", unit_label="Unit:", units=weight_unit_factors, opinions=list(weight_shittos),
                   default_unit='Dinnar/Zuz', default_opinion='Accepted Shiur', convert=convert_weight),
}

# Converter tab: halachic units, modern units and opinion values for each category.
CONVERTER_CATEGORIES = {
    'Length': dict(halachic=unit_conversion, modern=modern_units['Length'], shittos=etzba_shittos),
    'Volume': dict(halachic=volume_unit_factors, modern=modern_units['Volume'], shittos=volume_shittos),
    'Area':   dict(halachic=area_unit_factors, modern=modern_units['Area'], shittos=etzba_shittos),
    'Weight': dict(halachic=weight_unit_factors, modern=modern_units['Weight'], shittos=weight_shittos),
}

CURRENCIES = ['GBP', 'USD', 'EUR']
CURRENCY_SYMBOLS = {'USD': '$', 'EUR': '€', 'GBP': '£'}

def format_price_time(ts):
    """Show a price timestamp in UK time, e.g. '29/11/2026 14:05:00 GMT'."""
    if not ts:
        return 'unknown'
    bst_tz = pytz.timezone('Europe/London')
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(bst_tz).strftime("%d/%m/%Y %H:%M:%S %Z")

# === GUI Application ===
ROUNDING_THRESHOLD = 0.0001

def format_number(number, is_query=False):
    if is_query:
        if number == 0:
            return "0"
        formatted = f"{number:.8f}".rstrip('0')
        if formatted.endswith('.'):
            formatted = formatted[:-1]
        return formatted
    if number == 0:
        return "0"
    abs_num = abs(number)
    if abs_num > 1000 and abs(number - round(number)) < ROUNDING_THRESHOLD:
        return f"{int(round(number)):,}"
    if abs_num >= 0.01:
        decimals = 2
    elif abs_num >= 0.001:
        decimals = 3
    elif abs_num >= 0.0001:
        decimals = 4
    elif abs_num >= 0.00001:
        decimals = 5
    elif abs_num >= 0.000001:
        decimals = 6
    elif abs_num >= 0.0000001:
        decimals = 7
    elif abs_num >= 0.00000001:
        decimals = 8
    else:
        decimals = 9
    for d in range(2, decimals + 1):
        if round(number, d) != 0:
            decimals = d
            break
    rounded = round(number, decimals)
    if rounded == 0:   # too small to show: don't pretend it's 0
        return TINY_TEXT
    formatted = f"{rounded:,.{decimals}f}"
    stripped = formatted.rstrip('0').rstrip('.')
    return stripped

class HalachicConverterApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Halachic Converter")
        # Screen scaling relative to 100% (96 dpi). CustomTkinter already scales the
        # window size and Tk already scales font point sizes, so this is only used
        # for pixel padding on the ttk widgets (see self.pad).
        self.scale = self.winfo_fpixels('1i') / 96
        self.geometry("350x615")
        self.resizable(True, True)
        self.configure(bg='#2b2b2b')
        self._coin_request = 0  # used to ignore out-of-date price lookups

        self.default_currency = 'GBP'
        self.load_config()

        self.after(100, lambda: threading.Thread(target=prefetch_prices, daemon=True).start())

        font_file = resource_path("fonts/inter-regular.ttf")
        if os.path.exists(font_file):
            load_private_font(font_file)
        # One font for labels, buttons and drop-down menus
        self.menu_font = ('Inter', 10) if "Inter" in font.families() else ('Helvetica', 10, 'normal')

        style = ttk.Style(self)
        style.theme_use('clam')
        for widget_style in ('TLabel', 'TButton', 'TMenubutton', 'TCheckbutton'):
            style.configure(widget_style, font=self.menu_font)

        self.validate_cmd = self.register(self._validate_amount)

        self.nb = nb = ttk.Notebook(self)
        nb.pack(expand=True, fill='both')
        self.measure_tabs = {}  # tab title -> its widgets/variables
        for spec in MEASURE_TABS.values():
            nb.add(self.create_measure_tab(spec), text=spec['title'])
        nb.add(self.create_converter_tab(), text="Conv.")
        nb.add(self.create_calculator_tab(), text="Calc.")

        self.copy_label = ctk.CTkLabel(
            self,
            text="© Kaplin.Halachic.Converter@outlook.com",
            anchor="e",
            font=("Helvetica", 14),
            text_color="blue",
            cursor="hand2"
        )
        self.copy_label.pack(side="right", padx=self.pad(5), pady=self.pad(5))
        self.copy_label.bind("<Button-1>", lambda e: self.open_email())

    def load_config(self):
        try:
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, 'r') as f:
                    config = json.load(f)
                self.default_currency = config.get('currency', 'GBP')
                if self.default_currency not in ['USD', 'EUR', 'GBP']:
                    self.default_currency = 'GBP'
        except (json.JSONDecodeError, OSError):
            self.default_currency = 'GBP'

    def save_config(self):
        config = {'currency': self.currency_var.get()}
        try:
            with open(CONFIG_FILE, 'w') as f:
                json.dump(config, f)
        except OSError:
            logging.warning("Failed to save config file.")

    def open_email(self):
        webbrowser.open("mailto:Kaplin.Halachic.Converter@outlook.com")

    def _validate_amount(self, P):
        if P == "":
            return True
        return bool(re.fullmatch(r"\d{0,8}(\.\d{0,8})?", P))

    # ── Shared helpers ────────────────────────────────────────────────────────
    def pad(self, n):
        """Pixel padding scaled for the screen's DPI."""
        return int(n * self.scale)

    def _add_option_row(self, parent, row, label, default, values):
        """Label + drop-down on one grid row. Returns (variable, menu widget)."""
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky='e', padx=self.pad(5), pady=self.pad(5))
        var = tk.StringVar(value=default)
        menu = ttk.OptionMenu(parent, var, default, *values)
        menu['menu'].configure(font=self.menu_font)
        menu.grid(row=row, column=1, padx=self.pad(5), pady=self.pad(5))
        return var, menu

    def _add_amount_row(self, parent, on_enter):
        ttk.Label(parent, text="Amount:").grid(row=0, column=0, sticky='e', padx=self.pad(5), pady=self.pad(5))
        var = tk.StringVar(value="1")
        entry = ttk.Entry(parent, textvariable=var, validate='key', validatecommand=(self.validate_cmd, '%P'))
        entry.grid(row=0, column=1, padx=self.pad(5), pady=self.pad(5))
        entry.bind('<Return>', lambda event: on_enter())
        return var

    def _read_amount(self, var):
        """Return the amount as a float, or None (after showing an error) if it isn't valid."""
        try:
            amount = float(var.get())
        except (ValueError, tk.TclError):
            messagebox.showerror("Error", "Please enter a valid number for amount.")
            return None
        if abs(amount) > 1e12:
            messagebox.showerror("Error", "Input amount is too large.")
            return None
        return amount

    @staticmethod
    def _set_text(widget, text):
        widget.config(state='normal')
        widget.delete('1.0', tk.END)
        widget.insert(tk.END, text)
        widget.config(state='disabled')

    # ── Measurement tabs (Coins, Length, Volume, Area, Weight) ───────────────
    def create_measure_tab(self, spec):
        f = ttk.Frame(self)
        f.columnconfigure(1, weight=1)
        tab = SimpleNamespace(spec=spec)
        self.measure_tabs[spec['title']] = tab
        priced = spec.get('priced', False)
        calculate = (lambda: self.calc_coin(tab)) if priced else (lambda: self.calc_measure(tab))

        tab.amount = self._add_amount_row(f, calculate)
        tab.unit, _ = self._add_option_row(f, 1, spec['unit_label'], spec['default_unit'], list(spec['units']))
        tab.opinion, _ = self._add_option_row(f, 2, "Opinion:", spec['default_opinion'], spec['opinions'])
        tab.imperial = tk.BooleanVar()
        imperial_box = ttk.Checkbutton(f, text="Imperial", variable=tab.imperial, command=calculate)
        calc_button = ttk.Button(f, text="Calculate", command=calculate)

        if priced:
            self.currency_var, _ = self._add_option_row(f, 3, "Currency:", self.default_currency, CURRENCIES)
            self.currency_var.trace_add('write', lambda *args: self.save_config())
            imperial_box.grid(row=4, column=0, padx=self.pad(5), pady=self.pad(5))
            calc_button.grid(row=4, column=1, padx=self.pad(5), pady=self.pad(10))
        else:
            imperial_box.grid(row=3, column=1, padx=self.pad(5), pady=self.pad(5))
            calc_button.grid(row=4, column=1, padx=self.pad(5), pady=self.pad(10))

        # Coins needs one more result line (price, time, note); its list of 12 coins fits in 13 lines
        tab.result_text = tk.Text(f, height=6 if priced else 5, width=40, wrap='word', state='disabled')
        tab.result_text.grid(row=5, column=0, columnspan=2, padx=self.pad(10), pady=self.pad(5), sticky='ew')
        tab.equiv_text = tk.Text(f, height=13 if priced else 15, width=40, wrap='word', state='disabled')
        tab.equiv_text.grid(row=6, column=0, columnspan=2, padx=self.pad(10), pady=self.pad(5), sticky='ew')
        return f

    def _show_equivalences(self, tab, amount, unit):
        factors = tab.spec['units']
        lines = [
            f"{format_number(amount, is_query=True)} {unit} = "
            f"{format_number(amount * float(factors[unit]) / float(factors[other]))} {other}"
            for other in factors if other != unit
        ]
        self._set_text(tab.equiv_text, "\n".join(lines) + "\n")

    def calc_measure(self, tab):
        amount = self._read_amount(tab.amount)
        if amount is None:
            return
        unit, opinion = tab.unit.get(), tab.opinion.get()
        result = tab.spec['convert'](amount, unit, opinion, tab.imperial.get())
        self._set_text(tab.result_text,
                       f"{format_number(amount, is_query=True)} {unit} according to {opinion}:\n {result}")
        self._show_equivalences(tab, amount, unit)

    def calc_coin(self, tab):
        amount = self._read_amount(tab.amount)
        if amount is None:
            return
        coin, opinion = tab.unit.get(), tab.opinion.get()
        currency = self.currency_var.get()
        weight_result = convert_perutah(amount, coin, opinion, tab.imperial.get())
        grams = amount * coin_units[coin] * perutah_weights[opinion]
        self._show_equivalences(tab, amount, coin)

        def show(value_str, timestamp_str, note=""):
            text = (f"{format_number(amount, is_query=True)} × {coin} according to {opinion}:\n"
                    f"Weight: {weight_result}\n"
                    f"Current Value: {value_str}\n"
                    f"Checked: {timestamp_str}")
            if note:
                text += "\n" + note
            self._set_text(tab.result_text, text)

        self._coin_request += 1
        request_id = self._coin_request

        def on_price(price_per_oz, ts, price_currency):
            if request_id != self._coin_request:
                return  # a newer Calculate click has replaced this one
            if price_per_oz is None:
                show("No price found", format_price_time(ts))
                return
            value = grams * price_per_oz / TROY_OUNCE_IN_GRAMS
            value_str = format_money(value, CURRENCY_SYMBOLS[price_currency])
            # One short line, so it fits in the box (details are in app.log)
            age = datetime.now(timezone.utc).replace(tzinfo=None) - ts.replace(tzinfo=None)
            stale = age > timedelta(minutes=10)
            if stale and price_currency != currency:
                note = f"Offline: last saved {price_currency} price"
            elif stale:
                note = "Offline: last saved price"
            elif price_currency != currency:
                note = f"No {currency} price: shown in {price_currency}"
            else:
                note = ""
            show(value_str, format_price_time(ts), note)

        self._fetch_price_async(currency, on_price, on_waiting=lambda: show("Fetching…", "…"))

    def _fetch_price_async(self, currency, on_done, on_waiting):
        """Fetch the silver price on a background thread so the window never freezes.
        on_done(price, ts, price_currency) is called back on the main thread."""
        result = []

        def worker():
            try:
                result.append(fetch_silver_price(currency))
            except Exception as e:
                logging.warning(f"Price lookup failed: {e}")

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        t.join(timeout=0.05)  # a cached price comes back almost instantly
        if t.is_alive():
            on_waiting()

        def check():
            if t.is_alive():
                self.after(100, check)
            else:
                on_done(*(result[0] if result else (None, None, None)))
        check()

    # ── Converter tab ────────────────────────────────────────────────────────
    def create_converter_tab(self):
        f = ttk.Frame(self)
        f.columnconfigure(1, weight=1)

        self.converter_amt = self._add_amount_row(f, self.calc_converter)
        self.category_var, _ = self._add_option_row(f, 1, "Category:", 'Length', list(CONVERTER_CATEGORIES))
        self.from_unit_var, self.from_unit_menu = self._add_option_row(f, 2, "From Unit:", 'Etzba', [])
        self.to_unit_var, self.to_unit_menu = self._add_option_row(f, 3, "To Unit:", 'cm', [])

        ttk.Button(f, text="Calculate", command=self.calc_converter).grid(row=4, column=1, padx=self.pad(5), pady=self.pad(10))

        self.converter_result_text = tk.Text(f, height=10, wrap='word', state='disabled')
        self.converter_result_text.grid(row=5, column=0, columnspan=2, padx=self.pad(10), pady=self.pad(5), sticky='ew')

        self.last_category = None
        self.category_var.trace_add('write', lambda *args: self.update_menus())
        self.update_menus()
        return f

    def update_menus(self):
        cat = self.category_var.get()
        if cat == self.last_category or cat not in CONVERTER_CATEGORIES:
            return
        self.last_category = cat
        data = CONVERTER_CATEGORIES[cat]
        units = list(data['halachic']) + list(data['modern'])
        for menu_widget, var, default_index in ((self.from_unit_menu, self.from_unit_var, 0),
                                                (self.to_unit_menu, self.to_unit_var, 1)):
            menu = menu_widget['menu']
            menu.delete(0, 'end')
            for u in units:
                menu.add_command(label=u, command=lambda v=u, var=var: var.set(v))
            if var.get() not in units:
                var.set(units[min(default_index, len(units) - 1)])

    def calc_converter(self):
        amount = self._read_amount(self.converter_amt)
        if amount is None:
            return
        cat = self.category_var.get()
        from_unit = self.from_unit_var.get()
        to_unit = self.to_unit_var.get()
        if cat not in CONVERTER_CATEGORIES:
            messagebox.showerror("Error", f"Unknown category: {cat}")
            return
        data = CONVERTER_CATEGORIES[cat]
        halachic_units_dict = data['halachic']
        modern_dict = data['modern']
        shittos_dict = data['shittos']

        from_is_halachic = from_unit in halachic_units_dict
        to_is_halachic = to_unit in halachic_units_dict
        from_is_modern = from_unit in modern_dict
        to_is_modern = to_unit in modern_dict

        results = [f"{format_number(amount, is_query=True)} {from_unit} is:"]

        if from_is_halachic and to_is_modern:
            for shitto_name, shitto_value in shittos_dict.items():
                if cat == 'Area':
                    beis_rova = amount * float(halachic_units_dict[from_unit])
                    amah2 = beis_rova * float(Fraction(625, 6))
                    cm2 = amah2 * (shitto_value * 24) ** 2
                    result = cm2 / modern_dict[to_unit]
                else:
                    base_amount = amount * halachic_units_dict[from_unit] * shitto_value
                    result = base_amount / modern_dict[to_unit]
                results.append(f"{shitto_name}: {format_measure(result, to_unit)}")
        elif from_is_modern and to_is_halachic:
            for shitto_name, shitto_value in shittos_dict.items():
                if cat == 'Area':
                    cm2 = amount * modern_dict[from_unit]
                    amah2 = cm2 / ((shitto_value * 24) ** 2)
                    beis_rova = amah2 / float(Fraction(625, 6))
                    result = beis_rova / float(halachic_units_dict[to_unit])
                else:
                    result = (amount * modern_dict[from_unit]) / (halachic_units_dict[to_unit] * shitto_value)
                results.append(f"{shitto_name}: {format_number(result)} {to_unit}")
        elif from_is_halachic and to_is_halachic:
            result = (amount * float(halachic_units_dict[from_unit])) / float(halachic_units_dict[to_unit])
            results.append(f"{format_number(result)} {to_unit}")
        else:
            result = (amount * modern_dict[from_unit]) / modern_dict[to_unit]
            results.append(format_measure(result, to_unit))

        self._set_text(self.converter_result_text, "\n".join(results))

    def create_calculator_tab(self):
        calc_tab = ttk.Frame(self)
        center_frame = ttk.Frame(calc_tab)
        center_frame.pack(expand=True, fill='both')

        self.calc_display = tk.Text(
            center_frame,
            height=2,
            font=("Inter", 16),
            bd=2,
            relief="sunken",
            bg="#f5f5f5",
            fg="black",
            insertbackground="black",
            insertofftime=300,
            insertontime=600,
            wrap='char',
            state='disabled'
        )
        self.calc_display.pack(padx=10, pady=(10, 5), fill='x')
        self.calc_display.tag_configure("input", foreground="blue", font=("Inter", 18, "bold"))
        self.calc_display.tag_configure("result", foreground="green", font=("Inter", 14))
        MAX_DIGITS = 12  # longest single number you can type
        MAX_INPUT = 24   # longest whole expression

        self.current_input = ""
        self.last_result = None
        display_map = {'*': '×', '/': '÷'}
        symbol_map = {'×': '*', '÷': '/'}

        def safe_eval(expression):
            try:
                parsed = ast.parse(expression, mode='eval')
                allowed_nodes = (
                    ast.Expression, ast.UnaryOp, ast.BinOp, ast.Constant, ast.Call,
                    ast.Name, ast.Load, ast.Add, ast.Sub, ast.Mult, ast.Div,
                    ast.Mod, ast.Pow, ast.FloorDiv, ast.USub, ast.UAdd
                )
                for node in ast.walk(parsed):
                    if not isinstance(node, allowed_nodes):
                        raise ValueError("Invalid expression")
                    if isinstance(node, ast.Name) and node.id not in ("sqrt", "abs"):
                        raise ValueError(f"Invalid function: {node.id}")
                    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                        if abs(node.value) > 1e12:
                            raise ValueError("Number too large")
                result = eval(compile(parsed, '<string>', 'eval'),
                              {"__builtins__": None},
                              {"sqrt": math.sqrt, "abs": abs})
                if isinstance(result, (int, float)) and abs(result) > 1e12:
                    raise ValueError("Result too large")
                return result
            except ValueError as e:
                return str(e)
            except Exception:
                return "Invalid expression"

        def format_calc_number(num):
            """Calculator display format: up to 12 significant digits, no trailing
            zeros after the decimal point (170700.0 -> '170700', 0.1+0.2 -> '0.3')."""
            if not isinstance(num, float):
                return str(num)
            if num == 0:
                return "0"
            if abs(num) < 1e-10:
                return f"{num:.2e}"
            decimals = max(0, 11 - math.floor(math.log10(abs(num))))
            text = f"{num:.{decimals}f}"
            if '.' in text:  # only strip zeros after a decimal point, never from whole numbers
                text = text.rstrip('0').rstrip('.')
            return text

        def update_display():
            self.calc_display.configure(state="normal")
            self.calc_display.delete("1.0", tk.END)
            display_input = "".join(display_map.get(c, c) for c in self.current_input)
            self.calc_display.insert("1.0", (display_input or "0") + "\n", "input")
            if isinstance(self.last_result, (int, float)):
                result_text = format_calc_number(self.last_result)
            else:
                result_text = self.last_result or ""  # an error message, or nothing
            self.calc_display.insert("2.0", result_text, "result")
            self.calc_display.configure(state="disabled")
            self.calc_display.see("1.end")

        def evaluate():
            """'=' / Enter: work out the sum and carry the answer on as the new input."""
            if not self.current_input:
                return
            if self.current_input[-1] in "+-*/%":
                self.current_input = self.current_input[:-1]
            self.last_result = safe_eval(self.current_input)
            if isinstance(self.last_result, (int, float)):
                self.current_input = format_calc_number(self.last_result)
                self.last_result = None

        # Buttons that act on the whole current input
        single_input_ops = {
            "√": "sqrt({})",
            "x²": "({})**2",
            "x³": "({})**3",
            "%": "({})/100",
            "+/-": "-({})",
        }

        def button_click(value):
            self.calc_display.tag_remove("sel", "1.0", tk.END)
            if value == "=":
                evaluate()
            elif value == "C":
                self.current_input = ""
                self.last_result = None
            elif value == "CE":
                if self.current_input:
                    for i in reversed(range(len(self.current_input))):
                        if self.current_input[i] in "+-*/":
                            self.current_input = self.current_input[:i+1]
                            break
                    else:
                        self.current_input = ""
                    self.last_result = None
            elif value == "⌫":
                if self.current_input:
                    self.current_input = self.current_input[:-1]
                    self.last_result = None
            elif value in single_input_ops:
                if self.current_input:
                    res = safe_eval(single_input_ops[value].format(self.current_input))
                    if isinstance(res, (int, float)):
                        self.current_input = format_calc_number(res)
                        self.last_result = None
                    else:
                        self.last_result = res  # show the error message
            else:
                if len(self.current_input) >= MAX_INPUT:
                    return
                if value in "0123456789.":
                    last_number = re.split(r'[+\-*/()]', self.current_input)[-1]
                    if len(last_number) >= MAX_DIGITS:
                        return
                    if value == "." and '.' in last_number:
                        return
                if value in "+-*/%" and self.current_input and self.current_input[-1] in "+-*/%":
                    self.current_input = self.current_input[:-1]
                self.current_input += value
                self.last_result = None
            update_display()

        def key_press(event):
            # This sees key presses from every tab, so only act while the calculator is showing.
            if self.nb.select() != str(calc_tab):
                return None
            if event.keysym in ("Return", "KP_Enter"):
                button_click("=")
            elif event.keysym == "BackSpace":
                button_click("⌫")
            elif event.keysym.lower() == "c":
                button_click("C")
            elif event.char and event.char in "0123456789.+-*/%()":
                button_click(event.char)
            return "break"

        def on_tab_changed(event):
            # Start fresh each time the calculator tab is opened.
            if self.nb.select() == str(calc_tab):
                self.current_input = ""
                self.last_result = None
                update_display()
                self.calc_display.focus_set()

        self.nb.bind('<<NotebookTabChanged>>', on_tab_changed, add='+')
        calc_tab.bind_all("<Key>", key_press)
        self.calc_display.bind("<Button-1>", lambda e: self.calc_display.focus_set())

        style = ttk.Style()
        style.configure(
            "Calc.TButton",
            font=("Inter", 14, "bold"),
            padding=(6, 8),
            relief="raised",
            background="#f0f0f0"
        )
        style.map("Calc.TButton",
                  background=[("active", "#d0d0d0")],
                  foreground=[("disabled", "#888")])

        buttons = [
            ('√', 'CE', 'C', '⌫'),
            ('%', 'x²', 'x³', '÷'),
            ('7', '8', '9', '×'),
            ('4', '5', '6', '-'),
            ('1', '2', '3', '+'),
            ('+/-', '0', '.', '=')
        ]

        button_frame = ttk.Frame(center_frame)
        button_frame.pack(padx=10, pady=(5, 10))
        for r, row in enumerate(buttons):
            for c, char in enumerate(row):
                cmd_char = symbol_map.get(char, char)
                btn = ttk.Button(button_frame, text=char,
                                 command=lambda ch=cmd_char: button_click(ch),
                                 takefocus=False,
                                 style="Calc.TButton")
                btn.grid(row=r, column=c, padx=4, pady=4, sticky="nsew")
        for i in range(4):
            button_frame.columnconfigure(i, weight=1)
        for i in range(len(buttons)):
            button_frame.rowconfigure(i, weight=1)

        update_display()
        return calc_tab

if __name__ == '__main__':
    app = HalachicConverterApp()
    app.mainloop()