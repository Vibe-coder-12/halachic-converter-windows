"""Halachic Converter: the window.

Everything that doesn't draw on the screen (data tables, calculations, formatting, Hebrew
names, prices, saved files and the calculator's workings) is in halachic_core.py.
"""
import os
import re
import sys
import ctypes
import logging
import threading
import traceback
import webbrowser
import tkinter as tk
from tkinter import font
from types import SimpleNamespace
from logging.handlers import RotatingFileHandler

import customtkinter as ctk

import halachic_core as core

# DPI awareness for Windows to fix scaling issues
if os.name == 'nt':
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI awareness
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # System DPI awareness fallback
        except Exception:
            pass

# Log file: %APPDATA%\JewishMeasurements\app.log (kept under ~1 MB, one old copy as app.log.1).
# Every price check is written here with a timestamp, so you can see what happened.
_log_handler = RotatingFileHandler(str(core.APPDIR / 'app.log'), maxBytes=1_000_000, backupCount=1,
                                   encoding='utf-8')
_log_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s', '%d/%m/%Y %H:%M:%S'))
logging.basicConfig(level=logging.INFO, handlers=[_log_handler])
logging.getLogger('urllib3').setLevel(logging.WARNING)  # keep the network library quiet

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

# ── Look of the app: every colour is set here ─────────────────────────────────
EMAIL = "Kaplin.Halachic.Converter@outlook.com"
WINDOW_WIDTH, WINDOW_HEIGHT = 350, 660   # before DPI scaling
# Left and right margin of the Amount and drop-down rows: each label and its box sit together
# in the middle of the window, the boxes still wide enough for the longest name
FIELD_MARGIN = 52

THEME = dict(
    bg='#F0F2F5',           # window and page background
    card='#FFFFFF',         # input fields, drop-downs, number keys and lists
    result='#EAF1FE',       # the main result card
    result_border='#D3E1FB',
    border='#DDE1E7',
    key_fn='#E4E7EC',       # calculator function keys (C, CE, √ ...)
    text='#1F2328',
    muted='#6B7280',        # field labels, notes
    accent='#2F6FEB',
    accent_dark='#2459C4',  # accent while pressed
    accent_soft='#E1EAFD',  # selected tab, operator keys, selections
    hover='#ECEEF2',
)

# An invisible left-to-right mark after a Hebrew name in a label, so Windows keeps
# "1 אצבע (חזון איש)" in reading order instead of flipping the numbers around it.
# (Text boxes don't need it: _insert_with_hebrew puts their Hebrew in order.)
LRM = '‎'
NBSP = ' '   # no-break space: see _insert_with_hebrew
MONEY_SIGNS = set(core.CURRENCY_SYMBOLS.values())   # £ $ € ₪: bold with the amount after them

def with_lrm(text):
    return core.HEBREW_RE.sub(lambda m: m.group() + LRM, text)

def resource_path(relative_path: str) -> str:
    """Resolve path to bundled files (works in dev and in PyInstaller exe).
    In dev it looks next to this script, whatever folder it is run from."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative_path)

def screen_work_area():
    """(left, top, right, bottom) of the screen without the taskbar, in pixels."""
    if os.name == 'nt':
        try:
            from ctypes import wintypes
            rect = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
                return rect.left, rect.top, rect.right, rect.bottom
        except Exception:
            pass
    return None


class TabPages(ctk.CTkFrame):
    """The app's sections: rounded tab buttons in two rows, above the open page.
    Offers the few ttk.Notebook methods the app uses: add, select, tabs."""
    PER_ROW = 4  # tab buttons in each row

    def __init__(self, master, font):
        super().__init__(master, fg_color='transparent', corner_radius=0)
        self.font = font
        self.bar = ctk.CTkFrame(self, fg_color='transparent', corner_radius=0)
        self.bar.pack(fill='x', padx=10, pady=(10, 2))
        self.body = ctk.CTkFrame(self, fg_color='transparent', corner_radius=0)
        self.body.pack(fill='both', expand=True)
        self.body.grid_rowconfigure(0, weight=1)
        self.body.grid_columnconfigure(0, weight=1)
        self._pages, self._titles, self._buttons, self._callbacks = [], [], [], []
        self._current = None

    def new_page(self):
        return ctk.CTkFrame(self.body, fg_color='transparent', corner_radius=0)

    def add(self, page, text):
        button = ctk.CTkButton(self.bar, text=text, font=self.font, height=30, width=20, corner_radius=8,
                               border_width=1, command=lambda: self.select(page))
        self._pages.append(page)
        self._titles.append(text)
        self._buttons.append(button)
        # Lay the buttons out on a 12-column grid, so each row fills the width evenly
        # (4 buttons -> 3 columns each, 3 buttons -> 4 columns each)
        for col in range(12):
            self.bar.grid_columnconfigure(col, weight=1, uniform='tabs')
        for start in range(0, len(self._buttons), self.PER_ROW):
            row = self._buttons[start:start + self.PER_ROW]
            span = 12 // len(row)
            for i, b in enumerate(row):
                b.grid(row=start // self.PER_ROW, column=i * span, columnspan=span, sticky='ew', padx=2, pady=2)
        if self._current is None:
            self.select(page)
        else:
            self._paint_buttons()    # give the new button its colours straight away

    def _paint_buttons(self):
        """The open tab is light blue with a blue border and blue text;
        the others are separate white buttons with a grey border."""
        for p, button in zip(self._pages, self._buttons):
            on = p is self._current
            button.configure(fg_color=THEME['accent_soft'] if on else THEME['card'],
                             hover_color=THEME['accent_soft'] if on else THEME['hover'],
                             border_color=THEME['accent'] if on else THEME['border'],
                             text_color=THEME['accent'] if on else THEME['text'])

    def select(self, page=None):
        """select() returns the open page's name; select(page, index or tab name) opens a page.
        Only the open page is on screen. The others aren't laid out or drawn until they
        are first opened, so the window is ready sooner at start-up."""
        if page is None:
            return str(self._current) if self._current is not None else ''
        if isinstance(page, str):   # a tab's name ('Length') or a page's own name
            page = self._titles.index(page) if page in self._titles else self.tabs().index(page)
        if isinstance(page, int):
            page = self._pages[page]
        if page is not self._current:
            if self._current is not None:
                self._current.grid_remove()
            page.grid(row=0, column=0, sticky='nsew')
            self._current = page
        self._paint_buttons()
        for callback in self._callbacks:
            callback()

    def tabs(self):
        return [str(p) for p in self._pages]

    def current_title(self):
        """The open tab's name, e.g. 'Length'."""
        return self._titles[self._pages.index(self._current)] if self._current is not None else ''

    def on_change(self, callback):
        """Call callback() whenever a different page is opened."""
        self._callbacks.append(callback)


class HalachicConverterApp(ctk.CTk):
    RESULT_MAX_LINES = 11     # a longer result scrolls, so the list below it keeps some room
    PREVIOUS_DELAY_MS = 1500  # a result counts as "Previous" once it has shown this long (or Enter is pressed)
    _ready = False            # True once the window is built (see focus_set)

    def __init__(self):
        super().__init__()
        # (Don't withdraw() the window while building it: CustomTkinter would then never show it.)
        self.title("Halachic Converter")
        # The app's own icon in the title bar and taskbar (otherwise CTk shows its default blue one)
        try:
            self.iconbitmap(resource_path("app.ico"))
        except tk.TclError:
            logging.warning("Could not load app.ico for the window icon.")
        # Screen scaling relative to 100% (96 dpi). CustomTkinter already scales the
        # window size and Tk already scales font point sizes, so this is only used
        # for pixel padding on the plain tk widgets (see self.pad).
        self.scale = self.winfo_fpixels('1i') / 96
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.resizable(True, True)
        self.configure(fg_color=THEME['bg'])
        self._coin_request = 0  # used to ignore out-of-date price lookups
        self._after_ids = {}    # pending delayed recalculations, so fast typing only calculates once
        self._calc_incoming = None  # a number sent to the calculator from another tab
        self._offer_paste = False   # True just after a result number was copied
        self._amount_entries = {}   # page name -> its Amount box (see _focus_amount)

        # The saved settings, and where the window was left last time (see save_config)
        config = core.load_config()
        self._saved_config = config   # what config.json holds now

        self.after(100, lambda: threading.Thread(target=core.prefetch_prices, daemon=True).start())

        # Fonts: Segoe UI Variable (Windows 11), or Segoe UI on Windows 10.
        # "Text" is for normal text, "Display" for the big calculator numbers.
        # CTk widgets take CTkFont; the plain tk text boxes, lists and menus take a tuple.
        installed = font.families()
        family = 'Segoe UI Variable Text' if 'Segoe UI Variable Text' in installed else 'Segoe UI'
        display_family = 'Segoe UI Variable Display' if 'Segoe UI Variable Display' in installed else 'Segoe UI'
        self.font = ctk.CTkFont(family=family, size=13)
        self.small_font = ctk.CTkFont(family=family, size=12)
        # Segoe UI Variable has no Hebrew letters, so Windows borrows them from another font
        # and Tk then draws each Hebrew word separately, in the wrong order. Where Hebrew
        # names appear in labels and drop-downs, use Segoe UI, which has Hebrew.
        self.hebrew_font = ctk.CTkFont(family='Segoe UI', size=13)
        self.hebrew_small_font = ctk.CTkFont(family='Segoe UI', size=12)
        self.key_font = ctk.CTkFont(family=display_family, size=18)
        self.menu_font = (family, 10)
        self.display_family = display_family

        self._apply_theme()

        self.validate_cmd = self.register(self._validate_amount)

        # Hebrew names for the halachic units: one setting for all tabs, remembered in config.json
        self.hebrew = tk.BooleanVar(value=config['hebrew'])
        self._translated_menus = []  # (menu, English variable, shown variable)
        self.hebrew.trace_add('write', lambda *args: self._on_hebrew_changed())

        self.copy_label = ctk.CTkLabel(self, text="© " + EMAIL, font=self.small_font,
                                       text_color=THEME['muted'], height=20, cursor="hand2")
        self.copy_label.pack(side="bottom", anchor="e", padx=12, pady=(0, 4))
        self.copy_label.bind("<Button-1>", lambda e: self.open_email())

        self.nb = nb = TabPages(self, self.font)
        nb.pack(expand=True, fill='both')
        self.measure_tabs = {}  # tab title -> its widgets/variables
        for spec in core.MEASURE_TABS.values():
            nb.add(self.create_measure_tab(spec, config['measure'][spec['title']], config['currency']),
                   text=spec['title'])
        nb.add(self.create_converter_tab(config['converter']), text="Converter")
        nb.add(self.create_calculator_tab(), text="Calculator")
        nb.on_change(self._focus_amount)
        # Every choice is remembered as soon as it is made, so the app opens where it was left
        nb.on_change(self.save_config)
        remembered = [self.currency_var, self.category_var, self.from_unit_var, self.to_unit_var]
        for tab in self.measure_tabs.values():
            remembered += [tab.unit, tab.imperial, tab.all_opinions]
            if tab.opinion is not None:
                remembered.append(tab.opinion)
        for var in remembered:
            var.trace_add('write', lambda *args: self.save_config())

        # Menu shown when a result number is clicked
        self.number_menu = tk.Menu(self, tearoff=0, font=self.menu_font)
        self._clicked_number = ""
        self.number_menu.add_command(label="Copy", command=self._copy_number)
        self.number_menu.add_command(label="Send to calculator", command=self._send_number_to_calc)
        self.paste_menu = tk.Menu(self, tearoff=0, font=self.menu_font)  # filled by _paste_menu

        # Show every tab's results straight away (amount starts at 1)
        for tab in self.measure_tabs.values():
            tab.recalc()
        self.calc_converter()

        self._place_on_screen()
        nb.select(config['tab'])   # open on the tab that was open last time
        self._ready = True
        self._focus_amount()

    def _place_on_screen(self):
        """Open in the middle of the screen, above the taskbar. (Left to Windows, it opened
        at the top left, and on a 1366x768 screen its bottom was hidden by the taskbar.)"""
        area = screen_work_area()
        if not area:
            return
        left, top, right, bottom = area
        width = self._apply_window_scaling(WINDOW_WIDTH)
        height = self._apply_window_scaling(WINDOW_HEIGHT)
        # Title bar and borders (Windows 10/11 also has invisible 8-pixel resize borders)
        outer_width, outer_height = width + round(16 * self.scale), height + round(39 * self.scale)
        x = left + max(0, (right - left - outer_width) // 2)
        y = top + max(0, (bottom - top - outer_height) // 2)
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+{x}+{y}")

    def save_config(self):
        """Remember the settings and where the window was left, so the next start opens there
        (core.load_config reads them back). Called after every change once the window is built.
        config.json is only written when something remembered has changed (a write takes ~1 ms)."""
        if not self._ready:
            return
        config = {
            'currency': self.currency_var.get(),
            'hebrew': self.hebrew.get(),
            'tab': self.nb.current_title(),
            'measure': {title: {'unit': tab.unit.get(),
                                'opinion': tab.opinion.get() if tab.opinion is not None else None,
                                'imperial': tab.imperial.get(),
                                'all_opinions': tab.all_opinions.get()}
                        for title, tab in self.measure_tabs.items()},
            'converter': {'category': self.category_var.get(), 'from': self.from_unit_var.get(),
                          'to': self.to_unit_var.get()},
        }
        if config != self._saved_config:
            core.save_config(config)
            self._saved_config = config

    def report_callback_exception(self, exc_type, exc, tb):
        """An error inside a button, key or timer callback: write it to app.log
        (the .exe has no console). For a very deep error, only where it started and
        where it ended are kept."""
        try:
            frames = traceback.extract_tb(tb)
            if len(frames) > 30:
                lines = (traceback.format_list(frames[:15]) + [f"  ... {len(frames) - 25} more ...\n"]
                         + traceback.format_list(frames[-10:]))
            else:
                lines = traceback.format_list(frames)
            details = "".join(lines) + f"{exc_type.__name__}: {exc}"
        except Exception:
            details = f"{exc_type.__name__}: {exc}"
        logging.error("Unexpected error:\n%s", details)

    def destroy(self):
        # Cancel recalculations still waiting to run, so closing the window
        # doesn't leave Tk trying to call them afterwards
        for after_id in list(self._after_ids.values()):
            try:
                self.after_cancel(after_id)
            except tk.TclError:
                pass
        self._after_ids.clear()
        super().destroy()

    def open_email(self):
        webbrowser.open("mailto:" + EMAIL)

    # ── Look ─────────────────────────────────────────────────────────────────
    def _apply_theme(self):
        """Colours for the plain tk pop-up menu, and for selected text in the Amount boxes (the
        same soft blue as in the result boxes). The CTk widgets get theirs when created."""
        T = THEME
        for option, value in (('background', T['card']), ('foreground', T['text']),
                              ('activeBackground', T['accent_soft']), ('activeForeground', T['text']),
                              ('relief', 'flat'), ('borderWidth', 1), ('font', self.menu_font)):
            self.option_add(f'*Menu.{option}', value)
        self.option_add('*Entry.selectBackground', T['accent_soft'])
        self.option_add('*Entry.selectForeground', T['text'])

    def pad(self, n):
        """Pixel padding scaled for the screen's DPI, for plain tk widgets.
        (CTk widgets scale their own padding.)"""
        return int(n * self.scale)

    def _text_box(self, parent, height, main=False):
        """A read-only text box on a rounded card. main=True gives the tinted result card.
        Returns the tk.Text; grid its .card to place it."""
        bg = THEME['result'] if main else THEME['card']
        card = ctk.CTkFrame(parent, fg_color=bg, corner_radius=12, border_width=1,
                            border_color=THEME['result_border'] if main else THEME['border'])
        text = tk.Text(card, height=height, width=1, wrap='word', state='disabled',
                       font=self.menu_font, bg=bg, fg=THEME['text'], relief='flat', bd=0,
                       highlightthickness=0, cursor='arrow',
                       selectbackground=THEME['accent_soft'], selectforeground=THEME['text'],
                       inactiveselectbackground=THEME['accent_soft'])
        # A thin scrollbar, invisible (same colour as the card) when everything fits.
        # It always keeps its place: showing/hiding it would change the text width and
        # wrapping, which can make it flip on and off for ever (a RecursionError crash).
        scrollbar = ctk.CTkScrollbar(card, command=text.yview, width=12, height=20, fg_color='transparent',
                                     button_color=bg, button_hover_color=bg)
        scrollbar.pack(side='right', fill='y', padx=(0, 3), pady=6)
        text.pack(fill='both', expand=True, padx=(self.pad(12), 0), pady=self.pad(9))
        text.card = card
        text.fit = False  # True: the box's height follows its text (see _fit_height)
        if main:
            # The answer stands out: result numbers in bold (the lists below stay plain), and
            # lines that matter less, like when the price was checked, in grey (see _grey_line)
            bold = (self.menu_font[0], self.menu_font[1], 'bold')
            text.tag_configure('num', font=bold)
            text.tag_configure('bold', font=bold)   # a currency sign, bold with its amount
            text.tag_configure('muted', foreground=THEME['muted'])
        shown = [False]

        def on_scroll(first, last):
            needed = not (float(first) <= 0 and float(last) >= 1)
            # Redrawing a CTkScrollbar is slow, and Tk reports the position after every
            # change: skip it while the bar is invisible (everything fits)
            if needed or shown[0]:
                scrollbar.set(first, last)
            if needed != shown[0]:  # CTkScrollbar can't report its colour, so remember it
                shown[0] = needed
                if needed:
                    scrollbar.configure(button_color=THEME['border'], button_hover_color=THEME['muted'])
                else:
                    scrollbar.configure(button_color=bg, button_hover_color=bg)
        text.config(yscrollcommand=on_scroll)
        # The box's width is only known once it is on screen, and long lines wrap
        text.bind('<Configure>', lambda e: text.fit and self._fit_height(text), add='+')
        return text

    def _fit_height(self, widget):
        """Make a result box as tall as its text, counting a long line that wraps as two
        (e.g. "1 × Moneh Shel Kodesh according to Accepted Shiur:"), up to RESULT_MAX_LINES."""
        lines = int(widget.index('end-1c').split('.')[0])
        if widget.winfo_width() > 1:
            try:
                counted = widget.count('1.0', 'end', 'update', 'displaylines')
                if isinstance(counted, tuple):
                    counted = counted[0]
                lines = max(lines, counted or 0)
            except tk.TclError:
                pass
        height = min(max(2, lines), self.RESULT_MAX_LINES)
        if int(widget.cget('height')) != height:
            widget.config(height=height)

    # ── Rows of fields ───────────────────────────────────────────────────────
    def _field_label(self, parent, row, text):
        ctk.CTkLabel(parent, text=text.rstrip(':'), font=self.font, text_color=THEME['muted'],
                     anchor='w').grid(row=row, column=0, sticky='w', padx=(FIELD_MARGIN, 10), pady=3)

    def _add_option_row(self, parent, row, label, default, values, translate=False, pady=3):
        """Label + drop-down on one grid row. Returns (variable, menu widget).
        The variable always holds the English name. translate=True: the menu shows the
        Hebrew names of halachic units while the Hebrew switch is on."""
        self._field_label(parent, row, label)
        var = tk.StringVar(value=default)
        shown = var
        if translate:
            shown = tk.StringVar(value=self.unit_name(default))
            # Keep the English variable and the shown name in step, both ways
            def from_shown(*args):
                english = core.ENGLISH_NAMES.get(shown.get(), shown.get())
                if english != var.get():
                    var.set(english)
            def from_var(*args):
                name = self.unit_name(var.get())
                if name != shown.get():
                    shown.set(name)
            shown.trace_add('write', from_shown)
            var.trace_add('write', from_var)
        T = THEME
        menu = ctk.CTkOptionMenu(parent, values=[self.unit_name(v) for v in values] or [default], variable=shown,
                                 width=120, height=32, corner_radius=8, anchor='w', dynamic_resizing=False,
                                 font=self.hebrew_font if translate else self.font,
                                 dropdown_font=self.hebrew_font if translate else self.font,
                                 fg_color=T['card'], button_color=T['card'], button_hover_color=T['hover'],
                                 text_color=T['text'], dropdown_fg_color=T['card'],
                                 dropdown_hover_color=T['accent_soft'], dropdown_text_color=T['text'])
        menu.grid(row=row, column=1, sticky='ew', padx=(0, FIELD_MARGIN), pady=pady)
        menu.english_values = list(values)
        if translate:
            self._translated_menus.append((menu, var, shown))
        return var, menu

    def _add_amount_row(self, parent, on_enter, row=0, pady=(12, 4)):
        self._field_label(parent, row, "Amount")
        var = tk.StringVar(value="1")
        T = THEME
        entry = ctk.CTkEntry(parent, textvariable=var, width=120, height=32, corner_radius=8, font=self.font,
                             fg_color=T['card'], border_color=T['border'], border_width=1, text_color=T['text'],
                             validate='key', validatecommand=(self.validate_cmd, '%P'))
        entry.grid(row=row, column=1, sticky='ew', padx=(0, FIELD_MARGIN), pady=pady)
        # Blue border while typing in it
        entry.bind('<FocusIn>', lambda e: entry.configure(border_color=T['accent']))
        entry.bind('<FocusOut>', lambda e: entry.configure(border_color=T['border']))
        entry.bind('<Return>', lambda event: on_enter())

        def paste(number):
            text = core.amount_from_paste(number)
            if text is None:
                self.bell()  # negative, or too big for the Amount box
            else:
                var.set(text)
                entry.select_clear()   # an old selection would be left over part of the new number
                entry.icursor('end')

        def ctrl_v(event):
            # Ctrl+V works like the right-click Paste: commas removed, extra decimals rounded,
            # the whole amount replaced. (Tk's own paste deletes the selected amount and then
            # refuses "1,234", which left the box empty.)
            number = self._clipboard_number()
            if number is None:
                self.bell()
            else:
                paste(number)
            return "break"
        entry.bind('<<Paste>>', ctrl_v)
        self._bind_paste(entry, paste, var.get)
        self._amount_entries[str(parent)] = entry
        return var

    def _focus_amount(self):
        """Put the cursor in the open tab's Amount box with the amount selected, so a number
        can be typed straight away (it replaces the one there). Done when a tab is opened.
        The Calculator tab has no Amount box: the cursor goes to its display."""
        entry = self._amount_entries.get(self.nb.select())
        if entry is not None:
            entry.focus_set()   # (Tk waits until the box is on screen, if it isn't yet)
            entry.select_range(0, 'end')
            entry.icursor('end')
        elif self.nb.select() == str(self.calc_tab):
            self.calc_display.focus_set()

    def focus_set(self):
        """CustomTkinter gives the bare window the keyboard focus as it shows it (twice, in
        mainloop), which left the cursor nowhere: the window passes it on to the open tab."""
        if self._ready:
            self._focus_amount()
        else:
            super().focus_set()
    focus = focus_set

    @staticmethod
    def _validate_amount(text):
        return core.valid_amount(text)

    @staticmethod
    def _read_amount(var):
        """The amount in an Amount box as a float, or None if it isn't a usable number yet."""
        try:
            return core.read_amount(var.get())
        except tk.TclError:
            return None

    def _switch(self, parent, text, variable, font=None):
        T = THEME
        return ctk.CTkSwitch(parent, text=text, variable=variable, onvalue=True, offvalue=False,
                             font=font or self.font, text_color=T['text'], switch_width=32, switch_height=17, width=1,
                             fg_color=T['border'], progress_color=T['accent'],
                             button_color='white', button_hover_color='white')

    # ── Hebrew unit names ────────────────────────────────────────────────────
    def unit_name(self, english):
        """A unit's or opinion's name: Hebrew while the switch is on (modern units stay)."""
        return core.unit_name(english, self.hebrew.get())

    def _set_menu_values(self, menu, english_values):
        menu.english_values = list(english_values)
        menu.configure(values=[self.unit_name(v) for v in english_values])

    def _hebrew_switch(self, parent):
        # Labelled in Hebrew, like the Android app; Segoe UI has the Hebrew letters
        return self._switch(parent, "עברית", self.hebrew, font=self.hebrew_font)

    def _on_hebrew_changed(self):
        """Switch every drop-down and result between English and Hebrew names."""
        for menu, var, shown in self._translated_menus:
            self._set_menu_values(menu, menu.english_values)
            shown.set(self.unit_name(var.get()))
        for tab in self.measure_tabs.values():
            tab.recalc(now=True)
        self.calc_converter(now=True)
        self.save_config()

    # ── Recalculating while typing ───────────────────────────────────────────
    def _debounce(self, key, delay_ms, func):
        """Run func after delay_ms, cancelling any earlier pending run with the same key.
        So while typing '120', only the final amount is calculated."""
        if key in self._after_ids:
            self.after_cancel(self._after_ids.pop(key))
        def run():
            self._after_ids.pop(key, None)
            func()
        self._after_ids[key] = self.after(delay_ms, run)

    def _watch(self, variables, key, delay_ms, func):
        """Recalculate automatically whenever any of these variables changes."""
        for var in variables:
            var.trace_add('write', lambda *args: self._debounce(key, delay_ms, func))

    # ── Result boxes ─────────────────────────────────────────────────────────
    def _set_text(self, widget, text, fit=False):
        """Show text in a read-only box. Numbers wrapped by core.mark_numbers become
        clickable. fit=True makes the box as tall as the text."""
        widget.config(state='normal')
        widget.delete('1.0', tk.END)
        for i, part in enumerate(re.split(f'[{core.NUM_START}{core.NUM_END}]', text)):
            # Parts alternate: plain text, number, plain text, number...
            if i % 2:
                if widget.get('end-2c') in MONEY_SIGNS:
                    # "£" in bold with its amount; it isn't part of the number, so it isn't copied
                    widget.tag_add('bold', 'end-2c')
                widget.insert(tk.END, part, ('num',))
            else:
                self._insert_with_hebrew(widget, part)
        widget.fit = fit
        if fit:
            self._fit_height(widget)
        widget.config(state='disabled')

    def _clear_results(self, *boxes):
        for box in boxes:
            self._set_text(box, "")

    @staticmethod
    def _grey_line(widget, start):
        """Show the line that begins with `start` in grey (in a box made with main=True)."""
        index = widget.search(start, '1.0', 'end')
        if index and index.endswith('.0'):   # at the start of a line
            widget.tag_add('muted', index, f'{index} lineend')

    def _insert_with_hebrew(self, widget, text):
        """Insert text into a text box with any Hebrew names in the right order.
        The tk text box draws a line in pieces and Windows reorders Hebrew inside each
        piece, which jumbles it. So each Hebrew name is put in display order here
        (reversed), and each letter gets its own piece (alternating tags force the
        split), so there is nothing left for Windows to reorder."""
        pos = 0
        for match in core.HEBREW_RE.finditer(text):
            widget.insert(tk.END, text[pos:match.start()])
            # No-break spaces keep a name of several words on one line. Split over two
            # lines, its words would read in the wrong order (e.g. "קדש" before "מנה של").
            name = match.group().replace(' ', NBSP)
            for n, letter in enumerate(reversed(name)):
                widget.insert(tk.END, letter, ('he0',) if n % 2 else ('he1',))
            pos = match.end()
        widget.insert(tk.END, text[pos:])

    # ── Clickable result numbers, copy and paste ─────────────────────────────
    def _make_numbers_clickable(self, widget):
        # Numbers are bold in the result cards and plain in the lists; the one under the
        # mouse is underlined
        widget.tag_configure('hover', underline=True)

        def hover(event):
            widget.tag_remove('hover', '1.0', tk.END)
            index = widget.index(f"@{event.x},{event.y}")
            widget.tag_add('hover', *widget.tag_prevrange('num', f"{index}+1c"))
            widget.config(cursor='hand2')

        def unhover(event):
            widget.tag_remove('hover', '1.0', tk.END)
            widget.config(cursor='')

        widget.tag_bind('num', '<Enter>', hover)
        widget.tag_bind('num', '<Motion>', hover)
        widget.tag_bind('num', '<Leave>', unhover)
        widget.tag_bind('num', '<Button-1>', lambda e: self._on_number_click(widget, e))

    def _on_number_click(self, widget, event):
        index = widget.index(f"@{event.x},{event.y}")
        start, end = widget.tag_prevrange('num', f"{index}+1c")
        self._clicked_number = widget.get(start, end).replace(',', '')
        self.number_menu.entryconfigure(0, label=f"Copy {self._clicked_number}")
        self.number_menu.tk_popup(event.x_root, event.y_root)

    def _copy_number(self):
        self._set_clipboard(self._clicked_number)
        self._offer_paste = True  # the next click on an Amount box offers to paste it

    def _set_clipboard(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)

    def _clipboard_number(self):
        """The number on the clipboard (commas removed), or None if it holds something else."""
        try:
            return core.clipboard_number(self.clipboard_get())
        except tk.TclError:
            return None

    def _paste_menu(self, event, paste, copy_text, offer_only=False):
        """Right-click menu (Paste / Copy) for an Amount box or the calculator display.
        offer_only=True (a left click just after Copy) shows it only if there is a number to paste."""
        number = self._clipboard_number()
        if offer_only and number is None:
            return
        menu = self.paste_menu
        menu.delete(0, 'end')
        if number is not None:
            menu.add_command(label=f"Paste {number}", command=lambda: paste(number))
        else:
            menu.add_command(label="Paste", state='disabled')
        if not offer_only:
            menu.add_command(label="Copy", command=lambda: self._set_clipboard(copy_text()))
        # Posted after the click has been handled, so the box still gets its cursor
        self.after(1, lambda: menu.tk_popup(event.x_root, event.y_root))

    def _bind_paste(self, widget, paste, copy_text):
        def on_left_click(event):
            if self._offer_paste:
                self._offer_paste = False
                self._paste_menu(event, paste, copy_text, offer_only=True)
        widget.bind('<Button-3>', lambda e: self._paste_menu(e, paste, copy_text))
        widget.bind('<Button-1>', on_left_click, add='+')

    def _send_number_to_calc(self):
        self._calc_incoming = self._clicked_number
        self.nb.select(self.calc_tab)

    # ── "Previous" line: the last result that stayed on screen ──────────────
    def _add_previous_label(self, parent, row, tab):
        tab.committed = None   # (state, summary) of the result now showing, once it has settled
        tab.previous = None    # (state, summary) of the one before it
        tab.previous_label = ctk.CTkLabel(parent, text="", font=self.hebrew_small_font, text_color=THEME['muted'],
                                          height=18, anchor='w', cursor='hand2')
        tab.previous_label.grid(row=row, column=0, columnspan=2, sticky='w', padx=18)
        tab.previous_label.bind('<Button-1>', lambda e: tab.previous and tab.restore(tab.previous[0]))

    def _note_result(self, tab, state, summary, now=False):
        """Called after each calculation. Once a result has settled, the one before it becomes 'Previous'."""
        summary = with_lrm(summary)
        def commit():
            if tab.committed and tab.committed[0] != state:
                tab.previous = tab.committed
                tab.previous_label.configure(text=f"↩ Previous: {tab.previous[1]}")
            tab.committed = (state, summary)
        key = ('previous', id(tab))
        if now:
            if key in self._after_ids:
                self.after_cancel(self._after_ids.pop(key))
            commit()
        else:
            self._debounce(key, self.PREVIOUS_DELAY_MS, commit)

    # ── Measurement tabs (Coins, Length, Volume, Area, Weight) ───────────────
    def create_measure_tab(self, spec, saved, currency):
        """One measure tab. saved: its choices from last time (see core.load_config)."""
        f = self.nb.new_page()
        f.grid_columnconfigure(1, weight=1)
        tab = SimpleNamespace(spec=spec)
        self.measure_tabs[spec['title']] = tab
        priced = spec.get('priced', False)
        multi = spec.get('multi', False)
        tab.recalc = (lambda now=False: self.calc_coin(tab, now)) if priced else (lambda now=False: self.calc_measure(tab, now))

        tab.amount = self._add_amount_row(f, lambda: tab.recalc(now=True))
        tab.unit, _ = self._add_option_row(f, 1, spec['unit_label'], saved['unit'], list(spec['units']),
                                           translate=True)
        watched = [tab.amount, tab.unit]
        row = 2
        if multi:
            tab.opinion = None
        else:
            tab.opinion, _ = self._add_option_row(f, row, "Opinion:", saved['opinion'], spec['opinions'],
                                                  translate=True)
            watched.append(tab.opinion)
            row += 1
        if priced:
            self.currency_var, _ = self._add_option_row(f, row, "Currency:", currency, core.CURRENCIES)
            watched.append(self.currency_var)
            row += 1

        tab.imperial = tk.BooleanVar(value=saved['imperial'])
        tab.all_opinions = tk.BooleanVar(value=saved['all_opinions'])
        watched += [tab.imperial, tab.all_opinions]
        boxes = ctk.CTkFrame(f, fg_color='transparent', corner_radius=0)
        boxes.grid(row=row, column=0, columnspan=2, pady=(4, 0))   # in the middle of the window
        tab.switch_row = boxes
        self._switch(boxes, "Imperial", tab.imperial).pack(side='left', padx=(0, 10))
        if multi and len(spec.get('main', core.MAIN_OPINIONS)) < len(spec['opinions']):
            self._switch(boxes, "All opinions", tab.all_opinions).pack(side='left', padx=(0, 10))
        self._hebrew_switch(boxes).pack(side='left')
        row += 1

        # Coins waits a little longer before calculating, as it may need to download the price
        self._watch(watched, ('measure', spec['title']), 400 if priced else 150, tab.recalc)

        # The result box grows to fit its lines; the list of equivalents below takes the space left
        tab.result_text = self._text_box(f, 3, main=True)
        tab.result_text.card.grid(row=row, column=0, columnspan=2, padx=12, pady=(8, 0), sticky='ew')
        self._add_previous_label(f, row + 1, tab)
        tab.equiv_text = self._text_box(f, 5)
        tab.equiv_text.card.grid(row=row + 2, column=0, columnspan=2, padx=12, pady=(0, 6), sticky='nsew')
        f.grid_rowconfigure(row + 2, weight=1)
        for box in (tab.result_text, tab.equiv_text):
            self._make_numbers_clickable(box)

        def restore(state):
            tab.amount.set(state['amount'])
            tab.unit.set(state['unit'])
            if tab.opinion is not None:
                tab.opinion.set(state['opinion'])
            tab.imperial.set(state['imperial'])
            self._focus_amount()   # typing then replaces the amount brought back
        tab.restore = restore
        return f

    @staticmethod
    def _tab_state(tab):
        return dict(amount=tab.amount.get(), unit=tab.unit.get(),
                    opinion=tab.opinion.get() if tab.opinion is not None else None,
                    imperial=tab.imperial.get())

    def _show_equivalences(self, tab, amount, unit):
        self._set_text(tab.equiv_text, core.equivalences_text(tab.spec['units'], amount, unit, self.hebrew.get()))

    def calc_measure(self, tab, now=False):
        amount = self._read_amount(tab.amount)
        if amount is None:
            self._clear_results(tab.result_text, tab.equiv_text)
            return
        unit = tab.unit.get()
        opinion = tab.opinion.get() if tab.opinion is not None else None
        text, summary = core.measure_text(tab.spec, amount, unit, opinion, tab.imperial.get(),
                                          tab.all_opinions.get(), self.hebrew.get())
        self._set_text(tab.result_text, text, fit=True)
        self._show_equivalences(tab, amount, unit)
        self._note_result(tab, self._tab_state(tab), summary, now)

    def calc_coin(self, tab, now=False):
        amount = self._read_amount(tab.amount)
        if amount is None:
            self._coin_request += 1  # a price lookup still running mustn't fill the box afterwards
            self._clear_results(tab.result_text, tab.equiv_text)
            return
        coin, opinion = tab.unit.get(), tab.opinion.get()
        currency = self.currency_var.get()
        hebrew = self.hebrew.get()
        query, weight_result, grams, summary = core.coin_parts(amount, coin, opinion, tab.imperial.get(), hebrew)
        self._show_equivalences(tab, amount, coin)
        self._note_result(tab, self._tab_state(tab), summary, now)

        def show(value_str, timestamp_str, note=""):
            text = core.coin_text(query, opinion, weight_result, value_str, timestamp_str, note, hebrew)
            self._set_text(tab.result_text, text, fit=True)
            self._grey_line(tab.result_text, "Checked:")   # when the price was checked matters less

        self._coin_request += 1
        request_id = self._coin_request

        def on_price(price_per_oz, ts, price_currency, rate_fresh=True):
            if request_id != self._coin_request:
                return  # a newer calculation has replaced this one
            show(*core.coin_value(grams, price_per_oz, ts, price_currency, currency, rate_fresh))

        self._fetch_price_async(currency, on_price, on_waiting=lambda: show("Fetching…", "…"))

    def _fetch_price_async(self, currency, on_done, on_waiting):
        """Fetch the silver price on a background thread so the window never freezes.
        on_done(price, ts, price_currency[, rate_fresh]) is called back on the main thread.
        Shekels have no direct price, so they come from fetch_silver_price_ils."""
        result = []

        def worker():
            try:
                if currency == 'ILS':
                    result.append(core.fetch_silver_price_ils())
                else:
                    result.append(core.fetch_silver_price(currency))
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
    def create_converter_tab(self, saved):
        """The Converter. saved: its category and units from last time (see core.load_config)."""
        f = self.nb.new_page()
        f.grid_columnconfigure(1, weight=1)

        # Category first, then Amount
        self.category_var, _ = self._add_option_row(f, 0, "Category:", saved['category'],
                                                    list(core.CONVERTER_CATEGORIES), pady=(12, 4))
        self.converter_amt = self._add_amount_row(f, lambda: self.calc_converter(now=True), row=1, pady=3)
        self.from_unit_var, self.from_unit_menu = self._add_option_row(f, 2, "From Unit:", saved['from'], [],
                                                                       translate=True)

        # Swap button: Etzba -> mm becomes mm -> Etzba
        def swap_units():
            from_unit, to_unit = self.from_unit_var.get(), self.to_unit_var.get()
            self.from_unit_var.set(to_unit)
            self.to_unit_var.set(from_unit)
        ctk.CTkButton(f, text="⇅  Swap", command=swap_units, font=self.small_font, width=90, height=26,
                      corner_radius=8, border_width=1, fg_color=THEME['card'], hover_color=THEME['hover'],
                      border_color=THEME['border'], text_color=THEME['accent']
                      ).grid(row=3, column=1, sticky='w', pady=1)
        self._hebrew_switch(f).grid(row=3, column=1, sticky='e', padx=(0, FIELD_MARGIN))

        self.to_unit_var, self.to_unit_menu = self._add_option_row(f, 4, "To Unit:", saved['to'], [], translate=True)

        self.converter_result_text = self._text_box(f, 10, main=True)
        self.converter_result_text.card.grid(row=5, column=0, columnspan=2, padx=12, pady=(8, 0), sticky='ew')
        self._make_numbers_clickable(self.converter_result_text)

        conv = self.converter_state = SimpleNamespace()
        self._add_previous_label(f, 6, conv)
        def restore(state):
            self.converter_amt.set(state['amount'])
            self.category_var.set(state['category'])  # refills the unit menus first
            self.from_unit_var.set(state['from'])
            self.to_unit_var.set(state['to'])
            self._focus_amount()   # typing then replaces the amount brought back
        conv.restore = restore

        self.last_category = None
        self.category_var.trace_add('write', lambda *args: self.update_menus())
        self.update_menus()
        self._watch([self.converter_amt, self.category_var, self.from_unit_var, self.to_unit_var],
                    'converter', 150, self.calc_converter)
        return f

    def update_menus(self):
        cat = self.category_var.get()
        if cat == self.last_category or cat not in core.CONVERTER_CATEGORIES:
            return
        self.last_category = cat
        units = core.converter_units(cat)
        for menu_widget, var, default_index in ((self.from_unit_menu, self.from_unit_var, 0),
                                                (self.to_unit_menu, self.to_unit_var, 1)):
            self._set_menu_values(menu_widget, units)
            if var.get() not in units:
                var.set(units[min(default_index, len(units) - 1)])

    def calc_converter(self, now=False):
        amount = self._read_amount(self.converter_amt)
        if amount is None:
            self._clear_results(self.converter_result_text)
            return
        cat = self.category_var.get()
        from_unit, to_unit = self.from_unit_var.get(), self.to_unit_var.get()
        shown = core.converter_text(cat, amount, from_unit, to_unit, self.hebrew.get())
        if shown is None:
            return
        text, summary = shown
        self._set_text(self.converter_result_text, text)
        state = dict(amount=self.converter_amt.get(), category=cat, **{'from': from_unit, 'to': to_unit})
        self._note_result(self.converter_state, state, summary, now)

    # ── Calculator tab ───────────────────────────────────────────────────────
    # The calculator's workings are core.Calculator (self.calc); these give the
    # tests and the Android project's comparison test the names they read.
    current_input = property(lambda self: self.calc.current_input,
                             lambda self, value: setattr(self.calc, 'current_input', value))
    last_result = property(lambda self: self.calc.last_result)
    calc_repeat = property(lambda self: self.calc.repeat)
    calc_answer_shown = property(lambda self: self.calc.answer_shown)
    calc_history = property(lambda self: self.calc.history)

    def save_history(self):
        core.save_history(self.calc.history)

    def create_calculator_tab(self):
        calc_tab = self.calc_tab = self.nb.new_page()
        center_frame = ctk.CTkFrame(calc_tab, fg_color='transparent', corner_radius=0)
        center_frame.pack(expand=True, fill='both')

        T = THEME
        display_card = ctk.CTkFrame(center_frame, fg_color=T['card'], corner_radius=12,
                                    border_width=1, border_color=T['border'])
        display_card.pack(padx=12, pady=(10, 6), fill='x')
        self.calc_display = tk.Text(
            display_card,
            height=2,
            width=1,  # stretches to the card
            # Base font 18 so 2 lines fit the bold 18 input line plus the 14 result/error line
            font=(self.display_family, 18),
            bd=0,
            relief="flat",
            highlightthickness=0,
            bg=T['card'],
            fg=T['text'],
            insertbackground=T['text'],
            selectbackground=T['accent_soft'],
            selectforeground=T['text'],
            insertofftime=300,
            insertontime=600,
            wrap='char',
            state='disabled'
        )
        self.calc_display.pack(fill='x', padx=self.pad(12), pady=self.pad(8))
        self.calc_display.tag_configure("input", foreground=T['text'])  # its font is set in update_display
        self.calc_display.tag_configure("result", foreground=T['accent'], font=(self.display_family, 14))
        # The typed sum gets a smaller font as it grows, so it stays on one line
        input_fonts = [font.Font(family=self.display_family, size=size, weight='bold')
                       for size in (18, 16, 14, 12)]

        def update_display():
            display_input = self.calc.display_input()
            self.calc_display.configure(state="normal")
            self.calc_display.delete("1.0", tk.END)
            width = self.calc_display.winfo_width()
            if width < 50:  # not drawn yet
                width = self.pad(298)
            fitting = [f for f in input_fonts if f.measure(display_input) <= width - self.pad(4)]
            self.calc_display.tag_configure("input", font=fitting[0] if fitting else input_fonts[-1])
            self.calc_display.insert("1.0", display_input + "\n", "input")
            self.calc_display.insert("2.0", self.calc.result_text(), "result")
            self.calc_display.configure(state="disabled")
            self.calc_display.see("1.end")

        def history_changed():
            self.save_history()
            if hasattr(self, 'history_list'):
                refresh_history()

        self.calc = core.Calculator(core.load_history(), on_history_change=history_changed)

        def button_click(value):
            self.calc_display.tag_remove("sel", "1.0", tk.END)
            self.calc.press(value)
            update_display()

        def paste_into_calc(number):
            self.calc.paste(number)
            update_display()

        self._bind_paste(self.calc_display, paste_into_calc, lambda: self.calc.current_input)

        def key_press(event):
            # This sees key presses from every tab, so only act while the calculator is showing.
            if self.nb.select() != str(calc_tab):
                return None
            if event.state & 0x4 and event.keysym.lower() in ("v", "c"):  # Ctrl+V / Ctrl+C
                if event.keysym.lower() == "v":
                    number = self._clipboard_number()
                    if number is not None:
                        paste_into_calc(number)
                elif self.calc.current_input:
                    self._set_clipboard(self.calc.current_input)
                return "break"
            if event.keysym in ("Return", "KP_Enter"):
                button_click("=")
            elif event.keysym == "BackSpace":
                button_click("⌫")
            elif event.keysym.lower() == "c":
                button_click("C")
            elif event.char and event.char in "0123456789.+-*/%()":
                button_click(event.char)
            return "break"

        def on_tab_changed():
            # Start fresh each time the calculator tab is opened,
            # or with the number sent from another tab.
            if self.nb.select() == str(calc_tab):
                self.calc.open(self._calc_incoming)
                self._calc_incoming = None
                update_display()
                self.calc_display.focus_set()

        self.nb.on_change(on_tab_changed)
        # CTk frames refuse bind_all, so the keys are bound on the main window
        self.bind_all("<Key>", key_press)
        self.calc_display.bind("<Button-1>", lambda e: self.calc_display.focus_set(), add="+")

        # Key colours: white digits, blue-tinted operators, solid blue "=", grey for the rest
        def key_colours(char):
            if char == '=':
                return T['accent'], 'white', T['accent_dark']
            if char in '÷×-+':
                return T['accent_soft'], T['accent'], '#CFDDFB'
            if char in '0123456789.':
                return T['card'], T['text'], T['hover']
            return T['key_fn'], T['text'], T['border']

        button_frame = ctk.CTkFrame(center_frame, fg_color='transparent', corner_radius=0)
        button_frame.pack(padx=9, pady=(0, 6), fill='x')
        for r, row in enumerate(core.CALC_KEYS):
            for c, char in enumerate(row):
                bg, fg, hover = key_colours(char)
                ctk.CTkButton(button_frame, text=char, font=self.key_font, width=60, height=42, corner_radius=12,
                              command=lambda ch=core.CALC_SYMBOLS.get(char, char): button_click(ch),
                              fg_color=bg, text_color=fg, hover_color=hover
                              ).grid(row=r, column=c, padx=3, pady=3, sticky="nsew")
        for i in range(4):
            button_frame.grid_columnconfigure(i, weight=1, uniform='keys')

        # ── History: newest first; click a line to use its answer ──
        history_head = ctk.CTkFrame(center_frame, fg_color='transparent', corner_radius=0)
        history_head.pack(fill='x', padx=16)
        ctk.CTkLabel(history_head, text="History  ·  click to use the answer", font=self.small_font,
                     text_color=T['muted'], height=20).pack(side='left')
        clear_label = ctk.CTkLabel(history_head, text="Clear", font=self.small_font, text_color=T['accent'],
                                   height=20, cursor='hand2')
        clear_label.pack(side='right')

        history_card = ctk.CTkFrame(center_frame, fg_color=T['card'], corner_radius=12,
                                    border_width=1, border_color=T['border'])
        history_card.pack(fill='both', expand=True, padx=12, pady=(2, 6))
        self.history_list = tk.Listbox(history_card, height=3, width=1, font=self.menu_font, activestyle='none',
                                       exportselection=False, takefocus=False,
                                       bg=T['card'], fg=T['text'], relief='flat', bd=0, highlightthickness=0,
                                       selectbackground=T['accent_soft'], selectforeground=T['text'])
        scrollbar = ctk.CTkScrollbar(history_card, command=self.history_list.yview, width=12,
                                     fg_color='transparent', button_color=T['border'],
                                     button_hover_color=T['muted'])
        self.history_list.config(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y', padx=(0, 4), pady=6)
        self.history_list.pack(side='left', fill='both', expand=True,
                               padx=(self.pad(12), 0), pady=self.pad(8))

        def refresh_history():
            self.history_list.delete(0, tk.END)
            for sum_text, answer in self.calc.history:
                self.history_list.insert(tk.END, f"{sum_text} = {answer}")

        def use_history(event):
            selection = self.history_list.curselection()
            if not selection:
                return
            self.calc.use_history(selection[0])
            self.history_list.selection_clear(0, tk.END)
            update_display()
            self.calc_display.focus_set()

        self.history_list.bind('<<ListboxSelect>>', use_history)
        clear_label.bind('<Button-1>', lambda e: self.calc.clear_history())
        refresh_history()

        update_display()
        return calc_tab


if __name__ == '__main__':
    app = HalachicConverterApp()
    app.mainloop()
