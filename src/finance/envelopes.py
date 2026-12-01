"""
Koperty budżetowe (metoda kopertowa).

Każda kategoria wydatków to koperta z miesięcznym budżetem (`limit_amount`).
Koperta „elastyczna” (`rollover = 1`) przenosi NIEWYDANE środki na kolejny
miesiąc: dostępne = budżet + przeniesione z poprzedniego miesiąca.

    przeniesione(m) = max(0, dostępne(m-1) - wydane(m-1))     liczone od `rollover_since`

`rollover_since` = pierwszy miesiąc, którego reszta przechodzi dalej (np. „2026-11”: niewydane
w listopadzie jest dostępne w grudniu). Ustawiany przy włączaniu elastyczności (domyślnie miesiąc,
który oglądasz) albo ręcznie w edycji koperty („Przenoś od miesiąca”).

Budżet może być różny w różnych miesiącach (tabela category_budgets):
    * „tylko w miesiącu” (kind="only")  — np. Miasto 100 zł tylko w styczniu, bo planujesz wyjście,
    * „od miesiąca” (kind="from")      — nowy stały budżet od danego miesiąca (wcześniejsze zostają),
    * bez wpisów                        — `limit_amount` (budżet domyślny, jak dotąd).
Budżet miesiąca m = „tylko w m” › ostatnie „od” ≤ m › domyślny. Przenoszenie reszt w kopertach
elastycznych też liczy się z budżetem obowiązującym w danym miesiącu.

„Do rozdysponowania” = przychody − zwroty w kopertach − budżety − korekty − odłożone na oszczędności
(zob. savings.py). Zwrot (dochód w kopercie wydatków) zmniejsza wydatki tej koperty, więc nie jest drugi raz
wolnymi środkami.

Podsumowanie miesiąca: „plan” = suma dostępnych kwot kopert (budżety + przeniesione + korekty),
„zostało z planu” = plan − wydatki we wszystkich kopertach (przekroczenia zmniejszają tę kwotę).

Wydane w kopercie = wydatki - zwroty (dochody przypisane do tej kategorii).
Przelewy i operacje na celach nie obciążają kopert.

Korekty kopert (tabela envelope_adjustments) zmieniają kwotę dostępną w danym
miesiącu: ręczne ustawienie „zostało”, dołożenie/odjęcie kwoty albo przesunięcie
środków między kopertami. W kopertach elastycznych korekta przechodzi dalej
razem z niewydaną resztą.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from src.finance.storage import make_code, now_iso, open_user_db

MAX_ROLLOVER_MONTHS = 120


def month_add(ym: str, delta: int) -> str:
    y, m = map(int, ym.split("-"))
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def months_between(start_ym: str, end_ym: str) -> int:
    y1, m1 = map(int, start_ym.split("-"))
    y2, m2 = map(int, end_ym.split("-"))
    return (y2 * 12 + m2) - (y1 * 12 + m1)


# =============================================================================
# CRUD
# =============================================================================

def ensure_category(conn: sqlite3.Connection, name: str, limit_amount: float = 0.0) -> str:
    row = conn.execute("SELECT name FROM categories WHERE name = ?", (name,)).fetchone()
    if row:
        return row[0]
    cur = conn.execute("INSERT INTO categories (name, limit_amount, created_at) VALUES (?, ?, ?)",
                       (name, float(limit_amount or 0.0), now_iso()))
    conn.execute("UPDATE categories SET ct_code = ? WHERE id = ?", (make_code("CT", cur.lastrowid), cur.lastrowid))
    return name


ensure_internal_category = ensure_category  # zgodność wsteczna


def get_unique_categories() -> List[str]:
    with open_user_db() as conn:
        return [r[0] for r in conn.execute("SELECT name FROM categories ORDER BY name ASC").fetchall()]


def get_all_categories_data():
    with open_user_db() as conn:
        return conn.execute("SELECT * FROM categories ORDER BY name ASC").fetchall()


def get_category_by_id(c_id: int):
    with open_user_db() as conn:
        return conn.execute("SELECT * FROM categories WHERE id = ?", (c_id,)).fetchone()


def valid_month(value: Optional[str]) -> Optional[str]:
    """„2026-11” / „2026-1” / „11.2026” -> „2026-11”; None, gdy niepoprawne."""
    text = (value or "").strip()
    for fmt in ("%Y-%m", "%m.%Y", "%m/%Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m")
        except ValueError:
            continue
    return None


def add_category(name: str, limit_amount: float, rollover: bool = False,
                 since: Optional[str] = None, budget_scope: Optional[str] = None,
                 month: Optional[str] = None) -> Tuple[bool, str]:
    """since — od którego miesiąca reszta przechodzi dalej (domyślnie bieżący).
    budget_scope="only"/"from" + month — budżet tylko w tym miesiącu / od tego miesiąca (wcześniej 0);
    None/"all" — budżet we wszystkich miesiącach."""
    scoped = budget_scope in ("only", "from") and valid_month(month)
    try:
        with open_user_db(write=True) as conn:
            cur = conn.execute(
                "INSERT INTO categories (name, limit_amount, rollover, rollover_since, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (name, 0.0 if scoped else float(limit_amount or 0.0), 1 if rollover else 0,
                 (valid_month(since) or datetime.now().strftime("%Y-%m")) if rollover else None, now_iso()),
            )
            c_id = cur.lastrowid
            conn.execute("UPDATE categories SET ct_code=? WHERE id=?", (make_code("CT", c_id), c_id))
    except sqlite3.IntegrityError:
        return False, "Koperta o tej nazwie już istnieje!"
    if scoped and float(limit_amount or 0.0):
        set_budget(int(c_id), valid_month(month), float(limit_amount), str(budget_scope))
    return True, ""


def update_category(c_id: int, name: str, limit_amount: float, rollover: Optional[bool] = None,
                    since: Optional[str] = None, budget_scope: Optional[str] = None,
                    month: Optional[str] = None) -> Tuple[bool, str]:
    """since — od którego miesiąca reszta przechodzi dalej (np. „2026-11”); None = bez zmiany
    (przy włączaniu elastyczności: bieżący miesiąc).
    budget_scope — zakres zmiany budżetu w miesiącu `month`: "only" (tylko w nim), "from" (od niego na stałe),
    "all" (wszystkie miesiące); None — dawne zachowanie (zmiana budżetu domyślnego)."""
    scope = budget_scope if budget_scope in BUDGET_SCOPES else None
    month = valid_month(month) or datetime.now().strftime("%Y-%m")
    amount = float(limit_amount or 0.0)
    current, current_scope = budget_for(c_id, month)
    usual = budget_for(c_id, month, skip_only=True)[0]
    if scope == "only" and abs(usual - amount) < 0.005:
        scope = "clear" if current_scope == "only" else "keep"  # zwykła kwota — bez wyjątku na ten miesiąc
    elif scope in ("only", "from") and abs(current - amount) < 0.005 and (scope == "only" or current_scope != "only"):
        scope = "keep"  # budżet w tym miesiącu bez zmian — nic nie zapisujemy
    try:
        with open_user_db(write=True) as conn:
            old = conn.execute("SELECT * FROM categories WHERE id = ?", (c_id,)).fetchone()
            if not old:
                return False, "Nie ma takiej koperty"
            new_rollover = int(old["rollover"] or 0) if rollover is None else (1 if rollover else 0)
            since_old = old["rollover_since"]
            if new_rollover and valid_month(since):
                since_old = valid_month(since)
            elif new_rollover and not int(old["rollover"] or 0):
                since_old = datetime.now().strftime("%Y-%m")  # przenoszenie liczone od teraz
            since = since_old
            limit = float(limit_amount or 0.0) if scope in (None, "all") else float(old["limit_amount"] or 0.0)
            conn.execute("UPDATE categories SET name=?, limit_amount=?, rollover=?, rollover_since=? WHERE id=?",
                         (name, limit, new_rollover, since, c_id))
            if scope == "all":
                conn.execute("DELETE FROM category_budgets WHERE category_id = ?", (c_id,))
            if old["name"] != name:
                conn.execute("UPDATE transactions SET category=? WHERE category=?", (name, old["name"]))
                conn.execute("UPDATE recurring_payments SET category=? WHERE category=?", (name, old["name"]))
                conn.execute("UPDATE archive SET category=? WHERE category=?", (name, old["name"]))
    except sqlite3.IntegrityError:
        return False, "Koperta o tej nazwie już istnieje!"
    if scope in ("only", "from"):
        set_budget(c_id, month, amount, scope)
    elif scope == "clear":
        clear_month_budget(c_id, month)
    return True, ""


def delete_category(c_id: int) -> None:
    with open_user_db(write=True) as conn:
        row = conn.execute("SELECT name FROM categories WHERE id = ?", (c_id,)).fetchone()
        if row:
            conn.execute("UPDATE recurring_payments SET category = NULL WHERE category = ?", (row[0],))
        conn.execute("DELETE FROM envelope_adjustments WHERE category_id = ?", (c_id,))
        conn.execute("DELETE FROM category_budgets WHERE category_id = ?", (c_id,))
        conn.execute("DELETE FROM categories WHERE id = ?", (c_id,))


# =============================================================================
# Budżety zależne od miesiąca
# =============================================================================

BUDGET_SCOPES = {"only": "tylko w tym miesiącu", "from": "od tego miesiąca (na stałe)",
                 "all": "we wszystkich miesiącach (także wstecz)"}
_BASE_MONTH = "0000-01"  # „od zawsze” — budżet sprzed pierwszej zmiany


def _budget_plans(conn: sqlite3.Connection) -> Dict[int, Dict[str, Any]]:
    plans: Dict[int, Dict[str, Any]] = defaultdict(lambda: {"only": {}, "from": []})
    for row in conn.execute("SELECT category_id, ym, kind, amount FROM category_budgets ORDER BY ym").fetchall():
        entry = plans[int(row["category_id"])]
        if row["kind"] == "only":
            entry["only"][row["ym"]] = float(row["amount"])
        else:
            entry["from"].append((row["ym"], float(row["amount"])))
    return plans


def _budget_in(plans: Dict[int, Dict[str, Any]], cat: Any, ym: str, skip_only: bool = False) -> Tuple[float, str]:
    """Budżet koperty w miesiącu ym: (kwota, zakres). skip_only — „zwykły” budżet (bez zmiany tylko na ten miesiąc)."""
    entry = plans.get(int(cat["id"])) if plans else None
    if entry:
        if ym in entry["only"] and not skip_only:
            return entry["only"][ym], "only"
        current = None
        for start, amount in entry["from"]:
            if start <= ym:
                current = (amount, "from_here" if start == ym else "from")
            else:
                break
        if current is not None:
            return current
    return float(cat["limit_amount"] or 0.0), "default"


def budget_for(c_id: int, ym: str, skip_only: bool = False) -> Tuple[float, str]:
    with open_user_db() as conn:
        cat = conn.execute("SELECT * FROM categories WHERE id = ?", (c_id,)).fetchone()
        if not cat:
            return 0.0, "default"
        return _budget_in(_budget_plans(conn), cat, ym, skip_only)


def set_budget(c_id: int, ym: str, amount: float, scope: str = "only") -> None:
    """Ustawia budżet koperty: scope="only" — tylko w miesiącu ym, "from" — od ym na stałe
    (wcześniejsze miesiące bez zmian, późniejsze zaplanowane zmiany „od” zastąpione), "all" — wszędzie."""
    if scope not in BUDGET_SCOPES:
        raise ValueError("Nieznany zakres zmiany budżetu.")
    amount = round(float(amount or 0.0), 2)
    stamp = now_iso()
    with open_user_db(write=True) as conn:
        cat = conn.execute("SELECT * FROM categories WHERE id = ?", (c_id,)).fetchone()
        if not cat:
            raise ValueError("Nie ma takiej koperty.")
        if scope == "all":
            conn.execute("DELETE FROM category_budgets WHERE category_id = ?", (c_id,))
            conn.execute("UPDATE categories SET limit_amount = ? WHERE id = ?", (amount, c_id))
            return
        if scope == "only":
            conn.execute("INSERT OR REPLACE INTO category_budgets (category_id, ym, kind, amount, created_at) "
                         "VALUES (?, ?, 'only', ?, ?)", (c_id, ym, amount, stamp))
            return
        has_history = conn.execute("SELECT 1 FROM category_budgets WHERE category_id = ? AND kind = 'from'",
                                   (c_id,)).fetchone()
        if not has_history:  # zachowaj dotychczasowy budżet dla wcześniejszych miesięcy
            conn.execute("INSERT OR REPLACE INTO category_budgets (category_id, ym, kind, amount, created_at) "
                         "VALUES (?, ?, 'from', ?, ?)", (c_id, _BASE_MONTH, float(cat["limit_amount"] or 0.0), stamp))
        conn.execute("DELETE FROM category_budgets WHERE category_id = ? AND kind = 'from' AND ym > ?", (c_id, ym))
        conn.execute("DELETE FROM category_budgets WHERE category_id = ? AND kind = 'only' AND ym = ?", (c_id, ym))
        conn.execute("INSERT OR REPLACE INTO category_budgets (category_id, ym, kind, amount, created_at) "
                     "VALUES (?, ?, 'from', ?, ?)", (c_id, ym, amount, stamp))
        # budżet „domyślny” = obowiązujący w bieżącym miesiącu (dla list i telefonu w starszej wersji)
        current = _budget_in(_budget_plans(conn), cat, datetime.now().strftime("%Y-%m"))[0]
        conn.execute("UPDATE categories SET limit_amount = ? WHERE id = ?", (current, c_id))


def clear_month_budget(c_id: int, ym: str) -> None:
    """Usuwa budżet „tylko w tym miesiącu” (wraca budżet stały)."""
    with open_user_db(write=True) as conn:
        conn.execute("DELETE FROM category_budgets WHERE category_id = ? AND ym = ? AND kind = 'only'", (c_id, ym))


# =============================================================================
# Korekty kopert
# =============================================================================

def _adjustments(conn: sqlite3.Connection, start_ym: str, end_ym: str) -> Dict[Tuple[int, str], float]:
    out: Dict[Tuple[int, str], float] = defaultdict(float)
    for row in conn.execute("SELECT category_id, ym, SUM(amount) AS total FROM envelope_adjustments "
                            "WHERE ym BETWEEN ? AND ? GROUP BY category_id, ym", (start_ym, end_ym)).fetchall():
        out[(int(row["category_id"]), row["ym"])] = float(row["total"] or 0.0)
    return out


def adjust_envelope(c_id: int, ym: str, amount: float, note: str = "") -> None:
    """Dokłada (+) albo odejmuje (−) kwotę dostępną w kopercie w danym miesiącu."""
    amount = round(float(amount), 2)
    if amount == 0:
        raise ValueError("Kwota korekty nie może być równa zero.")
    with open_user_db(write=True) as conn:
        if not conn.execute("SELECT 1 FROM categories WHERE id = ?", (c_id,)).fetchone():
            raise ValueError("Nie ma takiej koperty.")
        conn.execute("INSERT INTO envelope_adjustments (category_id, ym, amount, note, created_at) "
                     "VALUES (?, ?, ?, ?, ?)", (c_id, ym, amount, note or "Korekta koperty", now_iso()))


def _envelope(c_id: int, ym: str) -> Dict[str, Any]:
    env = next((e for e in get_envelope_overview(ym) if e["id"] == c_id), None)
    if env is None:
        raise ValueError("Nie ma takiej koperty.")
    return env


def set_envelope_remaining(c_id: int, ym: str, target_remaining: float, note: str = "") -> float:
    """Ustawia kwotę „zostało” koperty w miesiącu (zapisując różnicę jako korektę). Zwraca różnicę."""
    diff = round(float(target_remaining) - _envelope(c_id, ym)["remaining"], 2)
    if diff:
        adjust_envelope(c_id, ym, diff, note or "Korekta stanu koperty")
    return diff


def move_between_envelopes(src_id: int, dst_id: int, ym: str, amount: float) -> None:
    """Przesuwa środki z jednej koperty do drugiej w danym miesiącu (metoda kopertowa)."""
    amount = round(float(amount), 2)
    if src_id == dst_id:
        raise ValueError("Wybierz dwie różne koperty.")
    if amount <= 0:
        raise ValueError("Kwota musi być większa od zera.")
    src = _envelope(src_id, ym)
    dst = _envelope(dst_id, ym)
    if src["remaining"] + 1e-9 < amount:
        raise ValueError(f"W kopercie „{src['name']}” zostało tylko {src['remaining']:.2f} zł.")
    with open_user_db(write=True) as conn:
        stamp = now_iso()
        conn.execute("INSERT INTO envelope_adjustments (category_id, ym, amount, note, created_at) VALUES (?,?,?,?,?)",
                     (src_id, ym, -amount, f"Przesunięcie do: {dst['name']}", stamp))
        conn.execute("INSERT INTO envelope_adjustments (category_id, ym, amount, note, created_at) VALUES (?,?,?,?,?)",
                     (dst_id, ym, amount, f"Przesunięcie z: {src['name']}", stamp))


def get_envelope_adjustments(c_id: int, ym: str) -> List[sqlite3.Row]:
    with open_user_db() as conn:
        return conn.execute("SELECT * FROM envelope_adjustments WHERE category_id = ? AND ym = ? ORDER BY id",
                            (c_id, ym)).fetchall()


def clear_envelope_adjustments(c_id: int, ym: str) -> int:
    """Usuwa korekty koperty w miesiącu (bez odłożeń na oszczędności — te cofa usunięcie przelewu).
    Zwraca liczbę usuniętych."""
    with open_user_db(write=True) as conn:
        return conn.execute("DELETE FROM envelope_adjustments WHERE category_id = ? AND ym = ? "
                            "AND link_group IS NULL", (c_id, ym)).rowcount


def clearable_adjustment(c_id: int, ym: str) -> float:
    """Suma korekt, które da się cofnąć (bez odłożeń na oszczędności)."""
    return round(sum(float(a["amount"] or 0.0) for a in get_envelope_adjustments(c_id, ym)
                     if not a["link_group"]), 2)


# =============================================================================
# Wydatki w kopertach
# =============================================================================

_SPENT_SQL = """
    SELECT category, substr(date, 1, 7) AS ym,
           SUM(CASE WHEN type = 'Wydatek' THEN amount ELSE 0 END) -
           SUM(CASE WHEN type = 'Dochód' THEN amount ELSE 0 END) AS spent
    FROM {table}
    WHERE category IS NOT NULL AND substr(date, 1, 7) BETWEEN ? AND ?
    GROUP BY category, ym
"""


def _spending_by_month(conn: sqlite3.Connection, start_ym: str, end_ym: str) -> Dict[Tuple[str, str], float]:
    out: Dict[Tuple[str, str], float] = defaultdict(float)
    for table in ("transactions", "archive"):
        for row in conn.execute(_SPENT_SQL.format(table=table), (start_ym, end_ym)).fetchall():
            out[(row["category"], row["ym"])] += float(row["spent"] or 0.0)
    return out


def get_category_spending_map(month_str: str) -> Dict[str, float]:
    with open_user_db() as conn:
        data = _spending_by_month(conn, month_str, month_str)
    return {cat: value for (cat, _), value in data.items()}


def get_category_spent(category_name: str, month_str: str) -> float:
    return float(get_category_spending_map(month_str).get(category_name, 0.0))


def get_envelope_overview(month: str) -> List[Dict[str, Any]]:
    """
    Stan kopert w miesiącu: budżet, przeniesione z poprzednich miesięcy, dostępne,
    wydane, pozostało, procent wykorzystania.
    """
    with open_user_db() as conn:
        cats = conn.execute("SELECT * FROM categories ORDER BY name").fetchall()
        starts = [c["rollover_since"] for c in cats if int(c["rollover"] or 0) and c["rollover_since"]]
        first = min(starts + [month]) if starts else month
        if months_between(first, month) > MAX_ROLLOVER_MONTHS:
            first = month_add(month, -MAX_ROLLOVER_MONTHS)
        spending = _spending_by_month(conn, first, month)
        adjustments = _adjustments(conn, first, month)
        plans = _budget_plans(conn)

    out = []
    for cat in cats:
        name = cat["name"]
        budget, scope = _budget_in(plans, cat, month)
        rollover = int(cat["rollover"] or 0) == 1
        carried = 0.0
        since = cat["rollover_since"]
        if rollover and since and since < month:
            m = max(since, first)
            while m < month:
                available = _budget_in(plans, cat, m)[0] + carried + adjustments.get((cat["id"], m), 0.0)
                carried = max(0.0, available - max(0.0, spending.get((name, m), 0.0)))
                m = month_add(m, 1)
        spent = max(0.0, spending.get((name, month), 0.0))  # kategorie dochodowe nie „wydają”
        adjustment = adjustments.get((cat["id"], month), 0.0)
        available = budget + carried + adjustment
        remaining = available - spent
        pct = (spent / available * 100.0) if available > 0 else None
        out.append({
            "id": cat["id"],
            "code": cat["ct_code"] or make_code("CT", cat["id"]),
            "name": name,
            "budget": budget,
            # "only" — tylko w tym miesiącu, "from_here" — stała zmiana od tego miesiąca, "from"/"default" — bez zmian
            "budget_scope": scope,
            "usual_budget": _budget_in(plans, cat, month, skip_only=True)[0],  # bez zmiany „tylko w tym miesiącu”
            "rollover": rollover,
            "carried": carried,
            "adjustment": adjustment,
            "available": available,
            "spent": spent,
            "remaining": remaining,
            "pct": pct,
            "over": available > 0 and spent > available,
        })
    return out


def _refunds_in_envelopes(month: str) -> float:
    """Zwroty (dochody w kopertach wydatków), które pomniejszyły wydatki kopert w miesiącu."""
    out, inc = defaultdict(float), defaultdict(float)
    with open_user_db() as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM categories").fetchall()}
        for table in ("transactions", "archive"):
            for row in conn.execute(
                    f"SELECT category, SUM(CASE WHEN type = 'Wydatek' THEN amount ELSE 0 END) AS w, "
                    f"SUM(CASE WHEN type = 'Dochód' THEN amount ELSE 0 END) AS d FROM {table} "
                    f"WHERE category IS NOT NULL AND substr(date, 1, 7) = ? GROUP BY category", (month,)).fetchall():
                out[row["category"]] += float(row["w"] or 0.0)
                inc[row["category"]] += float(row["d"] or 0.0)
    return round(sum(min(inc[c], out[c]) for c in names if c in out or c in inc), 2)


def get_budget_summary(month: str) -> Dict[str, float]:
    """Podsumowanie budżetu kopertowego: przydzielono / dostępne / wydano / do rozdysponowania."""
    from src.finance.analytics import get_monthly_summary
    from src.finance.savings import saved_in_month

    envelopes = get_envelope_overview(month)
    income, expense = get_monthly_summary(month)  # z archiwum — archiwizacja nie zmienia budżetu
    saved = saved_in_month(month)
    refunds = _refunds_in_envelopes(month)
    budgeted = sum(e["budget"] for e in envelopes)
    available = sum(e["available"] for e in envelopes)
    spent_in_envelopes = sum(max(0.0, e["spent"]) for e in envelopes if e["available"] > 0)
    remaining = sum(max(0.0, e["remaining"]) for e in envelopes if e["available"] > 0)
    planned = sum(e["available"] for e in envelopes if e["available"] > 0)
    spent_all = sum(max(0.0, e["spent"]) for e in envelopes)
    return {
        "income": income,
        "expense": expense,
        "planned": planned,  # plan miesiąca: budżety + przeniesione + korekty
        "spent_all": spent_all,  # wydatki we wszystkich kopertach (także poza planem)
        "left": planned - spent_all,  # zostało z planu (przekroczenia je zmniejszają)
        "budgeted": budgeted,
        "carried": sum(e["carried"] for e in envelopes),
        "adjusted": sum(e["adjustment"] for e in envelopes),
        "available": available,
        "spent": spent_in_envelopes,
        "remaining": remaining,
        "saved": saved,  # odłożone w miesiącu (przelewy z kont codziennych na oszczędności i cele, netto)
        # przychody bez przydziału: ani w kopertach, ani odłożone
        # (zwrot w kopercie wydatków wraca do koperty, więc nie jest drugi raz wolnymi środkami)
        "refunds": refunds,
        "unallocated": income - refunds - budgeted - sum(e["adjustment"] for e in envelopes) - saved,
        "over_count": sum(1 for e in envelopes if e["over"]),
    }
