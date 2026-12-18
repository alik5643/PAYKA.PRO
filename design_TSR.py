import sqlite3
import socket
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
import json
import os
import re
import csv
import uuid
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor, wait


# Чёткий рендеринг интерфейса на экранах Windows с масштабированием.
if os.name == "nt":
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except (AttributeError, OSError):
                pass
    except (ImportError, AttributeError, OSError):
        pass


COLORS = {
    "bg": "#f4f6f8",
    "sidebar": "#202b36",
    "sidebar_hover": "#2f3b46",
    "card": "#ffffff",
    "border": "#e2e7ec",
    "text": "#263238",
    "muted": "#7c8793",
    "green": "#17a673",
    "green_dark": "#12865b",
    "blue": "#3e78d8",
    "red": "#d94a4a",
}

ORDER_STATUSES = ("Новый", "В работе", "Ожидает детали", "Готов", "Выдан", "Отменён")
ORDER_STATUS_COLORS = {
    "Новый": "#e7efff",
    "В работе": "#fff1c7",
    "Ожидает детали": "#fde7d3",
    "Готов": "#dff3eb",
    "Выдан": "#e5e9ec",
    "Отменён": "#f7dddd",
}


class TSRApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("TSR — TCP клиент")
        self.geometry("980x620")
        self.minsize(820, 560)
        self.configure(bg=COLORS["bg"])

        self.socket = None
        self.receive_thread = None
        self.running = False

        self._configure_styles()
        self._build_ui()

    def _configure_styles(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Card.TFrame", background=COLORS["card"])
        style.configure("Content.TFrame", background=COLORS["bg"])
        style.configure("CardTitle.TLabel", background=COLORS["card"], foreground=COLORS["muted"], font=("Segoe UI", 10))
        style.configure("CardValue.TLabel", background=COLORS["card"], foreground=COLORS["text"], font=("Segoe UI", 18, "bold"))
        style.configure("Muted.TLabel", background=COLORS["bg"], foreground=COLORS["muted"], font=("Segoe UI", 9))

    def _build_ui(self):
        # Боковая панель в стиле административной CRM-системы
        sidebar = tk.Frame(self, bg=COLORS["sidebar"], width=220)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        brand = tk.Frame(sidebar, bg=COLORS["sidebar"])
        brand.pack(fill="x", pady=(18, 24))
        tk.Label(brand, text="TSR", bg=COLORS["sidebar"], fg="#ffffff",
                 font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=22)
        tk.Label(brand, text="TCP КЛИЕНТ", bg=COLORS["sidebar"], fg="#91a0ae",
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=22, pady=(2, 0))

        self.nav_buttons = {}
        for label in ("Подключение", "Сообщения", "Журнал", "Настройки"):
            button = tk.Button(
                sidebar, text="  " + label, bg=COLORS["sidebar"], fg="#dfe7ec",
                activebackground=COLORS["sidebar_hover"], activeforeground="#ffffff",
                relief="flat", anchor="w", padx=18, pady=11,
                font=("Segoe UI", 11), cursor="hand2",
                command=lambda name=label: self.switch_menu(name),
            )
            button.pack(fill="x", padx=8, pady=2)
            self.nav_buttons[label] = button

        tk.Frame(sidebar, bg="#3a4650", height=1).pack(fill="x", padx=18, pady=(22, 10))
        tk.Label(sidebar, text="Сетевое подключение", bg=COLORS["sidebar"], fg="#91a0ae",
                 font=("Segoe UI", 9)).pack(anchor="w", padx=22)
        self.sidebar_status_dot = tk.Canvas(sidebar, width=10, height=10,
                                            bg=COLORS["sidebar"], highlightthickness=0)
        self.sidebar_status_dot.pack(anchor="w", padx=22, pady=(14, 0))
        self.sidebar_status_dot.create_oval(1, 1, 9, 9, fill=COLORS["red"], outline="")

        self.switch_menu("Подключение")

        # Основная область
        main = ttk.Frame(self, style="Content.TFrame")
        main.pack(side="left", fill="both", expand=True)

        header = tk.Frame(main, bg=COLORS["card"], height=72)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="Подключение", bg=COLORS["card"], fg=COLORS["text"], font=("Segoe UI", 16, "bold")).pack(side="left", padx=24, pady=20)
        tk.Label(header, text="● Не подключено", bg=COLORS["card"], fg=COLORS["red"], font=("Segoe UI", 10)).pack(side="right", padx=24)

        body = ttk.Frame(main, style="Content.TFrame", padding=20)
        body.pack(fill="both", expand=True)

        # Карточки
        cards = tk.Frame(body, bg=COLORS["bg"])
        cards.pack(fill="x")
        self._card(cards, "Хост", "127.0.0.1", 0)
        self._card(cards, "Порт", "5000", 1)
        self._card(cards, "Сообщений", "0", 2)

        # Панель параметров
        connect_card = tk.Frame(body, bg=COLORS["card"], highlightbackground=COLORS["border"], highlightthickness=1)
        connect_card.pack(fill="x", pady=(16, 0))

        tk.Label(connect_card, text="Параметры подключения", bg=COLORS["card"], fg=COLORS["text"], font=("Segoe UI", 12, "bold")).grid(row=0, column=0, columnspan=4, sticky="w", padx=18, pady=(14, 10))

        tk.Label(connect_card, text="Адрес сервера", bg=COLORS["card"], fg=COLORS["muted"], font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", padx=18)
        tk.Label(connect_card, text="Порт", bg=COLORS["card"], fg=COLORS["muted"], font=("Segoe UI", 9)).grid(row=1, column=1, sticky="w", padx=8)

        self.host_entry = tk.Entry(connect_card, font=("Segoe UI", 10), relief="solid", bd=1, highlightthickness=0)
        self.host_entry.insert(0, "127.0.0.1")
        self.host_entry.grid(row=2, column=0, sticky="ew", padx=(18, 8), pady=(4, 16), ipady=6)

        self.port_entry = tk.Entry(connect_card, font=("Segoe UI", 10), relief="solid", bd=1, width=10, highlightthickness=0)
        self.port_entry.insert(0, "5000")
        self.port_entry.grid(row=2, column=1, sticky="ew", padx=8, pady=(4, 16), ipady=6)

        self.connect_button = tk.Button(connect_card, text="Подключиться", bg=COLORS["green"], fg="#ffffff", activebackground=COLORS["green_dark"], activeforeground="#ffffff", relief="flat", font=("Segoe UI", 10, "bold"), padx=16, command=self.toggle_connection, cursor="hand2")
        self.connect_button.grid(row=2, column=2, padx=12, pady=(4, 16), ipady=5)

        connect_card.grid_columnconfigure(0, weight=2)
        connect_card.grid_columnconfigure(1, weight=1)
        connect_card.grid_columnconfigure(2, weight=0)

        # Журнал сообщений
        chat_card = tk.Frame(body, bg=COLORS["card"], highlightbackground=COLORS["border"], highlightthickness=1)
        chat_card.pack(fill="both", expand=True, pady=(16, 0))

        tk.Label(chat_card, text="Журнал сообщений", bg=COLORS["card"], fg=COLORS["text"], font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=18, pady=(12, 8))

        text_frame = tk.Frame(chat_card, bg=COLORS["card"])
        text_frame.pack(fill="both", expand=True, padx=18)
        self.log = tk.Text(text_frame, relief="flat", bg="#fbfcfd", fg=COLORS["text"], font=("Consolas", 9), state="disabled", wrap="word", padx=10, pady=8)
        scrollbar = tk.Scrollbar(text_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=scrollbar.set)
        self.log.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        send_frame = tk.Frame(chat_card, bg=COLORS["card"])
        send_frame.pack(fill="x", padx=18, pady=12)
        self.message_entry = tk.Entry(send_frame, font=("Segoe UI", 10), relief="solid", bd=1, highlightthickness=0)
        self.message_entry.pack(side="left", fill="x", expand=True, ipady=7)
        self.message_entry.bind("<Return>", lambda event: self.send_message())

        send_button = tk.Button(send_frame, text="Отправить", bg=COLORS["blue"], fg="#ffffff", activebackground="#315fa9", activeforeground="#ffffff", relief="flat", font=("Segoe UI", 10, "bold"), padx=16, command=self.send_message, cursor="hand2")
        send_button.pack(side="left", padx=(10, 0), ipady=5)

    def _card(self, parent, title, value, column):
        card = tk.Frame(parent, bg=COLORS["card"], highlightbackground=COLORS["border"], highlightthickness=1)
        card.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 10, 0))
        parent.grid_columnconfigure(column, weight=1)
        tk.Label(card, text=title.upper(), bg=COLORS["card"], fg=COLORS["muted"], font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=14, pady=(10, 2))
        label = tk.Label(card, text=value, bg=COLORS["card"], fg=COLORS["text"], font=("Segoe UI", 16, "bold"))
        label.pack(anchor="w", padx=14, pady=(0, 10))
        setattr(self, {"Хост": "host_card", "Порт": "port_card", "Сообщений": "count_card"}[title], label)

    def add_log(self, text, tag=None):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", f"[{timestamp}] {text}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def toggle_connection(self):
        if self.running:
            self.running = False
            if self.socket:
                try:
                    self.socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    self.socket.close()
                except OSError:
                    pass
            self.connect_button.configure(text="Подключиться", bg=COLORS["green"])
            self.add_log("Соединение закрыто")
            self.sidebar_status_dot.delete("all")
            self.sidebar_status_dot.create_oval(1, 1, 9, 9, fill=COLORS["red"], outline="")
            return

        host = self.host_entry.get().strip()
        try:
            port = int(self.port_entry.get().strip())
        except ValueError:
            messagebox.showerror("Ошибка", "Порт должен быть числом")
            return

        try:
            self.socket = socket.create_connection((host, port), timeout=5)
            self.socket.settimeout(None)
            self.running = True
            self.connect_button.configure(text="Отключиться", bg=COLORS["red"])
            self.add_log(f"Подключено: {host}:{port}")
            self.sidebar_status_dot.delete("all")
            self.sidebar_status_dot.create_oval(1, 1, 9, 9, fill=COLORS["green"], outline="")
            self.host_card.configure(text=host)
            self.port_card.configure(text=str(port))
            self.receive_thread = threading.Thread(target=self.receive_loop, daemon=True)
            self.receive_thread.start()
        except OSError as exc:
            messagebox.showerror("Ошибка подключения", str(exc))

    def receive_loop(self):
        while self.running:
            try:
                data = self.socket.recv(4096)
                if not data:
                    break
                self.after(0, self.add_log, "Получено: " + data.decode("utf-8", errors="replace"))
            except OSError:
                break

        if self.running:
            self.running = False
            self.after(0, self.connection_lost)

    def connection_lost(self):
        self.connect_button.configure(text="Подключиться", bg=COLORS["green"])
        self.add_log("Соединение потеряно")
        self.sidebar_status_dot.delete("all")
        self.sidebar_status_dot.create_oval(1, 1, 9, 9, fill=COLORS["red"], outline="")

    def send_message(self):
        if not self.running or not self.socket:
            messagebox.showwarning("Нет подключения", "Сначала подключитесь к серверу")
            return
        message = self.message_entry.get().strip()
        if not message:
            return
        try:
            self.socket.sendall(message.encode("utf-8"))
            self.add_log("Отправлено: " + message)
            self.message_entry.delete(0, "end")
        except OSError as exc:
            messagebox.showerror("Ошибка отправки", str(exc))


# В собранном EXE данные должны храниться рядом с программой, а не во
# временном каталоге PyInstaller. Если каталог только для чтения, используем AppData.
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

try:
    os.makedirs(APP_DIR, exist_ok=True)
    test_file = os.path.join(APP_DIR, ".write_test")
    with open(test_file, "w", encoding="utf-8"):
        pass
    os.remove(test_file)
except (OSError, PermissionError):
    APP_DIR = os.path.join(os.getenv("LOCALAPPDATA", os.path.expanduser("~")), "ПАЙКА.ПРО")
    os.makedirs(APP_DIR, exist_ok=True)

DB_FILE = os.path.join(APP_DIR, "alt_sc_crm.db")
CONFIG_FILE = os.path.join(APP_DIR, "remonline_config.json")
CLIENTS_DIR = os.path.join(APP_DIR, "clients_data")
os.makedirs(CLIENTS_DIR, exist_ok=True)


def client_file_name(client_id, name):
    safe_name = re.sub(r"[^\w.-]+", "_", name.strip(), flags=re.UNICODE).strip("._")
    safe_name = safe_name or "client"
    return os.path.join(CLIENTS_DIR, f"{client_id}_{safe_name}.json")


def connect_db():
    conn = sqlite3.connect(DB_FILE, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.execute("PRAGMA cache_size = -32768")
    conn.execute("PRAGMA mmap_size = 268435456")
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            comment TEXT,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            device TEXT NOT NULL,
            defect TEXT,
            status TEXT NOT NULL DEFAULT 'Новый',
            cost REAL DEFAULT 0,
            created_at TEXT NOT NULL,
            completed_at TEXT,
            FOREIGN KEY(client_id) REFERENCES clients(id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS parts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            name TEXT NOT NULL,
            quantity INTEGER DEFAULT 1,
            price REAL DEFAULT 0,
            FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE SET NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_client ON orders(client_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_parts_order ON parts(order_id)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'Новая',
            due_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_order ON tasks(order_id)")
    conn.execute("DROP TABLE IF EXISTS users")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sync_tombstones (
            entity TEXT NOT NULL,
            id INTEGER NOT NULL,
            deleted_at TEXT NOT NULL,
            PRIMARY KEY(entity, id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS app_journal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            message TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS balances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            amount REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS finance_transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_balance_id INTEGER,
            to_balance_id INTEGER,
            amount REAL NOT NULL,
            comment TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(from_balance_id) REFERENCES balances(id) ON DELETE SET NULL,
            FOREIGN KEY(to_balance_id) REFERENCES balances(id) ON DELETE SET NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_finance_transfers_created ON finance_transfers(created_at)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shop_sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_date TEXT NOT NULL,
            name TEXT NOT NULL,
            cost REAL DEFAULT 0,
            paid REAL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Продажа',
            seller TEXT,
            comment TEXT,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_shop_sales_date ON shop_sales(sale_date)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shop_sale_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL,
            part_id INTEGER,
            name TEXT NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1,
            price REAL NOT NULL DEFAULT 0,
            cost REAL NOT NULL DEFAULT 0,
            FOREIGN KEY(sale_id) REFERENCES shop_sales(id) ON DELETE CASCADE,
            FOREIGN KEY(part_id) REFERENCES parts(id) ON DELETE SET NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_shop_sale_items_sale ON shop_sale_items(sale_id)")

    # Миграции для баз, созданных предыдущими версиями программы.
    def ensure_column(table, column, definition):
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    ensure_column("orders", "completed_at", "TEXT")
    ensure_column("shop_sales", "comment", "TEXT")
    ensure_column("shop_sale_items", "cost", "REAL NOT NULL DEFAULT 0")
    ensure_column("shop_sales", "created_at", "TEXT")
    conn.commit()
    return conn


def safe_connect_db():
    """Подключается к базе и восстанавливает запуск при повреждённом файле."""
    try:
        return connect_db()
    except sqlite3.DatabaseError:
        pass

    try:
        if os.path.isfile(DB_FILE):
            backup = DB_FILE + ".corrupt-" + datetime.now().strftime("%Y%m%d-%H%M%S")
            os.replace(DB_FILE, backup)
        for suffix in ("-wal", "-shm"):
            sidecar = DB_FILE + suffix
            if os.path.isfile(sidecar):
                os.remove(sidecar)
        return connect_db()
    except (OSError, sqlite3.DatabaseError) as exc:
        raise RuntimeError(f"Не удалось открыть или восстановить базу данных: {exc}")


class AltSCCRM:
    def __init__(self, root):
        self.root = root
        self.root.title("ПАЙКА.ПРО — Сервисный центр")
        self.root.geometry("1120x680")
        self.root.minsize(900, 600)
        self.root.configure(bg=COLORS["bg"])
        self.db = safe_connect_db()

        # Ограничиваем частые обновления интерфейса и не допускаем накопления задач.
        self._search_jobs = {}

        self.socket = None
        self.receive_thread = None
        self.running = False
        self._configure_remonline_styles()

        sidebar = tk.Frame(root, bg=COLORS["sidebar"], width=180)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        self.sidebar = sidebar

        brand = tk.Frame(sidebar, bg=COLORS["sidebar"])
        brand.pack(fill="x", pady=(18, 24))
        self.brand_name = tk.Label(brand, text="ПАЙКА.ПРО", bg=COLORS["sidebar"], fg="#ffffff",
                                   font=("Segoe UI", 16, "bold"))
        self.brand_name.pack(anchor="w", padx=22)
        self.brand_subtitle = tk.Label(brand, text="СЕРВИСНЫЙ ЦЕНТР", bg=COLORS["sidebar"], fg="#91a0ae",
                                       font=("Segoe UI", 8, "bold"))
        self.brand_subtitle.pack(anchor="w", padx=22, pady=(2, 0))

        self._build_brand_logo(brand)

        self.notebook = ttk.Notebook(root)
        self.nav_buttons = {}
        self._animation_jobs = {}
        self.order_table_columns = {
            "check": {"label": "# / чекбокс", "width": 28, "visible": False},
            "id": {"label": "#", "width": 45, "visible": True},
            "device": {"label": "Устройство", "width": 130, "visible": True},
            "defect": {"label": "Неисправность", "width": 170, "visible": True},
            "status": {"label": "Статус", "width": 105, "visible": True},
            "cost": {"label": "Цена", "width": 90, "visible": True},
            "client": {"label": "Клиент", "width": 150, "visible": True},
            "responsible": {"label": "Ответственный", "width": 120, "visible": True},
            "created": {"label": "Дата создания", "width": 110, "visible": True},
            "due": {"label": "Крайний срок", "width": 100, "visible": True},
        }

        menu = (
            ("Заявки", 0),
            ("Магазин", 1),
            ("Клиенты", 2),
            ("Запчасти", 3),
            ("Финансы", 4),
            ("TCP", 5),
        )
        for label, index in menu:
            button = tk.Button(
                sidebar, text="  " + label, bg=COLORS["sidebar"], fg="#dfe7ec",
                activebackground=COLORS["sidebar_hover"], activeforeground="#ffffff",
                relief="flat", anchor="w", padx=18, pady=11,
                font=("Segoe UI", 11), cursor="hand2",
                command=lambda i=index, name=label: self.switch_tab(i, name),
            )
            button.pack(fill="x", padx=8, pady=2)
            self.nav_buttons[label] = button

        tk.Frame(sidebar, bg="#3a4650", height=1).pack(fill="x", padx=18, pady=(22, 10))
        tk.Label(sidebar, text="Локальная база", bg=COLORS["sidebar"], fg="#91a0ae",
                 font=("Segoe UI", 9)).pack(anchor="w", padx=22)
        tk.Label(sidebar, text="Без учетной записи", bg=COLORS["sidebar"], fg="#ffffff",
                 font=("Segoe UI", 9)).pack(anchor="w", padx=22, pady=(14, 4))

        content = tk.Frame(root, bg=COLORS["bg"])
        content.pack(side="left", fill="both", expand=True)
        self.content = content

        header = tk.Frame(content, bg=COLORS["card"], height=52)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Frame(header, bg=COLORS["border"], height=1).pack(side="bottom", fill="x")
        self.section_title = tk.Label(header, text="Заявки", bg=COLORS["card"], fg=COLORS["text"],
                                      font=("Segoe UI", 15, "bold"))
        self.section_title.pack(side="left", padx=16, pady=10)
        tk.Label(header, text="● Онлайн", bg=COLORS["card"], fg=COLORS["green"],
                 font=("Segoe UI", 10, "bold")).pack(side="right", padx=24)

        self.notebook.pack(fill="both", expand=True, padx=8, pady=6)

        self.orders_tab = ttk.Frame(self.notebook)
        self.shop_tab = ttk.Frame(self.notebook)
        self.clients_tab = ttk.Frame(self.notebook)
        self.parts_tab = ttk.Frame(self.notebook)
        self.finance_tab = ttk.Frame(self.notebook)
        self.tcp_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.orders_tab)
        self.notebook.add(self.shop_tab)
        self.notebook.add(self.clients_tab)
        self.notebook.add(self.parts_tab)
        self.notebook.add(self.finance_tab)
        self.notebook.add(self.tcp_tab)

        self.build_orders()
        self.build_shop()
        self.build_clients()
        self.build_parts()
        self.build_finance()
        self.build_tcp()
        self.restore_app_state()
        self.switch_tab(0, "Заявки")

        self._fullscreen = False
        self._normal_geometry = None
        self._responsive_pending = None
        self.root.bind("<F11>", self.toggle_fullscreen)
        self.root.bind("<Escape>", self.exit_fullscreen)
        self.root.bind("<Control-n>", lambda event: self.open_order_window())
        self.root.bind("<Control-f>", lambda event: self.focus_order_search())
        self.root.bind("<Configure>", self._on_main_window_configure)

    def _build_brand_logo(self, brand):
        """Отключает внешний файл логотипа; в интерфейсе используется бренд ПАЙКА.ПРО."""
        self.brand_logo = None
        self.brand_logo_normal = None
        self.brand_logo_compact = None
        self.brand_name.configure(text="ПАЙКА.ПРО", font=("Segoe UI", 16, "bold"))
        self.brand_subtitle.configure(text="СЕРВИСНЫЙ ЦЕНТР", font=("Segoe UI", 8, "bold"))

    def _configure_remonline_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TNotebook", background=COLORS["bg"], borderwidth=0)
        # В приложении есть собственная боковая навигация.
        # Скрываем стандартную полоску вкладок Notebook, чтобы не было дублирования.
        style.layout("TNotebook.Tab", [])
        style.configure("TNotebook.Tab", padding=(0, 0), background=COLORS["bg"])
        style.map("TNotebook.Tab", background=[("selected", COLORS["bg"])])
        style.configure("TFrame", background=COLORS["bg"])
        style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"],
                        font=("Segoe UI", 9))
        style.configure("TLabelframe", background=COLORS["bg"], borderwidth=1, relief="solid")
        style.configure("TLabelframe.Label", background=COLORS["bg"], foreground=COLORS["muted"],
                        font=("Segoe UI", 9, "bold"))
        style.configure("TButton", background=COLORS["green"], foreground="#ffffff",
                        borderwidth=0, focusthickness=0, font=("Segoe UI", 9, "bold"), padding=(8, 5))
        style.map("TButton", background=[("active", COLORS["green_dark"]), ("pressed", COLORS["green_dark"])],
                  foreground=[("active", "#ffffff")])
        style.configure("TEntry", fieldbackground="#ffffff", foreground=COLORS["text"],
                        borderwidth=1, relief="solid", padding=4)
        style.configure("TCombobox", fieldbackground="#ffffff", foreground=COLORS["text"],
                        borderwidth=1, padding=4)
        style.map("TEntry", fieldbackground=[("!disabled", "#ffffff")])
        style.configure("Treeview", background="#ffffff", fieldbackground="#ffffff",
                        foreground=COLORS["text"], borderwidth=0, rowheight=36,
                        font=("Segoe UI", 9))
        style.configure("Treeview.Heading", background="#f8fafc", foreground=COLORS["text"],
                        borderwidth=0, font=("Segoe UI", 9, "bold"), padding=(8, 9))
        style.map("Treeview", background=[("selected", "#edf3ff")], foreground=[("selected", COLORS["text"])])
        style.configure("Vertical.TScrollbar", background=COLORS["border"], troughcolor="#f7f9fb", borderwidth=0)

    def save_app_state(self):
        """Сохраняет окно, сетевые параметры и выбранный раздел приложения."""
        try:
            state = {
                "geometry": self.root.geometry(),
                "host": getattr(self, "host_entry", None).get().strip() if hasattr(self, "host_entry") else "127.0.0.1",
                "port": getattr(self, "port_entry", None).get().strip() if hasattr(self, "port_entry") else "5000",
                "tcp_role": getattr(self, "tcp_role", None).get() if hasattr(self, "tcp_role") else "Устройство",
                "active_tab": getattr(self, "_active_tab_name", "Заявки"),
                "order_columns": json.dumps(self.order_table_columns, ensure_ascii=False),
            }
            with open(CONFIG_FILE, "w", encoding="utf-8") as config:
                json.dump(state, config, ensure_ascii=False, indent=2)
            for key, value in state.items():
                self.db.execute(
                    "INSERT INTO app_settings(key,value) VALUES(?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, str(value)),
                )
            self.db.commit()
        except (OSError, sqlite3.Error, tk.TclError):
            try:
                self.db.rollback()
            except sqlite3.Error:
                pass

    def restore_app_state(self):
        """Восстанавливает сохранённые параметры и данные интерфейса."""
        state = {}
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as config:
                state = json.load(config)
        except (OSError, json.JSONDecodeError):
            pass

        if not state:
            try:
                rows = self.db.execute("SELECT key,value FROM app_settings").fetchall()
                state = {key: value for key, value in rows}
            except sqlite3.Error:
                state = {}

        geometry = state.get("geometry")
        if geometry:
            try:
                match = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", str(geometry).strip())
                if match:
                    width, height = int(match.group(1)), int(match.group(2))
                    x, y = int(match.group(3)), int(match.group(4))
                    screen_width = self.root.winfo_screenwidth()
                    screen_height = self.root.winfo_screenheight()
                    if 980 <= width <= screen_width and 620 <= height <= screen_height:
                        if x > screen_width - 100 or y > screen_height - 100:
                            x = max(0, (screen_width - width) // 2)
                            y = max(0, (screen_height - height) // 2)
                        self.root.geometry(f"{width}x{height}+{x}+{y}")
                else:
                    self.root.geometry(str(geometry))
            except (tk.TclError, ValueError):
                pass
        if hasattr(self, "host_entry"):
            host = str(state.get("host", "127.0.0.1")).strip()
            self.host_entry.delete(0, "end")
            self.host_entry.insert(0, host)
        if hasattr(self, "port_entry"):
            port = str(state.get("port", "5000")).strip()
            self.port_entry.delete(0, "end")
            self.port_entry.insert(0, port)
        if hasattr(self, "tcp_role"):
            role = str(state.get("tcp_role", "Устройство"))
            if role in ("Устройство", "Сервер"):
                self.tcp_role.set(role)

        tab_titles = {"Заявки": 0, "Магазин": 1, "Клиенты": 2, "Запчасти": 3, "Финансы": 4, "TCP": 5}
        title = str(state.get("active_tab", "Заявки"))
        index = tab_titles.get(title, 0)
        self.switch_tab(index, title if title in tab_titles else "Заявки")

        try:
            saved_columns = json.loads(str(state.get("order_columns", "{}")))
            if isinstance(saved_columns, dict):
                for column, options in saved_columns.items():
                    if column in self.order_table_columns and isinstance(options, dict):
                        self.order_table_columns[column].update({
                            "visible": bool(options.get("visible", True)),
                            "width": int(options.get("width", self.order_table_columns[column]["width"])),
                        })
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        self.apply_order_table_columns()

        try:
            journal = self.db.execute(
                "SELECT message FROM app_journal ORDER BY id DESC LIMIT 500"
            ).fetchall()
            if journal:
                self.tcp_log.configure(state="normal")
                self.tcp_log.insert("end", "".join(row[0] for row in reversed(journal)))
                self.tcp_log.see("end")
                self.tcp_log.configure(state="disabled")
        except sqlite3.Error:
            pass

    def _hex_to_rgb(self, color):
        color = color.lstrip("#")
        return tuple(int(color[i:i + 2], 16) for i in range(0, 6, 2))

    def _rgb_to_hex(self, rgb):
        return "#" + "".join(f"{max(0, min(255, int(value))):02x}" for value in rgb)

    def _animate_widget_colors(self, widget, target_bg=None, target_fg=None, steps=8):
        """Мгновенная смена цвета: анимация кадров не нужна для производительности."""
        try:
            if target_bg:
                widget.configure(bg=target_bg)
            if target_fg:
                widget.configure(fg=target_fg)
        except tk.TclError:
            pass

    def _bind_nav_animation(self, button, name):
        button.bind("<Enter>", lambda event: self._animate_widget_colors(
            button,
            target_bg=COLORS["sidebar_hover"],
            target_fg="#ffffff",
        ))
        button.bind("<Leave>", lambda event: self._animate_widget_colors(
            button,
            target_bg=(COLORS["sidebar_hover"] if name == getattr(self, "_active_tab_name", "Заявки")
                       else COLORS["sidebar"]),
            target_fg="#ffffff" if name == getattr(self, "_active_tab_name", "Заявки")
                       else "#dfe7ec",
        ))

    def switch_tab(self, index, title):
        self.notebook.select(index)
        self._active_tab_name = title
        self.section_title.configure(text=title, fg=COLORS["text"])
        for name, button in self.nav_buttons.items():
            active = name == title
            button.configure(
                bg=COLORS["sidebar_hover"] if active else COLORS["sidebar"],
                fg="#ffffff" if active else "#dfe7ec",
            )

    def _animate_window_reveal(self, window):
        """Безмерцательный показ окна без покадровой прозрачности."""
        try:
            window.attributes("-alpha", 1.0)
        except tk.TclError:
            pass

    def toggle_fullscreen(self, event=None):
        if self._fullscreen:
            self.exit_fullscreen()
        else:
            self._normal_geometry = self.root.geometry()
            self.root.attributes("-fullscreen", True)
            self._fullscreen = True
        return "break"

    def exit_fullscreen(self, event=None):
        if not getattr(self, "_fullscreen", False):
            return None
        self.root.attributes("-fullscreen", False)
        if self._normal_geometry:
            self.root.geometry(self._normal_geometry)
        self._fullscreen = False
        return "break"

    def _on_main_window_configure(self, event=None):
        if event is not None and event.widget is not self.root:
            return
        if getattr(self, "_responsive_pending", None) is not None:
            self.root.after_cancel(self._responsive_pending)
        self._responsive_pending = self.root.after(120, self._apply_responsive_layout)

    def _apply_responsive_layout(self):
        self._responsive_pending = None
        if not hasattr(self, "sidebar"):
            return
        width = self.root.winfo_width()
        compact = width < 1000
        self.sidebar.configure(width=64 if compact else 180)
        if getattr(self, "brand_logo", None) is not None:
            self.brand_logo.configure(
                image=self.brand_logo_compact if compact else self.brand_logo_normal
            )
            self.brand_name.pack_forget()
            self.brand_subtitle.pack_forget()
        if compact:
            if getattr(self, "brand_logo", None) is None:
                self.brand_name.configure(text="RO", font=("Segoe UI", 13, "bold"))
                self.brand_name.pack(anchor="w", padx=22)
            self.brand_subtitle.pack_forget()
            labels = {"Заявки": "З", "Магазин": "М", "Клиенты": "К", "Запчасти": "Ч", "Финансы": "Ф", "TCP": "TCP"}
        else:
            if getattr(self, "brand_logo", None) is None:
                self.brand_name.configure(text="ПАЙКА.ПРО", font=("Segoe UI", 16, "bold"))
                self.brand_name.pack(anchor="w", padx=22)
                self.brand_subtitle.pack(anchor="w", padx=22, pady=(2, 0))
            labels = {"Заявки": "  Заявки", "Магазин": "  Магазин", "Клиенты": "  Клиенты",
                      "Запчасти": "  Запчасти", "Финансы": "  Финансы", "TCP": "  TCP"}
        for name, button in self.nav_buttons.items():
            button.configure(text=labels[name], padx=8 if compact else 18,
                             anchor="center" if compact else "w")

    def build_orders(self):
        # Компактная CRM-панель заявок: основное действие слева, поиск справа.
        toolbar = tk.Frame(self.orders_tab, bg="#ffffff", height=58)
        toolbar.pack(fill="x", padx=10, pady=(8, 6))
        toolbar.pack_propagate(False)

        create_button = tk.Button(
            toolbar, text="  + Новая заявка", bg="#4f74df", fg="#ffffff",
            activebackground="#3e63ca", activeforeground="#ffffff",
            relief="flat", bd=0, cursor="hand2", padx=14,
            font=("Segoe UI", 9, "bold"), command=lambda: self.open_order_window()
        )
        create_button.pack(side="left", padx=(8, 4), pady=10)

        action_frame = tk.Frame(toolbar, bg="#ffffff")
        action_frame.pack(side="left", padx=6)
        for text, command in (
            ("Изменить", lambda: self.open_order_window(edit=True)),
            ("Удалить", self.delete_order),
            ("Синхр.", self.request_sync),
        ):
            tk.Button(action_frame, text=text, bg="#f3f5f7", fg=COLORS["text"],
                      activebackground="#e8edf2", relief="flat", bd=0, cursor="hand2",
                      padx=9, font=("Segoe UI", 9), command=command).pack(side="left", padx=(0, 5), pady=10)

        search = tk.Frame(toolbar, bg="#ffffff")
        search.pack(side="right", padx=8)

        tk.Button(search, text="Фильтр", bg="#f3f5f7", fg=COLORS["text"],
                  activebackground="#e8edf2", activeforeground=COLORS["text"],
                  relief="flat", bd=0, cursor="hand2", padx=10,
                  font=("Segoe UI", 9), command=self.open_order_filter_window
                  ).pack(side="left", padx=(0, 8), pady=12)

        tk.Button(search, text="☷", bg="#f3f5f7", fg=COLORS["text"],
                  activebackground="#e8edf2", activeforeground=COLORS["text"],
                  relief="flat", bd=0, cursor="hand2", width=3,
                  font=("Segoe UI", 11), command=self.open_order_table_settings
                  ).pack(side="left", padx=(0, 8), pady=12)

        self.order_status_filter = ttk.Combobox(
            search, width=14, state="readonly", values=("Все",) + ORDER_STATUSES
        )
        self.order_status_filter.set("Все")
        self.order_status_filter.pack(side="left", padx=(0, 8), pady=12)
        self.order_status_filter.bind("<<ComboboxSelected>>", lambda event: self.refresh_orders())

        self.order_search = ttk.Entry(search, width=28)
        self.order_search.pack(side="left", pady=12)
        self.order_search.insert(0, "Поиск...")
        self.order_search.bind("<FocusIn>", lambda event: self.order_search.delete(0, "end")
                              if self.order_search.get() == "Поиск..." else None)
        self.order_search.bind("<FocusOut>", lambda event: self.order_search.insert(0, "Поиск...")
                               if not self.order_search.get() else None)
        self.order_search.bind("<KeyRelease>", self.on_order_search_modified)
        self.order_search.bind("<Escape>", lambda event: self.clear_order_search())

        self.quick_order_status = ttk.Combobox(search, width=14, state="readonly", values=ORDER_STATUSES)
        self.quick_order_status.set("Новый")
        self.quick_order_status.pack_forget()

        table_frame = tk.Frame(self.orders_tab, bg="#ffffff", highlightbackground="#e2e7ec",
                               highlightthickness=1)
        table_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        columns = ("check", "id", "device", "defect", "status", "cost", "client", "responsible", "created", "due")
        self.orders_tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        headings = ("", "#", "Устройство", "Неисправность", "Статус", "Цена", "Клиент", "Ответственный", "Дата создания", "Готов до")
        widths = (28, 45, 130, 170, 105, 90, 150, 120, 110, 100)
        for column, heading, width in zip(columns, headings, widths):
            self.orders_tree.heading(column, text=heading,
                                     anchor="w" if column not in ("check", "id") else "center")
            self.orders_tree.column(column, width=width, minwidth=28,
                                    anchor="w" if column not in ("check", "id") else "center")
        status_style = {
            "Новый": ("#edf2ff", "#4f74df"),
            "В работе": ("#fff2c7", "#9a7410"),
            "Ожидает детали": ("#fde9da", "#ad6842"),
            "Готов": ("#29d36a", "#ffffff"),
            "Выдан": ("#e6eaed", "#66717d"),
            "Отменён": ("#f8dddd", "#b94b4b"),
        }
        for status, (background, foreground) in status_style.items():
            self.orders_tree.tag_configure("status:" + status, background=background,
                                           foreground=foreground)
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.orders_tree.yview)
        self.orders_tree.configure(yscrollcommand=scrollbar.set)
        self.orders_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.orders_tree.bind("<<TreeviewSelect>>", self.on_order_select)
        self.orders_tree.bind("<Double-1>", self.on_order_double_click)
        self.orders_tree.bind("<Return>", self.on_order_double_click)
        self.orders_tree.bind("<Button-3>", self.on_order_right_click)
        self.orders_tree.tag_configure("oddrow", background="#f8fafb")
        self.orders_tree.tag_configure("evenrow", background="#ffffff")
        self.refresh_orders()

    def build_shop(self):
        toolbar = tk.Frame(self.shop_tab, bg="#ffffff", height=58)
        toolbar.pack(fill="x", padx=10, pady=(8, 6))
        toolbar.pack_propagate(False)

        tk.Button(toolbar, text="  + Новая продажа", bg="#4f74df", fg="#ffffff",
                  activebackground="#3e63ca", activeforeground="#ffffff", relief="flat", bd=0,
                  cursor="hand2", padx=14, font=("Segoe UI", 9, "bold"),
                  command=lambda: self.open_shop_window()).pack(side="left", padx=(8, 4), pady=10)

        tk.Button(toolbar, text="Изменить", bg="#f3f5f7", fg=COLORS["text"],
                  activebackground="#e8edf2", relief="flat", bd=0, cursor="hand2", padx=9,
                  font=("Segoe UI", 9), command=lambda: self.open_shop_window(edit=True)
                  ).pack(side="left", padx=(5, 5), pady=10)
        tk.Button(toolbar, text="Удалить", bg="#f3f5f7", fg=COLORS["text"],
                  activebackground="#e8edf2", relief="flat", bd=0, cursor="hand2", padx=9,
                  font=("Segoe UI", 9), command=self.delete_shop_sale
                  ).pack(side="left", padx=(0, 5), pady=10)

        search = tk.Frame(toolbar, bg="#ffffff")
        search.pack(side="right", padx=8)
        tk.Label(search, text="Поиск", bg="#ffffff", fg=COLORS["muted"],
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 6), pady=12)
        self.shop_search = ttk.Entry(search, width=28)
        self.shop_search.pack(side="left", pady=12)
        self.shop_search.bind("<KeyRelease>", lambda event: self.refresh_shop())

        table_frame = tk.Frame(self.shop_tab, bg="#ffffff", highlightbackground="#e2e7ec",
                               highlightthickness=1)
        table_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        columns = ("check", "id", "date", "name", "paid", "status", "seller")
        self.shop_tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        headings = ("", "#", "Дата продажи", "Наименование", "Оплачено", "Статус", "Продавец")
        widths = (28, 45, 150, 300, 120, 120, 150)
        for column, heading, width in zip(columns, headings, widths):
            self.shop_tree.heading(column, text=heading,
                                   anchor="w" if column not in ("check", "id") else "center")
            self.shop_tree.column(column, width=width, minwidth=28,
                                  anchor="w" if column not in ("check", "id") else "center")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.shop_tree.yview)
        self.shop_tree.configure(yscrollcommand=scrollbar.set)
        self.shop_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.shop_tree.bind("<<TreeviewSelect>>", self.on_shop_select)
        self.shop_tree.bind("<Double-1>", lambda event: self.open_shop_window(edit=True))
        self.refresh_shop()

    def refresh_shop(self):
        if not hasattr(self, "shop_tree"):
            return
        self.shop_tree.delete(*self.shop_tree.get_children())
        query = self.shop_search.get().strip().casefold() if hasattr(self, "shop_search") else ""
        rows = self.db.execute("""
            SELECT id, sale_date, name, cost, paid, status, seller
            FROM shop_sales ORDER BY id DESC
        """).fetchall()
        for row in rows:
            searchable = " ".join("" if value is None else str(value) for value in row).casefold()
            if query and query not in searchable:
                continue
            sale_date = str(row[1] or "").replace("-", ".", 2)
            paid = f"{float(row[4] or 0):,.2f}".replace(",", " ") + " ₽"
            self.shop_tree.insert("", "end", values=("", row[0], sale_date, row[2], paid, row[5], row[6] or ""))

    def on_shop_select(self, event=None):
        selected = self.shop_tree.selection()
        if selected:
            values = self.shop_tree.item(selected[0], "values")
            self.selected_shop_sale_id = int(values[1])

    def open_shop_window(self, edit=False):
        if edit and not hasattr(self, "selected_shop_sale_id"):
            messagebox.showwarning("Ошибка", "Выберите продажу в таблице")
            return

        window = tk.Toplevel(self.root)
        window.withdraw()
        window.title("Изменение продажи" if edit else "Новая продажа")
        window.transient(self.root)
        window.resizable(True, True)
        window.minsize(980, 620)
        window.configure(bg="#f7f9fb")

        width = min(1280, max(980, self.root.winfo_screenwidth() - 80))
        height = min(680, max(620, self.root.winfo_screenheight() - 100))

        titlebar = tk.Frame(window, bg="#ffffff", height=54)
        titlebar.pack(fill="x")
        titlebar.pack_propagate(False)
        tk.Button(titlebar, text="×", command=window.destroy,
                  bg="#ffffff", fg="#263238", activebackground="#f2f4f6",
                  activeforeground="#d94a4a", relief="flat", bd=0,
                  cursor="hand2", font=("Segoe UI", 12)).pack(side="right", padx=12)
        tk.Label(titlebar, text="ИЗМЕНЕНИЕ ПРОДАЖИ" if edit else "НОВАЯ ПРОДАЖА",
                 bg="#ffffff", fg="#263238", font=("Segoe UI", 12, "bold")
                 ).pack(side="left", padx=18)

        body = tk.Frame(window, bg="#f7f9fb")
        body.pack(fill="both", expand=True, padx=10, pady=(8, 10))
        body.grid_columnconfigure(0, weight=0, minsize=360)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        left = tk.Frame(body, bg="#ffffff", highlightbackground="#e2e7ec", highlightthickness=1)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = tk.Frame(body, bg="#ffffff", highlightbackground="#e2e7ec", highlightthickness=1)
        right.grid(row=0, column=1, sticky="nsew")

        def field(label, key, widget=None, value=""):
            cell = tk.Frame(left, bg="#ffffff")
            cell.pack(fill="x", padx=18, pady=(0, 8))
            tk.Label(cell, text=label, bg="#ffffff", fg="#6f7b86",
                     font=("Segoe UI", 8), anchor="w").pack(fill="x", pady=(0, 3))
            if widget is None:
                widget = tk.Entry(cell, font=("Segoe UI", 9), relief="solid", bd=1,
                                  highlightthickness=1, highlightbackground="#dfe5ea",
                                  highlightcolor="#9ab0c4", bg="#ffffff")
            widget.pack(fill="x", ipady=5)
            if value:
                widget.insert(0, value)
            fields[key] = widget

        fields = {}
        seller = ttk.Combobox(left, state="readonly", values=("Мой магазин", "I-Point Surgut"), font=("Segoe UI", 9))
        seller.set("Мой магазин")
        field("Мой магазин", "seller", seller)

        status = ttk.Combobox(left, state="readonly", values=("Продажа", "Продажа в рассрочку", "Возврат"), font=("Segoe UI", 9))
        status.set("Этап не выбран")
        field("Этап", "status", status)

        field("Дата продажи", "date", value=datetime.now().strftime("%Y-%m-%d"))

        money = tk.Frame(left, bg="#ffffff")
        money.pack(fill="x", padx=18, pady=(0, 8))
        for column in range(2):
            money.grid_columnconfigure(column, weight=1)

        tk.Label(money, text="Скидка", bg="#ffffff", fg="#6f7b86", font=("Segoe UI", 8), anchor="w").grid(row=0, column=0, sticky="ew", padx=(0, 5))
        tk.Label(money, text="Оплачено", bg="#ffffff", fg="#6f7b86", font=("Segoe UI", 8), anchor="w").grid(row=0, column=1, sticky="ew", padx=(5, 0))
        fields["discount"] = tk.Entry(money, font=("Segoe UI", 9), relief="solid", bd=1, highlightthickness=1, highlightbackground="#dfe5ea")
        fields["discount"].insert(0, "0")
        fields["discount"].grid(row=1, column=0, sticky="ew", padx=(0, 5), ipady=5)
        fields["paid"] = tk.Entry(money, font=("Segoe UI", 9), relief="solid", bd=1, highlightthickness=1, highlightbackground="#dfe5ea")
        fields["paid"].insert(0, "0")
        fields["paid"].grid(row=1, column=1, sticky="ew", padx=(5, 0), ipady=5)

        comment_cell = tk.Frame(left, bg="#ffffff")
        comment_cell.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        tk.Label(comment_cell, text="Комментарий", bg="#ffffff", fg="#6f7b86",
                 font=("Segoe UI", 8), anchor="w").pack(fill="x", pady=(0, 3))
        fields["comment"] = tk.Text(comment_cell, height=7, font=("Segoe UI", 9), relief="solid", bd=1,
                                    highlightthickness=1, highlightbackground="#dfe5ea")
        fields["comment"].pack(fill="both", expand=True)

        sale_items = []
        if edit:
            row = self.db.execute("""
                SELECT sale_date, paid, status, seller, comment
                FROM shop_sales WHERE id=?
            """, (self.selected_shop_sale_id,)).fetchone()
            if row:
                fields["date"].delete(0, "end")
                fields["date"].insert(0, row[0])
                fields["paid"].delete(0, "end")
                fields["paid"].insert(0, str(row[1]))
                fields["status"].set(row[2] if row[2] else "Продажа")
                fields["seller"].set(row[3] if row[3] else "Мой магазин")
                fields["comment"].insert("1.0", row[4] or "")
            item_rows = self.db.execute("""
                SELECT part_id, name, quantity, price
                FROM shop_sale_items WHERE sale_id=? ORDER BY id
            """, (self.selected_shop_sale_id,)).fetchall()
            sale_items = [{"part_id": r[0], "name": r[1], "quantity": r[2], "price": r[3]}
                          for r in item_rows]

        toolbar = tk.Frame(right, bg="#ffffff", height=58)
        toolbar.pack(fill="x")
        toolbar.pack_propagate(False)
        search = tk.Entry(toolbar, font=("Segoe UI", 9), relief="solid", bd=1,
                          highlightthickness=1, highlightbackground="#dfe5ea")
        search.pack(side="left", fill="x", expand=True, padx=12, pady=12, ipady=5)

        table_frame = tk.Frame(right, bg="#ffffff")
        table_frame.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        items_tree = ttk.Treeview(table_frame,
                                  columns=("name", "quantity", "price", "cost"),
                                  show="headings")
        for column, heading, width in (("name", "НАИМЕНОВАНИЕ", 360),
                                       ("quantity", "КОЛИЧЕСТВО", 110),
                                       ("price", "ЦЕНА, ₽", 110),
                                       ("cost", "СТОИМОСТЬ, ₽", 140)):
            items_tree.heading(column, text=heading)
            items_tree.column(column, width=width, minwidth=80,
                              anchor="w" if column == "name" else "center")
        items_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=items_tree.yview)
        items_tree.configure(yscrollcommand=items_scroll.set)
        items_tree.pack(side="left", fill="both", expand=True)
        items_scroll.pack(side="right", fill="y")

        def refresh_items():
            items_tree.delete(*items_tree.get_children())
            query = search.get().strip().casefold()
            for item in sale_items:
                if query and query not in str(item["name"]).casefold():
                    continue
                quantity = int(item["quantity"])
                price = float(item["price"])
                items_tree.insert("", "end", values=(item["name"], quantity,
                                                       f"{price:.2f}", f"{quantity * price:.2f}"))
            if not sale_items:
                items_tree.insert("", "end", values=("Пока нет товаров", "", "", ""))

        search.bind("<KeyRelease>", lambda event: refresh_items())
        refresh_items()

        def choose_part():
            picker = tk.Toplevel(window)
            picker.title("Выбор товара")
            picker.transient(window)
            picker.configure(bg="#ffffff")
            picker.resizable(False, False)
            picker.geometry("620x430")

            tk.Label(picker, text="ВЫБЕРИТЕ ТОВАР", bg="#ffffff", fg="#263238",
                     font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=14, pady=(12, 8))
            part_search = tk.Entry(picker, font=("Segoe UI", 9), relief="solid", bd=1)
            part_search.pack(fill="x", padx=14, pady=(0, 8), ipady=5)

            frame = tk.Frame(picker, bg="#ffffff")
            frame.pack(fill="both", expand=True, padx=14)
            parts_tree = ttk.Treeview(frame, columns=("id", "name", "quantity", "price"), show="headings")
            for column, heading, width in (("id", "ID", 45), ("name", "Название", 300),
                                           ("quantity", "Кол-во", 90), ("price", "Цена", 100)):
                parts_tree.heading(column, text=heading)
                parts_tree.column(column, width=width, anchor="w" if column == "name" else "center")
            scrollbar = ttk.Scrollbar(frame, orient="vertical", command=parts_tree.yview)
            parts_tree.configure(yscrollcommand=scrollbar.set)
            parts_tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            def load_parts(event=None):
                query = part_search.get().strip().casefold()
                parts_tree.delete(*parts_tree.get_children())
                for row in self.db.execute("SELECT id,name,quantity,price FROM parts ORDER BY id").fetchall():
                    if query and query not in (str(row[0]) + " " + str(row[1])).casefold():
                        continue
                    parts_tree.insert("", "end", values=(row[0], row[1], row[2], f"{float(row[3]):.2f}"))

            part_search.bind("<KeyRelease>", load_parts)
            load_parts()

            def add_selected():
                selected = parts_tree.selection()
                if not selected:
                    messagebox.showwarning("Ошибка", "Выберите товар")
                    return
                values = parts_tree.item(selected[0], "values")
                sale_items.append({"part_id": int(values[0]), "name": values[1],
                                   "quantity": 1, "price": float(values[3])})
                refresh_items()
                picker.destroy()

            actions = tk.Frame(picker, bg="#ffffff", height=55)
            actions.pack(fill="x")
            tk.Button(actions, text="Добавить", bg="#4f74df", fg="#ffffff", relief="flat", bd=0,
                      font=("Segoe UI", 9, "bold"), padx=16,
                      command=add_selected).pack(side="right", padx=14, pady=10, ipady=5)
            tk.Button(actions, text="Отменить", bg="#ffffff", fg="#d94a4a", relief="flat", bd=0,
                      command=picker.destroy).pack(side="right", padx=(0, 8), pady=10, ipady=5)
            parts_tree.bind("<Double-1>", lambda event: add_selected())
            picker.grab_set()

        tk.Button(toolbar, text="+ Товар", bg="#4f74df", fg="#ffffff", relief="flat", bd=0,
                  cursor="hand2", font=("Segoe UI", 9, "bold"), padx=14,
                  command=choose_part).pack(side="right", padx=12, pady=12, ipady=5)

        def remove_selected(event=None):
            selected = items_tree.selection()
            if not selected:
                return
            name = items_tree.item(selected[0], "values")[0]
            for index, item in enumerate(sale_items):
                if item["name"] == name:
                    sale_items.pop(index)
                    break
            refresh_items()

        items_tree.bind("<Delete>", remove_selected)

        def save():
            if not sale_items:
                messagebox.showwarning("Ошибка", "Добавьте хотя бы один товар")
                return
            try:
                discount = float(fields["discount"].get().strip().replace(",", ".") or "0")
                paid = float(fields["paid"].get().strip().replace(",", ".") or "0")
            except ValueError:
                messagebox.showwarning("Ошибка", "Скидка и оплата должны быть числами")
                return

            subtotal = sum(float(item["quantity"]) * float(item["price"]) for item in sale_items)
            cost = max(0.0, subtotal - discount)
            name = ", ".join(item["name"] for item in sale_items)
            comment = fields["comment"].get("1.0", "end").strip()
            sale_status = fields["status"].get()
            if sale_status == "Этап не выбран":
                sale_status = "Продажа"
            values = (fields["date"].get().strip(), name, cost, paid,
                      sale_status, fields["seller"].get().strip(), comment)
            try:
                if edit:
                    sale_id = self.selected_shop_sale_id
                    self.db.execute("""
                        UPDATE shop_sales SET sale_date=?, name=?, cost=?, paid=?, status=?, seller=?, comment=?
                        WHERE id=?
                    """, values + (sale_id,))
                    self.db.execute("DELETE FROM shop_sale_items WHERE sale_id=?", (sale_id,))
                else:
                    cursor = self.db.execute("""
                        INSERT INTO shop_sales(sale_date,name,cost,paid,status,seller,comment,created_at)
                        VALUES(?,?,?,?,?,?,?,?)
                    """, values + (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),))
                    sale_id = cursor.lastrowid
                for item in sale_items:
                    item_cost = int(item["quantity"]) * float(item["price"])
                    self.db.execute("""
                        INSERT INTO shop_sale_items(sale_id,part_id,name,quantity,price,cost)
                        VALUES(?,?,?,?,?,?)
                    """, (sale_id, item["part_id"], item["name"], int(item["quantity"]),
                          float(item["price"]), item_cost))
                self.db.commit()
                self.broadcast_sync_snapshot()
                self.refresh_shop()
                window.destroy()
            except sqlite3.Error as exc:
                self.db.rollback()
                messagebox.showerror("Ошибка базы данных", str(exc))

        footer = tk.Frame(window, bg="#ffffff", height=62)
        footer.pack(fill="x", side="bottom")
        tk.Frame(footer, bg="#e2e7ec", height=1).pack(fill="x", side="top")
        tk.Button(footer, text="Создать" if not edit else "Сохранить",
                  bg="#4f74df", fg="#ffffff", relief="flat", bd=0,
                  cursor="hand2", font=("Segoe UI", 9, "bold"), padx=18,
                  command=save).pack(side="right", padx=18, pady=12, ipady=5)
        tk.Button(footer, text="Отменить", bg="#ffffff", fg="#d94a4a", relief="flat", bd=0,
                  cursor="hand2", font=("Segoe UI", 9), padx=12,
                  command=window.destroy).pack(side="right", padx=(0, 8), pady=12, ipady=5)

        titlebar.winfo_children()[0].configure(command=window.destroy)

        window.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - width) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - height) // 2)
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.deiconify()
        window.lift()
        window.focus_force()
        window.grab_set()

    def delete_shop_sale(self):
        if not hasattr(self, "selected_shop_sale_id"):
            messagebox.showwarning("Ошибка", "Выберите продажу в таблице")
            return
        if not messagebox.askyesno("Удаление", "Удалить выбранную продажу?"):
            return
        try:
            self.db.execute("DELETE FROM shop_sales WHERE id=?", (self.selected_shop_sale_id,))
            self.db.commit()
            del self.selected_shop_sale_id
            self.refresh_shop()
        except sqlite3.Error as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка удаления", str(exc))

    def build_clients(self):
        title = ttk.Frame(self.clients_tab)
        title.pack(fill="x", padx=10, pady=(10, 5))
        ttk.Label(title, text="Клиенты", font=("Segoe UI", 14, "bold")).pack(side="left")
        ttk.Button(title, text="Импорт CSV", command=self.import_clients_csv).pack(side="right")

        form = ttk.Frame(self.clients_tab)
        form.pack(fill="x", padx=10, pady=5)
        labels = ("ФИО:", "Телефон:", "Email:", "Комментарий:")
        names = ("client_name", "client_phone", "client_email", "client_comment")
        widths = (24, 18, 24, 32)
        for index, (label, name, width) in enumerate(zip(labels, names, widths)):
            ttk.Label(form, text=label).grid(row=0, column=index, sticky="w", padx=(0 if index == 0 else 8, 0))
            entry = ttk.Entry(form, width=width)
            entry.grid(row=1, column=index, sticky="ew", padx=(0 if index == 0 else 8, 0), pady=(3, 8))
            setattr(self, name, entry)
            form.grid_columnconfigure(index, weight=1)

        buttons = ttk.Frame(self.clients_tab)
        buttons.pack(fill="x", padx=10, pady=(0, 5))
        ttk.Button(buttons, text="Добавить", command=self.add_client).pack(side="left")
        ttk.Button(buttons, text="Изменить", command=self.update_client).pack(side="left", padx=6)
        ttk.Button(buttons, text="Удалить", command=self.delete_client).pack(side="left", padx=6)

        # Основная таблица клиентов
        table_frame = ttk.Frame(self.clients_tab)
        table_frame.pack(fill="both", expand=True, padx=10, pady=(5, 10))
        columns = ("id", "name", "phone", "email", "comment", "created")
        self.clients_tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        headings = ("ID", "ФИО", "Телефон", "Email", "Комментарий", "Создан")
        widths = (45, 180, 130, 180, 260, 120)
        for column, heading, width in zip(columns, headings, widths):
            self.clients_tree.heading(column, text=heading)
            self.clients_tree.column(column, width=width, minwidth=45)
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.clients_tree.yview)
        self.clients_tree.configure(yscrollcommand=scrollbar.set)
        self.clients_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.clients_tree.bind("<<TreeviewSelect>>", self.on_client_select)

        self.refresh_clients()

    def build_parts(self):
        title = ttk.Frame(self.parts_tab)
        title.pack(fill="x", padx=10, pady=(10, 5))
        ttk.Label(title, text="Запчасти", font=("Segoe UI", 14, "bold")).pack(side="left")

        form = ttk.Frame(self.parts_tab)
        form.pack(fill="x", padx=10, pady=5)
        ttk.Label(form, text="Заявка:").grid(row=0, column=0, sticky="w")
        ttk.Label(form, text="Название:").grid(row=0, column=1, sticky="w", padx=(10, 0))
        ttk.Label(form, text="Количество:").grid(row=0, column=2, sticky="w", padx=(10, 0))
        ttk.Label(form, text="Цена:").grid(row=0, column=3, sticky="w", padx=(10, 0))

        self.part_order = ttk.Combobox(form, width=28, state="readonly")
        self.part_order.grid(row=1, column=0, sticky="ew", pady=(3, 8))
        self.part_name = ttk.Entry(form, width=26)
        self.part_name.grid(row=1, column=1, padx=(10, 0), sticky="ew", pady=(3, 8))
        self.part_quantity = ttk.Entry(form, width=12)
        self.part_quantity.insert(0, "1")
        self.part_quantity.grid(row=1, column=2, padx=(10, 0), sticky="ew", pady=(3, 8))
        self.part_price = ttk.Entry(form, width=12)
        self.part_price.insert(0, "0")
        self.part_price.grid(row=1, column=3, padx=(10, 0), sticky="ew", pady=(3, 8))

        buttons = ttk.Frame(form)
        buttons.grid(row=2, column=0, columnspan=4, sticky="w", pady=(0, 8))
        ttk.Button(buttons, text="Добавить", command=self.add_part).pack(side="left")
        ttk.Button(buttons, text="Изменить", command=self.update_part).pack(side="left", padx=6)
        ttk.Button(buttons, text="Удалить", command=self.delete_part).pack(side="left", padx=6)
        for column in range(4):
            form.grid_columnconfigure(column, weight=1)

        table_frame = ttk.Frame(self.parts_tab)
        table_frame.pack(fill="both", expand=True, padx=10, pady=(5, 10))
        columns = ("id", "order", "name", "quantity", "price")
        self.parts_tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        headings = ("ID", "Заявка", "Название", "Количество", "Цена")
        widths = (45, 300, 260, 100, 100)
        for column, heading, width in zip(columns, headings, widths):
            self.parts_tree.heading(column, text=heading)
            self.parts_tree.column(column, width=width, minwidth=45)
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.parts_tree.yview)
        self.parts_tree.configure(yscrollcommand=scrollbar.set)
        self.parts_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.parts_tree.bind("<<TreeviewSelect>>", self.on_part_select)
        self.refresh_parts()

    def refresh_clients(self):
        for item in self.clients_tree.get_children():
            self.clients_tree.delete(item)
        rows = self.db.execute(
            "SELECT id, name, phone, email, comment, created_at FROM clients ORDER BY id"
        ).fetchall()
        for row in rows:
            self.clients_tree.insert("", "end", values=row)

        self._client_options = {
            str(row[0]): row[1]
            for row in self.db.execute("SELECT id, name FROM clients ORDER BY name").fetchall()
        }

    def on_client_select(self, event=None):
        selected = self.clients_tree.selection()
        if not selected:
            return
        values = self.clients_tree.item(selected[0], "values")
        self.selected_client_id = int(values[0])
        self.client_name.delete(0, "end")
        self.client_name.insert(0, values[1])
        self.client_phone.delete(0, "end")
        self.client_phone.insert(0, values[2] or "")
        self.client_email.delete(0, "end")
        self.client_email.insert(0, values[3] or "")
        self.client_comment.delete(0, "end")
        self.client_comment.insert(0, values[4] or "")

    def add_client(self):
        name = self.client_name.get().strip()
        if not name:
            messagebox.showwarning("Ошибка", "Введите ФИО клиента")
            return
        try:
            cursor = self.db.execute(
                "INSERT INTO clients(name, phone, email, comment, created_at) VALUES (?, ?, ?, ?, ?)",
                (name, self.client_phone.get().strip(), self.client_email.get().strip(),
                 self.client_comment.get().strip(), datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            self.db.commit()
            try:
                self.export_client(cursor.lastrowid)
            except OSError:
                pass
            self.broadcast_sync_snapshot()
            self.clear_client_form()
            self.refresh_clients()
            self.refresh_orders()
        except (sqlite3.Error, OSError) as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка базы данных", str(exc))

    def update_client(self):
        if not hasattr(self, "selected_client_id"):
            messagebox.showwarning("Ошибка", "Выберите клиента в таблице")
            return
        name = self.client_name.get().strip()
        if not name:
            messagebox.showwarning("Ошибка", "Введите ФИО клиента")
            return
        try:
            self.db.execute(
                "UPDATE clients SET name=?, phone=?, email=?, comment=? WHERE id=?",
                (name, self.client_phone.get().strip(), self.client_email.get().strip(),
                 self.client_comment.get().strip(), self.selected_client_id),
            )
            self.export_client(self.selected_client_id)
            self.db.commit()
            self.broadcast_sync_snapshot()
            self.clear_client_form()
            self.refresh_clients()
            self.refresh_orders()
        except (sqlite3.Error, OSError) as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка базы данных", str(exc))

    def delete_client(self):
        if not hasattr(self, "selected_client_id"):
            messagebox.showwarning("Ошибка", "Выберите клиента в таблице")
            return
        if not messagebox.askyesno("Удаление", "Удалить выбранного клиента вместе с его заявками и запчастями?"):
            return

        client_id = self.selected_client_id
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.execute("BEGIN IMMEDIATE")

            order_ids = [row[0] for row in self.db.execute(
                "SELECT id FROM orders WHERE client_id=?", (client_id,)
            ).fetchall()]
            for order_id in order_ids:
                part_ids = [row[0] for row in self.db.execute(
                    "SELECT id FROM parts WHERE order_id=?", (order_id,)
                ).fetchall()]
                for part_id in part_ids:
                    self.mark_synced_deleted("part", part_id)
                self.mark_synced_deleted("order", order_id)

                self.db.execute("DELETE FROM parts WHERE order_id=?", (order_id,))
                self.db.execute("DELETE FROM orders WHERE id=?", (order_id,))

            client_row = self.db.execute(
                "SELECT name FROM clients WHERE id=?", (client_id,)
            ).fetchone()
            client_name = client_row[0] if client_row else "client"
            self.mark_synced_deleted("client", client_id)
            self.db.execute("DELETE FROM clients WHERE id=?", (client_id,))
            self.db.commit()

            try:
                path = client_file_name(client_id, client_name)
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass

            self.broadcast_sync_snapshot()
            self.clear_client_form()
            self.refresh_clients()
            self.refresh_orders()
            self.refresh_parts()
        except sqlite3.Error as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка удаления", str(exc))

    def clear_client_form(self):
        for widget in (self.client_name, self.client_phone, self.client_email, self.client_comment):
            widget.delete(0, "end")
        if hasattr(self, "selected_client_id"):
            del self.selected_client_id

    def import_clients_csv(self):
        path = filedialog.askopenfilename(
            title="Импорт клиентов из CSV",
            filetypes=(("CSV файлы", "*.csv"), ("Все файлы", "*.*")),
        )
        if not path:
            return

        text = None
        for encoding in ("utf-8-sig", "cp1251", "utf-8"):
            try:
                with open(path, "r", encoding=encoding, newline="") as file:
                    text = file.read()
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            messagebox.showerror("Ошибка импорта", "Не удалось прочитать файл CSV")
            return

        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t,")
        except csv.Error:
            dialect = csv.excel

        reader = csv.DictReader(text.splitlines(), dialect=dialect)
        fieldnames = reader.fieldnames or []
        normalized = {
            re.sub(r"[^a-zа-яё0-9]+", "", name.lower(), flags=re.UNICODE): name
            for name in fieldnames
        }

        def find_field(*aliases):
            for alias in aliases:
                key = re.sub(r"[^a-zа-яё0-9]+", "", alias.lower(), flags=re.UNICODE)
                if key in normalized:
                    return normalized[key]
            return None

        name_field = find_field("name", "ФИО", "фио", "клиент")
        phone_field = find_field("phone", "телефон", "тел")
        email_field = find_field("email", "почта", "e-mail")
        comment_field = find_field("comment", "комментарий", "примечание")

        if not name_field:
            messagebox.showerror(
                "Ошибка импорта",
                "В CSV не найдена колонка с именем клиента (name или ФИО)",
            )
            return

        imported = 0
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            for row in reader:
                name = (row.get(name_field) or "").strip()
                if not name:
                    continue
                phone = (row.get(phone_field) or "").strip() if phone_field else ""
                email = (row.get(email_field) or "").strip() if email_field else ""
                comment = (row.get(comment_field) or "").strip() if comment_field else ""
                self.db.execute(
                    "INSERT INTO clients(name, phone, email, comment, created_at) VALUES (?, ?, ?, ?, ?)",
                    (name, phone, email, comment, created_at),
                )
                imported += 1
            self.db.commit()
            self.root.update_idletasks()
            self.broadcast_sync_snapshot()
            self.refresh_clients()
            self.refresh_orders()
            messagebox.showinfo("Импорт CSV", f"Импортировано клиентов: {imported}")
        except (csv.Error, sqlite3.Error, OSError) as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка импорта", str(exc))
        finally:
            self._set_import_busy(False)

    def export_client(self, client_id):
        row = self.db.execute(
            "SELECT id, name, phone, email, comment, created_at FROM clients WHERE id=?", (client_id,)
        ).fetchone()
        if not row:
            return
        data = {
            "id": row[0], "name": row[1], "phone": row[2], "email": row[3],
            "comment": row[4], "created_at": row[5],
        }
        path = client_file_name(row[0], row[1])
        with open(path, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)

    def _set_import_busy(self, busy):
        if hasattr(self, "root"):
            try:
                self.root.configure(cursor="watch" if busy else "")
                self.root.update_idletasks()
            except tk.TclError:
                pass

    def import_orders_csv(self):
        path = filedialog.askopenfilename(
            title="Импорт заявок из CSV",
            filetypes=(("CSV файлы", "*.csv"), ("Все файлы", "*.*")),
        )
        if not path:
            return

        text = None
        for encoding in ("utf-8-sig", "cp1251", "utf-8"):
            try:
                with open(path, "r", encoding=encoding, newline="") as file:
                    text = file.read()
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            messagebox.showerror("Ошибка импорта", "Не удалось прочитать файл CSV")
            return

        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t,")
        except csv.Error:
            dialect = csv.excel

        try:
            reader = csv.DictReader(text.splitlines(), dialect=dialect)
            fieldnames = reader.fieldnames or []
            normalized = {
                re.sub(r"[^a-zа-яё0-9]+", "", name.lower(), flags=re.UNICODE): name
                for name in fieldnames
            }

            def find_field(*aliases):
                for alias in aliases:
                    key = re.sub(r"[^a-zа-яё0-9]+", "", alias.lower(), flags=re.UNICODE)
                    if key in normalized:
                        return normalized[key]
                return None

            device_field = find_field("device", "устройство", "equipment")
            if not device_field:
                messagebox.showerror(
                    "Ошибка импорта",
                    "В CSV не найдена колонка с устройством (device или Устройство)",
                )
                return

            client_id_field = find_field("client_id", "idклиента", "клиентid")
            client_field = find_field("client", "клиент", "фио", "name")
            phone_field = find_field("phone", "телефон", "тел")
            email_field = find_field("email", "почта", "e-mail")
            defect_field = find_field("defect", "неисправность", "проблема", "описание")
            status_field = find_field("status", "статус")
            cost_field = find_field("cost", "стоимость", "цена")
            created_field = find_field("created_at", "created", "создана", "дата")

            imported = 0
            for row in reader:
                device = (row.get(device_field) or "").strip()
                if not device:
                    continue

                client_id = None
                if client_id_field:
                    raw_client_id = (row.get(client_id_field) or "").strip()
                    try:
                        client_id = int(raw_client_id) if raw_client_id else None
                    except ValueError:
                        client_id = None
                    if client_id:
                        exists = self.db.execute("SELECT id FROM clients WHERE id=?", (client_id,)).fetchone()
                        if not exists:
                            client_id = None

                if client_id is None:
                    client_name = (row.get(client_field) or "").strip() if client_field else ""
                    if not client_name:
                        continue
                    existing = self.db.execute(
                        "SELECT id FROM clients WHERE name=? LIMIT 1", (client_name,)
                    ).fetchone()
                    if existing:
                        client_id = existing[0]
                    else:
                        phone = (row.get(phone_field) or "").strip() if phone_field else ""
                        email = (row.get(email_field) or "").strip() if email_field else ""
                        cursor = self.db.execute(
                            "INSERT INTO clients(name, phone, email, comment, created_at) VALUES (?, ?, ?, ?, ?)",
                            (client_name, phone, email, "",
                             datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                        )
                        client_id = cursor.lastrowid

                defect = (row.get(defect_field) or "").strip() if defect_field else ""
                status = (row.get(status_field) or "").strip() if status_field else "Новый"
                if status not in ("Новый", "В работе", "Ожидает детали", "Готов", "Выдан", "Отменён"):
                    status = "Новый"

                try:
                    cost = float((row.get(cost_field) or "0").strip().replace(" ", "").replace("\xa0", "").replace(",", "."))
                except (ValueError, AttributeError):
                    cost = 0

                created_at = (row.get(created_field) or "").strip() if created_field else ""
                if not created_at:
                    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                self.db.execute(
                    "INSERT INTO orders(client_id, device, defect, status, cost, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (client_id, device, defect, status, cost, created_at),
                )
                imported += 1

            self.db.commit()
            self.root.update_idletasks()
            self.broadcast_sync_snapshot()
            self.refresh_clients()
            self.refresh_orders()
            self.refresh_parts()
            messagebox.showinfo("Импорт CSV", f"Импортировано заявок: {imported}")
        except (csv.Error, sqlite3.Error, OSError) as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка импорта", str(exc))
        finally:
            self._set_import_busy(False)

    def _normalize_search_text(self, text):
        """Нормализует поиск: убирает пробелы и учитывает разные раскладки клавиатуры."""
        text = str(text or "").strip().casefold()
        english_to_russian = str.maketrans(
            "qwertyuiop[]asdfghjkl;'zxcvbnm,.`",
            "йцукенгшщзхъфывапролджэячсмитьбюё",
        )
        russian_to_english = str.maketrans(
            "йцукенгшщзхъфывапролджэячсмитьбюё",
            "qwertyuiop[]asdfghjkl;'zxcvbnm,.`",
        )
        text_ru = text.translate(russian_to_english)
        text_en = text.translate(english_to_russian)
        normalized = " ".join(dict.fromkeys((text, text_ru, text_en)))
        return normalized

    def on_order_search_modified(self, event=None):
        if not hasattr(self, "order_search"):
            return
        pending = getattr(self, "order_search_pending", None)
        if pending:
            self.root.after_cancel(pending)
        self.order_search_pending = self.root.after(180, self.refresh_orders)

    def clear_order_search(self):
        if hasattr(self, "order_search"):
            self.order_search.delete(0, "end")
            self.refresh_orders()

    def open_order_filter_window(self):
        """Открывает расширенный фильтр заявок в отдельном окне."""
        window = tk.Toplevel(self.root)
        window.withdraw()
        window.title("Фильтр заявок")
        window.transient(self.root)
        window.resizable(False, False)
        window.configure(bg="#ffffff")

        width, height = 480, 430
        titlebar = tk.Frame(window, bg="#ffffff", height=50)
        titlebar.pack(fill="x")
        titlebar.pack_propagate(False)
        tk.Label(titlebar, text="Фильтр", bg="#ffffff", fg="#263238",
                 font=("Segoe UI", 12, "bold")).pack(side="left", padx=18)
        tk.Button(titlebar, text="×", command=window.destroy, bg="#ffffff",
                  fg="#6f7b86", activebackground="#edf1f4", relief="flat", bd=0,
                  width=3, font=("Segoe UI", 14), cursor="hand2").pack(side="right", padx=8)

        body = tk.Frame(window, bg="#ffffff")
        body.pack(fill="both", expand=True, padx=18, pady=(8, 0))

        def filter_field(label, values=None, default=""):
            cell = tk.Frame(body, bg="#ffffff")
            cell.pack(fill="x", pady=(0, 10))
            tk.Label(cell, text=label, bg="#ffffff", fg="#6f7b86",
                     font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=(0, 4))
            if values is None:
                widget = tk.Entry(cell, font=("Segoe UI", 10), relief="solid", bd=1,
                                  highlightthickness=1, highlightbackground="#dfe5ea",
                                  highlightcolor="#9ab0c4", bg="#ffffff")
            else:
                widget = ttk.Combobox(cell, state="readonly", values=values,
                                      font=("Segoe UI", 10))
            widget.pack(fill="x", ipady=5)
            if default:
                widget.set(default)
            return widget

        self.order_filter_branch = filter_field("Филиал", ("Все", "I-Point Surgut"),
                                               getattr(self, "order_filter_branch_value", "Все"))
        self.order_filter_created = filter_field("Дата создания", default=getattr(self, "order_filter_created_value", ""))
        self.order_filter_completed = filter_field("Дата завершения", default=getattr(self, "order_filter_completed_value", ""))
        self.order_filter_status = filter_field("Этап", ("Все",) + ORDER_STATUSES,
                                                getattr(self, "order_filter_status_value", "Все"))
        self.order_filter_employee = filter_field("Сотрудник", ("Все", "Не назначен", "Диллюшбек"),
                                                  getattr(self, "order_filter_employee_value", "Все"))

        footer = tk.Frame(window, bg="#ffffff", height=62)
        footer.pack(fill="x", side="bottom")
        tk.Frame(footer, bg="#e2e7ec", height=1).pack(fill="x", side="top")

        def apply_filter():
            self.order_filter_branch_value = self.order_filter_branch.get()
            self.order_filter_created_value = self.order_filter_created.get().strip()
            self.order_filter_completed_value = self.order_filter_completed.get().strip()
            self.order_filter_status_value = self.order_filter_status.get()
            self.order_filter_employee_value = self.order_filter_employee.get()

            if self.order_filter_status_value != "Все":
                self.order_status_filter.set(self.order_filter_status_value)
            else:
                self.order_status_filter.set("Все")
            self.refresh_orders()
            window.destroy()

        def reset_filter():
            self.order_filter_branch.set("Все")
            self.order_filter_created.delete(0, "end")
            self.order_filter_completed.delete(0, "end")
            self.order_filter_status.set("Все")
            self.order_filter_employee.set("Все")

            self.order_filter_branch_value = "Все"
            self.order_filter_created_value = ""
            self.order_filter_completed_value = ""
            self.order_filter_status_value = "Все"
            self.order_filter_employee_value = "Все"
            self.order_status_filter.set("Все")
            self.refresh_orders()

        tk.Button(footer, text="Отменить", command=window.destroy,
                  bg="#ffffff", fg="#d94a4a", activebackground="#fff1f1",
                  activeforeground="#d94a4a", relief="solid", bd=1,
                  font=("Segoe UI", 9, "bold"), padx=16,
                  cursor="hand2").pack(side="right", padx=(0, 10), pady=12, ipady=4)
        tk.Button(footer, text="Сохранить", command=apply_filter,
                  bg="#4f74df", fg="#ffffff", activebackground="#3d62c5",
                  activeforeground="#ffffff", relief="flat", bd=0,
                  font=("Segoe UI", 9, "bold"), padx=16,
                  cursor="hand2").pack(side="right", padx=(0, 8), pady=12, ipady=5)
        tk.Button(footer, text="Сбросить", command=reset_filter,
                  bg="#ffffff", fg="#263238", activebackground="#f3f5f7",
                  relief="flat", bd=0, font=("Segoe UI", 9), padx=12,
                  cursor="hand2").pack(side="left", padx=18, pady=12, ipady=5)

        window.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - width) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - height) // 2)
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.deiconify()
        window.lift()
        window.focus_force()
        window.grab_set()

    def apply_order_table_columns(self):
        """Применяет видимость и ширину колонок таблицы заявок."""
        if not hasattr(self, "orders_tree"):
            return
        visible = tuple(
            column for column, options in self.order_table_columns.items()
            if options["visible"]
        )
        self.orders_tree.configure(displaycolumns=visible)
        for column, options in self.order_table_columns.items():
            try:
                self.orders_tree.column(
                    column,
                    width=options["width"],
                    minwidth=28 if options["visible"] else 0,
                    stretch=options["visible"],
                )
            except tk.TclError:
                pass

    def export_orders_csv(self):
        path = filedialog.asksaveasfilename(
            title="Экспорт заявок",
            defaultextension=".csv",
            filetypes=(("CSV файлы", "*.csv"), ("Все файлы", "*.*")),
        )
        if not path:
            return
        visible = [
            column for column, options in self.order_table_columns.items()
            if options["visible"]
        ]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as output:
                writer = csv.writer(output, delimiter=";")
                writer.writerow([self.order_table_columns[c]["label"] for c in visible])
                for item in self.orders_tree.get_children():
                    values = self.orders_tree.item(item, "values")
                    if len(values) >= 10:
                        columns = tuple(
                            values[["check", "id", "device", "defect", "status", "cost", "client", "responsible", "created", "due"].index(c)]
                            for c in visible
                        )
                        writer.writerow(columns)
            messagebox.showinfo("Экспорт", "Таблица заявок экспортирована в CSV")
        except (OSError, csv.Error) as exc:
            messagebox.showerror("Ошибка экспорта", str(exc))

    def open_order_table_settings(self):
        """Открывает панель настройки колонок справа от таблицы."""
        if getattr(self, "order_table_settings_window", None):
            try:
                if self.order_table_settings_window.winfo_exists():
                    self.order_table_settings_window.lift()
                    self.order_table_settings_window.focus_force()
                    return
            except tk.TclError:
                pass

        window = tk.Toplevel(self.root)
        window.withdraw()
        window.title("Настройки таблицы")
        window.transient(self.root)
        window.resizable(False, False)
        window.configure(bg="#ffffff")
        window.attributes("-topmost", True)
        self.order_table_settings_window = window

        width = 300
        height = max(500, self.root.winfo_height() - 4)
        x = self.root.winfo_rootx() + max(0, self.root.winfo_width() - width)
        y = self.root.winfo_rooty() + 2
        window.geometry(f"{width}x{height}+{x}+{y}")

        header = tk.Frame(window, bg="#ffffff", height=52)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="НАСТРОЙКИ ТАБЛИЦЫ", bg="#ffffff", fg="#263238",
                 font=("Segoe UI", 11, "bold")).pack(side="left", padx=16, pady=14)
        tk.Button(header, text="×", command=window.destroy, bg="#ffffff", fg="#6f7b86",
                  activebackground="#edf1f4", relief="flat", bd=0, width=3,
                  font=("Segoe UI", 13), cursor="hand2").pack(side="right", padx=8)

        tabs = tk.Frame(window, bg="#ffffff")
        tabs.pack(fill="x", padx=10, pady=(2, 8))
        table_tab = tk.Button(tabs, text="Таблица", bg="#4f74df", fg="#ffffff",
                              relief="flat", bd=0, font=("Segoe UI", 9, "bold"), pady=7)
        table_tab.pack(side="left", fill="x", expand=True)
        cards_tab = tk.Button(tabs, text="Карточки", bg="#eef2f7", fg="#66717d",
                              relief="flat", bd=0, font=("Segoe UI", 9, "bold"), pady=7)
        cards_tab.pack(side="left", fill="x", expand=True, padx=(4, 0))

        export_label = tk.Label(window, text="ЭКСПОРТ", bg="#ffffff", fg="#263238",
                                font=("Segoe UI", 9, "bold"))
        export_label.pack(anchor="w", padx=16, pady=(8, 4))
        tk.Button(window, text="CSV", bg="#ffffff", fg="#263238",
                  activebackground="#eef2f7", relief="solid", bd=1,
                  cursor="hand2", padx=18, pady=5,
                  command=self.export_orders_csv).pack(anchor="w", padx=16)

        tk.Label(window, text="КОЛОНКИ", bg="#ffffff", fg="#263238",
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=16, pady=(16, 6))

        original_columns = {
            column: dict(options)
            for column, options in self.order_table_columns.items()
        }

        variables = {}

        def preview_column(column, variable):
            """Мгновенно показывает выбранный вариант в таблице без сохранения."""
            self.order_table_columns[column]["visible"] = bool(variable.get())
            self.apply_order_table_columns()

        def cancel_settings():
            for column, options in original_columns.items():
                self.order_table_columns[column].update(options)
            self.apply_order_table_columns()
            try:
                self.order_table_settings_window = None
            except tk.TclError:
                pass
            window.destroy()

        for column, options in self.order_table_columns.items():
            variable = tk.BooleanVar(value=options["visible"])
            variables[column] = variable
            tk.Checkbutton(window, text=options["label"], variable=variable,
                           command=lambda c=column, v=variable: preview_column(c, v),
                           bg="#ffffff", fg="#263238", activebackground="#ffffff",
                           selectcolor="#ffffff", anchor="w", font=("Segoe UI", 9),
                           padx=4).pack(fill="x", padx=14, pady=1)

        footer = tk.Frame(window, bg="#ffffff", height=62)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        def save_settings():
            for column, variable in variables.items():
                self.order_table_columns[column]["visible"] = bool(variable.get())
            self.apply_order_table_columns()
            try:
                self.save_app_state()
            except (OSError, sqlite3.Error, tk.TclError):
                pass
            self.order_table_settings_window = None
            window.destroy()

        tk.Button(footer, text="Сохранить", bg="#17a673", fg="#ffffff",
                  activebackground="#12865b", activeforeground="#ffffff",
                  relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 9, "bold"),
                  padx=16, command=save_settings).pack(side="left", padx=16, pady=12, ipady=5)
        tk.Button(footer, text="Отменить", bg="#ffffff", fg="#d94a4a",
                  activebackground="#fff1f1", relief="flat", bd=0, cursor="hand2",
                  font=("Segoe UI", 9), padx=12, command=cancel_settings
                  ).pack(side="left", padx=(0, 16), pady=12, ipady=5)

        window.bind("<Escape>", lambda event: cancel_settings())
        window.protocol("WM_DELETE_WINDOW", cancel_settings)
        window.deiconify()
        window.lift()
        window.focus_force()

    def focus_order_search(self):
        """Ctrl+F переводит курсор в поиск заявок."""
        if hasattr(self, "order_search"):
            self.switch_tab(0, "Заявки")
            self.order_search.focus_set()
            self.order_search.select_range(0, "end")
        return "break"

    def refresh_orders(self):
        selected_order_id = getattr(self, "selected_order_id", None)
        if hasattr(self, "order_search_pending"):
            del self.order_search_pending

        status_filter = (
            self.order_status_filter.get()
            if hasattr(self, "order_status_filter") else "Все"
        )

        created_filter = getattr(self, "order_filter_created_value", "").strip()
        completed_filter = getattr(self, "order_filter_completed_value", "").strip()

        def normalize_date_filter(value):
            value = str(value or "").strip()
            for date_format in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
                try:
                    return datetime.strptime(value, date_format).strftime("%Y-%m-%d")
                except ValueError:
                    pass
            return ""

        created_filter = normalize_date_filter(created_filter)
        completed_filter = normalize_date_filter(completed_filter)

        if status_filter == "Все":
            rows = self.db.execute("""
                SELECT o.id, c.name, c.phone, o.device, o.defect, o.status, o.cost,
                       o.created_at, o.completed_at
                FROM orders o JOIN clients c ON c.id=o.client_id
                ORDER BY o.id
            """).fetchall()
        else:
            rows = self.db.execute("""
                SELECT o.id, c.name, c.phone, o.device, o.defect, o.status, o.cost,
                       o.created_at, o.completed_at
                FROM orders o JOIN clients c ON c.id=o.client_id
                WHERE o.status=?
                ORDER BY o.id
            """, (status_filter,)).fetchall()

        self.orders_tree.delete(*self.orders_tree.get_children())

        raw_query = self.order_search.get() if hasattr(self, "order_search") else ""
        if raw_query == "Поиск...":
            raw_query = ""
        query = self._normalize_search_text(raw_query)

        id_match = re.fullmatch(r"(?:заказ\s*)?#?\s*(\d+)", query)
        for row in rows:
            if status_filter != "Все" and row[5] != status_filter:
                continue
            if created_filter:
                created_value = str(row[7] or "")[:10]
                if created_value and not created_value.startswith(created_filter):
                    continue
            if completed_filter:
                completed_value = str(row[8] or "")[:10]
                if not completed_value or not completed_value.startswith(completed_filter):
                    continue
            if id_match:
                # Поиск по номеру заявки должен показывать только эту заявку,
                # а не заявки, у которых номер встречается в названии или других полях.
                if str(row[0]) != id_match.group(1):
                    continue
            else:
                searchable = self._normalize_search_text(
                    " ".join("" if value is None else str(value) for value in row)
                )
                searchable_phone = re.sub(r"[^0-9]+", "", str(row[2] or ""))
                if searchable_phone:
                    searchable += " " + searchable_phone
                terms = query.split()
                if terms and not all(term in searchable for term in terms):
                    continue

            created = str(row[7] or "")
            due = str(row[8] or "")
            if created:
                created = created.replace("-", ".", 2)
            if due:
                due = due.replace("-", ".", 2)
            client = str(row[1] or "")
            if row[2]:
                client = f"{client}\n{row[2]}"
            cost = f"{float(row[6] or 0):,.2f}".replace(",", " ") + " ₽"
            table_row = ("", row[0], row[3], row[4] or "", row[5], cost,
                         client, "—", created, due)
            tags = ("status:" + row[5],) if row[5] in ORDER_STATUS_COLORS else ()
            item = self.orders_tree.insert("", "end", values=table_row, tags=tags)

        if hasattr(self, "selected_order_id"):
            del self.selected_order_id

    def on_order_select(self, event=None):
        selected = self.orders_tree.selection()
        if selected:
            values = self.orders_tree.item(selected[0], "values")
            if len(values) > 1:
                self.selected_order_id = int(values[1])

    def on_order_double_click(self, event=None):
        """Открывает заявку в отдельном модальном окне по двойному клику."""
        selected = self.orders_tree.selection()
        if not selected:
            return "break"
        values = self.orders_tree.item(selected[0], "values")
        if len(values) > 1:
            self.selected_order_id = int(values[1])
        self.open_order_window(edit=True)
        return "break"

    def on_order_right_click(self, event=None):
        """Позволяет выбрать строку правой кнопкой перед открытием контекстного действия."""
        if event is None:
            return
        item = self.orders_tree.identify_row(event.y)
        if item:
            self.orders_tree.selection_set(item)
            self.orders_tree.focus(item)
            self.on_order_select()

    def open_order_window(self, edit=False):
        if edit and not hasattr(self, "selected_order_id"):
            messagebox.showwarning("Ошибка", "Выберите заявку в таблице")
            return

        window = tk.Toplevel(self.root)
        window.withdraw()
        window.title("Изменение заявки" if edit else "НОВАЯ ЗАЯВКА")
        window.transient(self.root)
        window.resizable(True, True)
        window.minsize(900, 560)
        window.configure(bg="#f7f9fb")

        screen_width = window.winfo_screenwidth()
        screen_height = window.winfo_screenheight()
        width = min(1120, max(900, screen_width - 80))
        height = min(620, max(560, screen_height - 100))

        # Заголовок окна в стиле RemOnline.
        titlebar = tk.Frame(window, bg="#ffffff", height=52)
        titlebar.pack(fill="x")
        titlebar.pack_propagate(False)
        tk.Label(titlebar, text="Изменение заявки" if edit else "НОВАЯ ЗАЯВКА",
                 bg="#ffffff", fg="#263238", font=("Segoe UI", 12, "bold")).pack(side="left", padx=18)
        tk.Button(titlebar, text="×", command=window.destroy, bg="#ffffff", fg="#6f7b86",
                  activebackground="#edf1f4", relief="flat", bd=0, width=3,
                  font=("Segoe UI", 14), cursor="hand2").pack(side="right", padx=8)

        # Верхняя строка параметров заявки.
        top = tk.Frame(window, bg="#ffffff", height=78)
        top.pack(fill="x", padx=0)
        top.pack_propagate(False)

        top_fields = (
            ("Филиал", "I-Point Surgut", 1),
            ("Тип заявки", "Ремонт", 1),
            ("Этап", "Новый", 1),
            ("Ответственный", "Диллюшбек", 1),
        )
        for index, (label, value, weight) in enumerate(top_fields):
            top.grid_columnconfigure(index, weight=weight)
            cell = tk.Frame(top, bg="#ffffff")
            cell.grid(row=0, column=index, sticky="nsew", padx=(16 if index == 0 else 8, 8 if index < 3 else 16), pady=14)
            tk.Label(cell, text=label, bg="#ffffff", fg="#7a8490",
                     font=("Segoe UI", 8), anchor="w").pack(fill="x")
            combo = ttk.Combobox(cell, state="readonly", font=("Segoe UI", 9))
            if label == "Этап":
                combo.configure(values=ORDER_STATUSES)
                combo.set("Новый")
                self.order_status = combo
            elif label == "Тип заявки":
                combo.configure(values=("Ремонт", "Настройка", "Продажа", "Диагностика"))
                combo.set(value)
            elif label == "Филиал":
                combo.configure(values=("I-Point Surgut",))
                combo.set(value)
            else:
                combo.configure(values=("Диллюшбек", "Не назначен"))
                combo.set(value)
            combo.pack(fill="x", pady=(3, 0), ipady=3)

        # Основная область из трех колонок.
        body = tk.Frame(window, bg="#ffffff")
        body.pack(fill="both", expand=True, padx=0, pady=(10, 0))
        for column in range(3):
            body.grid_columnconfigure(column, weight=1, uniform="order_columns")

        def section(parent, title, icon):
            frame = tk.Frame(parent, bg="#ffffff")
            frame.pack(fill="both", expand=True, padx=(16, 8), pady=(8, 6))
            tk.Label(frame, text=f"{icon}  {title}", bg="#ffffff", fg="#263238",
                     font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x", pady=(0, 10))
            return frame

        left = tk.Frame(body, bg="#ffffff")
        left.grid(row=0, column=0, sticky="nsew")
        left_sec = section(left, "Клиент", "♙")

        center = tk.Frame(body, bg="#ffffff")
        center.grid(row=0, column=1, sticky="nsew")
        center_sec = section(center, "Устройство", "▣")

        right = tk.Frame(body, bg="#ffffff")
        right.grid(row=0, column=2, sticky="nsew")
        right_sec = section(right, "Примерная стоимость и дата готовности", "▤")

        def field(parent, label, widget=None, height=0, text=""):
            cell = tk.Frame(parent, bg="#ffffff")
            cell.pack(fill="x", pady=(0, 8))
            tk.Label(cell, text=label, bg="#ffffff", fg="#6f7b86",
                     font=("Segoe UI", 8), anchor="w").pack(fill="x", pady=(0, 3))
            if widget is None:
                widget = tk.Entry(cell, font=("Segoe UI", 9), relief="solid", bd=1,
                                  highlightthickness=1, highlightbackground="#dfe5ea",
                                  highlightcolor="#9ab0c4", bg="#ffffff")
            if text:
                widget.insert(0, text)
            widget.pack(fill="x", ipady=height)
            return widget

        self.order_create_client = tk.BooleanVar(value=not edit)
        mode = tk.Checkbutton(left_sec, text="Создать нового клиента при заявке",
                              variable=self.order_create_client,
                              command=self.toggle_order_client_mode,
                              bg="#ffffff", fg="#263238", activebackground="#ffffff",
                              selectcolor="#ffffff", font=("Segoe UI", 8), anchor="w")
        mode.pack(fill="x", pady=(0, 6))

        client_options = [f"{row[0]}: {row[1]}" for row in
                         self.db.execute("SELECT id, name FROM clients ORDER BY name").fetchall()]
        self.order_client = ttk.Combobox(left_sec, state="readonly", values=client_options,
                                         font=("Segoe UI", 9))
        tk.Label(left_sec, text="Клиент", bg="#ffffff", fg="#6f7b86",
                 font=("Segoe UI", 8), anchor="w").pack(fill="x")
        self.order_client.pack(fill="x", ipady=4, pady=(3, 8))

        self.order_client_name = field(left_sec, "ФИО")
        self.order_client_phone = field(left_sec, "Номер телефона")
        self.order_client_email = field(left_sec, "Доп. номер / Email")

        source = ttk.Combobox(left_sec, state="readonly",
                              values=("Не указан", "Рекомендация", "Интернет", "Проходил мимо", "Соцсети"),
                              font=("Segoe UI", 9))
        source.set("Не указан")
        tk.Label(left_sec, text="Откуда узнали о нашей фирме?", bg="#ffffff", fg="#6f7b86",
                 font=("Segoe UI", 8), anchor="w").pack(fill="x")
        source.pack(fill="x", ipady=4, pady=(3, 8))
        self.order_client_comment = field(left_sec, "Комментарий к клиенту")

        self.order_device = field(center_sec, "Название")
        self.order_defect = field(center_sec, "Неисправность", height=3)
        self.order_unlock_code = field(center_sec, "Код разблокировки")
        self.order_appearance = ttk.Combobox(center_sec, state="readonly",
                                             values=("Царапины, потертости", "Повреждений нет", "Внешние повреждения"),
                                             font=("Segoe UI", 9))
        self.order_appearance.set("Царапины, потертости")
        tk.Label(center_sec, text="Внешний вид", bg="#ffffff", fg="#6f7b86",
                 font=("Segoe UI", 8), anchor="w").pack(fill="x")
        self.order_appearance.pack(fill="x", ipady=4, pady=(3, 8))
        self.order_serial = field(center_sec, "Серийный номер")
        self.order_completeness = field(center_sec, "Комплектация")

        self.order_completion = field(right_sec, "Дата исполнения", text=datetime.now().strftime("%d.%m.%Y"))
        self.order_cost = field(right_sec, "Примерная стоимость", text="0")

        tk.Label(right_sec, text="Оплата", bg="#ffffff", fg="#263238",
                 font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x", pady=(14, 8))
        self.order_prepayment = field(right_sec, "Предоплата", text="0")
        self.order_account = ttk.Combobox(right_sec, state="readonly",
                                          values=("Наличные", "Карта", "Безналичный расчет"),
                                          font=("Segoe UI", 9))
        self.order_account.set("Наличные")
        tk.Label(right_sec, text="Счёт", bg="#ffffff", fg="#6f7b86",
                 font=("Segoe UI", 8), anchor="w").pack(fill="x")
        self.order_account.pack(fill="x", ipady=4, pady=(3, 8))

        if edit:
            row = self.db.execute("""
                SELECT c.name, c.phone, c.email, c.comment, o.device, o.defect,
                       o.status, o.cost, o.completed_at
                FROM orders o JOIN clients c ON c.id=o.client_id WHERE o.id=?
            """, (self.selected_order_id,)).fetchone()
            if row:
                for option in self.order_client["values"]:
                    if option.endswith(": " + row[0]):
                        self.order_client.set(option)
                        break
                self.order_create_client.set(False)
                self.order_client_name.insert(0, row[0] or "")
                self.order_client_phone.insert(0, row[1] or "")
                self.order_client_email.insert(0, row[2] or "")
                self.order_client_comment.insert(0, row[3] or "")
                self.order_device.insert(0, row[4] or "")
                self.order_defect.insert(0, row[5] or "")
                self.order_status.set(row[6])
                self.order_cost.delete(0, "end")
                self.order_cost.insert(0, str(row[7]))
                if row[8]:
                    self.order_completion.delete(0, "end")
                    self.order_completion.insert(0, str(row[8]).replace("-", ".", 2))

        # Нижняя панель действий.
        footer = tk.Frame(window, bg="#ffffff", height=62)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        tk.Frame(footer, bg="#e2e7ec", height=1).pack(fill="x", side="top")

        action = self.update_order if edit else self.add_order

        def save_order():
            if action():
                window.destroy()

        tk.Button(footer, text="Создать" if not edit else "Сохранить",
                  bg="#4f74df", fg="#ffffff", activebackground="#3d62c5",
                  activeforeground="#ffffff", relief="flat", bd=0, cursor="hand2",
                  font=("Segoe UI", 9, "bold"), padx=18,
                  command=save_order).pack(side="left", padx=16, pady=12, ipady=5)

        print_combo = ttk.Combobox(footer, state="readonly", width=24,
                                   values=("не печатать документы", "печать квитанции", "печать акта"),
                                   font=("Segoe UI", 9))
        print_combo.set("не печатать документы")
        print_combo.pack(side="left", pady=12)

        self.toggle_order_client_mode()
        window.protocol("WM_DELETE_WINDOW", window.destroy)

        window.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - width) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - height) // 2)
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.deiconify()
        window.lift()
        window.focus_force()
        window.grab_set()

    def toggle_order_client_mode(self):
        new_client = self.order_create_client.get()
        if new_client:
            self.order_client.configure(state="disabled")
            for widget in (self.order_client_name, self.order_client_phone,
                           self.order_client_email, self.order_client_comment):
                widget.configure(state="normal")
        else:
            self.order_client.configure(state="readonly")
            for widget in (self.order_client_name, self.order_client_phone,
                           self.order_client_email, self.order_client_comment):
                widget.configure(state="disabled")

    def clear_order_client_form(self):
        for widget in (self.order_client_name, self.order_client_phone,
                       self.order_client_email, self.order_client_comment):
            widget.delete(0, "end")

    def add_order(self):
        device = self.order_device.get().strip()
        if not device:
            messagebox.showwarning("Ошибка", "Введите устройство")
            return False

        try:
            if self.order_create_client.get():
                client_name = self.order_client_name.get().strip()
                if not client_name:
                    messagebox.showwarning("Ошибка", "Введите ФИО нового клиента")
                    return False
                cursor = self.db.execute(
                    "INSERT INTO clients(name, phone, email, comment, created_at) VALUES (?, ?, ?, ?, ?)",
                    (client_name,
                     self.order_client_phone.get().strip(),
                     self.order_client_email.get().strip(),
                     self.order_client_comment.get().strip(),
                     datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                )
                client_id = cursor.lastrowid
                self.export_client(client_id)
            else:
                client = self.order_client.get().strip()
                if not client:
                    messagebox.showwarning("Ошибка", "Выберите существующего клиента")
                    return False
                client_id = int(client.split(":", 1)[0])

            cost = float(self.order_cost.get().strip().replace(",", "."))
            cursor = self.db.execute(
                "INSERT INTO orders(client_id, device, defect, status, cost, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (client_id, device, self.order_defect.get().strip(), self.order_status.get(),
                 cost, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            self.db.commit()
            self.broadcast_sync_snapshot()
            self.clear_order_client_form()
            self.order_device.delete(0, "end")
            self.order_defect.delete(0, "end")
            self.order_cost.delete(0, "end")
            self.order_cost.insert(0, "0")
            self.order_status.set("Новый")
            self.refresh_clients()
            self.refresh_orders()
            self.refresh_parts()
            return True
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка", str(exc))
            return False

    def update_order(self):
        if not hasattr(self, "selected_order_id"):
            messagebox.showwarning("Ошибка", "Выберите заявку в таблице")
            return False
        client = self.order_client.get().strip()
        device = self.order_device.get().strip()
        if not client or not device:
            messagebox.showwarning("Ошибка", "Заполните клиента и устройство")
            return False
        try:
            client_id = int(client.split(":", 1)[0])
            cost = float(self.order_cost.get().strip().replace(",", "."))
            new_status = self.order_status.get()
            if new_status in ("Готов", "Выдан"):
                completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.db.execute(
                    "UPDATE orders SET client_id=?, device=?, defect=?, status=?, cost=?, completed_at=? WHERE id=?",
                    (client_id, device, self.order_defect.get().strip(), new_status,
                     cost, completed_at, self.selected_order_id),
                )
            else:
                self.db.execute(
                    "UPDATE orders SET client_id=?, device=?, defect=?, status=?, cost=?, completed_at=NULL WHERE id=?",
                    (client_id, device, self.order_defect.get().strip(), new_status,
                     cost, self.selected_order_id),
                )
            self.db.commit()
            self.broadcast_sync_snapshot()
            self.refresh_orders()
            self.refresh_parts()
            return True
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка", str(exc))
            return False

    def change_selected_order_status(self):
        if not hasattr(self, "selected_order_id"):
            messagebox.showwarning("Ошибка", "Выберите заявку в таблице")
            return
        status = self.quick_order_status.get()
        if status not in ORDER_STATUSES:
            messagebox.showwarning("Ошибка", "Выберите статус заявки")
            return
        try:
            if status in ("Готов", "Выдан"):
                completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.db.execute(
                    "UPDATE orders SET status=?, completed_at=? WHERE id=?",
                    (status, completed_at, self.selected_order_id),
                )
            else:
                self.db.execute(
                    "UPDATE orders SET status=?, completed_at=NULL WHERE id=?",
                    (status, self.selected_order_id),
                )
            self.db.commit()
            self.broadcast_sync_snapshot()
            self.refresh_orders()
            self.refresh_parts()
        except sqlite3.Error as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка", str(exc))

    def delete_order(self):
        if not hasattr(self, "selected_order_id"):
            messagebox.showwarning("Ошибка", "Выберите заявку в таблице")
            return
        if not messagebox.askyesno("Удаление", "Удалить выбранную заявку?"):
            return
        try:
            order_id = self.selected_order_id
            part_ids = [row[0] for row in self.db.execute(
                "SELECT id FROM parts WHERE order_id=?", (order_id,)
            ).fetchall()]
            for part_id in part_ids:
                self.mark_synced_deleted("part", part_id)
            self.mark_synced_deleted("order", order_id)
            self.db.execute("DELETE FROM parts WHERE order_id=?", (order_id,))
            self.db.execute("DELETE FROM orders WHERE id=?", (order_id,))
            self.db.commit()
            self.broadcast_sync_snapshot()
            del self.selected_order_id
            self.refresh_orders()
            self.refresh_parts()
        except sqlite3.Error as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка удаления", str(exc))

    def refresh_parts(self):
        for item in self.parts_tree.get_children():
            self.parts_tree.delete(item)
        rows = self.db.execute("""
            SELECT p.id, p.order_id, p.name, p.quantity, p.price
            FROM parts p ORDER BY p.id
        """).fetchall()
        for row in rows:
            self.parts_tree.insert("", "end", values=row)
        orders = self.db.execute("SELECT id, device FROM orders ORDER BY id").fetchall()
        self.part_order.configure(values=[f"{row[0]}: {row[1]}" for row in orders])

    def on_part_select(self, event=None):
        selected = self.parts_tree.selection()
        if not selected:
            return
        values = self.parts_tree.item(selected[0], "values")
        self.selected_part_id = int(values[0])
        for option in self.part_order["values"]:
            if option.startswith(str(values[1]) + ":"):
                self.part_order.set(option)
                break
        self.part_name.delete(0, "end")
        self.part_name.insert(0, values[2])
        self.part_quantity.delete(0, "end")
        self.part_quantity.insert(0, str(values[3]))
        self.part_price.delete(0, "end")
        self.part_price.insert(0, str(values[4]))

    def add_part(self):
        if not self.part_order.get().strip() or not self.part_name.get().strip():
            messagebox.showwarning("Ошибка", "Выберите заявку и введите название")
            return
        try:
            order_id = int(self.part_order.get().split(":", 1)[0])
            quantity = int(self.part_quantity.get().strip())
            price = float(self.part_price.get().strip().replace(",", "."))
            self.db.execute(
                "INSERT INTO parts(order_id, name, quantity, price) VALUES (?, ?, ?, ?)",
                (order_id, self.part_name.get().strip(), quantity, price),
            )
            self.db.commit()
            self.broadcast_sync_snapshot()
            self.refresh_parts()
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Ошибка", str(exc))

    def update_part(self):
        if not hasattr(self, "selected_part_id"):
            messagebox.showwarning("Ошибка", "Выберите запчасть в таблице")
            return
        try:
            order_id = int(self.part_order.get().split(":", 1)[0])
            quantity = int(self.part_quantity.get().strip())
            price = float(self.part_price.get().strip().replace(",", "."))
            self.db.execute(
                "UPDATE parts SET order_id=?, name=?, quantity=?, price=? WHERE id=?",
                (order_id, self.part_name.get().strip(), quantity, price, self.selected_part_id),
            )
            self.db.commit()
            self.broadcast_sync_snapshot()
            self.refresh_parts()
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Ошибка", str(exc))

    def delete_part(self):
        if not hasattr(self, "selected_part_id"):
            messagebox.showwarning("Ошибка", "Выберите запчасть в таблице")
            return
        if messagebox.askyesno("Удаление", "Удалить выбранную запчасть?"):
            try:
                part_id = self.selected_part_id
                self.mark_synced_deleted("part", part_id)
                self.db.execute("DELETE FROM parts WHERE id=?", (part_id,))
                self.db.commit()
                del self.selected_part_id
                self.broadcast_sync_snapshot()
                self.refresh_parts()
            except sqlite3.Error as exc:
                self.db.rollback()
                messagebox.showerror("Ошибка удаления", str(exc))

    def build_finance(self):
        wrapper = ttk.Frame(self.finance_tab)
        wrapper.pack(fill="both", expand=True, padx=10, pady=10)

        ttk.Label(wrapper, text="Финансы", font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 8))

        content = ttk.Frame(wrapper)
        content.pack(fill="both", expand=True)
        content.grid_columnconfigure(0, weight=1)
        content.grid_columnconfigure(1, weight=1)
        content.grid_rowconfigure(1, weight=1)

        balances_card = ttk.LabelFrame(content, text="1. Мои балансы")
        balances_card.grid(row=0, column=0, sticky="nsew", padx=(0, 5), pady=(0, 8))

        add_row = ttk.Frame(balances_card)
        add_row.pack(fill="x", padx=8, pady=8)
        ttk.Label(add_row, text="Название").grid(row=0, column=0, sticky="w")
        ttk.Label(add_row, text="Сумма").grid(row=0, column=1, sticky="w", padx=(8, 0))
        self.balance_name = ttk.Entry(add_row)
        self.balance_name.grid(row=1, column=0, sticky="ew", pady=(3, 0))
        self.balance_amount = ttk.Entry(add_row, width=12)
        self.balance_amount.insert(0, "0")
        self.balance_amount.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(3, 0))
        ttk.Button(add_row, text="Добавить", command=self.add_balance).grid(
            row=1, column=2, padx=(8, 0), pady=(3, 0)
        )
        add_row.grid_columnconfigure(0, weight=2)

        balances_table = ttk.Frame(balances_card)
        balances_table.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        balance_columns = ("id", "name", "amount")
        self.balances_tree = ttk.Treeview(balances_table, columns=balance_columns, show="headings", height=5)
        for column, heading, width in zip(balance_columns, ("№", "Название", "Остаток"), (45, 220, 110)):
            self.balances_tree.heading(column, text=heading)
            self.balances_tree.column(column, width=width, minwidth=45)
        balance_scroll = ttk.Scrollbar(balances_table, orient="vertical", command=self.balances_tree.yview)
        self.balances_tree.configure(yscrollcommand=balance_scroll.set)
        self.balances_tree.pack(side="left", fill="both", expand=True)
        balance_scroll.pack(side="right", fill="y")

        transfer_card = ttk.LabelFrame(content, text="2. Переместить деньги")
        transfer_card.grid(row=0, column=1, sticky="nsew", padx=(5, 0), pady=(0, 8))

        transfer_form = ttk.Frame(transfer_card)
        transfer_form.pack(fill="x", padx=8, pady=8)

        ttk.Label(transfer_form, text="Откуда").grid(row=0, column=0, sticky="w")
        ttk.Label(transfer_form, text="Куда").grid(row=0, column=1, sticky="w", padx=(8, 0))
        ttk.Label(transfer_form, text="Сумма").grid(row=0, column=2, sticky="w", padx=(8, 0))

        self.transfer_from = ttk.Combobox(transfer_form, width=20, state="readonly")
        self.transfer_from.grid(row=1, column=0, sticky="ew", pady=(3, 0))
        self.transfer_to = ttk.Combobox(transfer_form, width=20, state="readonly")
        self.transfer_to.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(3, 0))
        self.transfer_amount = ttk.Entry(transfer_form, width=10)
        self.transfer_amount.grid(row=1, column=2, sticky="ew", padx=(8, 0), pady=(3, 0))

        ttk.Label(transfer_form, text="Комментарий").grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.transfer_comment = ttk.Entry(transfer_form)
        self.transfer_comment.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(3, 0))
        ttk.Button(transfer_form, text="Переместить", command=self.transfer_balance).grid(
            row=3, column=2, padx=(8, 0), pady=(3, 0)
        )
        transfer_form.grid_columnconfigure(0, weight=1)
        transfer_form.grid_columnconfigure(1, weight=1)

        history_card = ttk.LabelFrame(content, text="История перемещений")
        history_card.grid(row=1, column=0, columnspan=2, sticky="nsew")

        history_columns = ("id", "from", "to", "amount", "comment", "created")
        self.transfers_tree = ttk.Treeview(history_card, columns=history_columns, show="headings")
        headings = ("№", "Откуда", "Куда", "Сумма", "Комментарий", "Дата")
        widths = (45, 160, 160, 100, 240, 140)
        for column, heading, width in zip(history_columns, headings, widths):
            self.transfers_tree.heading(column, text=heading)
            self.transfers_tree.column(column, width=width, minwidth=45)
        history_scroll = ttk.Scrollbar(history_card, orient="vertical", command=self.transfers_tree.yview)
        self.transfers_tree.configure(yscrollcommand=history_scroll.set)
        self.transfers_tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        history_scroll.pack(side="right", fill="y", pady=8)

        self.refresh_finance()

    def add_balance(self):
        name = self.balance_name.get().strip()
        if not name:
            messagebox.showwarning("Ошибка", "Введите название баланса")
            return
        try:
            amount = float(self.balance_amount.get().strip().replace(",", "."))
        except ValueError:
            messagebox.showwarning("Ошибка", "Введите числовую сумму")
            return
        try:
            self.db.execute(
                "INSERT INTO balances(name, amount, created_at) VALUES(?,?,?)",
                (name, amount, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            self.db.commit()
            self.balance_name.delete(0, "end")
            self.balance_amount.delete(0, "end")
            self.balance_amount.insert(0, "0")
            self.broadcast_sync_snapshot()
            self.refresh_finance()
        except sqlite3.Error as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка базы данных", str(exc))

    def refresh_finance(self):
        if not hasattr(self, "balances_tree"):
            return
        for item in self.balances_tree.get_children():
            self.balances_tree.delete(item)
        rows = self.db.execute("SELECT id, name, amount FROM balances ORDER BY name").fetchall()
        options = []
        for balance_id, name, amount in rows:
            self.balances_tree.insert("", "end", values=(balance_id, name, f"{amount:.2f}"))
            options.append(f"{balance_id}: {name}")
        self.transfer_from.configure(values=options)
        self.transfer_to.configure(values=options)

        for item in self.transfers_tree.get_children():
            self.transfers_tree.delete(item)
        transfer_rows = self.db.execute("""
            SELECT t.id,
                   COALESCE(fb.name, 'Удалённый баланс'),
                   COALESCE(tb.name, 'Удалённый баланс'),
                   t.amount, t.comment, t.created_at
            FROM finance_transfers t
            LEFT JOIN balances fb ON fb.id=t.from_balance_id
            LEFT JOIN balances tb ON tb.id=t.to_balance_id
            ORDER BY t.id DESC
        """).fetchall()
        for row in transfer_rows:
            values = (row[0], row[1], row[2], f"{row[3]:.2f}", row[4] or "", row[5])
            self.transfers_tree.insert("", "end", values=values)

    def transfer_balance(self):
        source = self.transfer_from.get().strip()
        target = self.transfer_to.get().strip()
        if not source or not target:
            messagebox.showwarning("Ошибка", "Выберите балансы отправителя и получателя")
            return
        if source == target:
            messagebox.showwarning("Ошибка", "Выберите разные балансы")
            return
        try:
            amount = float(self.transfer_amount.get().strip().replace(",", "."))
            if amount <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Ошибка", "Сумма должна быть больше нуля")
            return

        source_id = int(source.split(":", 1)[0])
        target_id = int(target.split(":", 1)[0])
        try:
            self.db.execute("BEGIN IMMEDIATE")
            source_row = self.db.execute("SELECT amount FROM balances WHERE id=?", (source_id,)).fetchone()
            if not source_row:
                raise sqlite3.Error("Баланс отправителя не найден")
            if source_row[0] < amount:
                self.db.rollback()
                messagebox.showwarning("Недостаточно средств", "На балансе отправителя недостаточно средств")
                return
            self.db.execute("UPDATE balances SET amount=amount-? WHERE id=?", (amount, source_id))
            self.db.execute("UPDATE balances SET amount=amount+? WHERE id=?", (amount, target_id))
            self.db.execute(
                "INSERT INTO finance_transfers(from_balance_id,to_balance_id,amount,comment,created_at) "
                "VALUES(?,?,?,?,?)",
                (source_id, target_id, amount, self.transfer_comment.get().strip(),
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            self.db.commit()
            self.transfer_amount.delete(0, "end")
            self.transfer_comment.delete(0, "end")
            self.broadcast_sync_snapshot()
            self.refresh_finance()
        except sqlite3.Error as exc:
            self.db.rollback()
            messagebox.showerror("Ошибка перемещения", str(exc))

    def build_tcp(self):
        top = ttk.Frame(self.tcp_tab)
        top.pack(fill="x", padx=10, pady=8)

        ttk.Label(top, text="Адрес сервера:").pack(side="left")
        self.host_entry = ttk.Entry(top, width=22)
        self.host_entry.insert(0, "127.0.0.1")
        self.host_entry.pack(side="left", padx=(5, 10))

        ttk.Label(top, text="Порт:").pack(side="left")
        self.port_entry = ttk.Entry(top, width=10)
        self.port_entry.insert(0, "5000")
        self.port_entry.pack(side="left", padx=(5, 10))

        self.tcp_status = ttk.Label(top, text="Не подключено", foreground="#d94a4a")
        self.tcp_status.pack(side="left", padx=10)

        ttk.Label(top, text="Режим:").pack(side="left", padx=(10, 0))
        self.tcp_role = ttk.Combobox(top, width=13, state="readonly", values=("Устройство", "Сервер"))
        self.tcp_role.set("Устройство")
        self.tcp_role.pack(side="left", padx=(5, 10))
        self.server_button = ttk.Button(top, text="Запустить сервер", command=self.toggle_tcp_server)
        self.server_button.pack(side="left", padx=(0, 6))
        ttk.Button(top, text="Синхронизировать", command=self.request_sync).pack(side="right")
        self.connect_button = ttk.Button(top, text="Подключиться", command=self.toggle_connection)
        self.connect_button.pack(side="right", padx=(0, 6))

        paned = ttk.Panedwindow(self.tcp_tab, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        log_frame = ttk.Frame(paned)
        self.tcp_log = tk.Text(log_frame, wrap="word", font=("Consolas", 9), state="disabled")
        scrollbar = ttk.Scrollbar(log_frame, command=self.tcp_log.yview)
        self.tcp_log.configure(yscrollcommand=scrollbar.set)
        self.tcp_log.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        paned.add(log_frame, weight=3)

        sessions_frame = ttk.LabelFrame(paned, text="Сервера и подключённые устройства")

        servers_label = ttk.Label(sessions_frame, text="Обнаруженные сервера", font=("Segoe UI", 9, "bold"))
        servers_label.pack(fill="x", padx=6, pady=(6, 2))
        server_columns = ("host", "port")
        self.servers_tree = ttk.Treeview(sessions_frame, columns=server_columns, show="headings", height=4)
        self.servers_tree.heading("host", text="Адрес сервера")
        self.servers_tree.heading("port", text="Порт")
        self.servers_tree.column("host", width=150, minwidth=100)
        self.servers_tree.column("port", width=70, minwidth=50)
        servers_scroll = ttk.Scrollbar(sessions_frame, orient="vertical", command=self.servers_tree.yview)
        self.servers_tree.configure(yscrollcommand=servers_scroll.set)
        self.servers_tree.pack(side="left", fill="both", expand=True)
        servers_scroll.pack(side="right", fill="y")
        servers_scroll.pack_forget()

        server_buttons = ttk.Frame(sessions_frame)
        server_buttons.pack(side="bottom", fill="x", padx=6, pady=(4, 6))
        ttk.Button(server_buttons, text="Подключиться", command=self.connect_selected_server).pack(side="left", fill="x", expand=True)
        ttk.Button(server_buttons, text="Поиск", command=self.refresh_discovered_servers).pack(side="left", fill="x", expand=True, padx=(6, 0))

        ttk.Separator(sessions_frame, orient="horizontal").pack(side="bottom", fill="x", padx=6, pady=4)

        devices_label = ttk.Label(sessions_frame, text="Устройства сервера", font=("Segoe UI", 9, "bold"))
        devices_label.pack(side="bottom", fill="x", padx=6, pady=(2, 2))
        columns = ("device", "address", "status")
        self.sessions_tree = ttk.Treeview(sessions_frame, columns=columns, show="headings", height=7)
        for column, heading, width in zip(columns,
                                          ("Устройство", "Адрес", "Статус"),
                                          (120, 110, 90)):
            self.sessions_tree.heading(column, text=heading)
            self.sessions_tree.column(column, width=width, minwidth=80)
        sessions_scroll = ttk.Scrollbar(sessions_frame, orient="vertical", command=self.sessions_tree.yview)
        self.sessions_tree.configure(yscrollcommand=sessions_scroll.set)
        self.sessions_tree.pack(side="bottom", fill="both", expand=True)
        sessions_scroll.pack(side="bottom", after=None, fill="y")

        ttk.Button(sessions_frame, text="Обновить список", command=self.request_sessions).pack(side="bottom", fill="x", padx=6, pady=(4, 2))
        paned.add(sessions_frame, weight=2)

        send_frame = ttk.Frame(self.tcp_tab)
        send_frame.pack(fill="x", padx=10, pady=(0, 10))
        self.message_entry = ttk.Entry(send_frame)
        self.message_entry.pack(side="left", fill="x", expand=True)
        self.message_entry.bind("<Return>", lambda event: self.send_message())
        ttk.Button(send_frame, text="Отправить", command=self.send_message).pack(side="left", padx=(10, 0))

        self.network_session_id = str(uuid.uuid4())
        self.network_device_name = socket.gethostname()
        self.tcp_receive_buffer = b""
        self.tcp_send_lock = threading.Lock()
        self._sync_pending = False
        self._sync_ui_pending = None
        self._journal_commit_pending = None
        self._journal_dirty = False
        self.tcp_server_socket = None
        self.tcp_server_clients = {}
        self.tcp_server_lock = threading.Lock()
        self.discovery_port = 5001
        self.discovery_socket = None
        self.discovery_thread = None
        self.root.after(500, self.discover_lan_server)
        self.root.after(700, self.refresh_discovered_servers)
        self.root.after(5000, self._periodic_tcp_lists_refresh)

    def tcp_log_add(self, text):
        if not hasattr(self, "tcp_log_queue"):
            self.tcp_log_queue = []
            self.tcp_log_flush_pending = None
        timestamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{timestamp}] {text}\n"
        try:
            self.db.execute(
                "INSERT INTO app_journal(created_at,message) VALUES(?,?)",
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), line),
            )
            self._journal_dirty = True
            if getattr(self, "_journal_commit_pending", None) is None:
                self._journal_commit_pending = self.root.after(500, self.flush_tcp_journal)
        except sqlite3.Error:
            try:
                self.db.rollback()
            except sqlite3.Error:
                pass
        self.tcp_log_queue.append(text)
        if self.tcp_log_flush_pending is None:
            self.tcp_log_flush_pending = self.root.after(50, self.flush_tcp_log)

    def flush_tcp_journal(self):
        self._journal_commit_pending = None
        if not getattr(self, "_journal_dirty", False):
            return
        try:
            self.db.commit()
            self._journal_dirty = False
        except sqlite3.Error:
            try:
                self.db.rollback()
            except sqlite3.Error:
                pass

    def flush_tcp_log(self):
        self.tcp_log_flush_pending = None
        if not getattr(self, "tcp_log_queue", None):
            return
        timestamp = datetime.now().strftime("%H:%M:%S")
        block = "".join(f"[{timestamp}] {text}\n" for text in self.tcp_log_queue)
        self.tcp_log_queue.clear()
        self.tcp_log.configure(state="normal")
        self.tcp_log.insert("end", block)
        if int(self.tcp_log.index("end-1c").split(".")[0]) > 2000:
            self.tcp_log.delete("1.0", "500.0")
        self.tcp_log.see("end")
        self.tcp_log.configure(state="disabled")

    def toggle_tcp_server(self):
        if self.tcp_server_socket:
            self.close_tcp()
            self.connect_button.configure(text="Подключиться")
            self.server_button.configure(text="Запустить сервер")
            self.tcp_status.configure(text="Не подключено", foreground="#d94a4a")
            self.tcp_log_add("Сервер остановлен")
            return

        self.tcp_role.set("Сервер")
        try:
            port = int(self.port_entry.get().strip())
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror("Ошибка", "Порт должен быть числом от 1 до 65535")
            return

        self.start_tcp_server(port)
        if self.tcp_server_socket:
            self.server_button.configure(text="Остановить сервер")

    def toggle_connection(self):
        if getattr(self, "tcp_connecting", False):
            return

        if self.running or self.tcp_server_socket:
            self.close_tcp()
            self.connect_button.configure(text="Подключиться")
            if hasattr(self, "server_button"):
                self.server_button.configure(text="Запустить сервер")
            self.tcp_status.configure(text="Не подключено", foreground="#d94a4a")
            self.tcp_log_add("Соединение закрыто")
            return

        if self.tcp_role.get() == "Сервер":
            try:
                port = int(self.port_entry.get().strip())
                if not 1 <= port <= 65535:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Ошибка", "Порт должен быть числом от 1 до 65535")
                return
            self.start_tcp_server(port)
            return

        host = self.host_entry.get().strip()
        try:
            port = int(self.port_entry.get().strip())
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror("Ошибка", "Порт должен быть числом от 1 до 65535")
            return

        if not host:
            messagebox.showerror("Ошибка", "Введите адрес сервера")
            return

        self.tcp_connecting = True
        self.connect_button.configure(text="Подключение...", state="disabled")
        try:
            sock = socket.create_connection((host, port), timeout=5)
            sock.settimeout(None)
        except OSError as exc:
            self.tcp_connecting = False
            self.connect_button.configure(text="Подключиться", state="normal")
            messagebox.showerror("Ошибка подключения", str(exc))
            return

        self.tcp_connecting = False
        self.socket = sock
        self.running = True
        self.connect_button.configure(text="Отключиться", state="normal")
        self.tcp_status.configure(text=f"Подключено: {host}:{port}", foreground="#25883f")
        self.tcp_log_add(f"Подключено: {host}:{port}")
        self.receive_thread = threading.Thread(target=self.receive_loop, daemon=True)
        self.receive_thread.start()
        self.root.after(100, self.send_hello)

    def receive_loop(self):
        while self.running:
            try:
                data = self.socket.recv(4096)
                if not data:
                    break
                self.tcp_receive_buffer += data
                self.process_tcp_frames()
            except OSError:
                break

        if self.running:
            self.running = False
            self.root.after(0, self.connection_lost)

    def process_tcp_frames(self):
        while len(self.tcp_receive_buffer) >= 4:
            size = int.from_bytes(self.tcp_receive_buffer[:4], "big")
            if size > 16 * 1024 * 1024:
                self.tcp_receive_buffer = b""
                return
            if len(self.tcp_receive_buffer) < 4 + size:
                break
            payload = self.tcp_receive_buffer[4:4 + size]
            self.tcp_receive_buffer = self.tcp_receive_buffer[4 + size:]
            try:
                message = json.loads(payload.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self.root.after(0, self.tcp_log_add,
                                "Получено: " + payload.decode("utf-8", errors="replace"))
                continue
            self.root.after(0, self.handle_network_message, message)

    def send_tcp_json(self, message):
        if not self.running or not self.socket:
            return False
        try:
            payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            with self.tcp_send_lock:
                self.socket.sendall(len(payload).to_bytes(4, "big") + payload)
            return True
        except (OSError, AttributeError):
            self.close_tcp()
            self.root.after(0, self.connection_lost)
            return False

    def send_hello(self):
        if not self.send_tcp_json({
            "type": "hello",
            "device": self.network_device_name,
            "session": self.network_session_id,
        }):
            return
        self.request_sync()

    def get_sync_snapshot(self):
        tombstones = [dict(zip(("entity", "id", "deleted_at"), row))
                      for row in self.db.execute(
                          "SELECT entity,id,deleted_at FROM sync_tombstones")]
        return {
            "device": self.network_device_name,
            "session": self.network_session_id,
            "clients": [dict(zip(("id", "name", "phone", "email", "comment", "created_at"), row))
                        for row in self.db.execute("SELECT id,name,phone,email,comment,created_at FROM clients")],
            "orders": [dict(zip(("id", "client_id", "device", "defect", "status", "cost", "created_at", "completed_at"), row))
                       for row in self.db.execute("SELECT id,client_id,device,defect,status,cost,created_at,completed_at FROM orders")],
            "parts": [dict(zip(("id", "order_id", "name", "quantity", "price"), row))
                      for row in self.db.execute("SELECT id,order_id,name,quantity,price FROM parts")],
            "balances": [dict(zip(("id", "name", "amount", "created_at"), row))
                         for row in self.db.execute("SELECT id,name,amount,created_at FROM balances")],
            "finance_transfers": [dict(zip(("id", "from_balance_id", "to_balance_id", "amount", "comment", "created_at"), row))
                                  for row in self.db.execute("SELECT id,from_balance_id,to_balance_id,amount,comment,created_at FROM finance_transfers")],
            "shop_sales": [dict(zip(("id", "sale_date", "name", "cost", "paid", "status", "seller", "comment", "created_at"), row))
                           for row in self.db.execute("SELECT id,sale_date,name,cost,paid,status,seller,comment,created_at FROM shop_sales")],
            "shop_sale_items": [dict(zip(("id", "sale_id", "part_id", "name", "quantity", "price", "cost"), row))
                                for row in self.db.execute("SELECT id,sale_id,part_id,name,quantity,price,cost FROM shop_sale_items")],
            "tasks": [dict(zip(("id", "order_id", "title", "description", "status", "due_at", "created_at"), row))
                       for row in self.db.execute("SELECT id,order_id,title,description,status,due_at,created_at FROM tasks")],
            "tombstones": tombstones,
        }

    def request_sync(self):
        if self.tcp_server_socket:
            snapshot = self.get_sync_snapshot()
            self.broadcast_tcp_json({"type": "sync_snapshot", "snapshot": snapshot})
            self.tcp_log_add("Заявки и данные хоста отправлены всем подключённым устройствам")
            return
        if not self.running:
            messagebox.showwarning("Нет подключения", "Сначала подключитесь к серверу")
            return
        if self.send_tcp_json({"type": "sync_request", "device": self.network_device_name,
                               "session": self.network_session_id,
                               "snapshot": self.get_sync_snapshot()}):
            self.tcp_log_add("Запрос синхронизации заявок отправлен")

    def request_sessions(self):
        if self.tcp_server_socket:
            sessions = []
            with self.tcp_server_lock:
                for item in self.tcp_server_clients.values():
                    sessions.append({"device": item.get("device", "Неизвестно"),
                                     "session": item.get("session", ""),
                                     "address": item.get("address", ""), "status": "Онлайн"})
            self.refresh_sessions(sessions)
            return
        if not self.running:
            messagebox.showwarning("Нет подключения", "Сначала подключитесь к серверу")
            return
        self.send_tcp_json({"type": "sessions_request", "session": self.network_session_id,
                            "device": self.network_device_name})

    def broadcast_sync_snapshot(self):
        message = {"type": "sync_snapshot", "snapshot": self.get_sync_snapshot()}
        self.send_tcp_json(message)
        if self.tcp_server_socket:
            self.broadcast_tcp_json(message)

    def discover_lan_server(self):
        """Ищет сервер программы в локальной сети, не меняя Wi-Fi и не используя интернет."""
        if self.running or self.tcp_server_socket:
            return
        host = self.host_entry.get().strip()
        if host and host != "127.0.0.1":
            return

        def probe():
            addresses = []
            try:
                hostname = socket.gethostname()
                for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
                    ip = info[4][0]
                    if ip.startswith("127."):
                        continue
                    if ip not in addresses:
                        addresses.append(ip)
            except OSError:
                pass

            lan_ips = [ip for ip in addresses if ip.startswith(("192.168.", "10.")) or
                       (ip.startswith("172.") and 16 <= int(ip.split(".")[1]) <= 31)]
            if not lan_ips:
                return

            try:
                port = int(self.port_entry.get().strip() or "5000")
            except ValueError:
                return
            found = threading.Event()

            def check_candidate(candidate):
                if candidate == lan_ip:
                    return
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                        sock.settimeout(0.025)
                        if sock.connect_ex((candidate, port)) == 0 and not found.is_set():
                            found.set()
                            self.root.after(0, self._set_discovered_server, candidate)
                except OSError:
                    pass

            for lan_ip in lan_ips:
                found.clear()
                prefix = ".".join(lan_ip.split(".")[:3])
                candidates = [f"{prefix}.{last}" for last in range(1, 255)
                              if f"{prefix}.{last}" != lan_ip]
                with ThreadPoolExecutor(max_workers=32, thread_name_prefix="lan-scan") as executor:
                    futures = [executor.submit(check_candidate, candidate) for candidate in candidates]
                    wait(futures)
                if found.is_set():
                    return

        threading.Thread(target=probe, daemon=True).start()

    def _set_discovered_server(self, host):
        if self.running or self.tcp_server_socket:
            return
        self.host_entry.delete(0, "end")
        self.host_entry.insert(0, host)
        self.tcp_status.configure(text=f"Найден сервер в Wi-Fi: {host}", foreground="#25883f")
        self.tcp_log_add(f"Автоматически найден сервер в Wi-Fi: {host}")

    def refresh_discovered_servers(self):
        """Ищет TCP-сервера в локальной сети и показывает их в отдельном списке."""
        try:
            port = int(self.port_entry.get().strip() or "5000")
        except ValueError:
            port = 5000

        for item in self.servers_tree.get_children():
            self.servers_tree.delete(item)

        def probe():
            lan_networks = set()
            try:
                for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                    ip = info[4][0]
                    if ip.startswith("127."):
                        continue
                    parts = ip.split(".")
                    lan_networks.add(".".join(parts[:3]))
            except OSError:
                pass

            found = []

            def check_host(host):
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                        sock.settimeout(0.012)
                        return host if sock.connect_ex((host, port)) == 0 else None
                except OSError:
                    return None

            candidates = [f"{prefix}.{last}" for prefix in lan_networks for last in range(1, 255)]
            with ThreadPoolExecutor(max_workers=32, thread_name_prefix="server-scan") as executor:
                for result in executor.map(check_host, candidates):
                    if result:
                        found.append(result)
                        if len(found) >= 32:
                            break

            self.root.after(0, self._show_discovered_servers, found, port)

        threading.Thread(target=probe, daemon=True).start()

    def _show_discovered_servers(self, hosts, port):
        for item in self.servers_tree.get_children():
            self.servers_tree.delete(item)
        for host in hosts:
            self.servers_tree.insert("", "end", values=(host, port))

    def connect_selected_server(self):
        selected = self.servers_tree.selection()
        if not selected:
            messagebox.showwarning("Сервер не выбран", "Выберите сервер в списке обнаруженных серверов")
            return
        values = self.servers_tree.item(selected[0], "values")
        if not values:
            return
        host, port = values[0], values[1]

        self.close_tcp()
        self.tcp_role.set("Устройство")
        self.host_entry.delete(0, "end")
        self.host_entry.insert(0, host)
        self.port_entry.delete(0, "end")
        self.port_entry.insert(0, str(port))
        self.root.after(100, self.toggle_connection)

    def _periodic_tcp_lists_refresh(self):
        if getattr(self, "tcp_server_socket", None):
            self.refresh_server_sessions()
            self.request_sessions()
        elif getattr(self, "running", False):
            self.request_sessions()
        self.root.after(5000, self._periodic_tcp_lists_refresh)

    def refresh_server_sessions(self):
        if not getattr(self, "tcp_server_socket", None):
            return
        sessions = [{"device": f"Сервер {self.network_device_name}", "session": "",
                     "address": ", ".join(self.get_lan_addresses()) or "127.0.0.1",
                     "status": "Сервер"}]
        with self.tcp_server_lock:
            for item in self.tcp_server_clients.values():
                sessions.append({"device": item.get("device", "Неизвестно"),
                                 "session": item.get("session", ""),
                                 "address": item.get("address", ""), "status": "Онлайн"})
        self.refresh_sessions(sessions)
        self.broadcast_tcp_json({"type": "sessions", "sessions": sessions})

    def broadcast_tcp_json(self, message):
        payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        frame = len(payload).to_bytes(4, "big") + payload
        with self.tcp_server_lock:
            clients = list(self.tcp_server_clients.items())
        dead_keys = []
        for key, info in clients:
            try:
                info["socket"].sendall(frame)
            except (OSError, AttributeError):
                dead_keys.append(key)
                try:
                    info["socket"].close()
                except OSError:
                    pass
        if dead_keys:
            with self.tcp_server_lock:
                for key in dead_keys:
                    self.tcp_server_clients.pop(key, None)

    def mark_synced_deleted(self, entity, record_id):
        if record_id is None:
            return
        self.db.execute(
            "INSERT INTO sync_tombstones(entity,id,deleted_at) VALUES(?,?,?) "
            "ON CONFLICT(entity,id) DO UPDATE SET deleted_at=excluded.deleted_at",
            (entity, int(record_id), datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )

    def merge_sync_snapshot(self, snapshot):
        if not isinstance(snapshot, dict):
            return
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.execute("BEGIN IMMEDIATE")

            deleted = {}
            for tombstone in snapshot.get("tombstones", []):
                entity = tombstone.get("entity")
                record_id = tombstone.get("id")
                if entity and record_id is not None:
                    deleted.setdefault(entity, set()).add(int(record_id))

            for row in snapshot.get("clients", []):
                if int(row["id"]) in deleted.get("client", set()):
                    continue
                self.db.execute("""
                    INSERT INTO clients(id,name,phone,email,comment,created_at)
                    VALUES(?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name, phone=excluded.phone,
                    email=excluded.email, comment=excluded.comment, created_at=excluded.created_at
                """, (row["id"], row.get("name", ""), row.get("phone"), row.get("email"),
                      row.get("comment"), row.get("created_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))))
            for row in snapshot.get("orders", []):
                if int(row["id"]) in deleted.get("order", set()):
                    continue
                self.db.execute("""
                    INSERT INTO orders(id,client_id,device,defect,status,cost,created_at,completed_at)
                    VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET client_id=excluded.client_id, device=excluded.device,
                    defect=excluded.defect, status=excluded.status, cost=excluded.cost,
                    created_at=excluded.created_at, completed_at=excluded.completed_at
                """, (row["id"], row["client_id"], row["device"], row.get("defect"),
                      row.get("status", "Новый"), row.get("cost", 0),
                      row.get("created_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                      row.get("completed_at")))
            for row in snapshot.get("parts", []):
                if int(row["id"]) in deleted.get("part", set()):
                    continue
                self.db.execute("""
                    INSERT INTO parts(id,order_id,name,quantity,price)
                    VALUES(?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET order_id=excluded.order_id, name=excluded.name,
                    quantity=excluded.quantity, price=excluded.price
                """, (row["id"], row.get("order_id"), row.get("name", ""),
                      row.get("quantity", 1), row.get("price", 0)))
            for row in snapshot.get("shop_sales", []):
                self.db.execute("""
                    INSERT INTO shop_sales(id,sale_date,name,cost,paid,status,seller,comment,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET sale_date=excluded.sale_date, name=excluded.name,
                    cost=excluded.cost, paid=excluded.paid, status=excluded.status,
                    seller=excluded.seller, comment=excluded.comment, created_at=excluded.created_at
                """, (row["id"], row.get("sale_date"), row.get("name", ""), row.get("cost", 0),
                      row.get("paid", 0), row.get("status", "Продажа"), row.get("seller"),
                      row.get("comment"), row.get("created_at")))
            for row in snapshot.get("shop_sale_items", []):
                self.db.execute("""
                    INSERT INTO shop_sale_items(id,sale_id,part_id,name,quantity,price,cost)
                    VALUES(?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET sale_id=excluded.sale_id, part_id=excluded.part_id,
                    name=excluded.name, quantity=excluded.quantity, price=excluded.price, cost=excluded.cost
                """, (row["id"], row["sale_id"], row.get("part_id"), row.get("name", ""),
                      row.get("quantity", 1), row.get("price", 0), row.get("cost", 0)))
            for row in snapshot.get("tasks", []):
                if int(row["id"]) in deleted.get("task", set()):
                    continue
                self.db.execute("""
                    INSERT INTO tasks(id,order_id,title,description,status,due_at,created_at)
                    VALUES(?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET order_id=excluded.order_id, title=excluded.title,
                    description=excluded.description, status=excluded.status,
                    due_at=excluded.due_at, created_at=excluded.created_at
                """, (row["id"], row["order_id"], row.get("title", ""),
                      row.get("description", ""), row.get("status", "Новая"),
                      row.get("due_at"), row.get("created_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))))
            for row in snapshot.get("balances", []):
                self.db.execute("""
                    INSERT INTO balances(id,name,amount,created_at)
                    VALUES(?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name,
                    amount=excluded.amount, created_at=excluded.created_at
                """, (row["id"], row.get("name", ""), row.get("amount", 0),
                      row.get("created_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))))
            for row in snapshot.get("finance_transfers", []):
                self.db.execute("""
                    INSERT INTO finance_transfers(id,from_balance_id,to_balance_id,amount,comment,created_at)
                    VALUES(?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET from_balance_id=excluded.from_balance_id,
                    to_balance_id=excluded.to_balance_id, amount=excluded.amount,
                    comment=excluded.comment, created_at=excluded.created_at
                """, (row["id"], row.get("from_balance_id"), row.get("to_balance_id"),
                      row.get("amount", 0), row.get("comment"),
                      row.get("created_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))))
            for entity, ids in deleted.items():
                for record_id in ids:
                    if entity == "client":
                        order_ids = [row[0] for row in self.db.execute(
                            "SELECT id FROM orders WHERE client_id=?", (record_id,)
                        ).fetchall()]
                        for order_id in order_ids:
                            self.db.execute("DELETE FROM parts WHERE order_id=?", (order_id,))
                            self.db.execute("DELETE FROM orders WHERE id=?", (order_id,))
                        self.db.execute("DELETE FROM clients WHERE id=?", (record_id,))
                    elif entity == "order":
                        self.db.execute("DELETE FROM parts WHERE order_id=?", (record_id,))
                        self.db.execute("DELETE FROM orders WHERE id=?", (record_id,))
                    elif entity == "part":
                        self.db.execute("DELETE FROM parts WHERE id=?", (record_id,))
                    elif entity == "task":
                        self.db.execute("DELETE FROM tasks WHERE id=?", (record_id,))
                    deleted_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    for tombstone in snapshot.get("tombstones", []):
                        if tombstone.get("entity") == entity and int(tombstone.get("id", -1)) == record_id:
                            deleted_at = tombstone.get("deleted_at", deleted_at)
                            break
                    self.db.execute(
                        "INSERT INTO sync_tombstones(entity,id,deleted_at) VALUES(?,?,?) "
                        "ON CONFLICT(entity,id) DO UPDATE SET deleted_at=excluded.deleted_at",
                        (entity, record_id, deleted_at),
                    )
            self.db.commit()
            self.refresh_clients()
            self.refresh_orders()
            self.refresh_parts()
            if hasattr(self, "shop_tree"):
                self.refresh_shop()
            if hasattr(self, "balances_tree"):
                self.refresh_finance()
            self.tcp_log_add("Список заявок синхронизирован с устройством " + str(snapshot.get("device", "")))
        except sqlite3.Error as exc:
            self.db.rollback()
            self.tcp_log_add("Ошибка синхронизации: " + str(exc))

    def refresh_sessions(self, sessions):
        for item in self.sessions_tree.get_children():
            self.sessions_tree.delete(item)
        for session in sessions:
            if not isinstance(session, dict):
                continue
            self.sessions_tree.insert("", "end", values=(
                session.get("device", "Неизвестно"),
                session.get("address", ""),
                session.get("status", "TCP"),
            ))

    def handle_network_message(self, message):
        if not isinstance(message, dict):
            self.tcp_log_add("Получено: " + str(message))
            return
        message_type = message.get("type")
        if message_type == "sync_snapshot":
            snapshot = message.get("snapshot")
            if snapshot:
                self.queue_sync_snapshot(snapshot)
        elif message_type == "sync_request":
            snapshot = message.get("snapshot")
            if snapshot:
                self.queue_sync_snapshot(snapshot)
            self.send_tcp_json({"type": "sync_snapshot", "snapshot": self.get_sync_snapshot()})
        elif message_type == "sessions":
            self.refresh_sessions(message.get("sessions", []))
        elif message_type == "chat":
            self.tcp_log_add(f"{message.get('device', 'Устройство')}: {message.get('text', '')}")
        elif message_type == "hello":
            self.tcp_log_add("Подключено устройство: " + str(message.get("device", "неизвестно")))
        else:
            self.tcp_log_add("Получено: " + json.dumps(message, ensure_ascii=False))

    def connection_lost(self):
        self.running = False
        if self.socket:
            try:
                self.socket.close()
            except OSError:
                pass
            self.socket = None
        self.connect_button.configure(text="Подключиться", state="normal")
        self.tcp_status.configure(text="Соединение потеряно", foreground="#d94a4a")
        self.tcp_log_add("Соединение потеряно")

    def send_message(self):
        if not self.running:
            messagebox.showwarning("Нет подключения", "Сначала запустите хост или подключитесь к серверу")
            return
        message = self.message_entry.get().strip()
        if not message:
            return
        try:
            sent = False
            network_message = {"type": "chat", "text": message,
                               "device": self.network_device_name,
                               "session": self.network_session_id}
            if self.tcp_server_socket:
                self.tcp_log_add(f"{self.network_device_name}: {message}")
                self.broadcast_tcp_json(network_message)
                sent = True
            else:
                sent = self.send_tcp_json(network_message)
            if sent:
                self.message_entry.delete(0, "end")
        except (OSError, AttributeError) as exc:
            self.close_tcp()
            self.connect_button.configure(text="Подключиться", state="normal")
            self.tcp_status.configure(text="Соединение потеряно", foreground="#d94a4a")
            self.tcp_log_add("Соединение потеряно")
            messagebox.showerror("Ошибка отправки", str(exc))

    def queue_sync_snapshot(self, snapshot):
        if not isinstance(snapshot, dict):
            return
        if getattr(self, "_sync_pending", False):
            return
        self._sync_pending = True
        self.merge_sync_snapshot(snapshot)
        self._sync_pending = False

    def start_tcp_server(self, port):
        try:
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(("0.0.0.0", port))
            server.listen(32)
            server.settimeout(0.5)
        except OSError as exc:
            messagebox.showerror("Ошибка сервера", str(exc))
            return

        self.tcp_server_socket = server
        self.running = True
        lan_addresses = self.get_lan_addresses()
        address_text = ", ".join(f"{address}:{port}" for address in lan_addresses) or f"127.0.0.1:{port}"
        self.connect_button.configure(text="Отключить сервер", state="normal")
        self.tcp_status.configure(text=f"Хост запущен: {address_text}", foreground="#25883f")
        self.tcp_log_add(f"TCP-хост запущен: {address_text}")
        threading.Thread(target=self.tcp_server_accept_loop, daemon=True).start()

    def get_lan_addresses(self):
        addresses = []
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                address = info[4][0]
                if address.startswith("127."):
                    continue
                if address not in addresses:
                    addresses.append(address)
        except OSError:
            pass
        return addresses

    def tcp_server_accept_loop(self):
        while self.tcp_server_socket:
            try:
                client, address = self.tcp_server_socket.accept()
                client.settimeout(None)
                key = str(uuid.uuid4())
                with self.tcp_server_lock:
                    self.tcp_server_clients[key] = {
                        "socket": client,
                        "address": address[0],
                        "device": address[0],
                        "session": "",
                    }
                threading.Thread(target=self.tcp_server_client_loop,
                                 args=(key, client), daemon=True).start()
            except socket.timeout:
                continue
            except OSError:
                break

    def tcp_server_client_loop(self, key, client):
        buffer = b""
        while self.tcp_server_socket:
            try:
                data = client.recv(4096)
                if not data:
                    break
                buffer += data
                while len(buffer) >= 4:
                    size = int.from_bytes(buffer[:4], "big")
                    if size > 16 * 1024 * 1024:
                        buffer = b""
                        break
                    if len(buffer) < size + 4:
                        break
                    payload = buffer[4:size + 4]
                    buffer = buffer[size + 4:]
                    try:
                        message = json.loads(payload.decode("utf-8"))
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        continue
                    self.root.after(0, self._server_handle_message, key, message)
            except OSError:
                break
        with self.tcp_server_lock:
            info = self.tcp_server_clients.pop(key, None)
        if info:
            try:
                info["socket"].close()
            except OSError:
                pass

    def _server_handle_message(self, key, message):
        if not isinstance(message, dict):
            return
        info = None
        with self.tcp_server_lock:
            info = self.tcp_server_clients.get(key)
        if info:
            info["device"] = message.get("device", info["device"])
            info["session"] = message.get("session", info["session"])

        message_type = message.get("type")
        if message_type == "sync_request":
            snapshot = message.get("snapshot")
            if snapshot:
                self.merge_sync_snapshot(snapshot)
            response_snapshot = self.get_sync_snapshot()
            self.broadcast_tcp_json({"type": "sync_snapshot", "snapshot": response_snapshot})
            response = {"type": "sync_snapshot", "snapshot": response_snapshot}
            try:
                payload = json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                info["socket"].sendall(len(payload).to_bytes(4, "big") + payload)
            except (OSError, AttributeError):
                pass
        elif message_type == "sync_snapshot":
            snapshot = message.get("snapshot")
            if snapshot:
                self.merge_sync_snapshot(snapshot)
                self.broadcast_tcp_json(message)
        elif message_type == "hello":
            self.tcp_log_add("Подключено устройство: " + str(message.get("device", info["address"])))
            try:
                payload = json.dumps(
                    {"type": "sync_snapshot", "snapshot": self.get_sync_snapshot()},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
                info["socket"].sendall(len(payload).to_bytes(4, "big") + payload)
            except (OSError, AttributeError):
                pass
        elif message_type == "sessions_request":
            sessions = []
            with self.tcp_server_lock:
                for item in self.tcp_server_clients.values():
                    sessions.append({"device": item.get("device", "Неизвестно"),
                                     "session": item.get("session", ""),
                                     "address": item.get("address", ""), "status": "Онлайн"})
            try:
                payload = json.dumps({"type": "sessions", "sessions": sessions}, ensure_ascii=False).encode("utf-8")
                info["socket"].sendall(len(payload).to_bytes(4, "big") + payload)
            except (OSError, AttributeError):
                pass
        elif message_type == "chat":
            self.tcp_log_add(f"{message.get('device', 'Устройство')}: {message.get('text', '')}")
            self.broadcast_tcp_json(message)

    def open_order_window(self, edit=False):
        """Редактор заявки в компактном интерфейсе в стиле карточки RemOnline."""
        if edit and not hasattr(self, "selected_order_id"):
            messagebox.showwarning("Ошибка", "Выберите заявку в таблице")
            return

        window = tk.Toplevel(self.root)
        window.withdraw()
        window.title("Изменение заявки" if edit else "Новая заявка")
        window.transient(self.root)
        window.resizable(True, True)
        window.minsize(980, 620)
        window.configure(bg="#f7f9fb")

        screen_width = window.winfo_screenwidth()
        screen_height = window.winfo_screenheight()
        width = min(1280, max(980, screen_width - 80))
        height = min(680, max(620, screen_height - 100))

        titlebar = tk.Frame(window, bg="#ffffff", height=48)
        titlebar.pack(fill="x")
        titlebar.pack_propagate(False)
        tk.Label(titlebar, text="×  ЗАЯВКА №" + (str(self.selected_order_id) if edit else "новая") +
                 (" закрыта" if edit else " новая"),
                 bg="#ffffff", fg="#263238", font=("Segoe UI", 10, "bold")).pack(side="left", padx=16, pady=12)
        tk.Button(titlebar, text="×", command=window.destroy, bg="#ffffff", fg="#7b8793",
                  activebackground="#edf1f4", relief="flat", bd=0, width=3,
                  font=("Segoe UI", 13), cursor="hand2").pack(side="right", padx=8)

        top = tk.Frame(window, bg="#ffffff", height=72)
        top.pack(fill="x", pady=(1, 0))
        top.pack_propagate(False)

        def top_field(parent, label, values, current, width_chars=18):
            cell = tk.Frame(parent, bg="#ffffff")
            cell.pack(side="left", fill="x", expand=True, padx=(14 if parent is top else 8, 8))
            tk.Label(cell, text=label, bg="#ffffff", fg="#7d8791",
                     font=("Segoe UI", 8)).pack(anchor="w", pady=(10, 2))
            combo = ttk.Combobox(cell, state="readonly", values=values,
                                 width=width_chars, font=("Segoe UI", 9))
            combo.set(current)
            combo.pack(fill="x", ipady=3)
            return combo

        branch = top_field(top, "Филиал", ("I-Point Surgut",), "I-Point Surgut")
        request_type = top_field(top, "Тип заявки", ("Ремонт", "Настройка", "Продажа", "Диагностика"), "Ремонт")
        self.order_status = top_field(top, "Этап", ORDER_STATUSES, "Новый")
        responsible = top_field(top, "Ответственный", ("Диллюшбек", "Не назначен"), "Диллюшбек")

        main = tk.Frame(window, bg="#ffffff")
        main.pack(fill="both", expand=True, pady=(1, 0))
        main.grid_columnconfigure(0, weight=1, minsize=330)
        main.grid_columnconfigure(1, weight=2)
        main.grid_rowconfigure(0, weight=1)

        left = tk.Frame(main, bg="#ffffff", highlightbackground="#edf0f3", highlightthickness=1)
        left.grid(row=0, column=0, sticky="nsew", padx=(10, 5), pady=8)
        right = tk.Frame(main, bg="#ffffff", highlightbackground="#edf0f3", highlightthickness=1)
        right.grid(row=0, column=1, sticky="nsew", padx=(5, 10), pady=8)

        def label(parent, text, bold=False):
            return tk.Label(parent, text=text, bg="#ffffff", fg="#263238",
                            font=("Segoe UI", 9, "bold" if bold else "normal"), anchor="w")

        def entry(parent, text=""):
            widget = tk.Entry(parent, font=("Segoe UI", 9), relief="solid", bd=1,
                              highlightthickness=1, highlightbackground="#dfe5ea",
                              highlightcolor="#9ab0c4", bg="#ffffff")
            if text:
                widget.insert(0, text)
            widget.pack(fill="x", ipady=4)
            return widget

        left_inner = tk.Frame(left, bg="#ffffff")
        left_inner.pack(fill="both", expand=True, padx=14, pady=10)

        self.order_create_client = tk.BooleanVar(value=not edit)
        mode = tk.Checkbutton(left_inner, text="Создать нового клиента при заявке",
                              variable=self.order_create_client,
                              command=self.toggle_order_client_mode,
                              bg="#ffffff", fg="#263238", activebackground="#ffffff",
                              selectcolor="#ffffff", font=("Segoe UI", 8), anchor="w")
        mode.pack(fill="x", pady=(0, 6))

        client_options = [f"{row[0]}: {row[1]}" for row in
                         self.db.execute("SELECT id, name FROM clients ORDER BY name").fetchall()]
        label(left_inner, "Клиент").pack(fill="x")
        self.order_client = ttk.Combobox(left_inner, state="readonly", values=client_options,
                                         font=("Segoe UI", 9))
        self.order_client.pack(fill="x", ipady=4, pady=(3, 8))

        label(left_inner, "ФИО").pack(fill="x")
        self.order_client_name = entry(left_inner)
        tk.Frame(left_inner, bg="#ffffff", height=5).pack()
        label(left_inner, "Номер телефона").pack(fill="x")
        self.order_client_phone = entry(left_inner)
        tk.Frame(left_inner, bg="#ffffff", height=5).pack()
        label(left_inner, "Доп. номер / Email").pack(fill="x")
        self.order_client_email = entry(left_inner)
        tk.Frame(left_inner, bg="#ffffff", height=5).pack()

        label(left_inner, "Комментарий к клиенту").pack(fill="x")
        self.order_client_comment = entry(left_inner)

        tk.Label(left_inner, text="Устройство", bg="#ffffff", fg="#263238",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(12, 6))
        label(left_inner, "Название").pack(fill="x")
        self.order_device = entry(left_inner)
        tk.Frame(left_inner, bg="#ffffff", height=5).pack()
        label(left_inner, "Неисправность").pack(fill="x")
        self.order_defect = tk.Entry(left_inner, font=("Segoe UI", 9), relief="solid", bd=1,
                                     highlightthickness=1, highlightbackground="#dfe5ea",
                                     highlightcolor="#9ab0c4", bg="#ffffff")
        self.order_defect.pack(fill="x", ipady=7)

        label(left_inner, "Код разблокировки").pack(fill="x", pady=(6, 0))
        self.order_unlock_code = entry(left_inner)
        tk.Frame(left_inner, bg="#ffffff", height=5).pack()
        label(left_inner, "Внешний вид").pack(fill="x")
        self.order_appearance = ttk.Combobox(left_inner, state="readonly",
                                             values=("Царапины, потертости", "Повреждений нет", "Внешние повреждения"),
                                             font=("Segoe UI", 9))
        self.order_appearance.set("Царапины, потертости")
        self.order_appearance.pack(fill="x", ipady=4, pady=(3, 0))

        right_inner = tk.Frame(right, bg="#ffffff")
        right_inner.pack(fill="both", expand=True)

        tabs = tk.Frame(right_inner, bg="#ffffff", height=42)
        tabs.pack(fill="x", padx=12, pady=(8, 0))
        tabs.pack_propagate(False)

        content = tk.Frame(right_inner, bg="#ffffff")
        content.pack(fill="both", expand=True, padx=12, pady=(8, 12))

        tab_frames = {}

        def show_tab(name):
            for frame in tab_frames.values():
                frame.pack_forget()
            tab_frames[name].pack(fill="both", expand=True)
            for button_name, button in tab_buttons.items():
                selected = button_name == name
                button.configure(bg="#4f74df" if selected else "#eef2f7",
                                fg="#ffffff" if selected else "#66717d",
                                relief="solid" if selected else "flat", bd=1 if selected else 0,
                                highlightthickness=0)
            try:
                tab_frames[name].configure(cursor="hand2" if name == "Задачи" else "")
            except tk.TclError:
                pass

        tab_buttons = {}
        for name in ("Работы и материалы", "Задачи", "Платежи", "История"):
            button = tk.Button(tabs, text=name, bg="#eef2f7", fg="#66717d", relief="flat", bd=0,
                               font=("Segoe UI", 8, "bold"), pady=7,
                               command=lambda n=name: show_tab(n))
            button.pack(side="left", fill="x", expand=True, padx=(0 if name == "Работы и материалы" else 3, 0))
            tab_buttons[name] = button

        parts_frame = tk.Frame(content, bg="#ffffff")
        tab_frames["Работы и материалы"] = parts_frame
        table_frame = tk.Frame(parts_frame, bg="#ffffff")
        table_frame.pack(fill="both", expand=True)
        parts_tree = ttk.Treeview(table_frame,
                                  columns=("name", "executor", "warranty", "price", "quantity", "cost"),
                                  show="headings", height=8)
        headings = (("name", "НАИМЕНОВАНИЕ"), ("executor", "ИСПОЛНИТЕЛЬ"),
                    ("warranty", "ГАРАНТИЯ"), ("price", "ЦЕНА, ₽"),
                    ("quantity", "КОЛ-ВО"), ("cost", "СТОИМОСТЬ, ₽"))
        for column, heading in headings:
            parts_tree.heading(column, text=heading)
        parts_tree.column("name", width=300, anchor="w")
        parts_tree.column("executor", width=100, anchor="w")
        parts_tree.column("warranty", width=90, anchor="center")
        parts_tree.column("price", width=80, anchor="e")
        parts_tree.column("quantity", width=60, anchor="center")
        parts_tree.column("cost", width=100, anchor="e")
        parts_tree.pack(fill="both", expand=True)

        if edit:
            for row in self.db.execute("SELECT name, quantity, price FROM parts WHERE order_id=? ORDER BY id",
                                       (self.selected_order_id,)).fetchall():
                quantity = int(row[1] or 1)
                price = float(row[2] or 0)
                parts_tree.insert("", "end", values=(row[0], "—", "1 мес.", f"{price:,.2f}", quantity,
                                                      f"{quantity * price:,.2f}"))

        tasks_frame = tk.Frame(content, bg="#ffffff")
        tab_frames["Задачи"] = tasks_frame

        task_toolbar = tk.Frame(tasks_frame, bg="#ffffff")
        task_toolbar.pack(fill="x", padx=8, pady=(4, 6))

        tasks_tree = ttk.Treeview(tasks_frame,
                                  columns=("title", "status", "due", "description"),
                                  show="headings", height=8)
        for column, heading, width in (
            ("title", "ЗАДАЧА", 260),
            ("status", "СТАТУС", 110),
            ("due", "СРОК", 110),
            ("description", "ОПИСАНИЕ", 230),
        ):
            tasks_tree.heading(column, text=heading)
            tasks_tree.column(column, width=width, anchor="w", minwidth=80)
        task_scroll = ttk.Scrollbar(tasks_frame, orient="vertical", command=tasks_tree.yview)
        tasks_tree.configure(yscrollcommand=task_scroll.set)
        tasks_tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=(0, 8))
        task_scroll.pack(side="right", fill="y", padx=(0, 8), pady=(0, 8))

        def refresh_order_tasks():
            tasks_tree.delete(*tasks_tree.get_children())
            if not edit:
                tasks_tree.insert("", "end", values=("Сохраните заявку, чтобы добавить задачи", "", "", ""))
                return
            rows = self.db.execute("""
                SELECT id,title,status,due_at,description
                FROM tasks WHERE order_id=? ORDER BY id DESC
            """, (self.selected_order_id,)).fetchall()
            for task in rows:
                due = str(task[3] or "")
                if due:
                    due = due.replace("-", ".", 2)
                tasks_tree.insert("", "end", iid=str(task[0]),
                                  values=(task[1], task[2], due, task[4] or ""))

        def open_task_editor(task_id=None):
            if not edit:
                messagebox.showinfo("Задача", "Сначала сохраните заявку")
                return

            editor = tk.Toplevel(window)
            editor.withdraw()
            editor.title("Редактирование задачи" if task_id else "Новая задача")
            editor.transient(window)
            editor.resizable(False, False)
            editor.configure(bg="#ffffff")

            existing = None
            if task_id:
                existing = self.db.execute("""
                    SELECT title,description,status,due_at FROM tasks WHERE id=?
                """, (task_id,)).fetchone()

            tk.Label(editor, text="ЗАДАЧА" if not task_id else "ИЗМЕНЕНИЕ ЗАДАЧИ",
                     bg="#ffffff", fg="#263238", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=18, pady=(14, 10))

            form = tk.Frame(editor, bg="#ffffff")
            form.pack(fill="both", expand=True, padx=18)

            tk.Label(form, text="Название", bg="#ffffff", fg="#6f7b86", font=("Segoe UI", 8)).pack(anchor="w")
            title_entry = tk.Entry(form, font=("Segoe UI", 9), relief="solid", bd=1,
                                   highlightthickness=1, highlightbackground="#dfe5ea")
            title_entry.pack(fill="x", ipady=5, pady=(3, 8))

            status_combo = ttk.Combobox(form, state="readonly",
                                        values=("Новая", "В работе", "Выполнена", "Отменена"),
                                        font=("Segoe UI", 9))
            status_combo.set("Новая")
            tk.Label(form, text="Статус", bg="#ffffff", fg="#6f7b86", font=("Segoe UI", 8)).pack(anchor="w")
            status_combo.pack(fill="x", ipady=3, pady=(3, 8))

            due_entry = tk.Entry(form, font=("Segoe UI", 9), relief="solid", bd=1,
                                 highlightthickness=1, highlightbackground="#dfe5ea")
            tk.Label(form, text="Срок (ДД.ММ.ГГГГ)", bg="#ffffff", fg="#6f7b86", font=("Segoe UI", 8)).pack(anchor="w")
            due_entry.pack(fill="x", ipady=5, pady=(3, 8))

            tk.Label(form, text="Описание", bg="#ffffff", fg="#6f7b86", font=("Segoe UI", 8)).pack(anchor="w")
            description_entry = tk.Text(form, height=5, font=("Segoe UI", 9), relief="solid", bd=1,
                                        highlightthickness=1, highlightbackground="#dfe5ea")
            description_entry.pack(fill="both", expand=True, pady=(3, 10))

            if existing:
                title_entry.insert(0, existing[0] or "")
                description_entry.insert("1.0", existing[1] or "")
                status_combo.set(existing[2] or "Новая")
                if existing[3]:
                    due_entry.insert(0, str(existing[3]).replace("-", ".", 2))

            def save_task():
                title = title_entry.get().strip()
                if not title:
                    messagebox.showwarning("Ошибка", "Введите название задачи")
                    return
                due = due_entry.get().strip()
                normalized_due = None
                if due:
                    try:
                        normalized_due = datetime.strptime(due, "%d.%m.%Y").strftime("%Y-%m-%d")
                    except ValueError:
                        messagebox.showwarning("Ошибка", "Введите срок в формате ДД.ММ.ГГГГ")
                        return
                try:
                    if task_id:
                        self.db.execute("""
                            UPDATE tasks SET title=?,description=?,status=?,due_at=? WHERE id=?
                        """, (title, description_entry.get("1.0", "end-1c").strip(),
                              status_combo.get(), normalized_due, task_id))
                    else:
                        self.db.execute("""
                            INSERT INTO tasks(order_id,title,description,status,due_at,created_at)
                            VALUES(?,?,?,?,?,?)
                        """, (self.selected_order_id, title,
                              description_entry.get("1.0", "end-1c").strip(),
                              status_combo.get(), normalized_due,
                              datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                    self.db.commit()
                    self.broadcast_sync_snapshot()
                    refresh_order_tasks()
                    editor.destroy()
                except sqlite3.Error as exc:
                    self.db.rollback()
                    messagebox.showerror("Ошибка базы данных", str(exc))

            footer = tk.Frame(editor, bg="#ffffff", height=58)
            footer.pack(fill="x", side="bottom")
            tk.Frame(footer, bg="#e2e7ec", height=1).pack(fill="x", side="top")
            tk.Button(footer, text="Сохранить", bg="#4f74df", fg="#ffffff", relief="flat", bd=0,
                      font=("Segoe UI", 9, "bold"), padx=16,
                      command=save_task).pack(side="right", padx=18, pady=10, ipady=5)
            tk.Button(footer, text="Отменить", bg="#ffffff", fg="#d94a4a", relief="flat", bd=0,
                      command=editor.destroy).pack(side="right", padx=(0, 8), pady=10, ipady=5)

            editor.update_idletasks()
            editor.geometry("420x390+"
                            f"{window.winfo_rootx() + 180}+"
                            f"{window.winfo_rooty() + 120}")
            editor.deiconify()
            editor.lift()
            editor.focus_force()
            editor.grab_set()

        add_task_button = tk.Button(task_toolbar, text="+ Задача", bg="#4f74df", fg="#ffffff",
                                    activebackground="#3d62c5", relief="flat", bd=0,
                                    font=("Segoe UI", 9, "bold"), padx=12,
                                    command=lambda: open_task_editor())
        add_task_button.pack(side="left")
        tk.Button(task_toolbar, text="Редактировать", bg="#eef2f7", fg="#66717d", relief="flat", bd=0,
                  font=("Segoe UI", 9), padx=10,
                  command=lambda: open_task_editor(int(tasks_tree.selection()[0]))
                  if tasks_tree.selection() else messagebox.showwarning("Ошибка", "Выберите задачу")
                  ).pack(side="left", padx=(6, 0))

        tasks_tree.bind("<Double-1>", lambda event: open_task_editor(int(tasks_tree.selection()[0]))
                         if tasks_tree.selection() else None)
        refresh_order_tasks()

        for name in ("Платежи", "История"):
            frame = tk.Frame(content, bg="#ffffff")
            tab_frames[name] = frame
            tk.Label(frame, text="Нет данных", bg="#ffffff", fg="#7c8793",
                     font=("Segoe UI", 9)).pack(padx=20, pady=20, anchor="nw")

        show_tab("Работы и материалы")

        summary = tk.Frame(right_inner, bg="#ffffff")
        summary.pack(fill="x", padx=12, pady=(0, 8))
        summary.grid_columnconfigure(0, weight=1)

        summary_top = tk.Frame(summary, bg="#ffffff")
        summary_top.grid(row=0, column=0, sticky="ew")
        tk.Label(summary_top, text="Примерная стоимость", bg="#ffffff", fg="#263238",
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        self.order_cost = tk.Entry(summary_top, width=12, justify="right", font=("Segoe UI", 9),
                                   relief="solid", bd=1, highlightthickness=1,
                                   highlightbackground="#dfe5ea", highlightcolor="#9ab0c4")
        self.order_cost.insert(0, "0")
        self.order_cost.pack(side="right", ipady=3)

        cost_row = tk.Frame(summary, bg="#ffffff")
        cost_row.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        tk.Label(cost_row, text="Оплачено", bg="#ffffff", fg="#263238", font=("Segoe UI", 9)).pack(side="left")
        tk.Label(cost_row, text="0 ₽", bg="#ffffff", fg="#263238", font=("Segoe UI", 9, "bold")).pack(side="right")

        tk.Label(summary, text="К оплате:", bg="#ffffff", fg="#263238", font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w", pady=(8, 0))
        tk.Label(summary, text="0 ₽", bg="#ffffff", fg="#263238", font=("Segoe UI", 10, "bold")).grid(row=2, column=0, sticky="e", pady=(8, 0))

        self.order_completion = tk.Entry(right_inner, font=("Segoe UI", 9), relief="solid", bd=1,
                                         highlightthickness=1, highlightbackground="#dfe5ea",
                                         highlightcolor="#9ab0c4")
        self.order_completion.insert(0, datetime.now().strftime("%d.%m.%Y"))

        self.order_prepayment = tk.Entry(right_inner)
        self.order_prepayment.insert(0, "0")
        self.order_account = ttk.Combobox(right_inner, state="readonly",
                                          values=("Наличные", "Карта", "Безналичный расчет"))
        self.order_account.set("Наличные")

        row = None
        if edit:
            row = self.db.execute("""
                SELECT c.name, c.phone, c.email, c.comment, o.device, o.defect,
                       o.status, o.cost, o.completed_at
                FROM orders o JOIN clients c ON c.id=o.client_id WHERE o.id=?
            """, (self.selected_order_id,)).fetchone()

        if row:
            for option in self.order_client["values"]:
                if option.endswith(": " + str(row[0])):
                    self.order_client.set(option)
                    break
            self.order_create_client.set(False)
            self.order_client_name.delete(0, "end")
            self.order_client_name.insert(0, row[0] or "")
            self.order_client_phone.delete(0, "end")
            self.order_client_phone.insert(0, row[1] or "")
            self.order_client_email.delete(0, "end")
            self.order_client_email.insert(0, row[2] or "")
            self.order_client_comment.delete(0, "end")
            self.order_client_comment.insert(0, row[3] or "")
            self.order_device.delete(0, "end")
            self.order_device.insert(0, row[4] or "")
            self.order_defect.delete(0, "end")
            self.order_defect.insert(0, row[5] or "")
            self.order_status.set(row[6])
            self.order_cost.delete(0, "end")
            self.order_cost.insert(0, str(row[7]))
            if row[8]:
                self.order_completion.delete(0, "end")
                self.order_completion.insert(0, str(row[8]).replace("-", ".", 2))

        footer = tk.Frame(window, bg="#ffffff", height=62)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        tk.Frame(footer, bg="#e2e7ec", height=1).pack(fill="x", side="top")

        action = self.update_order if edit else self.add_order

        def save_order():
            if action():
                window.destroy()

        tk.Button(footer, text="Сохранить" if edit else "Создать",
                  bg="#4f74df", fg="#ffffff", activebackground="#3d62c5",
                  activeforeground="#ffffff", relief="flat", bd=0, cursor="hand2",
                  font=("Segoe UI", 9, "bold"), padx=18,
                  command=save_order).pack(side="left", padx=16, pady=12, ipady=5)

        print_combo = ttk.Combobox(footer, state="readonly", width=24,
                                   values=("не печатать документы", "печать квитанции", "печать акта"),
                                   font=("Segoe UI", 9))
        print_combo.set("не печатать документы")
        print_combo.pack(side="left", pady=12)

        tk.Button(footer, text="Открыть заявку", bg="#ffffff", fg="#263238",
                  activebackground="#eef2f7", relief="solid", bd=1,
                  font=("Segoe UI", 9), padx=14,
                  command=lambda: window.lift()).pack(side="right", padx=16, pady=12, ipady=4)

        self.toggle_order_client_mode()
        window.protocol("WM_DELETE_WINDOW", window.destroy)

        window.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - width) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - height) // 2)
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.deiconify()
        window.lift()
        window.focus_force()
        window.grab_set()

    def close_app(self):
        """Сохраняет состояние приложения, завершает сеть и закрывает SQLite-соединение."""
        self.save_app_state()
        if hasattr(self, "flush_tcp_journal"):
            self.flush_tcp_journal()
        self.close_tcp()
        try:
            if getattr(self, "db", None) is not None:
                self.db.close()
        except sqlite3.Error:
            pass
        try:
            if self.root.winfo_exists():
                self.root.destroy()
        except tk.TclError:
            pass

    def close_tcp(self):
        self.running = False
        self.tcp_connecting = False
        if getattr(self, "tcp_server_socket", None):
            try:
                self.tcp_server_socket.close()
            except OSError:
                pass
            self.tcp_server_socket = None

        lock = getattr(self, "tcp_server_lock", None)
        clients = getattr(self, "tcp_server_clients", None)
        if lock is not None and clients is not None:
            with lock:
                for info in list(clients.values()):
                    try:
                        info["socket"].close()
                    except OSError:
                        pass
                clients.clear()

        if getattr(self, "socket", None):
            try:
                self.socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.socket.close()
            except OSError:
                pass
            self.socket = None

        if getattr(self, "discovery_socket", None):
            try:
                self.discovery_socket.close()
            except OSError:
                pass
            self.discovery_socket = None


def main() -> int:
    """Запускает главное окно и возвращает код завершения процесса."""
    root = None
    app = None

    try:
        root = tk.Tk()
        root.withdraw()
        root.option_add("*tearOff", False)

        app = AltSCCRM(root)
        root.protocol("WM_DELETE_WINDOW", app.close_app)

        root.update()
        root.update_idletasks()
        app._apply_responsive_layout()

        root.deiconify()
        root.lift()
        root.focus_force()
        root.mainloop()
        return 0

    except Exception as exc:
        print(traceback.format_exc(), file=sys.stderr)

        try:
            if app is not None:
                app.close_app()
            elif root is not None:
                root.destroy()
        except (Exception, tk.TclError):
            pass

        try:
            if root is not None and root.winfo_exists():
                messagebox.showerror(
                    "Ошибка запуска",
                    f"{type(exc).__name__}: {exc}\n\n"
                    "Подробности записаны в консоль.",
                )
        except (tk.TclError, RuntimeError):
            pass

        return 1


if __name__ == "__main__":
    raise SystemExit(main())

