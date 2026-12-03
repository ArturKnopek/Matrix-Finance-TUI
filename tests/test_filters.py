"""Filtrowanie transakcji (koperta, konto, rodzaj) nie może zapętlać odświeżania."""
from __future__ import annotations

import asyncio

from textual.widgets import Select

from src.finance import ledger, storage
from src.ui.smart_table import SmartTable
from test_ui import _app, _open_dashboard


def test_filter_by_category_and_account_does_not_hang(user_db):
    db = user_db
    ym = storage.get_active_month_str()
    ledger.add_transaction(f"{ym}-02", "Wydatek", "Jedzenie", "Karta", "Lidl", 40, "", True)
    ledger.add_transaction(f"{ym}-03", "Wydatek", "Transport", "Gotówka", "Orlen", 90, "", True)
    ledger.add_transaction(f"{ym}-04", "Wydatek", "Jedzenie", "Gotówka", "Piekarnia", 12, "", True)
    loads = {"n": 0}

    async def scenario():
        app = _app()
        async with app.run_test(size=(140, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            await pilot.press("2")
            await pilot.pause(0.3)
            view = app.screen.query_one("TransactionsView")
            original = view.load_data

            def counting():
                loads["n"] += 1
                original()

            view.load_data = counting
            view.query_one("#trans-cat-select", Select).value = "Jedzenie"
            await pilot.pause(0.6)
            shops = sorted(r["shop"] for r in view.query_one("#trans-table", SmartTable).all_data)
            assert shops == ["Lidl", "Piekarnia"]
            view.query_one("#trans-acc-select", Select).value = "Gotówka"
            await pilot.pause(0.6)
            assert [r["shop"] for r in view.query_one("#trans-table", SmartTable).all_data] == ["Piekarnia"]
            assert view.query_one("#trans-cat-select", Select).value == "Jedzenie"  # filtr został
            view.query_one("#trans-type-select", Select).value = "Wydatek"
            await pilot.pause(0.6)
            await pilot.press("escape")
            await pilot.pause(0.4)
            assert len(view.query_one("#trans-table", SmartTable).all_data) == 3

    asyncio.run(asyncio.wait_for(scenario(), timeout=30))
    assert loads["n"] < 15, f"odświeżeń: {loads['n']} (zapętlenie)"


def test_autosave_dialog_modes(user_db):
    """Okno reguły: tryb „% każdego wydatku” i „Dopełnij do kwoty” — etykieta pola i przykład."""
    from textual.widgets import Label

    from src.finance import accounts, autosave
    from src.ui.forms import AutosaveRuleDialog

    db = user_db
    accounts.add_account("Oszczędnościowe", 0.0, account_kind="savings")

    async def scenario():
        app = _app()
        async with app.run_test(size=(120, 40)) as pilot:
            await _open_dashboard(app, pilot, db)
            app.push_screen(AutosaveRuleDialog(source="Karta"))
            await pilot.pause(0.3)
            dlg = app.screen
            dlg.query_one("#f-mode", Select).value = "expense_percent"
            dlg.query_one("#f-value").value = "10"
            await pilot.pause(0.2)
            assert "Procent" in str(dlg.query_one("#row-value .row-label", Label).render())
            assert "wydatek 200 zł" in str(dlg.query_one("#f-example", Label).render())
            dlg.query_one("#f-mode", Select).value = "roundup"
            await pilot.pause(0.2)
            assert "Dopełnij do" in str(dlg.query_one("#row-value .row-label", Label).render())
            assert "6.60" in str(dlg.query_one("#f-example", Label).render()).replace(",", ".")
            dlg.query_one("#f-mode", Select).value = "expense_percent"
            dlg.query_one("#f-target-account", Select).value = "Oszczędnościowe"
            await pilot.pause(0.2)
            await pilot.press("ctrl+s")
            await pilot.pause(0.3)

    asyncio.run(asyncio.wait_for(scenario(), timeout=30))
    rule = autosave.get_autosave_rules()[0]
    assert rule["mode"] == "expense_percent" and float(rule["value"]) == 10 and rule["target"] == "Oszczędnościowe"
