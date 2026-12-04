"""
Testy interfejsu (Textual Pilot) — uruchamiają prawdziwą aplikację bez terminala.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
from datetime import date, timedelta
from pathlib import Path

import pytest

from src.finance import accounts, autosave, goals, ledger, recurring, storage
from src.ui.smart_table import SmartTable

SIZES = [(64, 20), (80, 24), (100, 30), (120, 36), (180, 50)]


def run(coro):
    return asyncio.run(coro)


def _user_id(db) -> str:
    return Path(db.get_active_user_db()).stem


def _app():
    from src.app import MatrixApp

    storage.set_setting("ui_animations", "0")
    return MatrixApp()


async def _open_dashboard(app, pilot, db):
    app.set_current_user(_user_id(db), "tester")
    await app.switch_screen("main_dashboard")
    await pilot.pause(0.3)
    return app.screen


def _dialog_name(app) -> str:
    return app.screen.__class__.__name__


# --------------------------------------------------------------------------- transakcje

def test_add_transaction_via_dialog(user_db):
    db = user_db

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("ctrl+n")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "TransactionDialog"
            dlg = app.screen
            dlg.query_one("#f-amount").value = "12,5+2.5"
            dlg.query_one("#f-category").value = "Jedzenie"
            dlg.query_one("#f-shop").value = "[Sklep] test"
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "MainDashboard"

    run(scenario())
    rows = ledger.fetch_transactions()
    assert len(rows) == 1 and rows[0]["amount"] == pytest.approx(15.0) and rows[0]["shop"] == "[Sklep] test"
    assert db.get_account_balance("Karta") == pytest.approx(985.0)


def test_validation_error_is_shown_inside_dialog(user_db):
    db = user_db

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("ctrl+n")
            await pilot.pause(0.2)
            app.screen.query_one("#f-amount").value = "abc"
            await pilot.press("ctrl+s")
            await pilot.pause(0.2)
            assert _dialog_name(app) == "TransactionDialog"
            error = app.screen.query_one("#dialog-error")
            assert error.display and "kwot" in str(error.render()).lower()
            await pilot.press("escape")
            await pilot.pause(0.2)
            assert _dialog_name(app) == "MainDashboard"

    run(scenario())
    assert ledger.fetch_transactions() == []


def test_delete_transaction_with_confirmation(user_db):
    db = user_db
    ledger.add_transaction(date.today().isoformat(), "Wydatek", "Jedzenie", "Karta", "A", 50, "", True)

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("2")
            await pilot.pause(0.3)
            await pilot.press("ctrl+d")
            await pilot.pause(0.2)
            assert _dialog_name(app) == "ConfirmDialog"
            await pilot.press("t")
            await pilot.pause(0.3)

    run(scenario())
    assert ledger.fetch_transactions() == []
    assert db.get_account_balance("Karta") == pytest.approx(1000.0)


def test_transfer_dialog_from_anywhere(user_db):
    db = user_db

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("8")
            await pilot.pause(0.2)
            await pilot.press("ctrl+t")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "TransferDialog"
            dlg = app.screen
            dlg.query_one("#f-source").value = "Karta"
            dlg.query_one("#f-target").value = "Gotówka"
            dlg.query_one("#f-amount").value = "100"
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)

    run(scenario())
    assert db.get_account_balance("Karta") == pytest.approx(900)
    assert db.get_account_balance("Gotówka") == pytest.approx(300)


def test_single_click_selects_row_without_opening_editor(user_db):
    db = user_db
    for shop in ("A", "B", "C"):
        ledger.add_transaction(date.today().isoformat(), "Wydatek", "Jedzenie", "Karta", shop, 1, "", True)

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            screen = await _open_dashboard(app, pilot, db)
            await pilot.press("2")
            await pilot.pause(0.3)
            table = screen.query_one("#trans-table #smart-datatable")
            await pilot.click(table, offset=(3, 2))
            await pilot.pause(0.2)
            assert _dialog_name(app) == "MainDashboard" and table.cursor_row == 1
            await pilot.click(table, offset=(3, 2))
            await pilot.pause(0.3)
            assert _dialog_name(app) == "TransactionDialog"

    run(scenario())


def test_page_down_moves_to_next_page(user_db):
    db = user_db
    for i in range(60):
        ledger.add_transaction(date.today().isoformat(), "Wydatek", "Jedzenie", "Karta", f"S{i}", 1, "", True)

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            screen = await _open_dashboard(app, pilot, db)
            await pilot.press("2")
            await pilot.pause(0.3)
            smart = screen.query_one("#trans-table", SmartTable)
            assert smart.total_pages > 1
            await pilot.press("pagedown")
            await pilot.pause(0.2)
            assert smart.current_page == 2

    run(scenario())


# --------------------------------------------------------------------------- konta / cele / automaty

def test_open_term_deposit_from_accounts_view(user_db):
    db = user_db

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("4")
            await pilot.pause(0.3)
            await pilot.press("ctrl+n")
            await pilot.pause(0.3)
            dlg = app.screen
            assert _dialog_name(app) == "AccountDialog"
            dlg.query_one("#f-kind").value = "deposit"
            await pilot.pause(0.1)
            dlg.query_one("#f-name").value = "Lokata test"
            dlg.query_one("#f-source").value = "Karta"
            dlg.query_one("#f-principal").value = "400"
            dlg.query_one("#f-term").value = "6"
            dlg.query_one("#f-rate").value = "5"
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "MainDashboard"

    run(scenario())
    assert db.get_account_balance("Lokata test") == pytest.approx(400)
    assert db.get_account_balance("Karta") == pytest.approx(600)


def test_autosave_rule_from_accounts_view(user_db):
    db = user_db
    accounts.add_account("Oszczędności", 0, account_kind="savings")

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("4")
            await pilot.pause(0.3)
            await pilot.press("a")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "AutosaveRuleDialog"
            dlg = app.screen
            dlg.query_one("#f-source").value = "Karta"
            dlg.query_one("#f-value").value = "10"
            dlg.query_one("#f-target-account").value = "Oszczędności"
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)

    run(scenario())
    assert len(autosave.get_autosave_rules("Karta")) == 1
    ledger.add_transaction(date.today().isoformat(), "Dochód", "", "Karta", "Pensja", 1000, "", True)
    assert db.get_account_balance("Oszczędności") == pytest.approx(100)


def test_goal_deposit_with_plus_key(user_db):
    db = user_db
    goals.add_piggy_bank("Wakacje", 1000, "Karta")

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("5")
            await pilot.pause(0.3)
            await pilot.press("plus")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "GoalOperationDialog"
            app.screen.query_one("#f-amount").value = "100"
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)

    run(scenario())
    assert float(goals.get_all_piggy_banks()[0]["current_amount"]) == pytest.approx(100.0)
    assert db.get_account_balance("Karta") == pytest.approx(900.0)
    inc, exp = db.get_monthly_balance(date.today().strftime("%Y-%m"))
    assert exp == 0  # wpłata na cel nie jest wydatkiem


def test_corrections_from_views(user_db):
    db = user_db
    goals.add_piggy_bank("Wakacje", 1000, "Karta")

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 36)) as pilot:
            await _open_dashboard(app, pilot, db)
            # konto: K -> korekta salda (pierwsze konto w tabeli)
            await pilot.press("4")
            await pilot.pause(0.3)
            table = app.screen.query_one("#acc-table", SmartTable)
            table.select_id("Gotówka")
            await pilot.pause(0.1)
            await pilot.press("k")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "AccountOperationDialog"
            app.screen.query_one("#f-amount").value = "180,50"
            await pilot.pause(0.1)
            assert "-19.50" in str(app.screen.query_one("#f-diff").render())
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "MainDashboard"
            # koperta: M -> przesunięcie, K -> ustaw „zostało”
            await pilot.press("3")
            await pilot.pause(0.3)
            await pilot.press("k")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "EnvelopeAdjustDialog"
            app.screen.query_one("#f-mode").value = "add"
            app.screen.query_one("#f-amount").value = "40"
            await pilot.pause(0.1)
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "MainDashboard"
            await pilot.press("m")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "EnvelopeAdjustDialog"
            assert app.screen.query_one("#row-target").display
            await pilot.press("escape")
            await pilot.pause(0.2)
            # cel: K -> korekta stanu
            await pilot.press("5")
            await pilot.pause(0.3)
            await pilot.press("k")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "GoalCorrectionDialog"
            app.screen.query_one("#f-amount").value = "250"
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)

    run(scenario())
    assert db.get_account_balance("Gotówka") == pytest.approx(180.5)
    assert float(goals.get_all_piggy_banks()[0]["current_amount"]) == pytest.approx(250.0)
    from src.finance import envelopes

    month = storage.get_active_month_str()
    assert sum(e["adjustment"] for e in envelopes.get_envelope_overview(month)) == pytest.approx(40.0)


def test_sync_settings_cloud_buttons(user_db, tmp_path, monkeypatch):
    """Wybór dysku przyciskami: Dysk Google / OneDrive (wykryte) wpisują folder, „Inny folder” czyści pole."""
    from src.finance import sync

    db = user_db
    gdrive, onedrive = tmp_path / "G" / "Mój dysk", tmp_path / "OneDrive"
    gdrive.mkdir(parents=True)
    onedrive.mkdir()
    monkeypatch.setattr(sync, "google_drive_root", lambda: gdrive)
    monkeypatch.setattr(sync, "onedrive_root", lambda: onedrive)

    async def scenario():
        app = _app()
        async with app.run_test(size=(140, 50)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("ctrl+y")
            await pilot.pause(0.3)
            dlg = app.screen
            assert type(dlg).__name__ == "SyncSettingsDialog"
            field = dlg.query_one("#f-folder")
            dlg.query_one("#btn-cloud-onedrive").press()
            await pilot.pause(0.2)
            assert field.value == str(onedrive / "MatrixFinance")
            assert "OneDrive" in str(dlg.query_one("#f-cloud-hint").render())
            dlg.query_one("#btn-cloud-gdrive").press()
            await pilot.pause(0.2)
            assert field.value == str(gdrive / "MatrixFinance")
            assert "Dysk Google" in str(dlg.query_one("#f-cloud-hint").render())
            dlg.query_one("#btn-cloud-other").press()
            await pilot.pause(0.2)
            assert field.value == "" and type(app.screen).__name__ == "SyncSettingsDialog"

    asyncio.run(scenario())


def test_sync_settings_dialog_and_ctrl_y(user_db, tmp_path):
    db = user_db
    folder = tmp_path / "OneDrive" / "MatrixFinance"

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("ctrl+y")  # brak konfiguracji -> okno ustawień
            await pilot.pause(0.3)
            assert _dialog_name(app) == "SyncSettingsDialog"
            dlg = app.screen
            dlg.query_one("#f-folder").value = str(folder)
            dlg.query_one("#f-pass").value = "tajne123"
            dlg.query_one("#f-pass2").value = "inne"
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "SyncSettingsDialog"  # hasła się różnią
            dlg.query_one("#f-pass2").value = "tajne123"
            await pilot.press("ctrl+s")
            await pilot.pause(0.5)
            assert _dialog_name(app) == "MainDashboard"
            assert (folder / "MatrixFinance.mfsync").exists()
            first = (folder / "MatrixFinance.mfsync").stat().st_mtime_ns
            ledger.add_transaction(date.today().isoformat(), "Wydatek", "Jedzenie", "Karta", "Sklep", 5, "", True)
            await pilot.press("ctrl+y")  # skonfigurowane -> synchronizacja
            await pilot.pause(0.5)
            assert (folder / "MatrixFinance.mfsync").stat().st_mtime_ns != first
            await pilot.press("9")
            await pilot.pause(0.3)
            assert "WŁĄCZONA" in str(app.screen.query_one("#set-sync-status").render())

    run(scenario())


def test_custom_account_loan_and_existing_deposit_dialogs(user_db):
    from src.finance import loans
    from src.ui.forms import EXISTING

    db = user_db
    future = (date.today() + timedelta(days=10)).isoformat()

    async def fill(app, pilot, values: dict, kind: str) -> None:
        app.screen.query_one("#f-kind").value = kind
        await pilot.pause(0.2)
        for wid, val in values.items():
            app.screen.query_one(f"#{wid}").value = val
        await pilot.pause(0.2)
        await pilot.press("ctrl+s")
        await pilot.pause(0.4)

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("4")
            await pilot.pause(0.3)
            # własny rodzaj
            await pilot.press("ctrl+n")
            await pilot.pause(0.3)
            assert not app.screen.query_one("#row-custom-label").display
            await fill(app, pilot, {"f-name": "Obligacje co miesiąc", "f-custom-label": "Obligacje skarbowe",
                                    "f-custom-group": "Inwestycje", "f-flag-valuation": True}, "custom")
            assert _dialog_name(app) == "MainDashboard"
            # zakup na raty
            await pilot.press("ctrl+n")
            await pilot.pause(0.3)
            await fill(app, pilot, {"f-name": "Ekspres", "f-loan-amount": "1500", "f-loan-count": "10",
                                    "f-loan-due": future, "f-loan-cat": "Raty"}, "installments")
            assert _dialog_name(app) == "MainDashboard"
            # lokata już założona (bez przelewu)
            await pilot.press("ctrl+n")
            await pilot.pause(0.3)
            app.screen.query_one("#f-kind").value = "deposit"
            await pilot.pause(0.2)
            app.screen.query_one("#f-source").value = EXISTING
            await pilot.pause(0.2)
            assert app.screen.query_one("#row-return").display
            await fill(app, pilot, {"f-name": "Lokata stara", "f-principal": "2000", "f-term": "12",
                                    "f-start": "01.06.2026"}, "deposit")
            assert _dialog_name(app) == "MainDashboard"
            table = app.screen.query_one("#acc-table", SmartTable)
            table.select_id("Ekspres")
            await pilot.pause(0.2)
            assert "następna rata" in str(app.screen.query_one("#acc-detail").render())
            await pilot.press("minus")  # wypłata z kredytu — zablokowana
            await pilot.pause(0.3)
            assert _dialog_name(app) == "MainDashboard"

    run(scenario())
    from src.finance import accounts, ledger

    info = accounts.account_info(accounts.get_account("Obligacje co miesiąc"))
    assert info.label == "Obligacje skarbowe" and info.valuation and not info.liquid
    st = loans.loan_status(accounts.get_account("Ekspres"))
    assert st["remaining"] == 1500 and st["payment"] == 150 and st["installments"] == 10
    assert accounts.get_account_balance("Lokata stara") == 2000
    assert not any(t["account_type"] == "Lokata stara" for t in ledger.fetch_transactions())
    assert db.get_account_balance("Karta") == 1000  # nic nie przelano


def test_opening_mode_settings_and_dialog(user_db):
    from src.finance import accounts, ledger

    db = user_db

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("9")
            await pilot.pause(0.3)
            app.screen.query_one("#chk-opening").value = True
            await pilot.pause(0.3)
            assert accounts.opening_mode()
            assert "STAN POCZĄTKOWY" in str(app.screen.query_one("#header-title").render())
            app.screen.query_one("#btn-opening").press()
            await pilot.pause(0.4)
            assert _dialog_name(app) == "OpeningBalancesDialog"
            app.screen.query_one("#ob-acc-0").value = "2500"
            await pilot.press("ctrl+s")
            await pilot.pause(0.4)
            assert _dialog_name(app) == "MainDashboard"
            # korekta K w trybie stanu początkowego: domyślnie bez wpisu
            await pilot.press("4")
            await pilot.pause(0.3)
            app.screen.query_one("#acc-table", SmartTable).select_id("Gotówka")
            await pilot.press("k")
            await pilot.pause(0.3)
            assert app.screen.query_one("#f-no-history").value is True
            app.screen.query_one("#f-amount").value = "321"
            await pilot.press("ctrl+s")
            await pilot.pause(0.4)

    run(scenario())
    accounts.set_opening_mode(False)
    first = accounts.get_accounts_overview()[0]["name"]
    assert db.get_account_balance(first) == 2500
    assert db.get_account_balance("Gotówka") == 321
    assert ledger.fetch_transactions() == []


def test_welcome_timer_after_leaving_screen(user_db):
    """Regresja (Windows): timer mrugania przycisku działał po zamknięciu ekranu powitalnego."""
    db = user_db

    async def scenario():
        app = _app()
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause(0.2)
            welcome = app.screen
            assert welcome.__class__.__name__ == "WelcomeScreen"
            # jak przy zamykaniu aplikacji: elementy ekranu już usunięte, timer jeszcze działa
            await welcome.query_one("#start-btn").remove()
            welcome._toggle_blink()  # nie może rzucić NoMatches
            await _open_dashboard(app, pilot, db)
            welcome._toggle_blink()
            await pilot.pause(0.8)

    run(scenario())


def test_new_recurring_in_the_past_offers_catch_up(user_db):
    db = user_db
    start = (date.today() - timedelta(days=14)).isoformat()

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("6")
            await pilot.pause(0.3)
            await pilot.press("ctrl+n")
            await pilot.pause(0.3)
            dlg = app.screen
            assert _dialog_name(app) == "RecurringDialog"
            dlg.query_one("#f-name").value = "Kawa"
            dlg.query_one("#f-amount").value = "10"
            dlg.query_one("#f-category").value = "Jedzenie"
            dlg.query_one("#f-cycle").value = "Tygodniowo"
            dlg.query_one("#f-start").value = start
            await pilot.press("ctrl+s")
            await pilot.pause(0.5)
            assert _dialog_name(app) == "ConfirmDialog"
            await pilot.press("t")
            await pilot.pause(0.3)

    run(scenario())
    assert len(ledger.fetch_transactions()) == 3
    assert db.get_account_balance("Karta") == pytest.approx(970.0)


def test_ctrl_p_pauses_recurring(user_db):
    db = user_db
    recurring.add_recurring("Netflix", 49, "Wydatek", "Rozrywka", "Karta", "Miesięcznie",
                            (date.today() + timedelta(days=3)).isoformat(), 1)

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("6")
            await pilot.pause(0.3)
            await pilot.press("ctrl+p")
            await pilot.pause(0.3)

    run(scenario())
    assert int(recurring.get_all_recurring()[0]["is_registered"]) == 0


# --------------------------------------------------------------------------- nawigacja

def test_month_switch_and_global_search(user_db):
    db = user_db
    ledger.add_transaction("2025-03-04", "Wydatek", "Jedzenie", "Karta", "Unikalny sklep", 5, "", True)

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 36)) as pilot:
            screen = await _open_dashboard(app, pilot, db)
            before = storage.get_active_month_str()
            await pilot.press("right_square_bracket")
            await pilot.pause(0.2)
            assert storage.get_active_month_str() != before
            await pilot.press("ctrl+f")
            await pilot.pause(0.2)
            assert _dialog_name(app) == "SearchDialog"
            await pilot.press(*"unikalny")
            await pilot.pause(0.3)
            await pilot.press("enter")
            await pilot.pause(0.4)
            assert screen._current_view() == "view-transactions"
            assert storage.get_active_month_str() == "2025-03"

    run(scenario())


def test_calendar_view_keyboard(user_db):
    db = user_db

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            screen = await _open_dashboard(app, pilot, db)
            await pilot.press("7")
            await pilot.pause(0.4)
            cal = screen.query_one("#cal-main")
            assert cal.has_focus
            first = cal.selected
            await pilot.press("left" if first > 1 else "right")
            await pilot.pause(0.2)
            assert cal.selected != first
            await pilot.press("enter")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "TransactionDialog"
            assert app.screen.query_one("#f-date").value == cal.selected_date.isoformat()

    run(scenario())


def test_toggle_sidebar_in_compact_mode(user_db):
    db = user_db

    async def scenario():
        app = _app()
        async with app.run_test(size=(80, 24)) as pilot:
            screen = await _open_dashboard(app, pilot, db)
            assert screen.has_class("-compact")
            await pilot.press("f2")
            await pilot.pause(0.2)
            assert not screen.has_class("-compact")

    run(scenario())


@pytest.mark.parametrize("size", SIZES)
def test_layout_fits_terminal(user_db, size):
    """Stopka i kolumny tabel mieszczą się w oknie dla typowych rozmiarów terminala."""
    db = user_db
    for i in range(30):
        ledger.add_transaction(date.today().isoformat(), "Wydatek", "Rozrywka", "Karta",
                               f"Bardzo długa nazwa sklepu nr {i}", 1234.56, "opis " * 15, True)

    async def scenario():
        app = _app()
        async with app.run_test(size=size) as pilot:
            screen = await _open_dashboard(app, pilot, db)
            assert screen.has_class("-compact") == (size[0] < 100)
            for key in "123456789":
                await pilot.press(key)
                await pilot.pause(0.25)
                footer = screen.query_one("#footer")
                buttons = [b for b in screen.query(".footer-btn") if b.display]
                assert max(b.region.right for b in buttons) <= footer.region.right, (size, key)
            await pilot.press("2")
            await pilot.pause(0.3)
            smart = screen.query_one("#trans-table", SmartTable)
            table = smart.table
            used = sum(w + 2 * table.cell_padding for _, w in smart.active_columns)
            assert used <= table.size.width, (size, used, table.size.width)

    run(scenario())


# --------------------------------------------------------------------------- ustawienia / raporty

def test_theme_switch_leaves_no_old_colors(user_db):
    """Regresja: po zmianie motywu stopka innych zakładek zostawała w kolorach poprzedniego motywu."""
    import re

    from src.ui.theme import THEMES

    db = user_db
    storage.set_setting("ui_theme", "matrix")
    old = {c.lower() for c in (THEMES["matrix"].accent, THEMES["matrix"].accent_mid, THEMES["matrix"].accent_dim)}
    found = {}

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 36)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("9")
            await pilot.pause(0.3)
            app.screen.query_one("#set-theme").value = "amber"
            await pilot.pause(0.5)
            for key in "12345678":
                await pilot.press(key)
                await pilot.pause(0.4)
                colors = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}", app.export_screenshot())}
                found[key] = sorted(colors & old)

    run(scenario())
    storage.set_setting("ui_theme", "matrix")
    assert all(not v for v in found.values()), found


def test_theme_switch_applies_immediately(user_db):
    db = user_db
    from src.ui.theme import palette

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("9")
            await pilot.pause(0.3)
            app.screen.query_one("#set-theme").value = "amber"
            await pilot.pause(0.3)
            assert app.theme == "mx-amber"
            assert palette().name == "amber"

    try:
        run(scenario())
        assert storage.get_setting("ui_theme") == "amber"
    finally:
        storage.set_setting("ui_theme", "matrix")
        from src.ui.theme import set_palette

        set_palette("matrix")


def test_archive_month_from_reports(user_db):
    db = user_db
    ym = date.today().strftime("%Y-%m")
    ledger.add_transaction(f"{ym}-01", "Wydatek", "Jedzenie", "Karta", "A", 10, "", True)

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("8")
            await pilot.pause(0.3)
            await pilot.press("ctrl+d")
            await pilot.pause(0.2)
            assert _dialog_name(app) == "ConfirmDialog"
            await pilot.press("t")
            await pilot.pause(0.3)

    run(scenario())
    assert ledger.fetch_transactions(month_filter=ym) == []
    assert db.get_monthly_summary(ym)[1] == pytest.approx(10.0)


def test_reports_exports(user_db):
    db = user_db
    ym = date.today().strftime("%Y-%m")
    ledger.add_transaction(f"{ym}-02", "Wydatek", "Jedzenie", "Karta", "Biedronka", 42.5, "", True)

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            screen = await _open_dashboard(app, pilot, db)
            await pilot.press("8")
            await pilot.pause(0.3)
            view = screen.query_one("#view-reports")
            return view.generate_txt_report(), view.generate_csv_report()

    txt_path, csv_path = run(scenario())
    assert "42.50 PLN" in Path(txt_path).read_text(encoding="utf-8")
    assert "Biedronka" in Path(csv_path).read_text(encoding="utf-8-sig")


# --------------------------------------------------------------------------- logowanie

def _create_login_user(db, name="janek", password="tajne123"):
    """Tworzy użytkownika o unikalnym loginie (baza logowania jest wspólna dla sesji testów)."""
    import uuid

    from src.core.auth import AuthService

    login = f"{name}{uuid.uuid4().hex[:6]}"
    uid = AuthService.create_user(login, password)
    db.init_user_db(str(db.DATA_DIR / f"{uid}.db"))
    return uid, login


async def _login(app, pilot, name, password):
    await pilot.pause(0.2)
    await pilot.press("enter")
    await pilot.pause(0.2)
    assert _dialog_name(app) == "LoginScreen"
    app.screen.query_one("#user-login").value = name
    app.screen.query_one("#user-password").value = password
    await pilot.press("enter")
    await pilot.pause(0.5)


def test_login_and_logout_flow(user_db):
    db = user_db
    _, login = _create_login_user(db)

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            await _login(app, pilot, login, "tajne123")
            assert _dialog_name(app) == "MainDashboard" and app.current_username == login
            await pilot.press("ctrl+l")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "LoginScreen" and app.current_user_id is None

    run(scenario())


def test_login_with_encrypted_data(user_db):
    db = user_db
    from src.core import vault

    uid, login = _create_login_user(db, "szyfr", "tajne123")
    db.set_active_user_db(uid)
    ledger.add_transaction(date.today().isoformat(), "Wydatek", "Jedzenie", "Karta", "Sekret", 9, "", True)
    vault.DataVault.enable(uid, "tajne123").close()

    async def scenario():
        app = _app()
        async with app.run_test(size=(110, 32)) as pilot:
            await _login(app, pilot, login, "tajne123")
            assert _dialog_name(app) == "MainDashboard"
            assert app.vault is not None
            assert [r["shop"] for r in ledger.fetch_transactions()] == ["Sekret"]
            assert not db.user_db_path(uid).exists()
            await pilot.press("ctrl+l")
            await pilot.pause(0.3)
            assert app.vault is None

    run(scenario())
    assert vault.is_encrypted(uid) and not db.user_db_path(uid).exists()


def test_login_requires_yubikey(user_db):
    db = user_db
    from src.core import yubikey

    class FakeKey:
        def challenge_response(self, challenge_hex, slot, timeout=20.0):
            return hmac.new(b"klucz", bytes.fromhex(challenge_hex), hashlib.sha1).hexdigest()

    uid, login = _create_login_user(db, "yubi", "tajne123")
    yubikey.set_backend(FakeKey())
    try:
        yubikey.enroll(uid)

        async def scenario():
            app = _app()
            async with app.run_test(size=(110, 32)) as pilot:
                await _login(app, pilot, login, "tajne123")
                await pilot.pause(0.5)
                assert _dialog_name(app) == "MainDashboard"
                assert app.current_username == login

        run(scenario())
    finally:
        yubikey.set_backend(None)


def test_envelope_dialog_rollover_since_and_budget_tile(user_db):
    from src.finance import envelopes
    from src.finance.storage import set_active_month_str
    from src.ui.forms import EnvelopeDialog

    db = user_db
    envelopes.add_category("Prąd", 100)

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            set_active_month_str("2026-11")  # użytkownik ogląda listopad
            row = next(c for c in envelopes.get_all_categories_data() if c["name"] == "Prąd")
            app.push_screen(EnvelopeDialog(row))
            await pilot.pause(0.3)
            dlg = app.screen
            assert not dlg.query_one("#row-since").display  # ukryte, dopóki koperta nie jest elastyczna
            dlg.query_one("#f-rollover").value = True
            await pilot.pause(0.2)
            assert dlg.query_one("#row-since").display
            assert dlg.query_one("#f-since").value == "2026-11"  # domyślnie oglądany miesiąc
            await pilot.press("ctrl+s")
            await pilot.pause(0.4)
            set_active_month_str("2026-12")
            app.screen.refresh_all_views()
            await pilot.pause(0.3)

    run(scenario())
    cat = next(c for c in envelopes.get_all_categories_data() if c["name"] == "Prąd")
    assert cat["rollover"] == 1 and cat["rollover_since"] == "2026-11"
    dec = {e["name"]: e for e in envelopes.get_envelope_overview("2026-12")}["Prąd"]
    assert dec["carried"] == 100 and dec["available"] == 200


def test_month_plan_dialog_and_envelope_scope(user_db):
    """Plan miesiąca (P w kopertach): Miasto 100 zł tylko w styczniu; edycja koperty — zmiana na stałe."""
    from src.finance import envelopes
    from src.finance.storage import set_active_month_str
    from src.ui.forms import EnvelopeDialog

    db = user_db
    envelopes.add_category("Miasto", 50)
    c_id = next(c["id"] for c in envelopes.get_all_categories_data() if c["name"] == "Miasto")

    async def scenario():
        app = _app()
        async with app.run_test(size=(130, 44)) as pilot:
            await _open_dashboard(app, pilot, db)
            set_active_month_str("2027-01")
            await pilot.press("3")
            await pilot.pause(0.3)
            await pilot.press("p")
            await pilot.pause(0.4)
            assert _dialog_name(app) == "MonthPlanDialog"
            dlg = app.screen
            assert dlg.query_one("#f-scope").value == "only"
            dlg.query_one(f"#f-b-{c_id}").value = "100"
            await pilot.pause(0.2)
            assert "z przychodów" in str(dlg.query_one("#f-total").render())
            await pilot.press("ctrl+s")
            await pilot.pause(0.4)
            assert _dialog_name(app) == "MainDashboard"
            table = app.screen.query_one("#env-table", SmartTable)
            assert any("* 100" in str(r.get("budget")) for r in table.all_data)
            # edycja: budżet stycznia wypełniony kwotą tego miesiąca, zakres „tylko”
            row = envelopes.get_category_by_id(c_id)
            app.push_screen(EnvelopeDialog(row))
            await pilot.pause(0.3)
            dlg = app.screen
            assert dlg.query_one("#f-budget").value == "100.00" and dlg.query_one("#f-scope").value == "only"
            dlg.query_one("#f-budget").value = "60"
            dlg.query_one("#f-scope").value = "from"
            await pilot.press("ctrl+s")
            await pilot.pause(0.4)

    run(scenario())
    by_month = {m: {e["name"]: e for e in envelopes.get_envelope_overview(m)}["Miasto"]["budget"]
                for m in ("2026-12", "2027-01", "2027-02")}
    assert by_month == {"2026-12": 50, "2027-01": 60, "2027-02": 60}


def test_save_leftovers_dialog(user_db):
    """Koperty → O: po zakończonym miesiącu podpowiada wolne środki i reszty ze zwykłych kopert."""
    from src.finance import accounts, envelopes, ledger
    from src.finance.storage import open_user_db, set_active_month_str

    db = user_db
    accounts.add_account("Oszczędnościowe", 0.0, account_kind="savings")
    with open_user_db(write=True) as conn:
        conn.execute("UPDATE categories SET limit_amount = 0")
        conn.execute("UPDATE categories SET limit_amount = 500 WHERE name = 'Jedzenie'")
    ledger.add_transaction("2025-01-02", "Dochód", "Wynagrodzenie", "Karta", "Pensja", 3000, "", True)
    ledger.add_transaction("2025-01-05", "Wydatek", "Jedzenie", "Karta", "Lidl", 200, "", True)
    food = next(c["id"] for c in envelopes.get_all_categories_data() if c["name"] == "Jedzenie")

    async def scenario():
        app = _app()
        async with app.run_test(size=(130, 44)) as pilot:
            await _open_dashboard(app, pilot, db)
            set_active_month_str("2025-01")
            await pilot.press("3")
            await pilot.pause(0.3)
            await pilot.press("o")
            await pilot.pause(0.4)
            assert _dialog_name(app) == "SaveLeftoversDialog"
            dlg = app.screen
            assert dlg.query_one("#f-free").value == "2500.00"
            assert dlg.query_one(f"#f-e-{food}").value == "300.00"
            assert dlg.query_one("#f-target").value == "acc:Oszczędnościowe"
            assert "2 800.00" in str(dlg.query_one("#f-total").render())
            dlg.query_one(f"#f-e-{food}").value = "999"
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "SaveLeftoversDialog"  # więcej niż zostało w kopercie
            dlg.query_one(f"#f-e-{food}").value = "300"
            await pilot.press("ctrl+s")
            await pilot.pause(0.4)
            assert _dialog_name(app) == "MainDashboard"

    run(scenario())
    s = envelopes.get_budget_summary("2025-01")
    assert s["saved"] == 2800 and abs(s["unallocated"]) < 0.01
    assert accounts.get_account_balance("Oszczędnościowe") == 2800


def test_transfer_to_savings_from_flexible_envelope(user_db):
    """Ctrl+T Karta → Oszczędnościowe: pole „Z koperty” — część z koperty elastycznej, reszta przechodzi dalej."""
    from src.finance import accounts, envelopes
    from src.finance.storage import set_active_month_str
    from src.ui.forms import SaveLeftoversDialog, TransferDialog

    db = user_db
    accounts.add_account("Oszczędnościowe", 0.0, account_kind="savings")
    envelopes.add_category("Prąd", 100, rollover=True, since="2026-11")
    prad = next(c["id"] for c in envelopes.get_all_categories_data() if c["name"] == "Prąd")

    async def scenario():
        app = _app()
        async with app.run_test(size=(130, 44)) as pilot:
            await _open_dashboard(app, pilot, db)
            set_active_month_str("2026-12")
            app.push_screen(TransferDialog(source="Karta", target="Gotówka"))
            await pilot.pause(0.3)
            dlg = app.screen
            assert not dlg.query_one("#row-envelope").display  # zwykły przelew między kontami codziennymi
            dlg.query_one("#f-target").value = "Oszczędnościowe"
            await pilot.pause(0.2)
            assert dlg.query_one("#row-envelope").display
            dlg.query_one("#f-envelope").value = str(prad)
            dlg.query_one("#f-amount").value = "150"
            dlg.query_one("#f-date").value = "2026-12-20"
            await pilot.press("ctrl+s")
            await pilot.pause(0.4)
            assert _dialog_name(app) == "MainDashboard"
            # okno „odłóż”: informacja, ile przejdzie na kolejny miesiąc
            app.push_screen(SaveLeftoversDialog(prad))
            await pilot.pause(0.3)
            dlg = app.screen
            assert dlg.focused is dlg.query_one(f"#f-e-{prad}")
            dlg.query_one(f"#f-e-{prad}").value = "20"
            await pilot.pause(0.2)
            assert "przejdzie 30.00" in str(dlg.query_one(f"#f-ei-{prad}").render())
            await pilot.press("escape")
            await pilot.pause(0.2)

    run(scenario())
    dec = {e["name"]: e for e in envelopes.get_envelope_overview("2026-12")}["Prąd"]
    assert dec["remaining"] == 50
    assert {e["name"]: e for e in envelopes.get_envelope_overview("2027-01")}["Prąd"]["carried"] == 50
    assert accounts.get_account_balance("Oszczędnościowe") == 150


@pytest.mark.parametrize("seed", [11, 12])
def test_screens_show_engine_values_on_random_data(user_db, seed, caplog):
    """Losowe dane: każda zakładka i okno otwiera się bez błędu, a kwoty na ekranie = obliczenia silnika."""
    from test_consistency import MONTHS, Simulation

    from src.finance import envelopes
    from src.finance.storage import set_active_month_str
    from src.ui.widgets import KpiTile, money

    db = user_db
    sim = Simulation(seed)
    for _ in range(80):
        sim.step()
    month = MONTHS[-1]

    async def scenario():
        app = _app()
        async with app.run_test(size=(140, 44)) as pilot:
            await _open_dashboard(app, pilot, db)
            set_active_month_str(month)
            app.screen.refresh_all_views()
            await pilot.pause(0.4)
            s = envelopes.get_budget_summary(month)
            tile = app.screen.query_one("#tile-budget", KpiTile)
            assert money(s["left"]) in str(tile.query_one(".kpi-value").render())
            await pilot.press("3")
            await pilot.pause(0.4)
            stats = str(app.screen.query_one("#env-stats").render())
            for key in ("planned", "left", "unallocated"):
                assert money(s[key], "") in stats, (key, stats)
            if s["saved"]:
                assert money(s["saved"], "") in stats
            for key in ("p", "o"):
                await pilot.press(key)
                await pilot.pause(0.4)
                assert _dialog_name(app) in ("MonthPlanDialog", "SaveLeftoversDialog")
                await pilot.press("escape")
                await pilot.pause(0.2)
            await pilot.press("ctrl+t")
            await pilot.pause(0.3)
            assert _dialog_name(app) == "TransferDialog"
            await pilot.press("escape")
            await pilot.pause(0.2)
            for view in "123456789":
                await pilot.press(view)
                await pilot.pause(0.3)
                assert _dialog_name(app) == "MainDashboard"

    import logging

    with caplog.at_level(logging.ERROR):
        run(scenario())
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert not errors, errors  # żadnych połkniętych błędów (np. kafelka pulpitu)
