# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**Halachic Converter**: a Windows desktop app (Python 3.13, tkinter/ttk and CustomTkinter 5.2) that converts halachic measures into modern units, following several halachic opinions ("shittos"). It also values coins at the live silver price.

The code is in two files:
- `halachic_core.py`: everything that doesn't draw on the screen. That covers the data tables, calculations, formatting, Hebrew names, price and exchange-rate downloads, saved files, the text each result box shows, and the calculator's workings (`Calculator`). It is laid out like the Android app's `halachic_core.py`.
- `halachic_converter.py`: the window only. It does `import halachic_core as core` and calls `core.…`.

`tests/version_1.py` is the first version, which the tests compare with. Never edit it.

## Commands

```powershell
python halachic_converter.py              # run the app
pyinstaller --noconfirm --clean "Halachic Converter.spec"   # build dist\Halachic Converter.exe (one file, no console, no UPX, bundles app.ico for the window icon)
python tests/test_app.py                  # full test suite (~16,750 checks, ~2 min); run after every change
```

The exe is a single file, so it unpacks everything into a temporary folder each time it starts, and the virus scanner checks every file. To keep start-up quick (about 3.5 s, down from 6.5 s), the spec leaves things out:
- numpy and PIL, which other libraries pull in but the app never uses;
- about 1,350 unused data files: Tcl's own time-zone data and message translations, and every pytz zone except Europe/London.

The exe is about 14 MB. If you add a library, check that the spec doesn't drop a file it needs (`_wanted` in the spec).

Dependencies: `customtkinter`, `requests`, `certifi` and `pytz`. `requirements.txt` has the versions the exe is built with. There is no linter.

`tests/test_app.py` uses a temporary APPDATA and fakes every download. It compares all calculations with Version 1 (`tests/version_1.py`), and covers every tab/unit/opinion/switch combination, layout fit, Converter, calculator, paste, prices, exchange rates, Hebrew and damaged saved files. Add checks there for new features.

To test by hand, put the project folder on `sys.path`, load the module with `importlib`, create `HalachicConverterApp()` and call `withdraw()`. Then drive it by calling `calc_*` methods or `.invoke()` on buttons. Monkeypatch these **on the core module** (`hc.core`) so tests never use the network or overwrite the user's real data:
- `fetch_silver_price`, `fetch_exchange_rates` or `_price_session.get`
- the saved files: call `core.set_data_dir(temp_folder)`
- `prefetch_prices`, set to `lambda: None`, or the startup download races with any fake network

## Building on GitHub

Every push to `main` runs `.github/workflows/build-exe.yml` on a Windows machine: the test suite, then PyInstaller, then a check that the exe starts. The exe replaces the one on the `exe-latest` release: https://github.com/Vibe-coder-12/halachic-converter-windows/releases/download/exe-latest/HalachicConverter.exe. It is not kept as an artifact. A failed build's log goes to the `build-log` branch. The exe is not signed, so Windows shows an "unknown publisher" warning.

## Licence

All rights reserved, with a caution that nobody has checked whether the app infringes anyone's rights (`LICENSE`, `README.md` and the release notes). Parts made by others keep their own licences: `tools/third_party_licences.py` collects them into `THIRD-PARTY-LICENSES.txt`, which goes on the release beside the exe. A new library must allow use in a program that isn't open source (not GPL), and must be added to `PACKAGES` there.

## Architecture

`halachic_core.py` runs top to bottom: data tables, the price and exchange-rate downloads, formatting, conversion functions, Hebrew names, tab specs, result texts, saved files, then the calculator. `halachic_converter.py` holds the generic UI class.

- **Result texts** come from `core.measure_text`, `equivalences_text`, `coin_parts` / `coin_text` / `coin_value` and `converter_text`. Each returns the text with numbers marked by `mark_numbers`, plus the short summary for the "Previous" line. The window only shows them.
- **Calculator:** `core.Calculator` holds the state: `press(key)`, `paste(number)`, `open(sent_number)`, `use_history(i)` and `clear_history()`. The window shows `display_input()` and `result_text()`. `app.current_input`, `app.calc_history`, `app.calc_repeat` and `app.calc_answer_shown` read it, for the tests and the Android project's comparison test.

- **Data tables:**
  - `etzba_shittos` (cm per etzba) drives the Length and Area tabs.
  - `volume_shittos` (ml per Log) drives the Volume tab.
  - `perutah_weights` (g of silver per perutah) drives the Coins tab.
  - `weight_shittos` is **calculated** from `perutah_weights`, as `× coin_units['Dinnar/Zuz']`, so the Weight and Coins tabs always agree. Keep a single source of truth like this. Don't type a second copy of a value.
  - Unit tables (`unit_conversion`, `volume_unit_factors`, `weight_unit_factors`, `coin_units`, `area_unit_factors`) are multiples of the base halachic unit.
- **Where the values come from:** the opinion values are deliberate. They are checked so that the volume equals the 2×2×2.7 etzba cube: a reviis is 10.8 cubic etzbaos. Don't "correct" any value without asking, and that includes Gerah = 19.2, which is intentional.
- **`convert_*(amount, unit, shitto, imperial)`:** pure functions. Each returns display text and picks the unit that reads best (mm/cm/m/km, and so on). Imperial volume is in US measures only (fl oz, pt, qt, gal), shown without "(US)". The UK measures were taken away, also from the Converter. Imperial weight above 2,000 lb is in US tons, shown as "ton"; the Converter has `ton` (US, 2,000 lb) beside `metric tonne`. `tests/test_app.py` allows for these names when comparing with Version 1.
- **Hebrew unit names** (the names and `HEBREW_RE` are in the core):
  - `HEBREW_NAMES` maps each English halachic unit and opinion to its Hebrew spelling (the spellings are deliberate, e.g. קדש without a vav, שיעור מקובל). A new unit or opinion needs an entry there.
  - The Hebrew switch (`self.hebrew`) is labelled "עברית" (as in the Android app) and drawn in `hebrew_font`. It is one setting for all tabs, saved in `config.json`. Only the halachic unit and opinion names change; the rest of the app stays in English.
  - The code always works with English names. Drop-downs made with `_add_option_row(..., translate=True)` show Hebrew through a second variable. The "Previous" label goes through `with_lrm()`, which adds `LRM` after each Hebrew name; that's enough for labels, which Windows draws whole.
  - **Hebrew in `tk.Text` boxes:** Tk draws a line in pieces and Windows reorders Hebrew inside each piece, which jumbles the letters. So `_insert_with_hebrew` inserts each Hebrew name reversed, one letter per piece. Alternating tags `he0`/`he1` force the pieces, so nothing is left for Windows to reorder. `.get()` on those boxes returns the Hebrew reversed. Spaces inside a name become no-break spaces, so a long line never splits a name over two lines; split, its words would read in the wrong order. `tests/test_app.py` checks this with the longest and the smallest amounts.
- **`MEASURE_TABS` and `CONVERTER_CATEGORIES`:**
  - `MEASURE_TABS` describes each tab: its units, opinions, default unit and opinion, and convert function.
  - `create_measure_tab(spec)` builds every measure tab from it. Tab objects are `SimpleNamespace`s kept in `self.measure_tabs`.
  - The Coins tab has `priced=True`, so it uses `calc_coin`, which adds the value. Its result shows the value first, then the weight, then when the price was checked, in grey (`core.coin_text` and `_grey_line`). All other tabs use `calc_measure`.
  - To add a unit, opinion or tab, edit these tables rather than the UI code.
- **Look (CustomTkinter, light mode):**
  - Every colour is in `THEME`. The screen uses CTk widgets; ttk is no longer used.
  - Font: Segoe UI Variable Text, with Display for the calculator, falling back to Segoe UI.
  - Segoe UI Variable has **no Hebrew glyphs**, so Tk draws each Hebrew word separately, in the wrong order. Labels and drop-downs that can show Hebrew use `hebrew_font` / `hebrew_small_font` (plain Segoe UI, which has Hebrew). A pixel comparison confirmed it renders identically to the correct layout.
  - `TabPages` is the two-row tab bar above the open page. It offers `add`, `select`, `tabs` and `on_change`, in place of the old `ttk.Notebook`. Only the open page is gridded. The others are laid out and drawn the first time they are opened, which makes the window ready about 0.6 s sooner.
  - Result boxes are plain `tk.Text` on rounded CTk cards, made by `_text_box`, so the clickable-number tags still work. Grid the text's `.card`. A scrollbar appears only when the text is too long. A result box shown with `fit=True` is as tall as its text, and `_fit_height` counts a long line that wraps as two (e.g. "1 × Moneh Shel Kodesh according to Accepted Shiur:"). In the result cards (`main=True`) the numbers are bold, and a currency sign is bold with its amount but isn't part of the clickable number. The lists below stay plain. Bold Segoe UI Variable has the same line height, so the boxes keep their size.
  - CTk widgets scale their own padding. Use `self.pad()` only for plain tk widgets.
  - CTk frames refuse `bind_all`, so the calculator keys are bound on the main window.
- **Formatting rules (don't change without asking):**
  - Display numbers go through `format_measure` / `format_money`, which use `Decimal` with ROUND_HALF_UP.
  - Money always shows 2 decimals, with zeros kept.
  - `THREE_DECIMAL_UNITS` (kg, L, km, metric tonne) and Coins-tab grams show up to 3 decimals.
  - Everything else shows up to 2 decimals, with trailing zeros dropped.
  - Tiny values get extra decimals, up to `MAX_DECIMALS`, and below that show `TINY_TEXT` ("less than 0.000000001").
  - The halachic equivalence lists use the older `format_number` instead.
- **Calculator tab:**
  - Expressions are evaluated safely through `ast`, with a whitelist of node types.
  - Each number is limited to `CALC_MAX_DIGITS` (15), and the whole input to `CALC_MAX_INPUT` (31). Hitting a limit shows a short message on the result line. The typed sum steps down from font size 18 to 12 so it stays on one line.
  - Results above `CALC_MAX_RESULT` (1e100) show "Result too large". From `CALC_SCI_FROM` (1e12) up, `format_calc_number` shows short form, e.g. `1.23456789e+30`.
  - Pressing "=" again repeats the last + − × ÷ step (`Calculator.repeat`, from `last_operation`). Clicking a history line clears it, so "=" straight after doesn't repeat a step from an earlier sum.
  - After an answer, a digit starts a new number but an operator carries the answer on (`Calculator.answer_shown`). A number sent from another tab, or a history answer, works the same way, whatever was pressed before.
  - % works like most calculators (`percent_expression`): 50+10% = 55, 50×10% = 5, 50÷10% = 500, and a number on its own is ÷100. × ÷ % pressed before any number are ignored.
  - Key bindings only act while the Calc tab is selected. Ctrl+V pastes a number and Ctrl+C copies the input.
- **Copy and paste:** clicking a result number offers Copy or Send to calculator. Right-clicking an Amount box or the calculator display offers Paste and Copy. Straight after a Copy, the next left click on one of them offers "Paste N" (`_offer_paste`). Ctrl+V in an Amount box works like that Paste (it is bound to `<<Paste>>`): commas are removed, extra decimals rounded, and the whole amount replaced.
- **Typing straight away:** opening a tab puts the cursor in its Amount box with the amount selected (`_focus_amount`), so typing a number replaces it. Bringing back a "Previous" result does the same. The Calculator tab puts the cursor in its own display instead. CustomTkinter gives the bare window the focus as it shows it (twice, in `mainloop`), which left the cursor nowhere. So the window's own `focus_set` / `focus` pass it on to the open tab once the window is built (`_ready`). The tests don't run `mainloop`, so check this by starting the app for real.
- **Opens where it was left**: `config.json` also keeps the open tab and each tab's choices: unit, opinion, Imperial, All opinions, and the Converter's category and units. Amounts aren't kept: every tab opens with 1. `save_config` runs after every change but writes only when something remembered has changed, and does nothing until the window is built (`_ready`). `core.load_config` checks each saved choice and uses the default for any that is missing or no longer valid, so an old or damaged file still works.

### Silver price fetch (fragile, so be careful)

Change this only when asked, and minimally.

- `fetch_silver_price(currency)`:
  - takes `_price_lock`;
  - returns `(price_per_oz, utc_naive_timestamp, price_currency)`, or `(None, None, None)` if no price is available.
- It reads `silver_cache.json` and uses it if the saved price is under 10 minutes old.
- Otherwise it downloads GBP, USD and EUR prices from the BullionVault XML API (`XML_API_URL`). If the requested currency fails, it falls back to GBP or the saved price. `price_currency` tells the UI which currency the price is in.
- `_price_session` uses `_TrustWindowsCertsAdapter` (attached by `_use_windows_certificates()` just before the first download, on the download thread, because reading the Windows certificates takes about 0.7 s), which trusts certifi **plus the Windows certificate store** and turns off `VERIFY_X509_STRICT`. This is needed because some internet filters re-sign secure connections. Don't remove it or replace it with `verify=False`.
- The UI calls the fetch through `_fetch_price_async`, which uses a thread and polls it with `after`. `_coin_request` makes sure only the newest request updates the screen.
- `calc_coin.on_price` shows a short one-line note when the price is offline or in another currency. Keep the note short so it fits the result box.

### Shekel (ILS)

BullionVault has no ILS price, so this is built beside `fetch_silver_price` without changing it.
- `fetch_exchange_rates()` (with `_fx_lock`) downloads ILS, GBP and EUR per USD. It uses Frankfurter (ECB) first and open.er-api.com as a backup. It saves them to `fx_cache.json` and keeps them for `FX_MAX_AGE` (12 hours). If both downloads fail, it uses the saved rates with `fresh=False`.
- `fetch_silver_price_ils()` takes `fetch_silver_price('USD')` and converts it, from GBP if that's all BullionVault returned. It returns `(price, ts, price_currency, rate_fresh)`. If there are no rates at all, it returns the unconverted USD price, and the UI shows "No ILS price: shown in USD".
- `_fetch_price_async` uses it when the currency is ILS. `on_price` takes the optional `rate_fresh` and shows "Offline: last saved exchange rate".

## Constraints

- Don't rename `APPDIR` (`%APPDATA%\JewishMeasurements`). It holds `config.json` (the currency, the Hebrew switch, the open tab and each tab's choices: see **Opens where it was left**), `silver_cache.json`, `fx_cache.json`, `calc_history.json` and `app.log`, a rotating log with every price and exchange-rate check.
- These known issues were left alone on purpose. Don't fix them unprompted:
  - after a partial download failure, a stale saved USD price can show as fresh;
  - an amount of "nan" isn't blocked if it ever gets past the input check.
- The footer email address (`EMAIL`, also in the Android app) is shown in the app on purpose. Clicking it opens a new email.
- Errors inside callbacks are written to `app.log` by `report_callback_exception`, because the .exe has no console.
- The window is a fixed `350x660`, and CTk scales it for DPI. `_place_on_screen` opens it in the middle of the screen's free area, above the taskbar (Windows' own choice put its bottom under the taskbar on a 1366×768 screen). Never `withdraw()` it while building: CustomTkinter then never shows it, and the tests wouldn't notice because they don't run `mainloop()`. Text boxes are sized to fit their content, so check that long results still fit after changing any layout.
- The switches (Imperial, All opinions, עברית) sit in the middle of the window on every measure tab.
- The Converter's rows are Category, Amount, From Unit, Swap, To Unit. A halachic ↔ modern result starts "<amount> <unit> according to:", like the other tabs.
- The Amount and drop-down rows have `FIELD_MARGIN` (52 px) on both sides, so each label and box sit together in the middle (also in the Android app). The boxes must still fit the longest name; `tests/test_app.py` checks it.
