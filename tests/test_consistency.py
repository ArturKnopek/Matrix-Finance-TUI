"""
Test spójności: setki losowych operacji i po każdej niezależne przeliczenie wszystkich wartości z surowych tabel.

Sprawdzamy, że:
  * saldo każdego konta = saldo początkowe + suma wpisów (nic się nie dubluje ani nie gubi),
  * stan celu = wpłaty − wypłaty, a majątek zmienia się tylko o przychody − wydatki,
  * przelew ma zawsze dokładnie dwie „nogi”, identyfikatory wpisów są unikalne,
  * koperty (budżet miesiąca, przeniesione, korekty, wydane, zostało) zgadzają się z obliczeniem „od zera”,
  * podsumowanie (plan, zostało z planu, odłożone, do rozdysponowania) liczy każdą złotówkę raz,
  * nieudana operacja nie zostawia częściowych zmian,
  * eksport/import, archiwizacja miesiąca i synchronizacja z telefonem nie zmieniają wartości.
"""
from __future__ import annotations

import random
import uuid
from collections import defaultdict
from pathlib import Path

import pytest

from src.finance import accounts, autosave, data_io, envelopes, goals, ledger, savings, storage, sync
from src.finance.analytics import archive_month

MONTHS = ["2026-08", "2026-09", "2026-10", "2026-11"]
CHECK_MONTHS = MONTHS + ["2026-12"]
DAILY_KINDS = {"checking", "cash", "ewallet"}
LIABILITY_KINDS = {"loan", "installments"}
OPENING = {"Karta": 1000.0, "Gotówka": 200.0}
EPS = 0.011


# =============================================================================
# Niezależne obliczenia „od zera” (bez funkcji silnika)
# =============================================================================

def _rows(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _all_entries(conn):
    rows = _rows(conn, "SELECT *, 'transactions' AS tbl FROM transactions")
    for r in _rows(conn, "SELECT * FROM archive"):
        r.setdefault("is_registered", 1)
        r["tbl"] = "archive"
        rows.append(r)
    return rows


def _delta(row) -> float:
    amount = float(row["amount"] or 0.0)
    if row["type"] == "Wydatek":
        return -amount
    if row["type"] == "Dochód":
        return amount
    sub = row["entry_subtype"] or ""
    return amount if sub.endswith("_in") or sub.endswith("_up") else -amount


def _budget(cat, plans, ym) -> float:
    entry = plans.get(cat["id"], {"only": {}, "from": []})
    if ym in entry["only"]:
        return entry["only"][ym]
    value = None
    for start, amount in sorted(entry["from"]):
        if start <= ym:
            value = amount
    return float(cat["limit_amount"] or 0.0) if value is None else value


def expected_state():
    """Koperty i podsumowania wszystkich miesięcy policzone wprost z tabel."""
    with storage.open_user_db() as conn:
        cats = _rows(conn, "SELECT * FROM categories")
        entries = _all_entries(conn)
        adjustments = _rows(conn, "SELECT * FROM envelope_adjustments")
        budgets = _rows(conn, "SELECT * FROM category_budgets")
        accs = {a["name"]: a for a in _rows(conn, "SELECT * FROM accounts")}
    plans = {}
    for b in budgets:
        entry = plans.setdefault(b["category_id"], {"only": {}, "from": []})
        if b["kind"] == "only":
            entry["only"][b["ym"]] = float(b["amount"])
        else:
            entry["from"].append((b["ym"], float(b["amount"])))
    wydatki, dochody = defaultdict(float), defaultdict(float)  # (kategoria, miesiąc)
    income, expense = defaultdict(float), defaultdict(float)
    for e in entries:
        ym = str(e["date"])[:7]
        if e["type"] == "Wydatek":
            expense[ym] += float(e["amount"])
            if e["category"]:
                wydatki[(e["category"], ym)] += float(e["amount"])
        elif e["type"] == "Dochód":
            income[ym] += float(e["amount"])
            if e["category"]:
                dochody[(e["category"], ym)] += float(e["amount"])
    adj = defaultdict(float)
    for a in adjustments:
        adj[(a["category_id"], a["ym"])] += float(a["amount"])

    def kind(name):
        a = accs.get(name)
        return None if a is None else a["account_kind"]

    def is_daily(name):
        return kind(name) in DAILY_KINDS

    def is_saving(name):
        k = kind(name)
        return k is not None and k not in DAILY_KINDS and k not in LIABILITY_KINDS

    saved = defaultdict(float)
    groups = defaultdict(list)
    for e in entries:
        if e["type"] in ("Dochód", "Wydatek"):
            # wpływ/wydatek wprost na koncie oszczędnościowym nie przechodzi przez budżet
            if is_saving(e["account_type"]) and int(e.get("is_registered", 1) or 0) == 1:
                saved[str(e["date"])[:7]] += float(e["amount"]) * (1 if e["type"] == "Dochód" else -1)
            continue
        if e["type"] != "Transfer":
            continue
        ym = e.get("budget_ym") or str(e["date"])[:7]
        sub = e["entry_subtype"]
        if sub in ("goal_out", "goal_in") and is_daily(e["account_type"]):
            saved[ym] += float(e["amount"]) * (1 if sub == "goal_out" else -1)
        elif sub in ("transfer_out", "transfer_in"):
            groups[(e["tbl"], e["linked_group_id"])].append(e)
    for legs in groups.values():
        out = next(x for x in legs if x["entry_subtype"] == "transfer_out")
        inn = next(x for x in legs if x["entry_subtype"] == "transfer_in")
        ym = out.get("budget_ym") or str(out["date"])[:7]
        if is_daily(out["account_type"]) and is_saving(inn["account_type"]):
            saved[ym] += float(out["amount"])
        elif is_saving(out["account_type"]) and is_daily(inn["account_type"]):
            saved[ym] -= float(out["amount"])

    def spent(name, ym):
        return max(0.0, wydatki[(name, ym)] - dochody[(name, ym)])

    state = {}
    for ym in CHECK_MONTHS:
        envs = {}
        for cat in cats:
            carried = 0.0
            since = cat["rollover_since"]
            if int(cat["rollover"] or 0) and since and since < ym:
                m = since
                while m < ym:
                    available = _budget(cat, plans, m) + carried + adj[(cat["id"], m)]
                    carried = max(0.0, available - spent(cat["name"], m))
                    m = envelopes.month_add(m, 1)
            budget = _budget(cat, plans, ym)
            available = budget + carried + adj[(cat["id"], ym)]
            envs[cat["name"]] = {"budget": budget, "carried": carried, "adjustment": adj[(cat["id"], ym)],
                                 "available": available, "spent": spent(cat["name"], ym),
                                 "remaining": available - spent(cat["name"], ym)}
        # zwrot (dochód w kopercie wydatków) wraca do koperty — nie jest drugi raz „do rozdysponowania”
        refunds = sum(min(dochody[(c["name"], ym)], wydatki[(c["name"], ym)]) for c in cats)
        planned = sum(e["available"] for e in envs.values() if e["available"] > 0)
        spent_all = sum(e["spent"] for e in envs.values())
        state[ym] = {
            "envelopes": envs,
            "summary": {
                "income": income[ym], "expense": expense[ym], "saved": saved[ym], "planned": planned,
                "spent_all": spent_all, "left": planned - spent_all,
                "unallocated": income[ym] - refunds - sum(e["budget"] for e in envs.values())
                - sum(e["adjustment"] for e in envs.values()) - saved[ym],
            },
        }
    return state


def engine_state():
    state = {}
    for ym in CHECK_MONTHS:
        s = envelopes.get_budget_summary(ym)
        state[ym] = {
            "envelopes": {e["name"]: {k: e[k] for k in ("budget", "carried", "adjustment", "available", "spent",
                                                        "remaining")}
                          for e in envelopes.get_envelope_overview(ym)},
            "summary": {k: s[k] for k in ("income", "expense", "saved", "planned", "spent_all", "left",
                                          "unallocated")},
        }
    return state


def assert_close(actual, expected, where=""):
    if isinstance(expected, dict):
        assert set(actual) == set(expected), f"{where}: klucze {set(actual) ^ set(expected)}"
        for k in expected:
            assert_close(actual[k], expected[k], f"{where}/{k}")
    else:
        assert abs(float(actual) - float(expected)) < EPS, f"{where}: jest {actual}, powinno być {expected}"


def check_ledger_invariants(opening):
    with storage.open_user_db() as conn:
        entries = _all_entries(conn)
        accs = _rows(conn, "SELECT * FROM accounts")
        goal_rows = _rows(conn, "SELECT * FROM piggy_banks")
        adjustments = _rows(conn, "SELECT * FROM envelope_adjustments WHERE link_group IS NOT NULL")
    # 1) salda = początek + suma wpisów
    sums = defaultdict(float)
    for e in entries:
        if int(e.get("is_registered", 1) or 0) == 1:
            sums[e["account_type"]] += _delta(e)
    for a in accs:
        expected = opening.get(a["name"], 0.0) + sums[a["name"]]
        assert abs(float(a["balance"]) - expected) < EPS, f"saldo {a['name']}: {a['balance']} ≠ {expected}"
    # 2) cele = wpłaty − wypłaty
    for g in goal_rows:
        moved = sum(float(e["amount"]) * (1 if e["entry_subtype"] == "goal_out" else -1)
                    for e in entries if e.get("goal_id") == g["id"] and e["entry_subtype"] in ("goal_out", "goal_in"))
        assert abs(float(g["current_amount"]) - moved) < EPS, f"cel {g['name']}: {g['current_amount']} ≠ {moved}"
    # 3) majątek zmienia się tylko o przychody − wydatki
    total = sum(float(a["balance"]) for a in accs) + sum(float(g["current_amount"]) for g in goal_rows)
    flow = sum(float(e["amount"]) * (1 if e["type"] == "Dochód" else -1) for e in entries
               if e["type"] in ("Dochód", "Wydatek"))
    assert abs(total - (sum(opening.values()) + flow)) < EPS, "majątek ≠ początek + przychody − wydatki"
    # 4) przelewy: dokładnie dwie nogi, ta sama kwota, data i miesiąc budżetu
    legs = defaultdict(list)
    for e in entries:
        if e["entry_subtype"] in ("transfer_out", "transfer_in"):
            legs[(e["tbl"], e["linked_group_id"])].append(e)
    for key, pair in legs.items():
        assert sorted(x["entry_subtype"] for x in pair) == ["transfer_in", "transfer_out"], f"przelew {key}: {pair}"
        a, b = pair
        assert a["amount"] == b["amount"] and a["date"] == b["date"] and a.get("budget_ym") == b.get("budget_ym")
        assert a["account_type"] != b["account_type"]
    # 5) bez duplikatów
    current = [e for e in entries if e["tbl"] == "transactions"]
    uids = [e["tx_uid"] for e in current]
    codes = [e["human_code"] for e in current]
    assert len(uids) == len(set(uids)), "zdublowany tx_uid"
    assert len(codes) == len(set(codes)), "zdublowany kod TX"
    # 6) korekty „odłożono” mają swój przelew i nie przekraczają jego kwoty
    by_group = defaultdict(float)
    for a in adjustments:
        assert float(a["amount"]) < 0
        by_group[a["link_group"]] -= float(a["amount"])
    for group, amount in by_group.items():
        rows = [e for e in entries if e["linked_group_id"] == group]
        assert rows, f"korekta bez przelewu ({group})"
        moved = max(float(e["amount"]) for e in rows)
        assert amount <= moved + EPS


def fingerprint():
    return sync.data_fingerprint()


# =============================================================================
# Losowa symulacja
# =============================================================================

class Simulation:
    def __init__(self, seed: int) -> None:
        self.rnd = random.Random(seed)
        self.opening = dict(OPENING)
        accounts.add_account("Oszczędnościowe", 0.0, account_kind="savings")
        accounts.add_account("Maklerskie", 0.0, account_kind="investment")
        accounts.add_account("Revolut", 0.0, account_kind="ewallet")
        goals.add_piggy_bank("Wakacje", 5000, "Karta")
        self.goal_id = goals.get_all_piggy_banks()[0]["id"]
        with storage.open_user_db(write=True) as conn:
            for name, limit in (("Jedzenie", 900), ("Transport", 250), ("Rozrywka", 150), ("Rachunki", 400)):
                conn.execute("UPDATE categories SET limit_amount = ? WHERE name = ?", (limit, name))
        envelopes.add_category("Prąd", 100, rollover=True, since=MONTHS[0])
        envelopes.add_category("Miasto", 50)
        autosave.save_autosave_rule("Karta", "income_percent", 5, "account", "Oszczędnościowe")
        self.expense_cats = ["Jedzenie", "Transport", "Rozrywka", "Rachunki", "Prąd", "Miasto", "Zdrowie"]
        self.log = []

    # ------------------------------------------------------------------ pomocnicze
    def day(self, ym=None):
        return f"{ym or self.rnd.choice(MONTHS)}-{self.rnd.randint(1, 28):02d}"

    def amount(self, lo=5, hi=300):
        return round(self.rnd.uniform(lo, hi), 2)

    def cat_id(self, name):
        return next(c["id"] for c in envelopes.get_all_categories_data() if c["name"] == name)

    def any_tx(self, transfers=False):
        rows = [r for r in ledger.fetch_transactions() if (r["type"] == "Transfer") == transfers]
        return self.rnd.choice(rows) if rows else None

    # ------------------------------------------------------------------ operacje
    def op_income(self):
        ledger.add_transaction(self.day(), "Dochód", "Wynagrodzenie", "Karta", "Pensja", self.amount(1500, 4000),
                               "", True)

    def op_expense(self):
        ledger.add_transaction(self.day(), "Wydatek", self.rnd.choice(self.expense_cats),
                               self.rnd.choice(["Karta", "Gotówka", "Revolut"]), "Sklep", self.amount(), "", True)

    def op_refund(self):
        ledger.add_transaction(self.day(), "Dochód", self.rnd.choice(self.expense_cats), "Karta", "Zwrot",
                               self.amount(5, 80), "", True)

    def op_savings_account_flow(self):
        if self.rnd.random() < 0.5:
            ledger.add_transaction(self.day(), "Dochód", storage.INTEREST_CATEGORY, "Oszczędnościowe", "Odsetki",
                                   self.amount(1, 30), "", True)
        else:
            ledger.add_transaction(self.day(), "Wydatek", self.rnd.choice(self.expense_cats), "Oszczędnościowe",
                                   "Z oszczędności", self.amount(10, 150), "", True)

    def op_edit(self):
        row = self.any_tx()
        if row:
            ledger.update_transaction(row["id"], self.day(), row["type"],
                                      row["category"] if row["type"] == "Dochód" else
                                      self.rnd.choice(self.expense_cats), row["account_type"], row["shop"],
                                      self.amount(), row["description"] or "", True)

    def op_delete(self):
        row = self.any_tx(transfers=self.rnd.random() < 0.4)
        if row:
            ledger.delete_transaction(row["id"])

    def op_transfer(self):
        pairs = [("Karta", "Gotówka"), ("Karta", "Oszczędnościowe"), ("Oszczędnościowe", "Karta"),
                 ("Karta", "Maklerskie"), ("Revolut", "Karta"), ("Karta", "Revolut"), ("Maklerskie", "Oszczędnościowe")]
        src, dst = self.rnd.choice(pairs)
        accounts.transfer_between_accounts(src, dst, self.amount(10, 400), self.day())

    def op_goal(self):
        sign = 1 if self.rnd.random() < 0.7 else -1
        goals.update_piggy_bank_balance(self.goal_id, sign * self.amount(10, 200), self.rnd.choice(["Karta", "Gotówka"]))

    def op_adjust(self):
        name = self.rnd.choice(self.expense_cats)
        ym = self.rnd.choice(MONTHS)
        mode = self.rnd.choice(["add", "set", "move"])
        if mode == "add":
            envelopes.adjust_envelope(self.cat_id(name), ym, self.rnd.choice([-1, 1]) * self.amount(5, 60), "test")
        elif mode == "set":
            envelopes.set_envelope_remaining(self.cat_id(name), ym, self.amount(0, 200), "test")
        else:
            other = self.rnd.choice([c for c in self.expense_cats if c != name])
            envelopes.move_between_envelopes(self.cat_id(name), self.cat_id(other), ym, self.amount(5, 50))

    def op_budget(self):
        name = self.rnd.choice(self.expense_cats)
        scope = self.rnd.choice(["only", "only", "from", "all"])
        value = self.rnd.choice([0, 50, 100, 150, 300, 500])
        if self.rnd.random() < 0.5:
            envelopes.set_budget(self.cat_id(name), self.rnd.choice(MONTHS), value, scope)
        else:
            cat = envelopes.get_category_by_id(self.cat_id(name))
            envelopes.update_category(cat["id"], name, value, budget_scope=scope, month=self.rnd.choice(MONTHS))

    def op_rollover(self):
        name = self.rnd.choice(self.expense_cats)
        cat = envelopes.get_category_by_id(self.cat_id(name))
        on = self.rnd.random() < 0.6
        envelopes.update_category(cat["id"], name, float(cat["limit_amount"] or 0), on,
                                  since=self.rnd.choice(MONTHS) if on else None)

    def op_save(self):
        ym = self.rnd.choice(MONTHS)
        overview = [e for e in envelopes.get_envelope_overview(ym) if e["remaining"] > 0.01]
        parts = {}
        for e in self.rnd.sample(overview, k=min(len(overview), self.rnd.randint(0, 3))):
            parts[e["id"]] = round(e["remaining"] * self.rnd.choice([0.25, 0.5, 1.0, 1.0, 0.75, 1.3]), 2)  # 1.3: za dużo
        free = self.rnd.choice([0, 0, self.amount(10, 300)])
        target = self.rnd.choice(["acc:Oszczędnościowe"] * 3 + ["acc:Maklerskie", f"goal:{self.goal_id}",
                                                               f"goal:{self.goal_id}", "acc:Gotówka"])
        source = self.rnd.choice(["Karta"] * 4 + ["Revolut", "Oszczędnościowe"])
        savings.save_leftovers(ym, source, target, free, parts, day=self.day())

    def op_undo_save(self):
        rows = [r for r in ledger.fetch_transactions() if str(r["linked_group_id"] or "").startswith("sav")]
        if rows:
            ledger.delete_transaction(self.rnd.choice(rows)["id"])

    OPS = [("op_income", 3), ("op_expense", 8), ("op_refund", 2), ("op_edit", 2), ("op_delete", 2),
           ("op_transfer", 3), ("op_goal", 2), ("op_adjust", 3), ("op_budget", 3), ("op_rollover", 1),
           ("op_save", 3), ("op_undo_save", 1), ("op_savings_account_flow", 1)]

    def step(self):
        name = self.rnd.choices([n for n, _ in self.OPS], weights=[w for _, w in self.OPS])[0]
        before = fingerprint()
        try:
            getattr(self, name)()
            self.log.append(name)
        except ValueError:
            # odrzucona operacja (np. brak środków) — nic nie może się zmienić
            assert fingerprint() == before, f"{name}: częściowy zapis po błędzie"
            self.log.append(f"{name}!")

    def check(self):
        check_ledger_invariants(self.opening)
        assert_close(engine_state(), expected_state(), "stan")


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_random_operations_keep_everything_consistent(user_db, seed):
    sim = Simulation(seed)
    for i in range(120):
        sim.step()
        if i % 3 == 0:
            sim.check()
    sim.check()
    assert sum(1 for n in sim.log if not n.endswith("!")) > 60  # większość operacji się udała


@pytest.mark.parametrize("seed", [7, 8])
def test_export_import_archive_and_sync_do_not_change_values(user_db, tmp_path, seed):
    sim = Simulation(seed)
    for _ in range(100):
        sim.step()
    reference = engine_state()
    fp = fingerprint()
    # eksport -> wyczyszczenie danych -> import: te same wartości, bez duplikatów
    path = str(tmp_path / "kopia.json")
    data_io.export_json(path)
    ledger.add_transaction("2026-09-03", "Wydatek", "Jedzenie", "Karta", "Po eksporcie", 10, "", True)
    data_io.import_json(path)
    assert fingerprint() == fp
    assert_close(engine_state(), reference, "po imporcie")
    data_io.import_json(path)  # drugi import nie dubluje
    assert fingerprint() == fp
    check_ledger_invariants(sim.opening)
    # archiwizacja miesiąca nie zmienia żadnych wartości (koperty, przychody, odłożone)
    archive_month(MONTHS[1])
    assert_close(engine_state(), reference, "po archiwizacji")
    assert_close(engine_state(), expected_state(), "archiwum vs obliczenie")
    check_ledger_invariants(sim.opening)
    # synchronizacja: telefon dostaje te same wartości
    pc_db = storage.get_active_user_db()
    pc_state = engine_state()
    pc_balances = {a["name"]: round(float(a["balance"]), 2) for a in accounts.get_all_accounts_data()}
    sync.set_sync_setting(sync.SET_PASSWORD, "haslo")
    folder = tmp_path / "OneDrive"
    sync.sync_folder_now(folder)
    phone = uuid.uuid4().hex
    storage.init_user_db(storage.set_active_user_db(phone), 0, 0)
    sync.import_snapshot_bytes((folder / sync.SNAPSHOT_FILE).read_bytes(), "haslo")
    assert_close(engine_state(), pc_state, "telefon")
    assert {a["name"]: round(float(a["balance"]), 2) for a in accounts.get_all_accounts_data()} == pc_balances
    # telefon: wydatek i przelew; komputer stosuje plik zmian dwa razy — liczy się raz
    sync.record_op("tx.add", {"uid": sync.new_uid("tx"), "date": "2026-11-20", "type": "Wydatek",
                              "category": "Jedzenie", "account": "Karta", "shop": "Telefon", "amount": 12.5,
                              "desc": ""})
    sync.record_op("transfer", {"group": sync.new_uid("trf"), "source": "Karta", "target": "Oszczędnościowe",
                                "amount": 40, "date": "2026-11-21", "note": ""})
    phone_state = engine_state()
    ops_name = sync.ops_file_name()
    raw_ops = sync.build_ops_file("haslo")
    storage.set_active_user_db(Path(pc_db).stem)
    (folder / ops_name).write_bytes(raw_ops)
    sync.sync_folder_now(folder)
    (folder / ops_name).write_bytes(raw_ops)  # ten sam plik jeszcze raz
    sync.sync_folder_now(folder)
    assert_close(engine_state(), phone_state, "komputer po zmianach z telefonu")
    assert_close(engine_state(), expected_state(), "komputer vs obliczenie")
    check_ledger_invariants(sim.opening)
    assert len([r for r in ledger.fetch_transactions() if r["shop"] == "Telefon"]) == 1


def test_refund_is_counted_once(user_db):
    """Zwrot 50 zł w Jedzeniu wraca do koperty — nie jest drugi raz „do rozdysponowania”."""
    with storage.open_user_db(write=True) as conn:
        conn.execute("UPDATE categories SET limit_amount = 0")
        conn.execute("UPDATE categories SET limit_amount = 500 WHERE name = 'Jedzenie'")
    ledger.add_transaction("2026-10-01", "Dochód", "Wynagrodzenie", "Karta", "Pensja", 3000, "", True)
    ledger.add_transaction("2026-10-03", "Wydatek", "Jedzenie", "Karta", "Sklep", 200, "", True)
    before = envelopes.get_budget_summary("2026-10")
    ledger.add_transaction("2026-10-04", "Dochód", "Jedzenie", "Karta", "Zwrot", 50, "", True)
    after = envelopes.get_budget_summary("2026-10")
    food = {e["name"]: e for e in envelopes.get_envelope_overview("2026-10")}["Jedzenie"]
    assert food["remaining"] == 350  # zwrot wrócił do koperty
    assert after["unallocated"] == before["unallocated"] == 2500  # …i nie jest drugi raz wolnymi środkami
    assert after["income"] == 3050  # przychody pokazują wszystkie wpływy


def test_deposit_interest_counted_once(user_db):
    """Lokata 1000 zł z karty, po terminie wraca z odsetkami: do rozdysponowania rośnie dokładnie o to,
    co wróciło na kartę (odsetki nie liczą się dwa razy). Ponowne rozliczenie niczego nie dubluje."""
    from datetime import date

    ok, msg = accounts.open_term_deposit("Lokata 3M", "Karta", 1000, 6.0, 3, start_date="2026-06-10")
    assert ok, msg
    assert envelopes.get_budget_summary("2026-06")["saved"] == 1000
    before = envelopes.get_budget_summary("2026-09")
    accounts.settle_matured_deposits(date(2026, 9, 15))
    accounts.settle_matured_deposits(date(2026, 9, 20))  # drugi raz — nic nowego
    after = envelopes.get_budget_summary("2026-09")
    back = accounts.get_account_balance("Karta") - (1000 - 1000)
    assert back > 1000  # kapitał + odsetki netto
    interest = round(back - 1000, 2)
    assert after["income"] - before["income"] == pytest.approx(interest)
    assert after["unallocated"] - before["unallocated"] == pytest.approx(back)  # nie back + odsetki
    check_ledger_invariants({**OPENING})
    assert len([t for t in ledger.fetch_transactions() if t["category"] == storage.INTEREST_CATEGORY]) == 1


def test_expense_paid_from_savings(user_db):
    """Telewizor 2000 zł opłacony wprost z konta oszczędnościowego: koperta pokazuje wydatek,
    a do rozdysponowania rośnie o tyle samo (to wypłata z oszczędności) — budżet z karty się nie zmienia."""
    accounts.add_account("Oszczędnościowe", 5000.0, account_kind="savings")
    with storage.open_user_db(write=True) as conn:
        conn.execute("UPDATE categories SET limit_amount = 0")
    ledger.add_transaction("2026-10-01", "Dochód", "Wynagrodzenie", "Karta", "Pensja", 3000, "", True)
    before = envelopes.get_budget_summary("2026-10")
    ledger.add_transaction("2026-10-05", "Wydatek", "Zakupy", "Oszczędnościowe", "RTV", 2000, "", True)
    after = envelopes.get_budget_summary("2026-10")
    assert after["saved"] == before["saved"] - 2000
    assert after["unallocated"] == before["unallocated"] + 2000
    assert {e["name"]: e for e in envelopes.get_envelope_overview("2026-10")}["Zakupy"]["spent"] == 2000


def test_automations_do_not_duplicate(user_db):
    """Zlecenia stałe, raty i lokaty uruchamiane wielokrotnie księgują każdy termin tylko raz."""
    from datetime import date

    from src.finance import loans, recurring

    accounts.add_account("Oszczędnościowe", 0.0, account_kind="savings")
    goals.add_piggy_bank("Wakacje", 3000, "Karta")
    goal_id = goals.get_all_piggy_banks()[0]["id"]
    recurring.add_recurring("Pensja", 4000, "Dochód", "Wynagrodzenie", "Karta", "Miesięcznie", "2026-07-01", 1)
    recurring.add_recurring("Netflix", 50, "Wydatek", "Rozrywka", "Karta", "Miesięcznie", "2026-07-10", 1)
    recurring.add_recurring("Na cel", 200, "Na Skarbonkę", None, "Karta", "Miesięcznie", "2026-07-15", 1, goal_id)
    recurring.add_recurring("Oszczędzanie", 300, "Przelew", None, "Karta", "Miesięcznie", "2026-07-20", 1,
                            target_account="Oszczędnościowe")
    assert recurring.add_recurring("Zły", 10, "Transfer", None, "Karta", "Miesięcznie", "2026-07-01", 1)[0] is False
    ok, msg = loans.open_loan("Pralka", 1200, 6, "2026-07-25", "Karta", 0.0)
    assert ok, msg
    for day in (date(2026, 9, 30), date(2026, 9, 30), date(2026, 10, 1), date(2026, 10, 31), date(2026, 10, 31)):
        recurring.check_and_process_recurring(day)
    rows = ledger.fetch_transactions()
    count = defaultdict(int)
    for r in rows:
        count[(r["shop"] or r["description"] or "", r["date"], r["entry_subtype"])] += 1
    assert max(count.values()) == 1, [k for k, v in count.items() if v > 1]
    assert len([r for r in rows if r["shop"] == "Pensja"]) == 4  # lip–paź
    st = loans.loan_status(accounts.get_account("Pralka"), date(2026, 10, 31))
    assert st["paid"] == 4
    assert float(goals.get_piggy_bank_by_id(goal_id)["current_amount"]) == 800
    assert accounts.get_account_balance("Oszczędnościowe") == 1200
    for ym in ("2026-07", "2026-08", "2026-09", "2026-10"):
        assert envelopes.get_budget_summary(ym)["saved"] == 500  # 200 na cel + 300 na konto
    with storage.open_user_db() as conn:
        entries = _all_entries(conn)
    for a in accounts.get_all_accounts_data():  # salda = suma wpisów (kredyt: od −1200)
        start = OPENING.get(a["name"], -1200.0 if a["name"] == "Pralka" else 0.0)
        total = start + sum(_delta(e) for e in entries if e["account_type"] == a["name"]
                            and e["entry_subtype"] != "loan_open_out")
        assert float(a["balance"]) == pytest.approx(total), a["name"]
