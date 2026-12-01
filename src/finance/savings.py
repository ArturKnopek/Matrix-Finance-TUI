"""
Oszczędzanie w budżecie kopertowym.

Pieniądze z przychodu trafiają do kopert (budżety), na oszczędności albo czekają „do rozdysponowania”:

    do rozdysponowania = przychody − budżety − korekty kopert − odłożone w miesiącu

„Odłożone” = przelewy z kont codziennych (konto osobiste, gotówka, portfel) na konta oszczędnościowe,
lokaty, inwestycje, konta emerytalne i na cele — minus wypłaty z nich z powrotem na konta codzienne.
Liczą się też reguły automatycznego odkładania. Zobowiązania (kredyty) nie są oszczędzaniem.

„Odłóż na oszczędności” (Koperty → O) robi wszystko naraz: zabiera resztę z wybranych kopert
(korekta „Odłożono na oszczędności”), przelewa sumę na konto oszczędnościowe albo cel i zapisuje,
za który miesiąc budżetu to odłożenie (np. zamknięcie stycznia zrobione 2 lutego liczy się do stycznia).
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from src.finance.accounts import _transfer, account_info
from src.finance.goals import move_goal_funds
from src.finance.storage import now_iso, open_user_db

BUDGET_GROUP = "Codzienne"
NOT_SAVINGS = ("Codzienne", "Zobowiązania")
NOTE = "Odłożono na oszczędności"


def _account_groups(conn: sqlite3.Connection) -> Dict[str, str]:
    return {r["name"]: account_info(r).group for r in conn.execute("SELECT * FROM accounts").fetchall()}


def is_budget_account(conn: sqlite3.Connection, name: str) -> bool:
    return _account_groups(conn).get(name) == BUDGET_GROUP


def saved_by_month(conn: sqlite3.Connection, start_ym: str, end_ym: str) -> Dict[str, float]:
    """Odłożone (netto) w miesiącach budżetu od start_ym do end_ym."""
    groups = _account_groups(conn)
    out: Dict[str, float] = defaultdict(float)
    legs: Dict[str, List[Any]] = defaultdict(list)
    for table in ("transactions", "archive"):
        rows = conn.execute(
            f"SELECT id, amount, entry_subtype, account_type, linked_group_id, goal_id, "
            f"COALESCE(budget_ym, substr(date, 1, 7)) AS ym FROM {table} "
            f"WHERE type = 'Transfer' AND entry_subtype IN ('transfer_out', 'transfer_in', 'goal_out', 'goal_in') "
            f"AND COALESCE(budget_ym, substr(date, 1, 7)) BETWEEN ? AND ?", (start_ym, end_ym)).fetchall()
        for r in rows:
            daily = groups.get(r["account_type"]) == BUDGET_GROUP
            if r["entry_subtype"] in ("goal_out", "goal_in"):
                if daily:  # konto codzienne -> cel (+), cel -> konto codzienne (−)
                    out[r["ym"]] += float(r["amount"] or 0.0) * (1 if r["entry_subtype"] == "goal_out" else -1)
            elif r["linked_group_id"]:
                legs[f"{table}:{r['linked_group_id']}"].append(r)
    for pair in legs.values():
        src = next((r for r in pair if r["entry_subtype"] == "transfer_out"), None)
        dst = next((r for r in pair if r["entry_subtype"] == "transfer_in"), None)
        if not src or not dst:
            continue
        g_src, g_dst = groups.get(src["account_type"]), groups.get(dst["account_type"])
        amount = float(src["amount"] or 0.0)
        if g_src == BUDGET_GROUP and g_dst and g_dst not in NOT_SAVINGS:
            out[src["ym"]] += amount
        elif g_dst == BUDGET_GROUP and g_src and g_src not in NOT_SAVINGS:
            out[src["ym"]] -= amount
    return out


def saved_in_month(ym: str) -> float:
    with open_user_db() as conn:
        return round(saved_by_month(conn, ym, ym).get(ym, 0.0), 2)


def saving_sources() -> List[Tuple[str, str]]:
    """Konta codzienne (skąd odkładamy): (etykieta, nazwa)."""
    with open_user_db() as conn:
        rows = conn.execute("SELECT * FROM accounts WHERE COALESCE(is_active, 1) = 1 "
                            "ORDER BY sort_order, name").fetchall()
    return [(f"{r['name']}  ({float(r['balance'] or 0):,.2f})".replace(",", " "), r["name"])
            for r in rows if account_info(r).group == BUDGET_GROUP]


def saving_targets() -> List[Tuple[str, str]]:
    """Dokąd odkładamy: konta oszczędnościowe/inwestycyjne/emerytalne („acc:nazwa”) i cele („goal:id”)."""
    with open_user_db() as conn:
        accounts = conn.execute("SELECT * FROM accounts WHERE COALESCE(is_active, 1) = 1 "
                                "ORDER BY sort_order, name").fetchall()
        goals = conn.execute("SELECT * FROM piggy_banks WHERE COALESCE(is_active, 1) = 1 ORDER BY name").fetchall()
    out = [(f"{r['name']}  ({account_info(r).label})", f"acc:{r['name']}")
           for r in accounts if account_info(r).group not in NOT_SAVINGS]
    out += [(f"Cel: {g['name']}", f"goal:{g['id']}") for g in goals]
    return out


def save_leftovers(ym: str, source: str, target: str, free_amount: float = 0.0,
                   envelope_amounts: Optional[Dict[int, float]] = None, day: Optional[str] = None,
                   note: str = "") -> float:
    """
    Odkłada na oszczędności: free_amount z „do rozdysponowania” + reszty z kopert (id -> kwota) w miesiącu ym.
    Koperty dostają korektę −kwota (zostało maleje), suma idzie przelewem source -> target
    (target: „acc:nazwa” albo „goal:id”) z miesiącem budżetu ym. Zwraca odłożoną kwotę.
    """
    envelope_amounts = {int(k): round(float(v), 2) for k, v in (envelope_amounts or {}).items() if round(float(v), 2)}
    free_amount = round(float(free_amount or 0.0), 2)
    if free_amount < 0 or any(v < 0 for v in envelope_amounts.values()):
        raise ValueError("Kwoty do odłożenia nie mogą być ujemne.")
    total = round(free_amount + sum(envelope_amounts.values()), 2)
    if total <= 0:
        raise ValueError("Podaj kwotę do odłożenia.")
    day = day or date.today().isoformat()
    note = note or f"{NOTE} ({ym[5:7]}.{ym[:4]})"
    with open_user_db(write=True) as conn:
        if not is_budget_account(conn, source):
            raise ValueError("Odkładać można z konta codziennego (konto osobiste, gotówka, portfel).")
        for c_id, amount in envelope_amounts.items():
            if not conn.execute("SELECT 1 FROM categories WHERE id = ?", (c_id,)).fetchone():
                raise ValueError("Nie ma takiej koperty.")
            conn.execute("INSERT INTO envelope_adjustments (category_id, ym, amount, note, created_at) "
                         "VALUES (?, ?, ?, ?, ?)", (c_id, ym, -amount, NOTE, now_iso()))
        first_id = conn.execute("SELECT COALESCE(MAX(id), 0) FROM transactions").fetchone()[0]
        if target.startswith("goal:"):
            move_goal_funds(conn, int(target[5:]), total, source, day, note)
        elif target.startswith("acc:"):
            name = target[4:]
            group = _account_groups(conn).get(name)
            if group is None or group in NOT_SAVINGS:
                raise ValueError("Wybierz konto oszczędnościowe, inwestycyjne albo cel.")
            _transfer(conn, source, name, total, day, note, group_prefix="sav")
        else:
            raise ValueError("Wybierz, dokąd odłożyć pieniądze.")
        conn.execute("UPDATE transactions SET budget_ym = ? WHERE id > ?", (ym, first_id))
    return total
