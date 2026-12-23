"""Halachic Converter: everything except the window.

Data tables, calculations, number formatting, Hebrew names, the silver price and
exchange-rate downloads, saved settings and history, and the workings of the
calculator. Nothing here draws on the screen, so all of it can be tested on its own.
The window is in halachic_converter.py.

The Android app (a separate project) keeps a copy of the same functions, laid out the
same way, in its own halachic_core.py.
"""
import os
import json
import re
import ast
import math
import ssl
import logging
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

import requests
import certifi
import pytz
from requests.adapters import HTTPAdapter

os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

# ── Where the app keeps its files ─────────────────────────────────────────────
# %APPDATA%\JewishMeasurements holds config.json (currency, Hebrew switch and where the window
# was left: see load_config),
# silver_cache.json, fx_cache.json, calc_history.json and app.log.
# Don't rename it: it holds the user's saved settings and history.
APPDIR = Path(os.getenv('APPDATA', os.getcwd())) / 'JewishMeasurements'
CACHE_FILE = CONFIG_FILE = HISTORY_FILE = FX_CACHE_FILE = None

def set_data_dir(path):
    """Keep the saved files in this folder (created if missing). The tests use a temporary one."""
    global CACHE_FILE, CONFIG_FILE, HISTORY_FILE, FX_CACHE_FILE
    os.makedirs(path, exist_ok=True)
    CACHE_FILE = os.path.join(path, 'silver_cache.json')
    CONFIG_FILE = os.path.join(path, 'config.json')
    HISTORY_FILE = os.path.join(path, 'calc_history.json')  # calculator history, kept between runs
    FX_CACHE_FILE = os.path.join(path, 'fx_cache.json')

set_data_dir(APPDIR)

HISTORY_MAX = 50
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
# The two main opinions are always shown; "All opinions" adds the rest (smallest first).
MAIN_OPINIONS = ["R' Chaim Noeh", "Chazon Ish"]
hierarchy = MAIN_OPINIONS + sorted(
    [k for k in etzba_shittos if k not in MAIN_OPINIONS],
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
        # US measures only, so no "(US)" on them: the UK ones were taken away
        'fl oz': 29.5735295625, 'pt': 473.176473, 'qt': 946.352946, 'gal': 3785.411784
    },
    'Area': {
        'cm²': 1, 'm²': 10000, 'ha': 100000000,
        'in²': 6.4516, 'ft²': 929.0304, 'yd²': 8361.2736, 'acre': 40468564.224
    },
    'Weight': {
        'g': 1, 'kg': 1000, 'metric tonne': 1000000,
        'oz': 28.349523125, 'lb': 453.59237,
        'ton': 907184.74   # US ton (2,000 lb), as in the Weight tab's Imperial results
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

# === Silver price (fragile: change with care; it also has to work through internet filters) ===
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

# Making the adapter above reads every certificate Windows trusts, which takes about
# 0.7 s. So it is attached just before the first download, on the download thread,
# instead of while the window is opening. Every download goes through here first.
_secure_lock = threading.Lock()
_secure_ready = False

def _use_windows_certificates():
    global _secure_ready
    with _secure_lock:
        if not _secure_ready:
            _price_session.mount("https://", _TrustWindowsCertsAdapter())
            _secure_ready = True

# Only one thread may fetch prices / touch the cache file at a time
# (the start-up prefetch and a Coins calculation could otherwise overlap).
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
    _use_windows_certificates()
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

# === Shekel (ILS) ===
# BullionVault has no ILS price, so the USD silver price is converted with the daily
# exchange rate: the European Central Bank's rate from Frankfurter, or open.er-api.com
# if that fails. The rates are saved in their own file and kept for 12 hours (they
# only change once a day). fetch_silver_price itself is not changed.
FX_MAX_AGE = timedelta(hours=12)
FX_SOURCES = [
    ('Frankfurter (ECB)', 'https://api.frankfurter.app/latest?from=USD&to=ILS,GBP,EUR'),
    ('open.er-api.com', 'https://open.er-api.com/v6/latest/USD'),
]
_fx_lock = threading.Lock()

def fetch_exchange_rates():
    """Returns (rates, timestamp, fresh): rates is {'ILS': .., 'GBP': .., 'EUR': ..} per
    1 USD. fresh is False when the download failed and saved rates are used.
    Returns (None, None, False) if there are no rates at all."""
    with _fx_lock:
        now = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
        cache = {}
        try:
            with open(FX_CACHE_FILE, 'r') as f:
                cache = json.load(f)
        except (OSError, ValueError):
            pass
        ts = None
        try:
            ts = datetime.fromisoformat(cache['timestamp'])
        except (KeyError, TypeError, ValueError):
            pass
        rates = cache.get('per_usd')
        if ts and rates and now - ts < FX_MAX_AGE:
            logging.info(f"Exchange rate: using saved rates from {ts:%d/%m %H:%M} UTC (ILS {rates['ILS']})")
            return rates, ts, True

        _use_windows_certificates()
        for name, url in FX_SOURCES:
            try:
                response = _price_session.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=10)
                response.raise_for_status()
                downloaded = response.json()['rates']
                new_rates = {cur: float(downloaded[cur]) for cur in ('ILS', 'GBP', 'EUR')}
                logging.info(f"Exchange rate: downloaded from {name}: 1 USD = {new_rates['ILS']} ILS")
                try:
                    with open(FX_CACHE_FILE, 'w') as f:
                        json.dump({'per_usd': new_rates, 'timestamp': now.isoformat(), 'source': name}, f)
                except OSError:
                    logging.warning("Failed to write exchange rate cache.")
                return new_rates, now, True
            except Exception as e:
                logging.warning(f"Exchange rate: {name} failed: {e}")

        if rates:
            logging.warning(f"Exchange rate: downloads failed, using saved rates from {ts}")
            return rates, ts, False
        return None, None, False

def fetch_silver_price_ils():
    """The silver price in shekels: (price_per_oz, timestamp, price_currency, rate_fresh).
    Like fetch_silver_price, price_currency says what the price is really in: if there
    is no exchange rate at all, the USD (or GBP) price is returned unconverted."""
    price, ts, price_currency = fetch_silver_price('USD')
    if price is None:
        return None, None, None, True
    rates, _, rate_fresh = fetch_exchange_rates()
    if not rates:
        return price, ts, price_currency, True
    ils_per_unit = rates['ILS'] if price_currency == 'USD' else rates['ILS'] / rates[price_currency]
    return price * ils_per_unit, ts, 'ILS', rate_fresh

def prefetch_prices():
    """Run on a background thread at start-up, so the first Coins result is quick."""
    for currency in ['USD', 'EUR', 'GBP']:
        fetch_silver_price(currency)
    fetch_exchange_rates()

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
        return _imperial_volume(ml / 29.5735295625, fl_oz_per_pint=16, system='US')

def _imperial_volume(fl_oz, fl_oz_per_pint, system):
    """Pick the US unit that reads best (fl oz, pt, qt or gal)."""
    pints = fl_oz / fl_oz_per_pint
    if pints < 1:
        value, unit = fl_oz, 'fl oz'
    elif pints < 2:
        value, unit = pints, 'pt'
    elif pints < 8:
        value, unit = pints / 2, 'qt'
    else:
        value, unit = pints / 8, 'gal'
    return format_measure(value, unit)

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
        return format_measure(oz / 32000, 'ton')   # US ton (2,000 lb)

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

# === Hebrew names of the halachic units ===
# Shown instead of the English names when the "Hebrew" switch is on. The code always
# works with the English names; only what is displayed changes.
HEBREW_NAMES = {
    # Coins
    'Perutah': 'פרוטה', 'Issar': 'איסר', 'Pundyon': 'פונדיון', 'Gerah': 'גרה', 'Meoh': 'מעה',
    'Dinnar/Zuz': 'דינר/זוז', 'Shekel': 'שקל', 'Selah': 'סלע', 'Dinnar Zohov': 'דינר זהב',
    'Moneh': 'מנה', 'Moneh Shel Kodesh': 'מנה של קדש', 'Kikar': 'ככר', 'Kikar Shel Kodesh': 'ככר של קדש',
    # Length
    'Etzba': 'אצבע', 'Tefach': 'טפח', 'Tefach Shoichek': 'טפח שוחק', 'Zeres': 'זרת', 'Amah': 'אמה',
    'Amah Shoichek': 'אמה שוחק', 'Kaneh': 'קנה', 'Ris': 'ריס', 'Mil': 'מיל', 'Parsa': 'פרסה',
    # Volume
    'Kurtuv': 'קורטוב', 'Meshuroh': 'משורה', 'Beitzoh': 'ביצה', 'Reviis': 'רביעית', 'Log': 'לוג',
    'Kav': 'קב', 'Omer/Isaron': 'עומר/עשרון', 'Hin': 'הין', 'Seoh/Grav': 'סאה/גרב',
    'Eifoh/Bas': 'איפה/בת', 'Lesech': 'לתך', 'Cur/Chomer': 'כור/חומר',
    # Area
    'Amah²': 'אמה רבוע', 'Beis Rova': 'בית רובע', 'Beis Kav': 'בית קב', 'Beis Seoh': 'בית סאה',
    'Beis Seasayim': 'בית סאתים', 'Beis Lesech': 'בית לתך', 'Beis Cur': 'בית כור',
    # Weight (Dinnar/Zuz, Moneh and Kikar are above)
    'Tartimar': 'תרתימר', 'Kanter': 'קנתר',
    # Opinions (shittos)
    "Rambam - R' Beinish": 'רמב"ם - ר\' בייניש', "R' Chaim Noeh": "ר' חיים נאה", 'Igros Moishe': 'אגרות משה',
    'Noda Beyehuda': 'נודע ביהודה', 'Chazon Ish': 'חזון איש', 'Chasam Sofer': 'חתם סופר',
    'Rashi': 'רש"י', 'Rif': 'רי"ף', 'Accepted Shiur': 'שיעור מקובל',
}
ENGLISH_NAMES = {hebrew: english for english, hebrew in HEBREW_NAMES.items()}

# A Hebrew name, possibly several words, which may contain ' or ":
# "פרוטה", "מנה של קדש", "דינר/זוז", "רמב"ם - ר' בייניש"
HEBREW_RE = re.compile(r'''[א-ת][א-ת'"]*(?:(?: - | |/)[א-ת][א-ת'"]*)*''')

# === Tab definitions ===
# Every halachic measurement tab is built from one of these entries, so adding a
# unit or opinion only means editing the data tables above.
MEASURE_TABS = {
    'coins':  dict(title="Coins",  unit_label="Coin:", units=coin_units, opinions=list(perutah_weights),
                   default_unit='Perutah', default_opinion='Accepted Shiur', convert=convert_perutah, priced=True),
    # default_opinion is only for tabs with an Opinion menu.
    # multi=True: no Opinion menu; the main opinions (main=..., default MAIN_OPINIONS) are shown
    # together, with an "All opinions" switch when there are more than the main ones
    'length': dict(title="Length", unit_label="Unit:", units=unit_conversion, opinions=hierarchy,
                   default_unit='Etzba', convert=convert_length, multi=True),
    'volume': dict(title="Volume", unit_label="Unit:", units=volume_unit_factors, opinions=hierarchy,
                   default_unit='Kurtuv', convert=convert_volume, multi=True),
    'area':   dict(title="Area",   unit_label="Unit:", units=area_unit_factors, opinions=hierarchy,
                   default_unit='Beis Rova', convert=convert_area, multi=True),
    'weight': dict(title="Weight", unit_label="Unit:", units=weight_unit_factors, opinions=list(weight_shittos),
                   default_unit='Dinnar/Zuz', convert=convert_weight,
                   multi=True, main=list(weight_shittos)),  # all three opinions shown together
}

# Converter tab: halachic units, modern units and opinion values for each category.
CONVERTER_CATEGORIES = {
    'Length': dict(halachic=unit_conversion, modern=modern_units['Length'], shittos=etzba_shittos),
    'Volume': dict(halachic=volume_unit_factors, modern=modern_units['Volume'], shittos=volume_shittos),
    'Area':   dict(halachic=area_unit_factors, modern=modern_units['Area'], shittos=etzba_shittos),
    'Weight': dict(halachic=weight_unit_factors, modern=modern_units['Weight'], shittos=weight_shittos),
}

CURRENCIES = ['GBP', 'USD', 'EUR', 'ILS']
CURRENCY_SYMBOLS = {'USD': '$', 'EUR': '€', 'GBP': '£', 'ILS': '₪'}

# Result numbers are wrapped in these markers so the result boxes can make them
# clickable (copy / send to calculator). The window removes the markers.
NUM_START, NUM_END = '\x01', '\x02'
_NUMBER_RE = re.compile(r'\d[\d,]*(?:\.\d+)?')

def mark_numbers(text):
    """Mark every number in a result string as clickable. 'less than ...' isn't a real value, so it is left alone."""
    if 'less than' in text:
        return text
    return _NUMBER_RE.sub(lambda m: f"{NUM_START}{m.group(0)}{NUM_END}", text)

def format_price_time(ts):
    """Show a price timestamp in UK time, e.g. '29/11/2026 14:05:00 GMT'."""
    if not ts:
        return 'unknown'
    bst_tz = pytz.timezone('Europe/London')
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(bst_tz).strftime("%d/%m/%Y %H:%M:%S %Z")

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

# === What the result boxes show ===
# Each returns the text with Hebrew names (when hebrew is True) in normal order and the
# numbers marked by mark_numbers, plus a short summary for the "Previous" line.

def unit_name(english, hebrew):
    """A unit's or opinion's name: Hebrew while the Hebrew switch is on (modern units stay)."""
    return HEBREW_NAMES.get(english, english) if hebrew else english

def measure_text(spec, amount, unit, opinion, imperial, all_opinions, hebrew):
    """(result text, short summary for the 'Previous' line) of a measure tab.
    opinion is None on tabs that show several opinions together."""
    name = lambda english: unit_name(english, hebrew)
    query = f"{format_number(amount, is_query=True)} {name(unit)}"
    convert = spec['convert']
    if opinion is None:
        # Main opinions together (or all of them), one line each
        opinions = spec['opinions'] if all_opinions else spec.get('main', MAIN_OPINIONS)
        lines = [f"{query} according to:"]
        for each in opinions:
            result = mark_numbers(convert(amount, unit, each, imperial))
            lines.append(f"{name(each)}: {result}")
        return "\n".join(lines), query
    result = mark_numbers(convert(amount, unit, opinion, imperial))
    return f"{query} according to {name(opinion)}:\n {result}", f"{query} ({name(opinion)})"

def equivalences_text(units, amount, unit, hebrew):
    """The list under the result: the amount in every other unit of the tab."""
    name = lambda english: unit_name(english, hebrew)
    return "\n".join(
        f"{format_number(amount, is_query=True)} {name(unit)} = "
        f"{mark_numbers(format_number(amount * float(units[unit]) / float(units[other])))} {name(other)}"
        for other in units if other != unit
    )

def coin_parts(amount, coin, opinion, imperial, hebrew):
    """The parts of the Coins result that don't need the price:
    (query, weight text, grams of silver, summary for the 'Previous' line)."""
    weight_result = mark_numbers(convert_perutah(amount, coin, opinion, imperial))
    grams = amount * coin_units[coin] * perutah_weights[opinion]
    query = f"{format_number(amount, is_query=True)} × {unit_name(coin, hebrew)}"
    return query, weight_result, grams, f"{query} ({unit_name(opinion, hebrew)})"

def coin_text(query, opinion, weight_result, value_str, timestamp_str, note, hebrew):
    """The Coins result: the value first (the main answer), then the weight, then when the
    price was checked (the window shows that line in grey) and any note."""
    text = (f"{query} according to {unit_name(opinion, hebrew)}:\n"
            f"Current Value: {value_str}\n"
            f"Weight: {weight_result}\n"
            f"Checked: {timestamp_str}")
    if note:
        text += "\n" + note
    return text

def coin_value(grams, price_per_oz, ts, price_currency, currency, rate_fresh=True):
    """(value text, time checked, note) once the price lookup has finished.
    The note is one short line, so it fits in the box (details are in app.log)."""
    if price_per_oz is None:
        return "No price found", format_price_time(ts), ""
    value = grams * price_per_oz / TROY_OUNCE_IN_GRAMS
    value_str = mark_numbers(format_money(value, CURRENCY_SYMBOLS[price_currency]))
    age = datetime.now(timezone.utc).replace(tzinfo=None) - ts.replace(tzinfo=None)
    stale = age > timedelta(minutes=10)
    if stale and price_currency != currency:
        note = f"Offline: last saved {price_currency} price"
    elif stale and not rate_fresh:
        note = "Offline: last saved price and rate"
    elif stale:
        note = "Offline: last saved price"
    elif not rate_fresh:
        note = "Offline: last saved exchange rate"
    elif price_currency != currency:
        note = f"No {currency} price: shown in {price_currency}"
    else:
        note = ""
    return value_str, format_price_time(ts), note

def converter_units(category):
    """The units in the Converter's From and To lists: halachic first, then modern."""
    data = CONVERTER_CATEGORIES[category]
    return list(data['halachic']) + list(data['modern'])

def converter_text(cat, amount, from_unit, to_unit, hebrew):
    """(result text, summary for the 'Previous' line) of the Converter, or None."""
    if cat not in CONVERTER_CATEGORIES:
        return None
    name = lambda english: unit_name(english, hebrew)
    data = CONVERTER_CATEGORIES[cat]
    halachic_units_dict = data['halachic']
    modern_dict = data['modern']
    shittos_dict = data['shittos']

    from_is_halachic = from_unit in halachic_units_dict
    to_is_halachic = to_unit in halachic_units_dict
    from_is_modern = from_unit in modern_dict
    to_is_modern = to_unit in modern_dict

    query = f"{format_number(amount, is_query=True)} {name(from_unit)}"
    if from_is_halachic != to_is_halachic:  # halachic <-> modern depends on the opinion
        results = [f"{query} according to:"]
    else:
        results = [f"{query} is:"]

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
            results.append(f"{name(shitto_name)}: {mark_numbers(format_measure(result, to_unit))}")
    elif from_is_modern and to_is_halachic:
        for shitto_name, shitto_value in shittos_dict.items():
            if cat == 'Area':
                cm2 = amount * modern_dict[from_unit]
                amah2 = cm2 / ((shitto_value * 24) ** 2)
                beis_rova = amah2 / float(Fraction(625, 6))
                result = beis_rova / float(halachic_units_dict[to_unit])
            else:
                result = (amount * modern_dict[from_unit]) / (halachic_units_dict[to_unit] * shitto_value)
            results.append(f"{name(shitto_name)}: {mark_numbers(format_number(result))} {name(to_unit)}")
    elif from_is_halachic and to_is_halachic:
        result = (amount * float(halachic_units_dict[from_unit])) / float(halachic_units_dict[to_unit])
        results.append(f"{mark_numbers(format_number(result))} {name(to_unit)}")
    else:
        result = (amount * modern_dict[from_unit]) / modern_dict[to_unit]
        results.append(mark_numbers(format_measure(result, to_unit)))
    summary = f"{format_number(amount, is_query=True)} {name(from_unit)} → {name(to_unit)}"
    return "\n".join(results), summary

# === Amount boxes ===
_AMOUNT_RE = re.compile(r"\d{0,8}(\.\d{0,8})?")

def valid_amount(text):
    """What an Amount box accepts: up to 8 digits, a point and 8 decimals (or nothing)."""
    return text == "" or bool(_AMOUNT_RE.fullmatch(text))

def read_amount(text):
    """The amount as a float, or None if it isn't a usable number yet
    (empty, just '.', or too large). Results update while typing, so no message."""
    try:
        amount = float(text)
    except (ValueError, TypeError):
        return None
    if abs(amount) > 1e12:
        return None
    return amount

def clipboard_number(text):
    """The number in copied text (commas removed), or None if it holds something else."""
    if not isinstance(text, str):
        return None
    text = text.strip().replace(',', '')
    return text if re.fullmatch(r'-?\d+(\.\d+)?(e[+-]?\d+)?', text) else None

def amount_from_paste(number):
    """What pasting a number puts in an Amount box, or None if it can't go there
    (negative, or too big). Too many decimals are rounded to the 8 the box allows."""
    text = number
    if not valid_amount(text) and not text.startswith('-'):
        try:
            text = f"{float(text):.8f}".rstrip('0').rstrip('.')
        except ValueError:
            text = ""
    if text and valid_amount(text):
        return text
    return None

# === Saved settings and calculator history ===
# config.json holds the currency and the Hebrew switch, and where the window was left: the open
# tab and each tab's choices (unit, opinion, Imperial and All opinions, the Converter's category
# and units), so the app opens there again. Amounts aren't kept: every tab opens with 1.
TAB_TITLES = [spec['title'] for spec in MEASURE_TABS.values()] + ['Converter', 'Calculator']
CONVERTER_DEFAULTS = {'category': 'Length', 'from': 'Etzba', 'to': 'cm'}

def _choice(value, allowed, default):
    """A saved choice if it is still one of the allowed ones, otherwise the default.
    (A damaged or older file may hold anything, even a list.)"""
    return value if isinstance(value, str) and value in allowed else default

def load_config():
    """The saved settings, with the default for anything missing or damaged:
    {'currency', 'hebrew', 'tab', 'measure': {tab title: {'unit', 'opinion', 'imperial',
    'all_opinions'}}, 'converter': {'category', 'from', 'to'}}"""
    try:
        with open(CONFIG_FILE, 'r') as f:
            config = json.load(f)
    except (OSError, ValueError):   # no file yet, or a damaged one
        config = {}
    if not isinstance(config, dict):
        config = {}

    def part(container, key):
        value = container.get(key)
        return value if isinstance(value, dict) else {}

    measure = {}
    for spec in MEASURE_TABS.values():
        saved = part(part(config, 'measure'), spec['title'])
        measure[spec['title']] = {
            'unit': _choice(saved.get('unit'), spec['units'], spec['default_unit']),
            # Only Coins has an Opinion menu; the other tabs show several opinions together
            'opinion': (_choice(saved.get('opinion'), spec['opinions'], spec['default_opinion'])
                        if 'default_opinion' in spec else None),
            'imperial': saved.get('imperial') is True,
            'all_opinions': saved.get('all_opinions') is True,
        }

    saved = part(config, 'converter')
    category = _choice(saved.get('category'), CONVERTER_CATEGORIES, CONVERTER_DEFAULTS['category'])
    units = converter_units(category)
    if category == CONVERTER_DEFAULTS['category']:
        default_from, default_to = CONVERTER_DEFAULTS['from'], CONVERTER_DEFAULTS['to']
    else:
        default_from, default_to = units[0], units[1]   # as when the category is changed
    converter = {'category': category,
                 'from': _choice(saved.get('from'), units, default_from),
                 'to': _choice(saved.get('to'), units, default_to)}

    return {'currency': _choice(config.get('currency'), CURRENCIES, 'GBP'),
            'hebrew': config.get('hebrew') is True,
            'tab': _choice(config.get('tab'), TAB_TITLES, TAB_TITLES[0]),
            'measure': measure,
            'converter': converter}

def save_config(config):
    """Save the settings: a dict like the one load_config returns."""
    try:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(config, f)
    except OSError:
        logging.warning("Failed to save config file.")

def load_history():
    try:
        with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
            history = json.load(f)
        return [(str(sum_), str(answer)) for sum_, answer in history][:HISTORY_MAX]
    except (OSError, ValueError, TypeError):
        return []

def save_history(history):
    try:
        with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
            json.dump(history, f, ensure_ascii=False)
    except OSError:
        logging.warning("Failed to save calculator history.")

# === Calculator ===
CALC_MAX_DIGITS = 15     # longest single number you can type
CALC_MAX_INPUT = 31      # longest whole expression: two 15-digit numbers and a sign
CALC_MAX_RESULT = 1e100  # bigger answers show "Result too large"
CALC_SCI_FROM = 1e12     # answers this big are shown in short form: 1.23456789e+30
CALC_DISPLAY = {'*': '×', '/': '÷'}
CALC_SYMBOLS = {'×': '*', '÷': '/'}

def safe_eval(expression):
    """Work out a sum safely: only numbers, + - × ÷ and a few functions are allowed.
    Returns the answer, or an error message."""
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
                if abs(node.value) > CALC_MAX_RESULT:
                    raise ValueError("Number too large")
        result = eval(compile(parsed, '<string>', 'eval'),
                      {"__builtins__": None},
                      {"sqrt": math.sqrt, "abs": abs})
        if isinstance(result, (int, float)) and abs(result) > CALC_MAX_RESULT:
            raise ValueError("Result too large")
        return result
    except ValueError as e:
        return str(e)
    except Exception:
        return "Invalid expression"

def format_calc_number(num):
    """Calculator display format: up to 12 significant digits, no trailing
    zeros after the decimal point (170700.0 -> '170700', 0.1+0.2 -> '0.3')."""
    if abs(num) >= CALC_SCI_FROM or 0 < abs(num) < 1e-10:
        # Short form, up to 9 decimals: 1.23456789e+30 means 1.23456789 × 10^30,
        # 1e-11 means 1 × 10^-11
        mantissa, exponent = f"{float(num):.9e}".split('e')
        if '.' in mantissa:
            mantissa = mantissa.rstrip('0').rstrip('.')
        return f"{mantissa}e{exponent[0]}{int(exponent[1:])}"
    if not isinstance(num, float):
        return str(num)
    if num == 0:
        return "0"
    decimals = max(0, 11 - math.floor(math.log10(abs(num))))
    text = f"{num:.{decimals}f}"
    if '.' in text:  # only strip zeros after a decimal point, never from whole numbers
        text = text.rstrip('0').rstrip('.')
    return text

def last_operation(sum_text):
    """The final + - × ÷ step of a sum, to repeat it: '5+3' -> '+3', '2*(1+4)' -> '*(1+4)'."""
    try:
        body = ast.parse(sum_text, mode='eval').body
    except SyntaxError:
        return None
    symbols = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Div: '/'}
    if not isinstance(body, ast.BinOp) or type(body.op) not in symbols:
        return None
    right = ast.get_source_segment(sum_text, body.right)
    if not isinstance(body.right, ast.Constant):
        right = f"({right})"
    return symbols[type(body.op)] + right

def percent_expression(sum_text):
    """% the way most calculators do it: 50+10% = 50 + 10% of 50 = 55,
    50*10% = 5, and a number on its own: 10% = 0.1."""
    try:
        body = ast.parse(sum_text, mode='eval').body
    except SyntaxError:
        return f"({sum_text})/100"
    symbols = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Div: '/'}
    if not isinstance(body, ast.BinOp) or type(body.op) not in symbols:
        return f"({sum_text})/100"
    left = ast.get_source_segment(sum_text, body.left)
    right = ast.get_source_segment(sum_text, body.right)
    sign = symbols[type(body.op)]
    if sign in '+-':
        return f"({left}){sign}({left})*({right})/100"
    return f"({left}){sign}(({right})/100)"

# Keys that act on the whole current input (% is worked out by percent_expression)
SINGLE_INPUT_OPS = {
    "√": "sqrt({})",
    "x²": "({})**2",
    "x³": "({})**3",
    "+/-": "-({})",
}
# How each one is written in the history ("+/-" isn't worth saving)
SINGLE_INPUT_HISTORY = {"√": "√({})", "x²": "({})²", "x³": "({})³", "%": "{}%"}

CALC_KEYS = [
    ('√', 'CE', 'C', '⌫'),
    ('%', 'x²', 'x³', '÷'),
    ('7', '8', '9', '×'),
    ('4', '5', '6', '-'),
    ('1', '2', '3', '+'),
    ('+/-', '0', '.', '='),
]

class Calculator:
    """The calculator's state. press() is a key (× and ÷ as * and /), paste() a pasted
    number. The window shows display_input() and result_text() after each one."""

    def __init__(self, history=None, on_history_change=None):
        self.current_input = ""
        self.last_result = None      # an error message, or None
        self.repeat = None           # e.g. "+3": what "=" pressed again adds on
        self.answer_shown = False    # True while an answer is showing: a digit then starts a new number
        self.history = history if history is not None else []   # (sum, answer), newest first
        self.on_history_change = on_history_change

    def display_input(self):
        return "".join(CALC_DISPLAY.get(c, c) for c in self.current_input) or "0"

    def result_text(self):
        if isinstance(self.last_result, (int, float)):
            return format_calc_number(self.last_result)
        return self.last_result or ""  # an error message, or nothing

    def _add_to_history(self, sum_text, answer):
        """Newest first. sum_text is saved with the display symbols (× ÷)."""
        sum_text = "".join(CALC_DISPLAY.get(c, c) for c in sum_text)
        if sum_text == answer:
            return  # e.g. pressing = on a plain number
        self.history.insert(0, (sum_text, answer))
        del self.history[HISTORY_MAX:]
        if self.on_history_change:
            self.on_history_change()

    def _evaluate(self):
        """'=': work out the sum and carry the answer on as the new input.
        Pressed again straight away, it repeats the last step on the answer."""
        if not self.current_input:
            return
        if self.current_input[-1] in "+-*/%":
            self.current_input = self.current_input[:-1]
        sum_text = self.current_input
        if self.repeat:
            sum_text += self.repeat
        self.last_result = safe_eval(sum_text)
        if isinstance(self.last_result, (int, float)):
            self.repeat = self.repeat or last_operation(sum_text)
            self.current_input = format_calc_number(self.last_result)
            self.last_result = None
            self.answer_shown = True
            self._add_to_history(sum_text, self.current_input)

    def press(self, value):
        if value != "=":
            self.repeat = None  # only "=" straight after "=" repeats
        answer_shown, self.answer_shown = self.answer_shown, False
        if value == "=":
            self._evaluate()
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
        elif value in SINGLE_INPUT_OPS or value == "%":
            if self.current_input:
                if value == "%":
                    expression = percent_expression(self.current_input.rstrip("+-*/"))
                else:
                    expression = SINGLE_INPUT_OPS[value].format(self.current_input)
                res = safe_eval(expression)
                if isinstance(res, (int, float)):
                    sum_text = self.current_input
                    self.current_input = format_calc_number(res)
                    self.last_result = None
                    self.answer_shown = True
                    if value in SINGLE_INPUT_HISTORY:
                        self._add_to_history(SINGLE_INPUT_HISTORY[value].format(sum_text), self.current_input)
                else:
                    self.last_result = res  # show the error message
        else:
            if answer_shown and value in "0123456789.(":
                self.current_input = ""  # typing after an answer starts a new number
            if len(self.current_input) >= CALC_MAX_INPUT:
                self.last_result = "Sum too long"
                return
            if value in "0123456789.":
                last_number = re.split(r'[+\-*/()]', self.current_input)[-1]
                if sum(ch.isdigit() for ch in last_number) >= CALC_MAX_DIGITS and value != ".":
                    self.last_result = f"Max {CALC_MAX_DIGITS} digits in a number"
                    return
                if value == "." and '.' in last_number:
                    return
            if value in "*/%" and not self.current_input:
                return  # nothing to multiply, divide or take a percentage of
            if value in "+-*/%" and self.current_input and self.current_input[-1] in "+-*/%":
                self.current_input = self.current_input[:-1]
            self.current_input += value
            self.last_result = None

    def paste(self, number):
        """Paste a number: added after an operator, otherwise it replaces what is there."""
        self.repeat = None
        if self.current_input and self.current_input[-1] not in "+-*/(%":
            self.current_input = ""
        if len(self.current_input) + len(number) > CALC_MAX_INPUT:
            self.last_result = "Sum too long"
        else:
            self.current_input += number
            self.last_result = None

    def open(self, incoming=None):
        """The Calculator tab was opened: start fresh, or with a number sent from another
        tab. A number sent in works like an answer: a digit starts a new number and an
        operator carries it on, whatever was done in the calculator before."""
        self.current_input = incoming or ""
        self.last_result = None
        self.repeat = None
        self.answer_shown = bool(incoming)

    def use_history(self, index):
        """A history line was clicked: its answer comes back, and works like a new answer
        (so "=" straight after it doesn't repeat a step from an earlier sum)."""
        self.current_input = self.history[index][1]
        self.last_result = None
        self.repeat = None
        self.answer_shown = True

    def clear_history(self):
        self.history.clear()
        if self.on_history_change:
            self.on_history_change()
