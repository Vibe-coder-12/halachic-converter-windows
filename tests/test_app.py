"""Full test of the Halachic Converter (about 16,750 checks).

Run from the project folder:   python tests/test_app.py

- Uses a temporary data folder, so your real settings, history and price cache are
  never touched, and fakes every download, so it never uses the internet.
- Compares every calculation with Version 1 (tests/version_1.py).
- Opens app windows briefly while it runs; takes a few minutes.
"""
import importlib.util, os, sys, json, time, re, threading, tempfile, traceback
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
APP = os.path.join(PROJECT, "halachic_converter.py")
CORE = os.path.join(PROJECT, "halachic_core.py")
sys.path.insert(0, PROJECT)   # so the window can import halachic_core
V1_FILE = os.path.join(HERE, "version_1.py")

# Temporary data folder: the app reads APPDATA when it is loaded
DATA = tempfile.mkdtemp(prefix="halachic_test_")
os.environ['APPDATA'] = DATA

def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

hc = load(APP, "hc")
core = hc.core   # calculations, prices and saved files (halachic_core.py)
v1 = load(V1_FILE, "v1")
TMP = tempfile.mkdtemp(dir=DATA)
core.set_data_dir(TMP)
core.prefetch_prices = lambda: None

def no_network(*a, **k):
    raise AssertionError("a test tried to use the network")
core._price_session.get = no_network

results = {}   # section -> [passed, failures list]
def check(section, cond, what):
    r = results.setdefault(section, [0, []])
    if cond: r[0] += 1
    else: r[1].append(what)

NOW = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

# ─── 1. Calculations identical to Version 1 (every unit, opinion, Imperial, many amounts) ───
S = "1 Calculations vs Version 1"
amounts = [0, 1e-8, 0.001, 0.25, 0.5, 1, 2, 3, 7.25, 10, 99.99, 100, 1234.5678, 99999.999, 12345678, 99999999]
for fname, units, opinions in (("convert_length", core.unit_conversion, core.etzba_shittos),
                               ("convert_area", core.area_unit_factors, core.etzba_shittos),
                               ("convert_volume", core.volume_unit_factors, core.volume_shittos),
                               ("convert_weight", core.weight_unit_factors, core.weight_shittos),
                               ("convert_perutah", core.coin_units, core.perutah_weights)):
    for unit in units:
        for op in opinions:
            for imp in (False, True):
                for a in amounts:
                    new, old = getattr(core, fname)(a, unit, op, imp), getattr(v1, fname)(a, unit, op, imp)
                    if fname == "convert_volume" and imp:
                        old = old.split('\n')[0].replace(' (US)', '')   # Version 1 also had a UK line, since taken away
                    old = old.replace('US ton', 'ton')   # US measures are now shown without "US"
                    check(S, new == old, f"{fname}({a}, {unit}, {op}, {imp}): {new!r} vs v1 {old!r}")
for table in ("etzba_shittos", "volume_shittos", "perutah_weights", "weight_shittos", "unit_conversion",
              "volume_unit_factors", "weight_unit_factors", "coin_units", "area_unit_factors"):
    check(S, getattr(core, table) == getattr(v1, table), f"data table {table} differs from Version 1")

# ─── 2. Facts from the halachic system (consistency of the tables) ───
S = "2 Consistency of the tables"
for op, grams in core.perutah_weights.items():
    check(S, abs(core.weight_shittos[op] - grams * core.coin_units['Dinnar/Zuz']) < 1e-9, f"weight {op} != perutah x 192")
check(S, set(core.weight_shittos) == set(core.perutah_weights), "weight and coin opinions differ")
check(S, core.unit_conversion['Etzba'] == 1 and core.coin_units['Perutah'] == 1, "base units are not 1")
for op, cm in core.etzba_shittos.items():   # reviis = 10.8 cubic etzbaos (CLAUDE.md); Log = 4 reviis
    if op in core.volume_shittos:
        expect = 4 * 10.8 * cm ** 3
        check(S, abs(core.volume_shittos[op] - expect) / expect < 0.01,
              f"{op}: Log {core.volume_shittos[op]} ml vs 4 x 10.8 x {cm}^3 = {expect:.1f}")
check(S, set(core.volume_shittos) == set(core.etzba_shittos), "volume and length opinions differ")
names_by_hebrew = {}
for en, he in core.HEBREW_NAMES.items():
    names_by_hebrew.setdefault(he, set()).add(en)
check(S, all(len(v) == 1 for v in names_by_hebrew.values()), f"one Hebrew name for two English names: {[v for v in names_by_hebrew.values() if len(v) > 1]}")
all_names = set(core.coin_units) | set(core.unit_conversion) | set(core.volume_unit_factors) | set(core.area_unit_factors) \
    | set(core.weight_unit_factors) | set(core.etzba_shittos) | set(core.perutah_weights)
check(S, all_names <= set(core.HEBREW_NAMES), f"no Hebrew for: {all_names - set(core.HEBREW_NAMES)}")
check(S, not (set(core.HEBREW_NAMES) - all_names), f"Hebrew for names not in the app: {set(core.HEBREW_NAMES) - all_names}")
for cat, data in core.CONVERTER_CATEGORIES.items():
    check(S, not (set(data['halachic']) & set(data['modern'])), f"{cat}: a unit is both halachic and modern")

# ─── 3. Number formatting ───
S = "3 Number formatting"
cases = [(core.format_measure, (2.4, 'cm'), "2.4 cm"), (core.format_measure, (2.0, 'cm'), "2 cm"),
         (core.format_measure, (0.125, 'cm'), "0.13 cm"), (core.format_measure, (1.2345, 'kg'), "1.235 kg"),
         (core.format_measure, (1.0005, 'kg'), "1.001 kg"), (core.format_measure, (2.675, 'cm'), "2.68 cm"),
         (core.format_measure, (1234567.891, 'm'), "1,234,567.89 m"),
         (core.format_money, (3.1, '£'), "£3.10"), (core.format_money, (0.005, '£'), "£0.01"),
         (core.format_money, (1234.5, '₪'), "₪1,234.50"), (core.format_money, (0, '$'), "$0.00")]
for f, args, want in cases:
    try: got = f(*args)
    except Exception as e: got = f"ERROR {e!r}"
    check(S, got == want, f"{f.__name__}{args} = {got!r}, expected {want!r}")
tiny = core.format_measure(1e-12, 'cm')
check(S, 'less than' in tiny, f"tiny value shows {tiny!r}")
small = core.format_measure(0.0004, 'cm')
check(S, small.startswith("0.0004"), f"0.0004 cm shows {small!r}")
for v in (1e-5, 0.003, 0.5, 1, 9.999, 1e6, 1e12):
    for u in ('cm', 'kg', 'ml'):
        out = core.format_measure(v, u)
        check(S, not re.search(r'nan|inf|e[+-]\d', out), f"format_measure({v},{u}) = {out!r}")
check(S, core.mark_numbers("less than 0.000000001 cm") == "less than 0.000000001 cm", "'less than' got marked as a number")

# ─── 4. Amount box rules ───
S = "4 Amount box"
app = hc.HalachicConverterApp(); app.update()
# The window opens fully on the screen, above the taskbar (it used to hang below it on 1366x768)
area = hc.screen_work_area()
if area:
    import ctypes
    from ctypes import wintypes
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(ctypes.windll.user32.GetParent(app.winfo_id()), ctypes.byref(rect))
    border = round(8 * app.scale)   # Windows' invisible resize border
    check(S, rect.top >= area[1] and rect.bottom - border <= area[3] and rect.left + border >= area[0]
          and rect.right - border <= area[2], f"window {(rect.left, rect.top, rect.right, rect.bottom)} not inside the screen {area}")
app.geometry("+40+20")
errors = []
app.report_callback_exception = lambda t, e, tb: errors.append("".join(traceback.format_exception(t, e, tb))[-600:])
def settle(s=0.3):
    t0 = time.time()
    while time.time() - t0 < s: app.update()
settle(0.8)
for text, ok in (("", True), ("0", True), ("12345678", True), ("123456789", False), (".5", True),
                 ("1.12345678", True), ("1.123456789", False), ("1.2.3", False), ("-1", False),
                 ("1e5", False), ("abc", False), (" 1", False)):
    check(S, app._validate_amount(text) == ok, f"validate {text!r} should be {ok}")
for text, want in (("", None), (".", None), ("1", 1.0), ("0.5", 0.5)):
    import tkinter as tk
    v = tk.StringVar(value=text)
    check(S, app._read_amount(v) == want, f"read_amount({text!r}) = {app._read_amount(v)} expected {want}")

# Opening a tab puts the cursor in its Amount box with the amount selected, so typing replaces it
for i in range(6):
    app.nb.select(i); settle(0.1)
    box = app._amount_entries[app.nb.select()]._entry
    check(S, str(app.focus_lastfor()) == str(box), f"tab {i}: cursor not in the Amount box ({app.focus_lastfor()})")
    check(S, box.selection_present() and box.index('sel.first') == 0 and box.index('sel.last') == len(box.get()),
          f"tab {i}: amount {box.get()!r} not selected")
app.nb.select(0); settle(0.1)
# CustomTkinter gives the focus to the bare window as it shows it (in mainloop, which these tests
# don't run): the window passes it on to the open tab's Amount box
app.measure_tabs['Coins'].equiv_text.focus_set(); settle(0.05)   # the cursor somewhere else first
check(S, str(app.focus_lastfor()) == str(app.measure_tabs['Coins'].equiv_text), "couldn't move the cursor away first")
app.focus(); settle(0.05)                     # what CustomTkinter calls
box = app._amount_entries[app.nb.select()]._entry
check(S, str(app.focus_lastfor()) == str(box), f"focus on the bare window not passed on ({app.focus_lastfor()})")

# ─── 5. Every tab, unit, opinion and switch ───
S = "5 Every screen combination"
fake_price = {'USD': 40.0, 'EUR': 37.0, 'GBP': 32.0}
core.fetch_silver_price = lambda cur: (fake_price[cur], NOW, cur)
core.fetch_exchange_rates = lambda: ({'ILS': 3.25, 'GBP': 0.8, 'EUR': 0.92}, NOW, True)
bad_words = re.compile(r'None|nan|inf\b|Traceback|Error|\{|\}')
def text_of(w):
    return w.get("1.0", "end-1c")
for title, tab in app.measure_tabs.items():
    spec = tab.spec
    opinions = [None] if tab.opinion is None else spec['opinions']
    currencies = core.CURRENCIES if spec.get('priced') else [None]
    for hebrew in (False, True):
        app.hebrew.set(hebrew)
        for unit in spec['units']:
            tab.unit.set(unit)
            for op in opinions:
                if op: tab.opinion.set(op)
                for imp in (False, True):
                    tab.imperial.set(imp)
                    for allop in (False, True):
                        tab.all_opinions.set(allop)
                        for cur in currencies:
                            if cur: app.currency_var.set(cur)
                            n0 = len(errors)
                            tab.recalc(now=True)
                            app.update_idletasks()
                            res, eq = text_of(tab.result_text), text_of(tab.equiv_text)
                            where = f"{title}/{unit}/{op}/imp={imp}/all={allop}/heb={hebrew}/{cur}"
                            check(S, len(errors) == n0, f"error at {where}")
                            check(S, res.strip() and not bad_words.search(res), f"result at {where}: {res!r}")
                            check(S, eq.count("\n") == len(spec['units']) - 2, f"list lines at {where}")
                            if cur:
                                sym = core.CURRENCY_SYMBOLS[cur]
                                check(S, f"Current Value: {sym}" in res, f"value not in {cur} at {where}: {res!r}")
app.hebrew.set(False)
for t in app.measure_tabs.values():
    t.imperial.set(False); t.all_opinions.set(False)
app.currency_var.set('GBP')
settle(0.5)

# Coin value maths: grams x price per oz / 31.1034768
C = app.measure_tabs['Coins']
C.unit.set('Dinnar/Zuz'); C.opinion.set('Accepted Shiur'); C.amount.set('10'); app.currency_var.set('USD')
C.recalc(now=True); settle(0.2)
want = core.format_money(10 * 192 * 0.025 * 40.0 / core.TROY_OUNCE_IN_GRAMS, '$')
check(S, f"Current Value: {want}" in text_of(C.result_text), f"coin value {text_of(C.result_text)!r}, expected {want}")
app.currency_var.set('ILS'); C.recalc(now=True); settle(0.2)
want = core.format_money(10 * 192 * 0.025 * 40.0 * 3.25 / core.TROY_OUNCE_IN_GRAMS, '₪')
check(S, f"Current Value: {want}" in text_of(C.result_text), f"ILS value {text_of(C.result_text)!r}, expected {want}")
app.currency_var.set('GBP'); C.amount.set('1'); C.unit.set('Perutah'); settle(0.6)

# Empty / partial amount clears the boxes without errors
for tab in app.measure_tabs.values():
    for text in ("", "."):
        tab.amount.set(text); tab.recalc(now=True)
        check(S, text_of(tab.result_text) == "" and text_of(tab.equiv_text) == "", f"{tab.spec['title']} not cleared for {text!r}")
    tab.amount.set("1"); tab.recalc(now=True)
settle(0.5)

# ─── 6. Layout: everything fits for every unit (normal amounts) ───
S = "6 Layout fits"
footer_top = lambda: app.copy_label.winfo_rooty()
for i, (title, tab) in enumerate(app.measure_tabs.items()):
    app.nb.select(i)
    for hebrew in (False, True):
        app.hebrew.set(hebrew)
        for unit in tab.spec['units']:
            tab.unit.set(unit); tab.recalc(now=True); settle(0.05)
            card = tab.equiv_text.card
            check(S, card.winfo_rooty() + card.winfo_height() <= footer_top() + 1, f"{title}/{unit}/heb={hebrew}: list runs under the footer")
            check(S, tab.equiv_text.yview()[1] >= 1, f"{title}/{unit}/heb={hebrew}: list needs scrolling")
            # The result box is as tall as its text, counting a long line that wraps
            check(S, tab.result_text.yview() == (0.0, 1.0), f"{title}/{unit}/heb={hebrew}: result cut off {tab.result_text.yview()}")
        tab.unit.set(tab.spec['default_unit'])
app.hebrew.set(False)

# A Hebrew name of several words is never split over two lines, even with the longest and the
# smallest amounts (split, its words would read in the wrong order: "קדש" before "מנה של")
def split_hebrew_names(w):
    ranges = []
    for tag in ('he0', 'he1'):   # each Hebrew letter is its own piece, with one of these tags
        r = w.tag_ranges(tag)
        ranges += [(str(r[i]), str(r[i + 1])) for i in range(0, len(r), 2)]
    ranges.sort(key=lambda r: tuple(int(p) for p in r[0].split('.')))
    names = []
    for start, end in ranges:
        if names and w.compare(names[-1][1], '==', start):
            names[-1][1] = end
        else:
            names.append([start, end])
    split = []
    for start, end in names:
        n = w.count(start, f"{end}-1c", 'update', 'displaylines') or 0
        if (n[0] if isinstance(n, tuple) else n):
            split.append(w.get(start, end)[::-1])
    return split
app.hebrew.set(True)
for i, (title, tab) in enumerate(app.measure_tabs.items()):
    app.nb.select(i); settle(0.05)
    for amount in ('12345678.12345678', '0.00000001'):
        tab.amount.set(amount)
        for unit in tab.spec['units']:
            tab.unit.set(unit); tab.recalc(now=True); app.update_idletasks()
            for box in (tab.result_text, tab.equiv_text):
                split = split_hebrew_names(box)
                check(S, not split, f"{title}/{unit}/{amount}: Hebrew split over two lines: {split}")
    tab.amount.set('1'); tab.unit.set(tab.spec['default_unit']); tab.recalc(now=True)
app.nb.select(5); settle(0.05)
for cat, data in core.CONVERTER_CATEGORIES.items():
    app.category_var.set(cat); settle(0.05)
    app.converter_amt.set('12345678.12345678')
    for fu in core.converter_units(cat):
        for tu in core.converter_units(cat):
            app.from_unit_var.set(fu); app.to_unit_var.set(tu); app.calc_converter(now=True); app.update_idletasks()
            split = split_hebrew_names(app.converter_result_text)
            check(S, not split, f"Converter {fu}->{tu}: Hebrew split over two lines: {split}")
app.converter_amt.set('1'); app.category_var.set('Length'); app.from_unit_var.set('Etzba'); app.to_unit_var.set('cm')
app.hebrew.set(False); settle(0.3)
for b in app.nb._buttons:
    check(S, b._text_label.winfo_reqwidth() + 8 <= b.winfo_width(), f"tab name {b.cget('text')} doesn't fit")
# Each row's label and box sit together in the middle, and the boxes still fit the longest name
import customtkinter as ctk
all_names = set()
for spec_ in core.MEASURE_TABS.values():
    all_names |= set(spec_['units']) | set(spec_.get('opinions', []))
for data in core.CONVERTER_CATEGORIES.values():
    all_names |= set(data['halachic']) | set(data['modern'])
widest = max(max(app.font.measure(n), app.hebrew_font.measure(core.HEBREW_NAMES.get(n, n))) for n in all_names)
for i in range(6):
    app.nb.select(i); settle(0.1)
    page = app.nb._pages[i]
    boxes = [w for w in page.winfo_children() if isinstance(w, (ctk.CTkOptionMenu, ctk.CTkEntry))]
    for box in boxes:
        row = box.grid_info()['row']
        label = [w for w in page.grid_slaves(row=row, column=0) if isinstance(w, ctk.CTkLabel)][0]
        right = page.winfo_width() - box.winfo_x() - box.winfo_width()
        check(S, abs(label.winfo_x() - right) <= 2 and right >= 40, f"tab {i} row {row}: not centred ({label.winfo_x()} | {right})")
        if isinstance(box, ctk.CTkOptionMenu):
            check(S, widest + 45 <= box.winfo_width(), f"tab {i} row {row}: box {box.winfo_width()} too narrow for {widest}")
for i, (title, tab) in enumerate(app.measure_tabs.items()):   # switches in the middle of the window
    app.nb.select(i); settle(0.1)
    row = tab.switch_row
    left, right = row.winfo_x(), app.nb._pages[i].winfo_width() - row.winfo_x() - row.winfo_width()
    check(S, abs(left - right) <= 2 and left > 0, f"{title}: switches not centred ({left} | {right})")
check(S, not any('UK' in u for u in core.modern_units['Volume']), "UK volume units still in the Converter")
check(S, 'US' not in core.convert_volume(1, 'Log', 'Chazon Ish', True) and '\n' not in core.convert_volume(1, 'Log', 'Chazon Ish', True),
      core.convert_volume(1, 'Log', 'Chazon Ish', True))
check(S, core.convert_weight(1000, 'Kanter', 'Rashi', True).endswith(' ton') and 'ton' in core.modern_units['Weight'],
      "US ton missing from the Converter or still called 'US ton'")
check(S, abs(core.modern_units['Weight']['ton'] / core.modern_units['Weight']['lb'] - 2000) < 1e-9, "ton isn't 2,000 lb")
app.nb.select(5); settle(0.1)
page = app.nb._pages[5]
category_row = [w for w in page.grid_slaves(row=0, column=1)][0]
check(S, isinstance(category_row, ctk.CTkOptionMenu) and category_row.cget('variable') is app.category_var
      or category_row.cget('values')[:1] == ['Length'], "Category isn't the first row of the Converter")
check(S, any(isinstance(w, ctk.CTkEntry) for w in page.grid_slaves(row=1, column=1)), "Amount isn't the second row of the Converter")
app.calc_converter(now=True)
check(S, text_of(app.converter_result_text).splitlines()[0].endswith(" according to:"), text_of(app.converter_result_text)[:60])
app.nb.select(0)
check(S, app.copy_label.cget('text') == "© Kaplin.Halachic.Converter@outlook.com", app.copy_label.cget('text'))
opened = []
real_open = hc.webbrowser.open
hc.webbrowser.open = opened.append
app.open_email()
hc.webbrowser.open = real_open
check(S, opened == ["mailto:Kaplin.Halachic.Converter@outlook.com"], f"email link opens {opened}")
app.nb.select(0)
settle(0.3)

# ─── 7. Converter: every category, unit pair, both languages, round trips ───
S = "7 Converter"
app.nb.select(5); settle(0.2)
num = re.compile(r'(-?[\d,]*\.?\d+)')
def first_numbers(text):
    return [float(m.replace(',', '')) for m in num.findall(text)]
for cat, data in core.CONVERTER_CATEGORIES.items():
    app.category_var.set(cat); settle(0.05)
    units = list(data['halachic']) + list(data['modern'])
    check(S, list(app.from_unit_menu.english_values) == units, f"{cat}: From menu values wrong")
    for hebrew in (False, True):
        app.hebrew.set(hebrew)
        for fu in units:
            for tu in units:
                app.from_unit_var.set(fu); app.to_unit_var.set(tu)
                n0 = len(errors); app.calc_converter(now=True)
                out = text_of(app.converter_result_text)
                check(S, len(errors) == n0 and out and not bad_words.search(out), f"{cat} {fu}->{tu} heb={hebrew}: {out!r}")
app.hebrew.set(False)
# Round trip: 3 Etzba -> cm (Chazon Ish) then that many cm -> Etzba gives 3 back
app.category_var.set('Length'); app.converter_amt.set('3'); app.from_unit_var.set('Etzba'); app.to_unit_var.set('cm')
app.calc_converter(now=True)
line = [l for l in text_of(app.converter_result_text).splitlines() if l.startswith('Chazon Ish')][0]
check(S, line == "Chazon Ish: 7.2 cm", f"3 Etzba Chazon Ish = {line!r}")
app.converter_amt.set('7.2'); app.from_unit_var.set('cm'); app.to_unit_var.set('Etzba'); app.calc_converter(now=True)
line = [l for l in text_of(app.converter_result_text).splitlines() if l.startswith('Chazon Ish')][0]
check(S, line == "Chazon Ish: 3 Etzba", f"7.2 cm -> {line!r}")
# Swap button
app.from_unit_var.set('Amah'); app.to_unit_var.set('m')
[w for w in app.nb._pages[5].winfo_children() if w.winfo_class() == 'Frame' and hasattr(w, 'invoke')]
swap = [w for w in app.nb._pages[5].winfo_children() if hasattr(w, 'invoke') and 'Swap' in str(w.cget('text'))][0]
swap.invoke()
check(S, (app.from_unit_var.get(), app.to_unit_var.get()) == ('m', 'Amah'), "Swap didn't swap")
# Changing category resets units that don't belong
app.category_var.set('Weight'); settle(0.05)
check(S, app.from_unit_var.get() in core.CONVERTER_CATEGORIES['Weight']['halachic'] or
      app.from_unit_var.get() in core.CONVERTER_CATEGORIES['Weight']['modern'], "units not reset after category change")
app.converter_amt.set('1'); app.category_var.set('Length'); settle(0.3)

# ─── 8. Calculator ───
S = "8 Calculator"
app.nb.select(6); settle(0.2)
keys = {b.cget("text"): b for b in app.calc_tab.winfo_children()[0].winfo_children()[1].winfo_children()}
def press(*seq):
    for k in seq:
        keys[k].invoke()
def disp():
    return app.calc_display.get("1.0", "end-1c")
def typed(seq):  # keyboard typing, including brackets
    for ch in seq:
        ev = type("E", (), {"keysym": {"=": "Return"}.get(ch, ch), "char": ch, "state": 0})()
        app.bind_all  # (keys go through the same key_press handler)
        app.event_generate("<Key>", keysym={"(": "parenleft", ")": "parenright", "+": "plus", "-": "minus",
                                            "*": "asterisk", "/": "slash", ".": "period", "%": "percent",
                                            "=": "Return"}.get(ch, ch), when="now")
calc_cases = [
    (["C", "1", "+", "2", "×", "3", "="], "7"),
    (["C", "1", "0", "÷", "4", "="], "2.5"),
    (["C", "0", ".", "1", "+", "0", ".", "2", "="], "0.3"),
    (["C", "1", "6", "√"], "4"),
    (["C", "5", "0", "%"], "0.5"),                     # a number on its own: / 100
    (["C", "3", "x²"], "9"),
    (["C", "2", "x³"], "8"),
    (["C", "4", "+/-"], "-4"),
    (["C", "×", "5", "="], "5"),                       # × with nothing before it is ignored
    (["C", "÷", "%", "2", "="], "2"),
    (["C", "-", "5", "="], "-5"),                      # - can start a number
    (["C", "0", ".", *["0"] * 10, "1", "="], "1e-11"), # tiny answers in short form
    (["C", "5", "+", "×", "2", "="], "10"),            # second operator replaces the first
    (["C", "1", "2", "3", "⌫"], "12"),
    (["C", "1", "2", "+", "3", "4", "CE"], "12+"),
    (["C", "5", "+", "3", "=", "="], "11"),            # repeat =
    (["C", "2", "×", "3", "=", "=", "="], "54"),
    (["C", "1", "0", "-", "3", "=", "="], "4"),
    (["C", "1", ".", ".", "5", "="], "1.5"),            # second "." ignored
    (["C", "8", "=", "3"], "3"),                       # a digit after an answer starts a new number
    (["C", "8", "=", "+", "2", "="], "10"),            # an operator after an answer carries it on
    (["C", "1", "6", "√", "5"], "5"),
    (["C", "5", "0", "+", "1", "0", "%"], "55"),       # % of the first number
    (["C", "5", "0", "-", "1", "0", "%"], "45"),
    (["C", "5", "0", "×", "1", "0", "%"], "5"),
    (["C", "5", "0", "÷", "1", "0", "%"], "500"),
    (["C", "1", "0", "0", "+", "5", "0", "+", "1", "0", "%"], "165"),
    (["C", "5", "%", "%"], "0.0005"),
]
for seq, want in calc_cases:
    press(*seq)
    got = disp().split("\n")[0]
    check(S, got == want, f"{' '.join(seq)} -> {got!r}, expected {want!r}")
press("C", "8", "÷", "0", "=")
check(S, "Invalid" in disp() or "zero" in disp().lower(), f"8÷0 shows {disp()!r}")
press("C", "4", "+/-", "√")
check(S, disp().split("\n")[1] != "", f"√ of -4 shows no message: {disp()!r}")
press("C", *list("999999999999999"), "×", *list("999999999999999"), "=")
check(S, disp().split("\n")[0] == "1e+30", f"15x15 digits -> {disp()!r}")
press("×", "2", "=")
check(S, disp().split("\n")[0] == "2e+30", f"1e+30 x 2 -> {disp()!r}")
press("C", *list("1234567890123456"))
check(S, "Max 15 digits" in disp(), f"16th digit gives no message: {disp()!r}")
press("C", *(["9"] * 15), "x²", "x²", "x²", "x²")
check(S, "Result too large" in disp(), f"too large: {disp()!r}")
# keyboard: brackets and Enter
press("C"); typed("(2+3)*4=")
check(S, disp().split("\n")[0] == "20", f"typed (2+3)*4= -> {disp()!r}")
# history
app.calc_history.clear(); app.save_history()
press("C", "6", "×", "7", "=")
check(S, app.calc_history and app.calc_history[0] == ("6×7", "42"), f"history {app.calc_history[:1]}")
saved = json.load(open(core.HISTORY_FILE, encoding='utf-8'))
check(S, saved and saved[0] == ["6×7", "42"], f"history file {saved[:1]}")
press("C"); app.history_list.selection_set(0); app.history_list.event_generate("<<ListboxSelect>>"); settle(0.1)
check(S, disp().split("\n")[0] == "42", f"clicking history gives {disp()!r}")
# "=" straight after clicking a history line mustn't repeat a step from an earlier sum
press("C", "8", "+", "3", "=")      # history: 8+3 = 11 (newest), 6×7 = 42
app.history_list.selection_set(1); app.history_list.event_generate("<<ListboxSelect>>"); settle(0.1)
press("=")
check(S, disp().split("\n")[0] == "42", f"history 42 then = gives {disp()!r} (an old +3 repeated?)")
# paste
app._set_clipboard("1,234.5"); press("C", "3", "+")
app.event_generate("<Control-v>", when="now"); settle(0.1)
check(S, app.current_input == "3+1234.5", f"Ctrl+V -> {app.current_input!r}")
# keys typed on other tabs must not reach the calculator
app.nb.select(1); settle(0.1); before = app.current_input
app.event_generate("<Key>", keysym="5", when="now"); settle(0.05)
check(S, app.current_input == before, "a key on the Length tab changed the calculator")
# send-to-calculator
app._clicked_number = "2.4"; app._send_number_to_calc(); settle(0.1)
check(S, app.current_input == "2.4", f"send to calculator gave {app.current_input!r}")
# A number sent in works like an answer, whatever was pressed before: a digit starts a new
# number and an operator carries it on
for before in (["C"], ["C", "8", "="], ["C", "1", "+"]):
    for after, want in ((["5"], "5"), (["+", "1", "="], "3.4")):
        app.nb.select(1); settle(0.05); app.nb.select(6); press(*before)
        app._clicked_number = "2.4"; app._send_number_to_calc(); settle(0.05); press(*after)
        check(S, disp().split("\n")[0] == want, f"{before} then 2.4 sent then {after} -> {disp()!r}, expected {want}")

# ─── 9. Previous line and restore ───
S = "9 Previous line"
L = app.measure_tabs['Length']; app.nb.select(1)
L.amount.set('5'); L.recalc(now=True); L.amount.set('7'); L.recalc(now=True); settle(0.1)
check(S, L.previous_label.cget('text') == "↩ Previous: 5 Etzba", f"previous = {L.previous_label.cget('text')!r}")
L.restore(L.previous[0]); settle(0.4)
check(S, L.amount.get() == '5', "restore didn't bring back 5")
L.amount.set('1'); settle(0.4)

# ─── 10. Paste into Amount boxes ───
S = "10 Paste into Amount"
entry = [w for w in app.nb._pages[1].winfo_children() if w.__class__.__name__ == 'CTkEntry'][0]
posted = []
app.paste_menu.tk_popup = lambda x, y: posted.append([app.paste_menu.entrycget(i, 'label') for i in range(app.paste_menu.index('end') + 1)])
for clip, want in (("2.4", "2.4"), ("1,234", "1234"), ("0.123456789", "0.12345679"), ("-5", None), ("123456789", None), ("hello", None)):
    app._set_clipboard(clip); posted.clear(); L.amount.set('1')
    entry._entry.event_generate("<Button-3>", x=5, y=5); settle(0.05)
    if want is None:
        check(S, posted and posted[-1][0] in ("Paste",) or (posted and 'Paste' in posted[-1][0]), f"menu for {clip!r}: {posted}")
        if posted and posted[-1][0].startswith("Paste "):
            app.paste_menu.invoke(0); settle(0.05)
            check(S, L.amount.get() == '1', f"pasting {clip!r} changed the amount to {L.amount.get()!r}")
    else:
        app.paste_menu.invoke(0); settle(0.05)
        check(S, L.amount.get() == want, f"paste {clip!r} -> {L.amount.get()!r}, expected {want!r}")
        check(S, not entry._entry.selection_present(), f"paste {clip!r}: an old selection was left over")
L.amount.set('1')
# Ctrl+V in an Amount box works like the right-click Paste, also with the amount selected
for clip, want in (("1,234", "1234"), ("0.123456789", "0.12345679"), ("hello", "1"), ("-5", "1")):
    app._set_clipboard(clip); L.amount.set('1'); entry.select_range(0, 'end')
    entry._entry.event_generate("<<Paste>>"); settle(0.05)
    check(S, L.amount.get() == want, f"Ctrl+V {clip!r} -> {L.amount.get()!r}, expected {want!r}")
L.amount.set('1')

# ─── 11. Silver price download and cache (fake BullionVault) ───
S = "11 Silver price"
hc_fetch = load(CORE, "core_fetch")    # a fresh copy with the real fetch functions
hc_fetch.CACHE_FILE = os.path.join(TMP, "silver_test.json"); hc_fetch.FX_CACHE_FILE = os.path.join(TMP, "fx_test.json")
class R:
    def __init__(s, text=None, body=None): s.text, s.body = text, body
    def raise_for_status(s): pass
    def json(s): return s.body
xml = lambda kg: f'<x><pitch><sellPrices><price limit="{kg}"/></sellPrices></pitch></x>'
calls = []
def bv_ok(url, params=None, **k):
    calls.append(params['considerationCurrency']); return R(text=xml({'USD': 1400, 'EUR': 1290, 'GBP': 1070}[params['considerationCurrency']]))
def bv_fail(url, **k):
    calls.append('fail'); raise ConnectionError("offline")
def bv_only_gbp(url, params=None, **k):
    if params['considerationCurrency'] != 'GBP': raise ConnectionError("x")
    return R(text=xml(1070))
hc_fetch._price_session.get = bv_ok
p, ts, cur = hc_fetch.fetch_silver_price('USD')
check(S, cur == 'USD' and abs(p - 1400 / 32.1507466) < 1e-9 and len(calls) == 3, f"fresh download {p, cur, calls}")
calls.clear(); p2, _, _ = hc_fetch.fetch_silver_price('EUR')
check(S, not calls and abs(p2 - 1290 / 32.1507466) < 1e-9, f"cache not used within 10 min: {calls}")
c = json.load(open(hc_fetch.CACHE_FILE)); c['timestamp'] = (NOW - timedelta(hours=1)).isoformat(); json.dump(c, open(hc_fetch.CACHE_FILE, 'w'))
hc_fetch._price_session.get = bv_fail; calls.clear()
p3, ts3, cur3 = hc_fetch.fetch_silver_price('GBP')
check(S, cur3 == 'GBP' and ts3 < NOW - timedelta(minutes=30) and len(calls) == 3, f"offline fallback {p3, ts3, cur3}")
os.remove(hc_fetch.CACHE_FILE)
check(S, hc_fetch.fetch_silver_price('USD') == (None, None, None), "no cache + offline should give None")
hc_fetch._price_session.get = bv_only_gbp
p4, _, cur4 = hc_fetch.fetch_silver_price('EUR')
check(S, cur4 == 'GBP', f"EUR failing should fall back to GBP, got {cur4}")
open(hc_fetch.CACHE_FILE, 'w').write("{not json")
hc_fetch._price_session.get = bv_ok
check(S, hc_fetch.fetch_silver_price('USD')[2] == 'USD', "damaged cache file broke the download")
# two threads at once must not corrupt the cache
os.remove(hc_fetch.CACHE_FILE)
threads = [threading.Thread(target=hc_fetch.fetch_silver_price, args=(c,)) for c in ('USD', 'EUR', 'GBP', 'USD')]
[t.start() for t in threads]; [t.join() for t in threads]
check(S, set(json.load(open(hc_fetch.CACHE_FILE))) >= {'usd_per_oz', 'eur_per_oz', 'gbp_per_oz', 'timestamp'}, "cache damaged by parallel fetches")

# ─── 12. Exchange rate (fake Frankfurter / open.er-api) ───
S = "12 Exchange rate"
fx_calls = []
def fx(ok_sources):
    def get(url, **k):
        fx_calls.append(url)
        if not any(s in url for s in ok_sources): raise ConnectionError("blocked")
        return R(body={'rates': {'ILS': 3.3 if 'er-api' in url else 3.25, 'GBP': 0.8, 'EUR': 0.92, 'USD': 1}})
    return get
hc_fetch._price_session.get = fx(['frankfurter']); fx_calls.clear()
rates, _, fresh = hc_fetch.fetch_exchange_rates()
check(S, rates['ILS'] == 3.25 and fresh and len(fx_calls) == 1, f"frankfurter {rates, fresh, fx_calls}")
fx_calls.clear(); hc_fetch.fetch_exchange_rates()
check(S, not fx_calls, "saved rate not reused")
os.remove(hc_fetch.FX_CACHE_FILE); hc_fetch._price_session.get = fx(['er-api'])
check(S, hc_fetch.fetch_exchange_rates()[0]['ILS'] == 3.3, "backup source not used")
c = json.load(open(hc_fetch.FX_CACHE_FILE)); c['timestamp'] = (NOW - timedelta(days=3)).isoformat(); json.dump(c, open(hc_fetch.FX_CACHE_FILE, 'w'))
hc_fetch._price_session.get = fx([])
r, _, fresh = hc_fetch.fetch_exchange_rates()
check(S, r and not fresh, "offline should give the saved rate, not fresh")
os.remove(hc_fetch.FX_CACHE_FILE)
check(S, hc_fetch.fetch_exchange_rates() == (None, None, False), "no rate at all should give None")
def bad_body(url, **k): return R(body={'error': 'x'})
hc_fetch._price_session.get = bad_body
check(S, hc_fetch.fetch_exchange_rates()[0] is None, "a strange reply should be treated as a failure")

# ─── 13. Coin tab notes and out-of-order price replies ───
S = "13 Coin notes"
app.nb.select(0); C.amount.set('1'); settle(0.4)
def coin_with(fetch, fx_rates, currency):
    core.fetch_silver_price = fetch; core.fetch_exchange_rates = fx_rates
    app.currency_var.set(currency); C.recalc(now=True); settle(0.3)
    return text_of(C.result_text)
old = NOW - timedelta(hours=2)
out = coin_with(lambda c: (32.0, old, c), lambda: ({'ILS': 3.25, 'GBP': .8, 'EUR': .92}, NOW, True), 'GBP')
check(S, out.endswith("Offline: last saved price"), f"offline note: {out!r}")
out = coin_with(lambda c: (32.0, NOW, 'GBP'), lambda: ({}, NOW, True), 'EUR')
check(S, out.endswith("No EUR price: shown in GBP"), f"fallback note: {out!r}")
out = coin_with(lambda c: (40.0, NOW, 'USD'), lambda: ({'ILS': 3.25, 'GBP': .8, 'EUR': .92}, old, False), 'ILS')
check(S, out.endswith("Offline: last saved exchange rate") and "₪" in out, f"ILS offline rate: {out!r}")
out = coin_with(lambda c: (40.0, NOW, 'USD'), lambda: (None, None, False), 'ILS')
check(S, out.endswith("No ILS price: shown in USD") and "$" in out, f"ILS no rate: {out!r}")
out = coin_with(lambda c: (None, None, None), lambda: (None, None, False), 'GBP')
check(S, "No price found" in out, f"no price: {out!r}")
# a slow first reply must not overwrite a newer one
def slow_then_fast(c):
    if c == 'USD': time.sleep(0.6); return (40.0, NOW, 'USD')
    return (32.0, NOW, 'GBP')
core.fetch_silver_price = slow_then_fast
app.currency_var.set('USD'); C.recalc(now=True)
app.currency_var.set('GBP'); C.recalc(now=True); settle(1.2)
check(S, "£" in text_of(C.result_text) and "$" not in text_of(C.result_text), f"old reply won: {text_of(C.result_text)!r}")
core.fetch_silver_price = lambda cur: (fake_price.get(cur, 40.0), NOW, cur)
core.fetch_exchange_rates = lambda: ({'ILS': 3.25, 'GBP': 0.8, 'EUR': 0.92}, NOW, True)
settle(0.5)

# ─── 14. Hebrew switch round trip and saved settings ───
S = "14 Hebrew and settings"
def walk(w):
    yield w
    for child in w.winfo_children():
        yield from walk(child)
switches = [w for w in walk(app) if isinstance(w, hc.ctk.CTkSwitch)]
heb_switches = [w for w in switches if w.cget('text') == "עברית"]
check(S, len(heb_switches) == len(app.measure_tabs) + 1, f"{len(heb_switches)} switches labelled עברית, expected one per tab")
check(S, not [w for w in switches if w.cget('text') == "Hebrew"], "a switch still says Hebrew")
check(S, all(w.cget('font').cget('family') == 'Segoe UI' for w in heb_switches), "עברית switch not in Segoe UI (no Hebrew letters)")
app.hebrew.set(True); settle(0.2)
for menu, var, shown in app._translated_menus:
    check(S, shown.get() == core.HEBREW_NAMES.get(var.get(), var.get()), f"menu shows {shown.get()!r} for {var.get()!r}")
    check(S, list(menu._values) == [core.HEBREW_NAMES.get(v, v) for v in menu.english_values], "menu values not Hebrew")
cfg = json.load(open(core.CONFIG_FILE))
check(S, cfg.get('hebrew') is True, f"config after Hebrew on: {cfg}")
app.hebrew.set(False); settle(0.2)
for menu, var, shown in app._translated_menus:
    check(S, shown.get() == var.get(), f"menu shows {shown.get()!r} after switching back")
check(S, json.load(open(core.CONFIG_FILE)).get('hebrew') is False, "Hebrew off not saved")

# ─── 17. Look of the results: answers in bold, Coins value first, "Checked" in grey ───
S = "17 Look of the results"
app.hebrew.set(False); settle(0.1)
for title, tab in app.measure_tabs.items():
    tab.amount.set('1'); tab.recalc(now=True); settle(0.1)
    check(S, 'bold' in str(tab.result_text.tag_cget('num', 'font')), f"{title}: result numbers not bold")
    check(S, 'bold' not in str(tab.equiv_text.tag_cget('num', 'font')), f"{title}: list numbers bold")
    check(S, len(tab.result_text.tag_ranges('num')) >= 2, f"{title}: no numbers marked in the result")
app.calc_converter(now=True)
check(S, 'bold' in str(app.converter_result_text.tag_cget('num', 'font')), "Converter result numbers not bold")
app.nb.select(0); app.currency_var.set('GBP'); C.unit.set('Perutah'); C.opinion.set('Accepted Shiur')
C.recalc(now=True); settle(0.3)
lines = text_of(C.result_text).splitlines()
check(S, len(lines) == 4 and lines[1].startswith("Current Value: £") and lines[2].startswith("Weight: ")
      and lines[3].startswith("Checked: "), f"Coins lines: {lines}")
muted = C.result_text.tag_ranges('muted')
check(S, len(muted) == 2 and C.result_text.get(*muted) == lines[3], f"grey part: {[str(i) for i in muted]}")
check(S, C.result_text.tag_cget('muted', 'foreground') == hc.THEME['muted'], "Checked line not grey")
pound = C.result_text.search('£', '1.0', 'end')
check(S, bool(pound) and 'bold' in C.result_text.tag_names(pound), "£ not bold")
value = C.result_text.tag_nextrange('num', pound) if pound else ()
check(S, bool(value) and C.result_text.compare(value[0], '==', f"{pound}+1c")
      and bool(re.fullmatch(r'[\d,.]+', C.result_text.get(*value))),
      f"value's number {value}: copying it would copy {C.result_text.get(*value) if value else None!r}")
# An offline note stays black (it matters); only the Checked line is grey
core.fetch_silver_price = lambda c: (32.0, NOW - timedelta(hours=2), c)
C.recalc(now=True); settle(0.3)
lines = text_of(C.result_text).splitlines()
muted = C.result_text.tag_ranges('muted')
check(S, lines[-1] == "Offline: last saved price" and len(muted) == 2 and C.result_text.get(*muted) == lines[3],
      f"offline: {lines}, grey {[str(i) for i in muted]}")
core.fetch_silver_price = lambda cur: (fake_price.get(cur, 40.0), NOW, cur)
C.recalc(now=True); settle(0.3)

S = "15 Errors logged during the run"
check(S, not errors, f"{len(errors)} errors, first: {errors[:1]}")
app.destroy()

# ─── 16. Damaged or odd saved files at start-up ───
S = "16 Damaged saved files"
for cfg_text, want_cur, want_heb in (('{bad json', 'GBP', False), ('{"currency": "XYZ"}', 'GBP', False),
                                     ('{"currency": "ILS", "hebrew": true}', 'ILS', True),
                                     ('{"currency": "USD", "hebrew": "yes"}', 'USD', False), ('[]', 'GBP', False)):
    open(core.CONFIG_FILE, 'w').write(cfg_text)
    open(core.HISTORY_FILE, 'w').write('[["1+1"], "x", 5]' if want_heb else '{bad')
    try:
        a2 = hc.HalachicConverterApp(); a2.withdraw(); a2.update()
        check(S, a2.currency_var.get() == want_cur and a2.hebrew.get() == want_heb,
              f"config {cfg_text!r} -> {a2.currency_var.get()}, hebrew={a2.hebrew.get()}")
        check(S, isinstance(a2.calc_history, list), "history not a list")
        a2.destroy()
    except Exception as e:
        check(S, False, f"start-up crashed with config {cfg_text!r}: {e!r}")

# ─── 18. Opens where it was left: the open tab and each tab's choices (not the amounts) ───
S = "18 Opens where it was left"
errors18 = []
def start_app():
    a = hc.HalachicConverterApp(); a.withdraw()
    a.report_callback_exception = lambda t, e, tb: errors18.append("".join(traceback.format_exception(t, e, tb))[-600:])
    t0 = time.time()
    while time.time() - t0 < 0.8: a.update()
    return a
if os.path.exists(core.CONFIG_FILE): os.remove(core.CONFIG_FILE)
a2 = start_app()
check(S, a2.nb.current_title() == 'Coins', f"first start opens on {a2.nb.current_title()!r}")
L2, C2, W2 = a2.measure_tabs['Length'], a2.measure_tabs['Coins'], a2.measure_tabs['Weight']
L2.unit.set('Amah'); L2.imperial.set(True); L2.all_opinions.set(True); L2.amount.set('7')
C2.unit.set('Selah'); C2.opinion.set('Rashi'); a2.currency_var.set('USD')
W2.unit.set('Kikar')
a2.category_var.set('Volume'); a2.from_unit_var.set('Reviis'); a2.to_unit_var.set('fl oz')
a2.hebrew.set(True)
a2.nb.select('Area')
saved = json.load(open(core.CONFIG_FILE))
check(S, saved.get('tab') == 'Area' and saved['measure']['Length']['unit'] == 'Amah'
      and saved['converter'] == {'category': 'Volume', 'from': 'Reviis', 'to': 'fl oz'}, f"saved: {saved}")
a2.destroy()
writes = []
real_save = core.save_config
core.save_config = lambda c: (writes.append(c), real_save(c))
a3 = start_app()
core.save_config = real_save
check(S, not writes, f"opening the app rewrote config.json {len(writes)} times")
L3, C3, W3 = a3.measure_tabs['Length'], a3.measure_tabs['Coins'], a3.measure_tabs['Weight']
check(S, a3.nb.current_title() == 'Area', f"opens on {a3.nb.current_title()!r}, expected Area")
check(S, (L3.unit.get(), L3.imperial.get(), L3.all_opinions.get()) == ('Amah', True, True), "Length choices not kept")
check(S, L3.amount.get() == '1', f"amount kept: {L3.amount.get()!r} (every tab should open with 1)")
check(S, (C3.unit.get(), C3.opinion.get(), a3.currency_var.get()) == ('Selah', 'Rashi', 'USD'), "Coins choices not kept")
check(S, W3.unit.get() == 'Kikar' and a3.hebrew.get() is True, "Weight unit or Hebrew not kept")
check(S, (a3.category_var.get(), a3.from_unit_var.get(), a3.to_unit_var.get()) == ('Volume', 'Reviis', 'fl oz'),
      "Converter choices not kept")
check(S, list(a3.from_unit_menu.english_values) == core.converter_units('Volume'), "Converter menus not filled for Volume")
for menu, var, shown in a3._translated_menus:
    check(S, shown.get() == core.HEBREW_NAMES.get(var.get(), var.get()), f"menu shows {shown.get()!r} for {var.get()!r}")
res = text_of(L3.result_text).splitlines()
check(S, len(res) == 1 + len(core.etzba_shittos) and all(' ft' in l for l in res[1:]), f"Length result after reopening: {res}")
check(S, "Current Value: $" in text_of(C3.result_text), f"Coins result after reopening: {text_of(C3.result_text)!r}")
a3.destroy()
# Odd or damaged saved choices fall back to the defaults, one by one
open(core.CONFIG_FILE, 'w').write(json.dumps({
    'currency': 'EUR', 'tab': 'Nonsense',
    'measure': {'Length': {'unit': 'Mile', 'imperial': 'yes', 'all_opinions': 1}, 'Coins': ['x'],
                'Volume': {'unit': ['a list']}, 'Area': {'unit': 'Beis Kav'}},
    'converter': {'category': 'Weight', 'from': 'Etzba', 'to': 'kg'}}))
a4 = start_app()
L4, C4 = a4.measure_tabs['Length'], a4.measure_tabs['Coins']
check(S, a4.nb.current_title() == 'Coins' and a4.currency_var.get() == 'EUR', "odd config: tab or currency")
check(S, (L4.unit.get(), L4.imperial.get(), L4.all_opinions.get()) == ('Etzba', False, False), "odd Length choices not reset")
check(S, (C4.unit.get(), C4.opinion.get()) == ('Perutah', 'Accepted Shiur'), "odd Coins choices not reset")
check(S, a4.measure_tabs['Volume'].unit.get() == 'Kurtuv' and a4.measure_tabs['Area'].unit.get() == 'Beis Kav',
      "odd Volume choice not reset, or good Area choice lost")
check(S, (a4.category_var.get(), a4.from_unit_var.get(), a4.to_unit_var.get()) == ('Weight', 'Dinnar/Zuz', 'kg'),
      f"odd Converter: {(a4.category_var.get(), a4.from_unit_var.get(), a4.to_unit_var.get())}")
a4.destroy()
# A settings file saved by the original exe (currency and Hebrew only) still works
open(core.CONFIG_FILE, 'w').write('{"currency": "ILS", "hebrew": true}')
a5 = start_app()
check(S, a5.nb.current_title() == 'Coins' and a5.currency_var.get() == 'ILS' and a5.hebrew.get() is True
      and a5.measure_tabs['Length'].unit.get() == 'Etzba', "the original exe's settings file isn't read")
a5.destroy()
check(S, not errors18, f"{len(errors18)} errors, first: {errors18[:1]}")

# ─── Report ───
total_pass = sum(r[0] for r in results.values()); total_fail = sum(len(r[1]) for r in results.values())
for sec in sorted(results, key=lambda s: int(s.split()[0])):
    p, f = results[sec]
    print(f"{'PASS' if not f else 'FAIL'}  {sec}: {p} passed, {len(f)} failed")
    for what in f[:6]:
        print("      -", what[:300])
    if len(f) > 6: print(f"      ... and {len(f) - 6} more")
print(f"\nTOTAL: {total_pass} passed, {total_fail} failed")
sys.exit(1 if total_fail else 0)
