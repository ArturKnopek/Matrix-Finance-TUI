"""Synchronizacja telefon ↔ komputer przez wspólny folder (symulacja dwóch urządzeń)."""
from __future__ import annotations

import uuid

import pytest

from src.finance import accounts, envelopes, goals, ledger, storage, sync

PASSWORD = "haslo-sync"
YM = "2026-03"


class Devices:
    """Dwie bazy (PC i telefon) w jednym procesie — przełączamy aktywną bazę."""

    def __init__(self) -> None:
        self.pc = uuid.uuid4().hex
        self.phone = uuid.uuid4().hex
        storage.init_user_db(storage.set_active_user_db(self.phone), 0, 0)
        storage.init_user_db(storage.set_active_user_db(self.pc), 1000, 200)

    def use(self, which: str) -> None:
        storage.set_active_user_db(self.pc if which == "pc" else self.phone)


@pytest.fixture()
def devices(user_db, tmp_path):
    d = Devices()
    d.use("pc")
    accounts.add_account("Oszczędnościowe", 500, account_kind="savings")
    with storage.open_user_db(write=True) as conn:
        conn.execute("UPDATE categories SET limit_amount = 800 WHERE name = 'Jedzenie'")
        conn.execute("UPDATE categories SET limit_amount = 200 WHERE name = 'Transport'")
    goals.add_piggy_bank("Wakacje", 3000, "Karta")
    ledger.add_transaction(f"{YM}-01", "Wydatek", "Jedzenie", "Karta", "Lidl", 100, "", True)
    sync.set_sync_setting(sync.SET_PASSWORD, PASSWORD)
    d.folder = tmp_path / "OneDrive" / "MatrixFinance"
    return d


def _balances():
    return {a["name"]: round(float(a["balance"]), 2) for a in accounts.get_accounts_overview()}


def _phone_pull(d: Devices) -> sync.SnapshotImport:
    d.use("phone")
    return sync.import_snapshot_bytes((d.folder / sync.SNAPSHOT_FILE).read_bytes(), PASSWORD)


def _phone_push(d: Devices, name: str = None) -> str:
    d.use("phone")
    name = name or sync.ops_file_name()
    (d.folder / name).write_bytes(sync.build_ops_file(PASSWORD))
    return name


def test_full_round_trip_phone_and_pc(devices):
    d = devices
    sync.sync_folder_now(d.folder)  # PC: pierwsza migawka
    assert (d.folder / sync.SNAPSHOT_FILE).exists()

    _phone_pull(d)
    assert _balances() == {"Karta": 900.0, "Gotówka": 200.0, "Oszczędnościowe": 500.0}
    goal_id = goals.get_all_piggy_banks()[0]["id"]
    lidl = ledger.fetch_transactions(month_filter=YM)[0]

    # telefon: kilka operacji (od razu widoczne na telefonie)
    exp_uid = sync.new_uid("tx")
    sync.record_op("tx.add", {"uid": exp_uid, "date": f"{YM}-05", "type": "Wydatek", "category": "Jedzenie",
                              "account": "Karta", "shop": "Żabka", "amount": 25.5, "desc": ""})
    sync.record_op("transfer", {"group": sync.new_uid("trf"), "source": "Karta", "target": "Oszczędnościowe",
                                "amount": 100, "date": f"{YM}-06", "note": ""})
    sync.record_op("goal.move", {"uid": sync.new_uid("tx"), "goal_id": goal_id, "goal_name": "Wakacje",
                                 "amount": 50, "account": "Karta", "date": f"{YM}-07"})
    sync.record_op("account.set_balance", {"uid": sync.new_uid("tx"), "account": "Gotówka", "balance": 180,
                                           "date": f"{YM}-08"})
    sync.record_op("envelope.move", {"source": "Transport", "target": "Jedzenie", "ym": YM, "amount": 40})
    sync.record_op("tx.update", {"uid": lidl["tx_uid"], "date": f"{YM}-01", "type": "Wydatek",
                                 "category": "Jedzenie", "account": "Karta", "shop": "Lidl", "amount": 110,
                                 "desc": "poprawka"})
    phone_view = _balances()
    assert phone_view == {"Karta": 900 - 25.5 - 100 - 50 - 10, "Gotówka": 180.0, "Oszczędnościowe": 600.0}
    assert len(sync.pending_ops()) == 6

    # telefon zapisuje plik dwa razy (np. OneDrive nadał nazwę „(1)”) — operacje mają się wykonać raz
    live_name = _phone_push(d)
    _phone_push(d, "telefon (1).mfops")

    # komputer w tym czasie też coś dodał
    d.use("pc")
    ledger.add_transaction(f"{YM}-09", "Wydatek", "Transport", "Karta", "Orlen", 60, "", True)
    result = sync.sync_folder_now(d.folder)
    assert len(result.applied) == 6 and not result.rejected
    assert result.processed_files == 2
    # stały plik telefonu zostaje (telefon nadpisuje go w miejscu), kopia „(1)” trafia do „przetworzone”
    assert [p.name for p in d.folder.glob("*.mfops")] == [live_name]
    pc_view = _balances()
    assert pc_view == {"Karta": round(900 - 25.5 - 100 - 50 - 10 - 60, 2), "Gotówka": 180.0,
                       "Oszczędnościowe": 600.0}
    assert float(goals.get_piggy_bank_by_id(goal_id)["current_amount"]) == 50
    env = {e["name"]: e for e in envelopes.get_envelope_overview(YM)}
    assert env["Jedzenie"]["adjustment"] == 40 and env["Transport"]["adjustment"] == -40

    # ponowna synchronizacja nie duplikuje
    sync.sync_folder_now(d.folder)
    assert _balances() == pc_view

    # telefon: nowa migawka potwierdza operacje i czyści skrzynkę
    imp = _phone_pull(d)
    assert imp.confirmed == 6 and imp.replayed == 0 and not imp.rejected
    assert sync.pending_ops() == []
    assert _balances() == pc_view
    assert ledger.get_transaction_by_uid(exp_uid)["shop"] == "Żabka"


def test_pending_ops_survive_older_snapshot(devices):
    d = devices
    sync.sync_folder_now(d.folder)
    _phone_pull(d)
    sync.record_op("tx.add", {"uid": sync.new_uid("tx"), "date": f"{YM}-10", "type": "Wydatek",
                              "category": "Jedzenie", "account": "Karta", "shop": "Biedronka", "amount": 30,
                              "desc": ""})
    # telefon wczytuje ponownie tę samą (starą) migawkę — jego operacja nie może zniknąć
    imp = _phone_pull(d)
    assert imp.replayed == 1
    assert _balances()["Karta"] == 870.0
    assert len(sync.pending_ops()) == 1


def test_rejected_operation_is_reported_and_dropped(devices):
    d = devices
    sync.sync_folder_now(d.folder)
    _phone_pull(d)
    goal_id = goals.get_all_piggy_banks()[0]["id"]
    sync.record_op("goal.move", {"uid": sync.new_uid("tx"), "goal_id": goal_id, "goal_name": "Wakacje",
                                 "amount": 20, "account": "Karta", "date": f"{YM}-07"})
    _phone_push(d)
    d.use("pc")
    goals.delete_piggy_bank(goal_id)  # na komputerze cel usunięto
    result = sync.sync_folder_now(d.folder)
    assert len(result.rejected) == 1 and not result.applied
    imp = _phone_pull(d)
    assert len(imp.rejected) == 1 and "Wakacje" in imp.rejected[0]
    assert sync.pending_ops() == []


def test_wrong_password_and_local_settings(devices):
    d = devices
    sync.sync_folder_now(d.folder)
    d.use("phone")
    sync.set_sync_setting(sync.SET_PASSWORD, PASSWORD)
    device = sync.device_id()
    with pytest.raises(sync.SyncError):
        sync.import_snapshot_bytes((d.folder / sync.SNAPSHOT_FILE).read_bytes(), "zle-haslo")
    sync.import_snapshot_bytes((d.folder / sync.SNAPSHOT_FILE).read_bytes(), PASSWORD)
    # ustawienia telefonu (hasło, id urządzenia) nie zostały nadpisane danymi z komputera
    assert sync.get_sync_setting(sync.SET_PASSWORD) == PASSWORD
    assert sync.device_id() == device
    # a hasło komputera nie trafiło do migawki
    from src.finance import data_io

    d.use("pc")
    assert all(not r["key"].startswith("sync_") for r in data_io.export_data_dict()["tables"]["settings"])
    # plik z operacjami zaszyfrowany innym hasłem jest pomijany, nie psuje synchronizacji
    (d.folder / "obcy.mfops").write_bytes(b"x" * 64)
    result = sync.sync_folder_now(d.folder)
    assert result.skipped_files and result.snapshot


def test_strict_checks_on_phone(devices):
    d = devices
    sync.sync_folder_now(d.folder)
    _phone_pull(d)
    with pytest.raises(ValueError):
        sync.record_op("transfer", {"group": sync.new_uid("trf"), "source": "Gotówka", "target": "Karta",
                                    "amount": 5000, "date": f"{YM}-06", "note": ""})
    assert sync.pending_ops() == []  # nieudana operacja nie trafia do skrzynki
    with pytest.raises(ValueError):
        sync.record_op("nieznana", {})


def test_ops_file_uploaded_one_level_up_is_found(devices):
    d = devices
    sync.sync_folder_now(d.folder)
    _phone_pull(d)
    sync.record_op("tx.add", {"uid": sync.new_uid("tx"), "date": f"{YM}-11", "type": "Wydatek",
                              "category": "Jedzenie", "account": "Karta", "shop": "Żabka", "amount": 7, "desc": ""})
    d.use("phone")
    (d.folder.parent / "telefon-abc123-kopia.mfops").write_bytes(sync.build_ops_file(PASSWORD))  # jednorazowy
    d.use("pc")
    result = sync.sync_folder_now(d.folder)
    assert len(result.applied) == 1
    assert not list(d.folder.parent.glob("*.mfops"))  # przeniesiony do „przetworzone”


def test_snapshot_only_when_changed(devices):
    d = devices
    first = sync.sync_folder_now(d.folder, only_if_changed=True)
    assert first.snapshot
    assert sync.sync_folder_now(d.folder, only_if_changed=True).snapshot is None  # nic się nie zmieniło
    ledger.add_transaction(f"{YM}-12", "Wydatek", "Jedzenie", "Karta", "Piekarnia", 9, "", True)
    assert sync.sync_folder_now(d.folder, only_if_changed=True).snapshot  # zmiana -> nowa migawka


def test_default_folder_prefers_onedrive_env(monkeypatch, tmp_path):
    onedrive = tmp_path / "OneDrive"
    onedrive.mkdir()
    monkeypatch.setenv("OneDrive", str(onedrive))
    assert sync.default_sync_folder() == onedrive / "MatrixFinance"
    assert sync.onedrive_detected()


def test_live_phone_file_stays_and_snapshot_keeps_identity(devices):
    """Telefon z zapamiętanymi plikami (Android): nadpisuje stały plik zmian, czyta tę samą migawkę."""
    d = devices
    sync.sync_folder_now(d.folder)
    snapshot = d.folder / sync.SNAPSHOT_FILE
    inode = snapshot.stat().st_ino
    _phone_pull(d)
    sync.record_op("tx.add", {"uid": sync.new_uid("tx"), "date": f"{YM}-13", "type": "Wydatek",
                              "category": "Jedzenie", "account": "Karta", "shop": "Lidl", "amount": 11, "desc": ""})
    live_name = _phone_push(d)
    d.use("pc")
    first = sync.sync_folder_now(d.folder)
    assert len(first.applied) == 1 and (d.folder / live_name).exists()
    assert snapshot.stat().st_ino == inode  # migawka nadpisana w miejscu — ten sam plik w OneDrive
    again = sync.sync_folder_now(d.folder, only_if_changed=True)
    assert again.processed_files == 0 and again.snapshot is None  # plik bez zmian — pominięty
    # telefon dopisuje kolejną zmianę do tego samego pliku
    _phone_pull(d)
    sync.record_op("tx.add", {"uid": sync.new_uid("tx"), "date": f"{YM}-14", "type": "Wydatek",
                              "category": "Jedzenie", "account": "Karta", "shop": "Żabka", "amount": 6, "desc": ""})
    _phone_push(d)
    d.use("pc")
    third = sync.sync_folder_now(d.folder)
    assert len(third.applied) == 1 and "Żabka" in third.applied[0]
    shops = [t["shop"] for t in ledger.fetch_transactions(month_filter=YM)]
    assert shops.count("Lidl") == 2 and shops.count("Żabka") == 1  # 1×Lidl z przygotowania + 1×Lidl z telefonu


def test_phone_saving_operation_reaches_pc_once(devices):
    """Telefon: „odłóż na oszczędności” (wolne środki + część koperty) — na komputerze te same wpisy, raz."""
    from src.finance import savings

    d = devices
    sync.sync_folder_now(d.folder)
    _phone_pull(d)
    group = sync.new_uid("sav")
    sync.record_op("savings.save", {"group": group, "ym": YM, "source": "Karta", "target_kind": "account",
                                    "target": "Oszczędnościowe", "free": 50, "envelopes": {"Jedzenie": 100},
                                    "date": f"{YM}-20", "note": "", "amount": 150})
    phone_food = {e["name"]: e for e in envelopes.get_envelope_overview(YM)}["Jedzenie"]
    phone_saved = envelopes.get_budget_summary(YM)["saved"]
    assert phone_saved == 150 and phone_food["remaining"] == 800 - 100 - 100
    name = _phone_push(d)
    d.use("pc")
    sync.sync_folder_now(d.folder)
    (d.folder / name).write_bytes((d.folder / name).read_bytes())  # ten sam plik jeszcze raz
    sync.sync_folder_now(d.folder)
    food = {e["name"]: e for e in envelopes.get_envelope_overview(YM)}["Jedzenie"]
    assert food["remaining"] == phone_food["remaining"]
    assert envelopes.get_budget_summary(YM)["saved"] == phone_saved
    assert _balances()["Oszczędnościowe"] == 650
    rows = [t for t in ledger.fetch_transactions() if t["linked_group_id"] == group]
    assert sorted(t["tx_uid"] for t in rows) == [f"{group}:in", f"{group}:out"]
    # usunięcie na telefonie -> na komputerze znika przelew i korekta koperty
    sync.sync_folder_now(d.folder)
    _phone_pull(d)
    sync.record_op("tx.delete", {"uid": f"{group}:out"})
    name = _phone_push(d)
    d.use("pc")
    sync.sync_folder_now(d.folder)
    food = {e["name"]: e for e in envelopes.get_envelope_overview(YM)}["Jedzenie"]
    assert food["remaining"] == 700  # pieniądze wróciły do koperty
    assert envelopes.get_budget_summary(YM)["saved"] == 0
    assert savings.is_saving_transfer("Karta", "Oszczędnościowe")


def test_phone_saving_to_goal(devices):
    d = devices
    sync.sync_folder_now(d.folder)
    _phone_pull(d)
    goal = goals.get_all_piggy_banks()[0]
    group = sync.new_uid("sav")
    sync.record_op("savings.save", {"group": group, "ym": YM, "source": "Karta", "target_kind": "goal",
                                    "goal_id": goal["id"], "goal_name": goal["name"], "free": 70, "envelopes": {},
                                    "date": f"{YM}-21", "note": "", "amount": 70})
    _phone_push(d)
    d.use("pc")
    sync.sync_folder_now(d.folder)
    assert float(goals.get_all_piggy_banks()[0]["current_amount"]) == 70
    assert ledger.get_transaction_by_uid(f"{group}:goal") is not None


def test_live_phone_file_with_copy_suffix_stays_in_place(devices):
    """2.3.9: „telefon-xxxxxx (1).mfops” (okno „Zapisz” na telefonie / Dysk Google przy istniejącej nazwie) to stały
    plik telefonu — zostaje w folderze (telefon dalej go nadpisuje), a niezmieniony nie jest czytany ponownie."""
    d = devices
    sync.sync_folder_now(d.folder)
    _phone_pull(d)
    sync.record_op("tx.add", {"uid": sync.new_uid("tx"), "date": f"{YM}-11", "type": "Wydatek",
                              "category": "Jedzenie", "account": "Karta", "shop": "Netto", "amount": 12,
                              "desc": ""})
    name = sync.ops_file_name().replace(".mfops", " (1).mfops")
    _phone_push(d, name)
    d.use("pc")
    result = sync.sync_folder_now(d.folder)
    assert len(result.applied) == 1 and (d.folder / name).exists()
    again = sync.sync_folder_now(d.folder)
    assert again.processed_files == 0  # bez zmian — pominięty
    report = "\n".join(sync.folder_report(d.folder))
    assert name in report and "bez zmian od ostatniej synchronizacji" in report and sync.SNAPSHOT_FILE in report


def test_google_drive_folder_detected(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(sync, "_drive_letter_roots", lambda: [])  # bez prawdziwego G:\ na komputerze z testami
    assert sync.google_drive_root() is None
    root = tmp_path / "Library" / "CloudStorage" / "GoogleDrive-jan@example.com" / "My Drive"
    root.mkdir(parents=True)
    assert sync.google_drive_root() == root
    assert sync.default_sync_folder() == root / "MatrixFinance"
    (tmp_path / "OneDrive").mkdir()
    assert [name for name, _ in sync.cloud_folders()] == ["Dysk Google", "OneDrive"]


def test_cloud_of_folder(monkeypatch, tmp_path):
    gdrive, onedrive = tmp_path / "G" / "Mój dysk", tmp_path / "OneDrive"
    gdrive.mkdir(parents=True)
    onedrive.mkdir()
    monkeypatch.setattr(sync, "google_drive_root", lambda: gdrive)
    monkeypatch.setattr(sync, "onedrive_root", lambda: onedrive)
    assert sync.cloud_of(gdrive / "MatrixFinance") == "Dysk Google"
    assert sync.cloud_of(onedrive / "MatrixFinance") == "OneDrive"
    assert sync.cloud_of(tmp_path / "Dropbox" / "MatrixFinance") == ""
