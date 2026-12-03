"""Testy nowych funkcji silnika: przelewy, lokaty, inwestycje, koperty, auto-oszczędzanie, eksport."""
from __future__ import annotations

from datetime import date

import pytest

from src.finance import accounts, analytics, autosave, data_io, envelopes, goals, ledger, recurring


# --------------------------------------------------------------------------- przelewy

def test_transfer_moves_money_without_touching_budget(user_db):
    db = user_db
    accounts.add_account("Revolut", 0, account_kind="ewallet", institution="Revolut")
    accounts.transfer_between_accounts("Karta", "Revolut", 250, "2026-03-02")
    assert db.get_account_balance("Karta") == pytest.approx(750)
    assert db.get_account_balance("Revolut") == pytest.approx(250)
    assert analytics.get_monthly_balance("2026-03") == (0.0, 0.0)  # przelew to nie wydatek/dochód
    rows = ledger.fetch_transactions(month_filter="2026-03")
    assert {r["entry_subtype"] for r in rows} == {"transfer_out", "transfer_in"}


def test_deleting_one_leg_deletes_whole_transfer(user_db):
    db = user_db
    accounts.add_account("Oszczędnościowe", 0, account_kind="savings")
    accounts.transfer_between_accounts("Karta", "Oszczędnościowe", 100, "2026-03-02")
    t_id = ledger.fetch_transactions()[0]["id"]
    assert ledger.delete_transaction(t_id) == 2
    assert db.get_account_balance("Karta") == pytest.approx(1000)
    assert db.get_account_balance("Oszczędnościowe") == pytest.approx(0)


def test_transfer_requires_funds_and_editing_is_blocked(user_db):
    accounts.add_account("Lokata X", 0, account_kind="savings")
    with pytest.raises(ValueError):
        accounts.transfer_between_accounts("Gotówka", "Lokata X", 999)
    accounts.transfer_between_accounts("Gotówka", "Lokata X", 50)
    row = ledger.fetch_transactions()[0]
    with pytest.raises(ValueError):
        ledger.update_transaction(row["id"], row["date"], "Wydatek", "Inne", "Karta", "x", 1, "", True)


def test_balance_correction_is_logged(user_db):
    db = user_db
    diff = accounts.set_account_balance("Gotówka", 260)
    assert diff == pytest.approx(60)
    assert db.get_account_balance("Gotówka") == pytest.approx(260)
    assert ledger.fetch_transactions()[0]["entry_subtype"] == "correction_up"


# --------------------------------------------------------------------------- lokaty

def test_term_deposit_lifecycle_with_belka_tax(user_db):
    db = user_db
    ok, msg = accounts.open_term_deposit("Lokata 6M", "Karta", 600, 6.0, 6, start_date="2026-01-01",
                                         institution="Revolut")
    assert ok, msg
    assert db.get_account_balance("Karta") == pytest.approx(400)
    acc = accounts.get_account("Lokata 6M")
    proj = accounts.deposit_projection(acc, today=date(2026, 4, 1))
    assert proj["end"] == date(2026, 7, 1)
    assert 0 < proj["progress"] < 100
    # 600 * 6% * 181/365 = 17.85 brutto, podatek 19% = 3.39, netto 14.46
    assert proj["gross_interest"] == pytest.approx(17.85)
    assert proj["net_interest"] == pytest.approx(14.46)

    msgs = accounts.settle_matured_deposits(today=date(2026, 7, 2))
    assert msgs and "Karta" in msgs[0]
    assert db.get_account_balance("Karta") == pytest.approx(400 + 600 + 14.46)
    assert int(accounts.get_account("Lokata 6M")["is_active"]) == 0
    inc, _ = analytics.get_monthly_balance("2026-07")
    assert inc == pytest.approx(14.46)  # odsetki to dochód


def test_auto_renewing_deposit_capitalizes(user_db):
    db = user_db
    accounts.open_term_deposit("Odnawialna", "Karta", 500, 5.0, 3, start_date="2026-01-01", auto_renew=True)
    accounts.settle_matured_deposits(today=date(2026, 7, 15))  # 2 okresy
    acc = accounts.get_account("Odnawialna")
    assert int(acc["is_active"]) == 1
    assert acc["maturity_date"] == "2026-10-01"
    assert db.get_account_balance("Odnawialna") > 500


def test_breaking_deposit_returns_principal_only(user_db):
    db = user_db
    accounts.open_term_deposit("Krótka", "Karta", 300, 7.0, 12, start_date="2026-01-01")
    ok, _ = accounts.break_term_deposit("Krótka", today=date(2026, 3, 1))
    assert ok
    assert db.get_account_balance("Karta") == pytest.approx(1000)


def test_investment_valuation_and_retirement_limits(user_db):
    db = user_db
    accounts.add_account("IKE ETF", 0, account_kind="ike", yearly_limit=10000)
    accounts.transfer_between_accounts("Karta", "IKE ETF", 400, f"{date.today().year}-01-05")
    accounts.external_contribution("IKE ETF", 50)
    diff = accounts.update_valuation("IKE ETF", 520)
    assert diff == pytest.approx(70)
    assert db.get_account_balance("IKE ETF") == pytest.approx(520)
    assert accounts.contributions_in_year("IKE ETF") == pytest.approx(450)
    nw = accounts.get_net_worth()
    assert nw["Emerytalne"] == pytest.approx(520)
    assert nw["liquid"] == pytest.approx(600 + 200)
    assert analytics.get_monthly_balance(date.today().strftime("%Y-%m")) == (0.0, 0.0)


# --------------------------------------------------------------------------- koperty

def test_rollover_envelope_carries_unspent_money(user_db):
    with envelopes.open_user_db(write=True) as conn:
        conn.execute("UPDATE categories SET limit_amount = 500, rollover = 1, rollover_since = '2026-01' "
                     "WHERE name = 'Jedzenie'")
        conn.execute("UPDATE categories SET limit_amount = 200, rollover = 0 WHERE name = 'Transport'")
    ledger.add_transaction("2026-01-10", "Wydatek", "Jedzenie", "Karta", "A", 300, "", True)  # zostaje 200
    ledger.add_transaction("2026-02-10", "Wydatek", "Jedzenie", "Karta", "B", 650, "", True)  # 700 dostępne
    ledger.add_transaction("2026-01-10", "Wydatek", "Transport", "Karta", "C", 50, "", True)
    over = {e["name"]: e for e in envelopes.get_envelope_overview("2026-02")}
    assert over["Jedzenie"]["carried"] == pytest.approx(200)
    assert over["Jedzenie"]["available"] == pytest.approx(700)
    assert over["Jedzenie"]["remaining"] == pytest.approx(50)
    assert over["Transport"]["carried"] == 0  # bez przenoszenia
    march = {e["name"]: e for e in envelopes.get_envelope_overview("2026-03")}
    assert march["Jedzenie"]["carried"] == pytest.approx(50)
    summary = envelopes.get_budget_summary("2026-02")
    assert summary["budgeted"] == pytest.approx(700)


def test_envelope_corrections_and_moving_money(user_db):
    with envelopes.open_user_db(write=True) as conn:
        conn.execute("UPDATE categories SET limit_amount = 500, rollover = 1, rollover_since = '2026-01' "
                     "WHERE name = 'Jedzenie'")
        conn.execute("UPDATE categories SET limit_amount = 200, rollover = 0 WHERE name = 'Transport'")
    ids = {c["name"]: c["id"] for c in envelopes.get_all_categories_data()}
    food, transport = ids["Jedzenie"], ids["Transport"]
    ledger.add_transaction("2026-01-10", "Wydatek", "Jedzenie", "Karta", "A", 300, "", True)

    # ustawienie „zostało” = 250 (było 200) -> korekta +50
    assert envelopes.set_envelope_remaining(food, "2026-01", 250) == pytest.approx(50)
    jan = {e["name"]: e for e in envelopes.get_envelope_overview("2026-01")}
    assert jan["Jedzenie"]["adjustment"] == pytest.approx(50)
    assert jan["Jedzenie"]["remaining"] == pytest.approx(250)
    # korekta przechodzi dalej w kopercie elastycznej
    feb = {e["name"]: e for e in envelopes.get_envelope_overview("2026-02")}
    assert feb["Jedzenie"]["carried"] == pytest.approx(250)

    # przesunięcie 80 zł z Transportu do Jedzenia
    envelopes.move_between_envelopes(transport, food, "2026-01", 80)
    jan = {e["name"]: e for e in envelopes.get_envelope_overview("2026-01")}
    assert jan["Transport"]["remaining"] == pytest.approx(120)
    assert jan["Jedzenie"]["remaining"] == pytest.approx(330)
    with pytest.raises(ValueError):
        envelopes.move_between_envelopes(transport, food, "2026-01", 500)  # za mało w kopercie
    with pytest.raises(ValueError):
        envelopes.move_between_envelopes(food, food, "2026-01", 10)

    envelopes.adjust_envelope(transport, "2026-01", -20)
    assert {e["name"]: e for e in envelopes.get_envelope_overview("2026-01")}["Transport"]["remaining"] \
        == pytest.approx(100)
    # korekty nie zmieniają sald kont ani bilansu
    assert analytics.get_monthly_balance("2026-01") == (0.0, 300.0)
    assert envelopes.clear_envelope_adjustments(transport, "2026-01") == 2
    assert {e["name"]: e for e in envelopes.get_envelope_overview("2026-01")}["Transport"]["remaining"] \
        == pytest.approx(200)
    # usunięcie koperty usuwa jej korekty
    envelopes.delete_category(food)
    with envelopes.open_user_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM envelope_adjustments WHERE category_id = ?",
                            (food,)).fetchone()[0] == 0


def test_corrections_for_savings_account_and_goal(user_db):
    db = user_db
    accounts.add_account("Konto oszczędnościowe", 1000, account_kind="savings", interest_rate=5)
    diff = accounts.set_account_balance("Konto oszczędnościowe", 1012.34, "Zgodnie z bankiem", "2026-03-05")
    assert diff == pytest.approx(12.34)
    assert db.get_account_balance("Konto oszczędnościowe") == pytest.approx(1012.34)
    row = ledger.fetch_transactions(account_filter="Konto oszczędnościowe")[0]
    assert row["date"] == "2026-03-05" and row["entry_subtype"] == "correction_up"
    assert analytics.get_monthly_balance("2026-03") == (0.0, 0.0)  # korekta to nie dochód
    assert accounts.set_account_balance("Konto oszczędnościowe", -50) == pytest.approx(-1062.34)  # debet

    goals.add_piggy_bank("Wakacje", 1000, "Karta")
    g_id = goals.get_all_piggy_banks()[0]["id"]
    assert goals.set_goal_amount(g_id, 300) == pytest.approx(300)
    assert float(goals.get_piggy_bank_by_id(g_id)["current_amount"]) == pytest.approx(300)
    assert db.get_account_balance("Karta") == pytest.approx(1000)  # bez ruchu na koncie
    with pytest.raises(ValueError):
        goals.set_goal_amount(g_id, -1)


def test_export_import_keeps_envelope_corrections(user_db, tmp_path):
    food = {c["name"]: c["id"] for c in envelopes.get_all_categories_data()}["Jedzenie"]
    envelopes.adjust_envelope(food, "2026-04", 75, "premia")
    path = str(tmp_path / "dane.json")
    data_io.export_json(path)
    envelopes.clear_envelope_adjustments(food, "2026-04")
    data_io.import_json(path)
    assert [float(r["amount"]) for r in envelopes.get_envelope_adjustments(food, "2026-04")] == [75.0]


# --------------------------------------------------------------------------- auto-oszczędzanie

def test_income_percent_autosave_to_account(user_db):
    db = user_db
    accounts.add_account("Poduszka", 0, account_kind="savings")
    ok, msg = autosave.save_autosave_rule("Karta", "income_percent", 10, "account", "Poduszka")
    assert ok, msg
    ledger.add_transaction("2026-05-01", "Dochód", "Wynagrodzenie", "Karta", "Pensja", 5000, "", True)
    assert db.get_account_balance("Poduszka") == pytest.approx(500)
    assert db.get_account_balance("Karta") == pytest.approx(1000 + 5000 - 500)
    assert autosave.autosave_total_in_month("2026-05") == pytest.approx(500)


def test_roundup_autosave_to_goal(user_db):
    db = user_db
    goals.add_piggy_bank("Wakacje", 1000, "Karta")
    goal_id = goals.get_all_piggy_banks()[0]["id"]
    autosave.save_autosave_rule("Karta", "roundup", 10, "goal", str(goal_id))
    ledger.add_transaction("2026-05-02", "Wydatek", "Jedzenie", "Karta", "Sklep", 23.40, "", True)
    assert float(goals.get_piggy_bank_by_id(goal_id)["current_amount"]) == pytest.approx(6.60)
    assert db.get_account_balance("Karta") == pytest.approx(1000 - 30)


def test_recurring_income_triggers_autosave_and_transfer_type(user_db):
    db = user_db
    accounts.add_account("IKE", 0, account_kind="ike")
    autosave.save_autosave_rule("Karta", "income_percent", 20, "account", "Gotówka")
    recurring.add_recurring("Pensja", 1000, "Dochód", "", "Karta", "Miesięcznie", "2026-01-01", 1)
    recurring.add_recurring("Na IKE", 100, "Przelew", None, "Karta", "Kwartalnie", "2026-01-15", 1,
                            target_account="IKE")
    assert recurring.check_and_process_recurring(date(2026, 4, 20)) == 4 + 2
    assert db.get_account_balance("IKE") == pytest.approx(200)
    assert db.get_account_balance("Gotówka") == pytest.approx(200 + 4 * 200)


def test_goal_plan_monthly_needed(user_db):
    goals.add_piggy_bank("Auto", 12000, "Karta", target_date="2027-01-15")
    plan = goals.goal_plan(goals.get_all_piggy_banks()[0], today=date(2026, 1, 10))
    assert plan["months_left"] == 12
    assert plan["monthly_needed"] == pytest.approx(1000)


# --------------------------------------------------------------------------- analityka

def test_calendar_insights_and_search(user_db):
    ym = date.today().strftime("%Y-%m")
    ledger.add_transaction(f"{ym}-03", "Wydatek", "Jedzenie", "Karta", "Żabka", 20, "", True)
    recurring.add_recurring("Netflix", 49, "Wydatek", "Rozrywka", "Karta", "Miesięcznie", f"{ym}-15", 1)
    cal = analytics.get_calendar_data(ym)
    assert cal[3].spent == pytest.approx(20)
    assert any("Netflix" in p for p in cal[15].planned)
    assert analytics.get_insights(ym)
    kinds = {h.kind for h in analytics.search_everything("netf")}
    assert "recurring" in kinds
    assert any(h.kind == "transaction" for h in analytics.search_everything("żab"))


# --------------------------------------------------------------------------- eksport / import

def test_json_export_import_roundtrip_encrypted(user_db, tmp_path):
    db = user_db
    ledger.add_transaction("2026-01-05", "Wydatek", "Jedzenie", "Karta", "Przed eksportem", 10, "", True)
    path = tmp_path / "dane.mfx"
    data_io.export_json(str(path), password="sekret123")
    assert b"Przed eksportem" not in path.read_bytes() and b'"tables"' not in path.read_bytes()
    ledger.add_transaction("2026-01-06", "Wydatek", "Jedzenie", "Karta", "Po eksporcie", 10, "", True)
    with pytest.raises(ValueError):
        data_io.import_json(str(path), password="zle")
    counts = data_io.import_json(str(path), password="sekret123")
    assert counts["transactions"] == 1
    assert [r["shop"] for r in ledger.fetch_transactions()] == ["Przed eksportem"]
    assert db.get_account_balance("Karta") == pytest.approx(990)


def test_csv_export_and_import_without_balance_change(user_db, tmp_path):
    db = user_db
    ledger.add_transaction("2026-02-05", "Wydatek", "Jedzenie", "Karta", "Sklep; z średnikiem", 12.5, "x", True)
    path = tmp_path / "t.csv"
    assert data_io.export_transactions_csv(str(path)) == 1
    imported, errors = data_io.import_transactions_csv(str(path), update_balances=False)
    assert imported == 1 and not errors
    assert len(ledger.fetch_transactions()) == 2
    assert db.get_account_balance("Karta") == pytest.approx(987.5)  # import nie zmienił salda


def test_html_report(user_db, tmp_path):
    ledger.add_transaction("2026-02-05", "Wydatek", "Jedzenie", "Karta", "<script>", 12.5, "", True)
    path = data_io.save_monthly_report("2026-02", folder=tmp_path)
    text = path.read_text(encoding="utf-8")
    assert "Raport miesięczny 2026-02" in text and "&lt;script&gt;" in text


# --------------------------------------------------------------------------- koperta elastyczna: „Przenoś od miesiąca”

def test_flexible_envelope_carries_from_chosen_month(user_db):
    """Prąd: 100 zł/mies., płacony co 2 miesiące — niewydane 100 zł z listopada daje 200 zł w grudniu."""
    from src.finance import envelopes, ledger

    ok, _ = envelopes.add_category("Prąd", 100, rollover=True, since="2026-11")
    assert ok
    cat = next(c for c in envelopes.get_all_categories_data() if c["name"] == "Prąd")
    assert cat["rollover_since"] == "2026-11"
    dec = {e["name"]: e for e in envelopes.get_envelope_overview("2026-12")}["Prąd"]
    assert dec["carried"] == 100 and dec["available"] == 200
    ledger.add_transaction("2026-12-10", "Wydatek", "Prąd", "Karta", "PGE", 195, "", True)
    jan = {e["name"]: e for e in envelopes.get_envelope_overview("2027-01")}["Prąd"]
    assert jan["carried"] == 5 and jan["available"] == 105
    # zmiana „przenoś od” istniejącej koperty (np. włączona dopiero w grudniu, a reszta ma być z listopada)
    envelopes.update_category(cat["id"], "Prąd", 100, True, since="2026-12")
    assert {e["name"]: e for e in envelopes.get_envelope_overview("2026-12")}["Prąd"]["carried"] == 0
    envelopes.update_category(cat["id"], "Prąd", 100, True, since="11.2026")
    assert {e["name"]: e for e in envelopes.get_envelope_overview("2026-12")}["Prąd"]["carried"] == 100
    assert envelopes.valid_month("2026-1") == "2026-01" and envelopes.valid_month("zle") is None


def test_budget_summary_plan_and_left(user_db):
    """„Do wydania” = plan z kopert (budżety + przeniesione + korekty) − wydatki; przekroczenia zmniejszają."""
    from src.finance import envelopes, ledger

    with storage_write() as conn:
        conn.execute("UPDATE categories SET limit_amount = 400 WHERE name = 'Jedzenie'")
        conn.execute("UPDATE categories SET limit_amount = 150 WHERE name = 'Transport'")
    envelopes.add_category("Prąd", 100, rollover=True, since="2026-11")
    ledger.add_transaction("2026-12-02", "Wydatek", "Jedzenie", "Karta", "Lidl", 100, "", True)
    ledger.add_transaction("2026-12-03", "Wydatek", "Transport", "Karta", "Orlen", 200, "", True)  # 50 ponad plan
    s = envelopes.get_budget_summary("2026-12")
    assert s["planned"] == 400 + 150 + 200  # Prąd: 100 + 100 z listopada
    assert s["spent_all"] == 300 and s["left"] == 450
    assert s["remaining"] == 300 + 0 + 200  # dawna wartość: bez przekroczeń


def storage_write():
    from src.finance.storage import open_user_db

    return open_user_db(write=True)


def _env(month, name):
    return {e["name"]: e for e in envelopes.get_envelope_overview(month)}[name]


def test_budget_only_in_one_month(user_db):
    """Miasto: zwykle 50 zł, w styczniu 100 zł (zaplanowane wyjście) — tylko w styczniu."""
    envelopes.add_category("Miasto", 50)
    c_id = next(c["id"] for c in envelopes.get_all_categories_data() if c["name"] == "Miasto")
    ok, _ = envelopes.update_category(c_id, "Miasto", 100, budget_scope="only", month="2027-01")
    assert ok
    assert _env("2026-12", "Miasto")["budget"] == 50
    jan = _env("2027-01", "Miasto")
    assert jan["budget"] == 100 and jan["budget_scope"] == "only" and jan["usual_budget"] == 50
    assert _env("2027-02", "Miasto")["budget"] == 50
    assert envelopes.budget_for(c_id, "2027-01") == (100, "only")
    # powrót do zwykłego budżetu
    envelopes.clear_month_budget(c_id, "2027-01")
    assert _env("2027-01", "Miasto")["budget"] == 50
    # „tylko” → „na stałe” z tą samą kwotą: 100 zł od stycznia dalej
    envelopes.set_budget(c_id, "2027-01", 100, "only")
    envelopes.update_category(c_id, "Miasto", 100, budget_scope="from", month="2027-01")
    assert _env("2027-01", "Miasto")["budget_scope"] == "from_here" and _env("2027-04", "Miasto")["budget"] == 100
    assert _env("2026-12", "Miasto")["budget"] == 50
    # „tylko” ze zwykłą kwotą usuwa wyjątek miesiąca
    envelopes.set_budget(c_id, "2027-02", 30, "only")
    envelopes.update_category(c_id, "Miasto", 100, budget_scope="only", month="2027-02")
    assert _env("2027-02", "Miasto")["budget_scope"] == "from"
    # zmiana nazwy bez zmiany kwoty nie tworzy wpisu „tylko w tym miesiącu”
    envelopes.update_category(c_id, "Wyjścia", 100, budget_scope="only", month="2027-03")
    assert _env("2027-03", "Wyjścia")["budget_scope"] == "from" and _env("2027-03", "Wyjścia")["budget"] == 100


def test_budget_from_month_keeps_earlier_months(user_db):
    envelopes.add_category("Jedzenie2", 800)
    c_id = next(c["id"] for c in envelopes.get_all_categories_data() if c["name"] == "Jedzenie2")
    envelopes.set_budget(c_id, "2027-02", 900, "from")
    assert _env("2027-01", "Jedzenie2")["budget"] == 800  # wcześniej bez zmian
    feb = _env("2027-02", "Jedzenie2")
    assert feb["budget"] == 900 and feb["budget_scope"] == "from_here"
    assert _env("2027-06", "Jedzenie2")["budget"] == 900 and _env("2027-06", "Jedzenie2")["budget_scope"] == "from"
    # kolejna zmiana „od” wcześniejszego miesiąca zastępuje późniejsze plany
    envelopes.set_budget(c_id, "2027-04", 1000, "from")
    envelopes.set_budget(c_id, "2027-03", 950, "from")
    assert _env("2027-05", "Jedzenie2")["budget"] == 950
    # „tylko” ma pierwszeństwo przed „od”
    envelopes.set_budget(c_id, "2027-05", 1200, "only")
    assert _env("2027-05", "Jedzenie2")["budget"] == 1200 and _env("2027-06", "Jedzenie2")["budget"] == 950
    # „wszędzie” usuwa plany miesięczne
    envelopes.update_category(c_id, "Jedzenie2", 700, budget_scope="all", month="2027-05")
    assert all(_env(m, "Jedzenie2")["budget"] == 700 for m in ("2026-01", "2027-02", "2027-05", "2027-09"))
    with pytest.raises(ValueError):
        envelopes.set_budget(c_id, "2027-05", 1, "zly")


def test_new_envelope_from_month_and_rollover_uses_month_budget(user_db):
    """Nowa koperta „od” miesiąca nie zawyża planu wcześniejszych miesięcy; przenoszenie liczy budżet danego m-ca."""
    envelopes.add_category("Wakacje", 300, rollover=True, since="2027-01", budget_scope="from", month="2027-01")
    assert _env("2026-12", "Wakacje")["budget"] == 0 and _env("2027-01", "Wakacje")["budget"] == 300
    c_id = next(c["id"] for c in envelopes.get_all_categories_data() if c["name"] == "Wakacje")
    envelopes.set_budget(c_id, "2027-02", 500, "only")
    mar = _env("2027-03", "Wakacje")
    assert mar["budget"] == 300 and mar["carried"] == 800 and mar["available"] == 1100
    envelopes.add_category("Prezenty", 200, budget_scope="only", month="2027-12")
    assert _env("2027-11", "Prezenty")["budget"] == 0 and _env("2027-12", "Prezenty")["budget"] == 200


def test_month_budgets_survive_export_and_delete(user_db, tmp_path):
    envelopes.add_category("Miasto", 50)
    c_id = next(c["id"] for c in envelopes.get_all_categories_data() if c["name"] == "Miasto")
    envelopes.set_budget(c_id, "2027-01", 100, "only")
    path = str(tmp_path / "kopia.json")
    data_io.export_json(path)
    envelopes.clear_month_budget(c_id, "2027-01")
    data_io.import_json(path)
    assert _env("2027-01", "Miasto")["budget"] == 100
    envelopes.delete_category(c_id)
    from src.finance.storage import open_user_db

    with open_user_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM category_budgets").fetchone()[0] == 0


def _savings_setup():
    from src.finance import accounts as acc

    acc.add_account("Oszczędnościowe", 0.0, account_kind="savings")
    ledger.add_transaction("2027-01-02", "Dochód", "Wynagrodzenie", "Karta", "Pensja", 6000, "", True)
    with storage_write() as conn:
        conn.execute("UPDATE categories SET limit_amount = 0")
        conn.execute("UPDATE categories SET limit_amount = 1000 WHERE name = 'Jedzenie'")
        conn.execute("UPDATE categories SET limit_amount = 400 WHERE name = 'Transport'")
    ledger.add_transaction("2027-01-10", "Wydatek", "Jedzenie", "Karta", "Lidl", 700, "", True)
    return acc


def test_saving_leftovers_keeps_envelopes_consistent(user_db):
    """Koniec stycznia: wolne 4600 + reszta z Jedzenia 300 -> konto oszczędnościowe; wszystko się zgadza."""
    from src.finance import savings

    acc = _savings_setup()
    s = envelopes.get_budget_summary("2027-01")
    assert s["unallocated"] == 6000 - 1400 and s["saved"] == 0
    assert any(t.text.startswith("Do rozdysponowania 4 600.00") for t in analytics.get_insights("2027-01"))
    food = _env("2027-01", "Jedzenie")
    total = savings.save_leftovers("2027-01", "Karta", "acc:Oszczędnościowe", 4600, {food["id"]: 300},
                                   day="2027-02-02")
    assert total == 4900
    assert acc.get_account_balance("Oszczędnościowe") == 4900
    assert acc.get_account_balance("Karta") == 1000 + 6000 - 700 - 4900
    s = envelopes.get_budget_summary("2027-01")
    assert s["saved"] == 4900 and abs(s["unallocated"]) < 0.01  # odłożenie liczy się do stycznia
    assert _env("2027-01", "Jedzenie")["remaining"] == 0
    assert envelopes.get_budget_summary("2027-02")["saved"] == 0
    assert not any(t.text.startswith("Do rozdysponowania") for t in analytics.get_insights("2027-01"))
    # wypłata z oszczędności na konto codzienne zmniejsza odłożone
    acc.transfer_between_accounts("Oszczędnościowe", "Karta", 400, day="2027-01-20")
    assert envelopes.get_budget_summary("2027-01")["saved"] == 4500
    # przelew między kontami codziennymi nie jest oszczędzaniem
    acc.transfer_between_accounts("Karta", "Gotówka", 100, day="2027-01-21")
    assert envelopes.get_budget_summary("2027-01")["saved"] == 4500


def test_saving_to_goal_and_flexible_envelope(user_db):
    from src.finance import savings

    _savings_setup()
    envelopes.add_category("Prąd", 100, rollover=True, since="2027-01")
    goals.add_piggy_bank("Wakacje", 5000, "Karta")
    goal_id = goals.get_all_piggy_banks()[0]["id"]
    prad = _env("2027-01", "Prąd")
    savings.save_leftovers("2027-01", "Karta", f"goal:{goal_id}", 0, {prad["id"]: 60}, day="2027-01-31")
    assert float(goals.get_piggy_bank_by_id(goal_id)["current_amount"]) == 60
    assert _env("2027-02", "Prąd")["carried"] == 40  # elastyczna: przechodzi tylko to, czego nie odłożono
    assert envelopes.get_budget_summary("2027-01")["saved"] == 60
    targets = dict((v, k) for k, v in savings.saving_targets())
    assert "acc:Oszczędnościowe" in targets and f"goal:{goal_id}" in targets and "acc:Karta" not in targets
    with pytest.raises(ValueError):
        savings.save_leftovers("2027-01", "Oszczędnościowe", f"goal:{goal_id}", 10)  # nie z konta codziennego
    with pytest.raises(ValueError):
        savings.save_leftovers("2027-01", "Karta", "acc:Gotówka", 10)  # Gotówka to nie oszczędności
    with pytest.raises(ValueError):
        savings.save_leftovers("2027-01", "Karta", "acc:Oszczędnościowe", 0)


def test_autosave_counts_as_saved(user_db):
    from src.finance import accounts as acc

    acc.add_account("Oszczędnościowe", 0.0, account_kind="savings")
    autosave.save_autosave_rule("Karta", "income_percent", 10, "account", "Oszczędnościowe")
    ledger.add_transaction("2027-01-02", "Dochód", "Wynagrodzenie", "Karta", "Pensja", 5000, "", True)
    assert envelopes.get_budget_summary("2027-01")["saved"] == 500


def test_saving_part_of_flexible_envelope_and_undo(user_db):
    """Prąd ↻ 100 zł/mies.: w grudniu dostępne 200 — 150 przelewam na oszczędności, 50 przechodzi dalej.
    Usunięcie przelewu przywraca pieniądze w kopercie."""
    from src.finance import accounts as acc
    from src.finance import savings

    acc.add_account("Oszczędnościowe", 0.0, account_kind="savings")
    envelopes.add_category("Prąd", 100, rollover=True, since="2026-11")
    prad = _env("2026-12", "Prąd")
    assert prad["available"] == 200
    with pytest.raises(ValueError):
        savings.save_leftovers("2026-12", "Karta", "acc:Oszczędnościowe", 0, {prad["id"]: 250}, day="2026-12-20")
    savings.save_leftovers("2026-12", "Karta", "acc:Oszczędnościowe", 0, {prad["id"]: 150}, day="2026-12-20")
    assert _env("2026-12", "Prąd")["remaining"] == 50
    assert _env("2027-01", "Prąd")["carried"] == 50 and _env("2027-01", "Prąd")["available"] == 150
    assert envelopes.get_budget_summary("2026-12")["saved"] == 150
    # „cofnij korekty” nie rusza odłożenia (pieniądze są już na oszczędnościach)
    assert envelopes.clear_envelope_adjustments(prad["id"], "2026-12") == 0
    assert envelopes.clearable_adjustment(prad["id"], "2026-12") == 0
    # usunięcie przelewu cofa też korektę koperty
    tx = next(t for t in ledger.get_transactions_by_month("2026-12") if t["account_type"] == "Oszczędnościowe")
    assert tx["budget_ym"] == "2026-12"
    ledger.delete_transaction(tx["id"])
    assert _env("2026-12", "Prąd")["remaining"] == 200
    assert acc.get_account_balance("Oszczędnościowe") == 0 and acc.get_account_balance("Karta") == 1000
    assert envelopes.get_budget_summary("2026-12")["saved"] == 0
    assert savings.is_saving_transfer("Karta", "Oszczędnościowe") and not savings.is_saving_transfer("Karta", "Gotówka")


def test_saving_to_goal_can_be_undone(user_db):
    from src.finance import savings

    envelopes.add_category("Wakacje", 300, rollover=True, since="2026-12")
    goals.add_piggy_bank("Urlop", 3000, "Karta")
    goal_id = goals.get_all_piggy_banks()[0]["id"]
    env_id = _env("2026-12", "Wakacje")["id"]
    savings.save_leftovers("2026-12", "Karta", f"goal:{goal_id}", 0, {env_id: 100}, day="2026-12-20")
    assert float(goals.get_piggy_bank_by_id(goal_id)["current_amount"]) == 100
    tx = next(t for t in ledger.get_transactions_by_month("2026-12") if t["entry_subtype"] == "goal_out")
    ledger.delete_transaction(tx["id"])
    assert float(goals.get_piggy_bank_by_id(goal_id)["current_amount"]) == 0
    assert _env("2026-12", "Wakacje")["remaining"] == 300


def test_expense_percent_autosave_and_recurring(user_db):
    """10% każdego wydatku z Karty na konto oszczędnościowe — także ze zleceń stałych; dopełnianie do 10 zł."""
    from datetime import date

    from src.finance import recurring

    accounts.add_account("Oszczędnościowe", 0.0, account_kind="savings")
    ok, msg = autosave.save_autosave_rule("Karta", "expense_percent", 10, "account", "Oszczędnościowe")
    assert ok, msg
    assert autosave.save_autosave_rule("Karta", "expense_percent", 150, "account", "Oszczędnościowe")[0] is False
    ledger.add_transaction("2026-11-03", "Wydatek", "Jedzenie", "Karta", "Lidl", 200, "", True)
    assert accounts.get_account_balance("Oszczędnościowe") == 20
    ledger.add_transaction("2026-11-04", "Dochód", "Wynagrodzenie", "Karta", "Pensja", 1000, "", True)
    assert accounts.get_account_balance("Oszczędnościowe") == 20  # dochód nie uruchamia reguły wydatków
    recurring.add_recurring("Netflix", 50, "Wydatek", "Rozrywka", "Karta", "Miesięcznie", "2026-11-10", 1)
    recurring.check_and_process_recurring(date(2026, 11, 30))
    assert accounts.get_account_balance("Oszczędnościowe") == 25  # 10% z 50 zł
    assert envelopes.get_budget_summary("2026-11")["saved"] == 25
    rule = autosave.get_autosave_rules()[0]
    assert autosave.describe_rule(rule) == "Karta: 10% każdego wydatku"
    assert autosave.compute_autosave_amount("roundup", 10, "Wydatek", 23.40) == 6.60
    assert autosave.compute_autosave_amount("roundup", 10, "Wydatek", 40) == 0
    assert autosave.compute_autosave_amount("expense_percent", 10, "Dochód", 100) == 0
