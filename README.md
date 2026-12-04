# Matrix Finance TUI

Matrix Finance to kompleksowe narzędzie do prowadzenia **budżetu domowego połączonego z oszczędzaniem kopertowym**, działające w terminalu (Python + Textual). Obsługa w całości z klawiatury, architektura local-first — dane zostają na Twoim komputerze i mogą być szyfrowane.

## Najważniejsze funkcje

### Budżet kopertowy
* **Koperty** — każda kategoria wydatków ma miesięczny budżet. Pulpit i zakładka *Koperty* pokazują: dostępne, wydane, pozostało i wykorzystanie (pasek).
* **Koperty elastyczne (↻)** — niewydane środki przechodzą na kolejny miesiąc i zwiększają budżet (np. budżet 500 zł, wydano 420 zł → w kolejnym miesiącu dostępne 580 zł). W edycji koperty pole **„Przenoś od miesiąca”** (RRRR-MM) wskazuje pierwszy miesiąc, którego reszta przechodzi dalej — np. prąd 100 zł/mies. płacony co 2 miesiące: „od 2026-11” → w grudniu dostępne 200 zł.
* **Budżet inny w każdym miesiącu** — w Kopertach klawisz **`P` (plan miesiąca)** pokazuje budżety wszystkich kopert oglądanego miesiąca; zapisujesz je „tylko w tym miesiącu” (np. Miasto 100 zł zamiast zwykłych 50 zł, bo planujesz wyjście) albo „na stałe od tego miesiąca”. To samo w edycji koperty (pole *Zmiana budżetu*; „we wszystkich miesiącach” zmienia też miesiące wcześniejsze). W tabeli: `*` budżet tylko w tym miesiącu, `»` zmiana od tego miesiąca.
* **Oszczędzanie** — w Kopertach klawisz **`O` (odłóż na oszczędności)**: wolne środki i reszty z kopert jednym przelewem na konto oszczędnościowe, lokatę, inwestycje albo cel; koperty i „do rozdysponowania” od razu się zgadzają (do rozdysponowania = przychody − budżety − korekty − odłożone). Odłożone liczą się też zwykłe przelewy z konta codziennego na oszczędności/cele i auto-oszczędzanie. Z **koperty elastycznej (↻)** możesz odłożyć część — reszta przejdzie na kolejny miesiąc; przy przelewie (`Ctrl+T`) na oszczędności pole *Z koperty* wskazuje, z której koperty pochodzą pieniądze (usunięcie przelewu oddaje je kopercie).
* **Do wydania** (pulpit) — ile zostało z planu na ten miesiąc: plan z kopert (budżety + przeniesione + korekty) minus wydatki; przekroczenie którejś koperty zmniejsza tę kwotę.
* **Do rozdysponowania** — ile przychodów nie zostało jeszcze przydzielonych do kopert.
* **Korekty kopert** (`K`) — ręczne ustawienie kwoty „zostało”, dołożenie/odjęcie środków albo cofnięcie korekt miesiąca; **przesuwanie środków między kopertami** (`M`), np. z „Rozrywki” do „Jedzenia”.

### Konta i produkty finansowe
| Grupa | Rodzaje kont |
|---|---|
| Codzienne | konto osobiste, gotówka, fintech / portfel (Revolut, PayPal…) |
| Oszczędności | konto oszczędnościowe (z oprocentowaniem), **lokata** |
| Inwestycje | **obligacje skarbowe**, konto maklerskie, **robodoradca** |
| Emerytalne | **IKE, IKZE, PPK** (z limitem rocznych wpłat) |
| Zobowiązania | **kredyt / pożyczka**, **zakup na raty** (saldo ujemne = dług) |
| Własny rodzaj | **dowolny** — nazwa rodzaju, grupa i właściwości ustawiane ręcznie |

* **Przelewy między kontami** (`Ctrl+T` z każdego miejsca) — nie są ani wydatkiem, ani dochodem, więc nie zaburzają budżetu.
* **Lokaty i obligacje** — zakładane z dowolnego konta (np. z Revoluta), z oprocentowaniem, okresem i podatkiem Belki (19%). Postęp okresu i prognoza zysku netto; po terminie odsetki dopisują się automatycznie, a środki wracają na konto źródłowe albo lokata odnawia się z kapitalizacją. Można ją też zerwać (zwrot kapitału bez odsetek).
* **Inwestycje** — wpłaty/wypłaty, ręczna aktualizacja wyceny (zysk/strata), wpłaty zewnętrzne (np. pracodawca do PPK), dopisywanie odsetek.
* **Własny rodzaj konta** (Konta → `Ctrl+N` → *Własny rodzaj*) — zamiast gotowca: nazwa rodzaju (np. „Obligacje co miesiąc”), grupa (Codzienne / Oszczędności / Inwestycje / Emerytalne / Zobowiązania) i przełączniki: środki dostępne na co dzień, oprocentowanie, wycena ręczna (`W`), roczny limit wpłat. Np. obligacje kupowane co miesiąc: wycena ręczna + zlecenie stałe „Przelew” 100 zł.
* **Kredyty i raty** (Konta → `Ctrl+N` → *Zobowiązania*): kwota, liczba rat, oprocentowanie (raty 0% — puste), rata wyliczana sama (albo wpisana), najbliższa rata, konto spłaty i koperta rat. Raty księgują się same (także zaległe): **wydatek w kopercie** (budżet widzi ratę) + **spłata kapitału** na koncie kredytu (odsetki liczone od pozostałego długu); po spłacie spłata się kończy. `+` = nadpłata (kredyt kończy się szybciej), `K` = ile zostało do spłaty, `Ctrl+E` = zmiana raty / terminu. Raty widać w „Nadchodzących płatnościach”, a dług — w majątku („długi”). Kredyt gotówkowy może wpłynąć na wybrane konto (to nie dochód).
* **Korekta salda** (`K`) dla każdego konta — także oszczędnościowego, lokaty i inwestycji: wpisujesz rzeczywiste saldo z banku, a różnica zapisuje się w historii jako „Korekta salda (+/−)” (nie jest wydatkiem ani dochodem).
* **Majątek netto** z podziałem na grupy, środki dostępne i ulokowane.

### Oszczędzanie automatyczne
* **Auto-oszczędzanie procentowe** — X% każdego wpływu albo **X% każdego wydatku** z wybranego konta trafia na konto oszczędnościowe lub do celu (np. 10% wydatków: zakup za 200 zł → 20 zł na oszczędności).
* **Dopełnij do kwoty** — każdy wydatek dopełniany w górę do pełnych N zł, różnica odkładana (jak „zaokrąglenia” w Revolut; 23,40 zł przy 10 zł → 6,60 zł). Reguły działają też dla wpisów ze zleceń stałych.
* **Cele oszczędnościowe** z terminem — aplikacja liczy, ile odkładać miesięcznie, żeby zdążyć. Stan celu można skorygować (`K`) bez ruszania sald kont.
* **Zlecenia cykliczne**: wydatki, dochody, wpłaty na cel i przelewy (np. co miesiąc na IKE) — dzienne, tygodniowe, miesięczne, kwartalne, roczne. Zaległe terminy księgowane są wszystkie naraz.

### Analiza i raporty
* **Pulpit**: kafelki (majątek, do wydania, bilans, stopa oszczędności z wykresem 6 miesięcy), koperty, kalendarz, nadchodzące płatności, **Doradca** (wskazówki: poduszka finansowa, przekroczone koperty, kończące się lokaty, plan celów), cele i struktura majątku.
* **Kalendarz** — miesiąc z intensywnością wydatków, kwotami dni, zaplanowanymi zleceniami (•) i końcami lokat (◆); szczegóły wybranego dnia, nowa transakcja w danym dniu.
* **Raporty** — bilans, porównanie z poprzednim miesiącem, trend 6 miesięcy, TOP koperty i sklepy.
* **Drukowanie raportu miesięcznego** — raport HTML otwiera się w przeglądarce z oknem drukowania (można też zapisać jako PDF).

### Synchronizacja z telefonem (Dysk Google / OneDrive / inny folder)
Aplikacja na Androida — osobny projekt **[Matrix Finance Mobile](https://github.com/ArturKnopek/Matrix-Finance-Mobile)** (korzysta z tego samego silnika). Synchronizacja odbywa się przez plik we wspólnym folderze w chmurze — najlepiej **Dysk Google** (program „Dysk Google na komputer”), może być też OneDrive — bez własnego serwera:

* komputer zapisuje zaszyfrowaną migawkę danych `MatrixFinance.mfsync` (po zalogowaniu, co 2 minuty, gdy coś się zmieniło, i przy wyjściu; ręcznie `Ctrl+Y`),
* telefon wczytuje migawkę i odkłada swoje zmiany (wydatki, dochody, przelewy, wpłaty na cele, korekty sald i kopert) w pliku `*.mfops` w tym samym folderze,
* komputer dopisuje zmiany z telefonu — każdą tylko raz, nawet jeśli plik zapisano kilka razy — i zapisuje nową migawkę; telefon po jej wczytaniu ma znowu komplet danych,
* stały plik telefonu `telefon-XXXXXX.mfops` zostaje w folderze (aplikacja na Androida 1.5+ nadpisuje go sama po każdej zmianie — miejsce wybierane raz), a migawka jest nadpisywana w miejscu; inne pliki (np. „(1)” z Udostępnij) trafiają do podfolderu `przetworzone`,
* zmiana, której nie da się wykonać (np. cel usunięty na komputerze), jest odrzucana i telefon o tym informuje,
* oba pliki są szyfrowane hasłem synchronizacji (AES/Fernet, PBKDF2).

Konfiguracja: *Ustawienia (9) → Synchronizacja z telefonem → Ustaw synchronizację* → **wybór dysku przyciskiem: DYSK GOOGLE / ONEDRIVE** (wykryte foldery wpisują się same) albo **INNY FOLDER** (np. Dropbox, dysk sieciowy), hasło; pod folderem widać, na jakim dysku jest i co wybrać na telefonie, a niżej diagnostykę folderu (pliki telefonu, daty zmian, czy są nowe zmiany). Na telefonie z Androidem (aplikacja 1.8.1+): *Synchronizacja →* przycisk **tego samego dysku** (Dysk Google / OneDrive / Inne miejsce) — raz; potem wszystko dzieje się samo. OneDrive na Androidzie nie pozwala innym aplikacjom tworzyć plików, więc telefon tworzy swój plik raz przez *Udostępnij › OneDrive* i od razu go wskazuje (aplikacja prowadzi przez to sama).

### Stan początkowy (przy zakładaniu programu)
*Ustawienia → Stan początkowy*: **tryb stanów początkowych** — korekty sald (`K`), istniejące lokaty („lokata już założona — bez przelewu”) i trwające kredyty zapisują się **bez wpisów w historii** i bez wpływu na budżet (w nagłówku widać „⚑ STAN POCZĄTKOWY”). Przycisk *Ustaw salda kont i celów* — wszystkie salda i stany celów w jednym oknie.

### Dane i bezpieczeństwo
* **Eksport**: pełny JSON, pełny eksport **zaszyfrowany** hasłem (.mfx), transakcje CSV (Excel), kopia całej bazy (.matrix).
* **Import**: pełne dane z JSON/.mfx (zastępuje obecne), transakcje z CSV (dopisuje), kopia .matrix jako nowy użytkownik (ekran logowania).
* **Szyfrowanie danych na dysku** (Ustawienia → Bezpieczeństwo): baza przechowywana tylko jako plik zaszyfrowany (AES/Fernet, klucz z hasła PBKDF2); w trakcie pracy dane są wyłącznie w pamięci RAM i zapisywane co 2 minuty oraz przy wylogowaniu/wyjściu.
* **Logowanie z kluczem YubiKey (eksperymentalne)** — drugi składnik po haśle (HMAC-SHA1 challenge-response przez `ykman`), z kodem awaryjnym.
* Hasła: PBKDF2-SHA256.

### Wygląd
* **Motywy kolorów**: Matrix (zielony), Bursztyn (pomarańczowy), Cyber (cyjan), Fiolet, Karmazyn, Monochromatyczny — zmiana natychmiastowa w Ustawieniach.
* **Animacja „cyfrowego deszczu”** na ekranie powitalnym i logowania (można wyłączyć).
* Jeden, czytelny styl pasków postępu w całej aplikacji: `━━━━━━────  62%` (zielony → żółty → czerwony dla budżetu).
* Interfejs dopasowuje się do okna (od ok. 60×20 do bardzo szerokich ekranów): chowane menu, 1/2/3 kolumny na pulpicie, tabele same dobierają kolumny, stopka skraca etykiety.

## Instalacja i uruchomienie

### Windows — instalator (zalecane)

Pobierz **`MatrixFinance-Setup-<wersja>.exe`** z [najnowszego wydania (Releases)](https://github.com/ArturKnopek/Matrix-Finance-TUI/releases/latest) i uruchom go:

* instaluje program **razem z własnym Pythonem** — nie trzeba niczego doinstalowywać ani mieć uprawnień administratora,
* tworzy **skrót na pulpicie** i w menu Start (program, „Sprawdź instalację”, folder z danymi, deinstalator),
* dodaje wpis w *Ustawienia → Aplikacje* (odinstalowanie), aktualizacja = uruchomienie nowszego instalatora,
* dane (`%USERPROFILE%\.matrix_finance`) nie są ruszane przy aktualizacji; deinstalator pyta o nie osobno (domyślnie zostają),
* program otwiera się w **Windows Terminal** (jeśli jest — Windows 11 ma go domyślnie), w przeciwnym razie w zwykłej konsoli.

Instalator nie ma płatnego podpisu cyfrowego, więc Windows może pokazać „System Windows ochronił ten komputer” → *Więcej informacji* → *Uruchom mimo to*. Instalacja cicha: `MatrixFinance-Setup-<wersja>.exe /S`.

Budowanie instalatora (Linux lub Windows, potrzebny NSIS 3): `python installer/windows/build_installer.py` → `dist/`. Nowe wydanie z instalatorem: wypchnięcie tagu `vX.Y.Z` (GitHub Actions zbuduje, przetestuje na Windows i opublikuje). Python dla Windows pobierany jest z oficjalnego pakietu NuGet PSF i weryfikowany sumą SHA-256.

### Ze źródeł (Linux, macOS, Windows)

```bash
git clone https://github.com/ArturKnopek/Matrix-Finance-TUI.git
cd Matrix-Finance-TUI
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Test instalacji (na danych tymczasowych): `python main.py --selftest`.

Opcjonalnie (YubiKey): `pip install yubikey-manager` i przygotowanie klucza: `ykman otp chalresp --generate --touch 2`.

Dane: `~/.matrix_finance/` — zmienna `MATRIX_FINANCE_HOME` zmienia lokalizację (`auth.db`, `data/<id>.db` lub zaszyfrowane `data/<id>.db.enc`). Logi błędów: `~/.matrix_finance/matrix.log`. Eksporty i raporty: `~/Documents/Matrix_Finance/`.

## Skróty klawiszowe

| Klawisz | Działanie |
|---|---|
| `1` – `9` | zakładki: Pulpit, Transakcje, Koperty, Konta, Cele, Automaty, Kalendarz, Raporty, Ustawienia |
| `[` / `]` | poprzedni / następny miesiąc roboczy (z każdego miejsca) |
| `Ctrl+F` | szukaj wszędzie (transakcje ze wszystkich miesięcy, konta, koperty, cele, zlecenia) |
| `Ctrl+N` | nowy element w zakładce (na pulpicie: transakcja) |
| `Ctrl+T` | przelew między kontami |
| `Ctrl+E` / `Ctrl+D` | edytuj / usuń zaznaczone (w Kontach `Ctrl+D` zamyka konto lub zrywa lokatę) |
| `+` / `-` | wpłata / wypłata (Konta, Cele); w Kopertach `+` = wydatek z koperty |
| `W` / `A` / `O` | Konta: wycena lub odsetki / reguła auto-oszczędzania / wpłata zewnętrzna |
| `K` | korekta: saldo konta (Konta) · stan koperty (Koperty) · stan celu (Cele) |
| `M` | Koperty: przesuń środki do innej koperty |
| `P` | Koperty: plan miesiąca (budżety wszystkich kopert w oglądanym miesiącu) |
| `O` | Koperty: odłóż wolne środki i reszty z kopert na oszczędności (konto lub cel) |
| `Ctrl+P` | pauza / wznowienie zlecenia lub reguły |
| `Ctrl+R` | odśwież, zaksięguj zaległe zlecenia, rozlicz lokaty |
| `Ctrl+Y` | synchronizuj z telefonem (Dysk Google / OneDrive) |
| `P` / `G` / `C` | Raporty: drukuj / TXT / CSV |
| `Enter` | otwórz / edytuj; w formularzu: następne pole (w ostatnim — zapis) |
| `Ctrl+S` | zapisz formularz |
| `ESC` | zamknij okno · wróć do menu · wyczyść filtry |
| `F1` | pomoc · `F2` / `Ctrl+B` pokaż/ukryj menu |
| `Ctrl+L` / `Ctrl+Q` | wyloguj / wyjście |

**Daty** w formularzach: puste = dziś, `wczoraj`, `12`, `12.05`, `12.05.2026`, `2026-05-12`.
**Kwoty**: `12,50`, `1 200`, działania `12.5+3*2`.

## Struktura projektu

```
src/finance/   silnik: storage (baza, schemat), ledger (transakcje, przelewy), envelopes (koperty),
               accounts (konta, lokaty, inwestycje), goals (cele), recurring (zlecenia),
               autosave (auto-oszczędzanie), analytics (doradca, kalendarz, wyszukiwanie),
               data_io (eksport/import/druk), sync (synchronizacja z telefonem przez Dysk Google / OneDrive)
src/core/      auth (hasła), vault (szyfrowanie na dysku), yubikey (2FA)
src/ui/        theme (motywy), widgets (paski, kalendarz, animacja), smart_table, dialogs, forms
src/views/     zakładki aplikacji
src/screens/   powitanie, logowanie, ekran główny, okna systemowe
src/selftest.py  test instalacji (python main.py --selftest)
installer/windows/  instalator Windows (NSIS): skrypt budujący, uruchamiacz, ikona, instrukcja
```

## Testy

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Test spójności (`tests/test_consistency.py`) wykonuje setki losowych operacji i po każdej przelicza wszystko od zera z surowych tabel: salda = suma wpisów, cele, majątek, przelewy (zawsze dwie nogi), koperty, plan, odłożone i do rozdysponowania; sprawdza też, że odrzucona operacja nic nie zmienia, a eksport/import, archiwizacja i synchronizacja z telefonem nie zmieniają wartości. Testy obejmują silnik (salda, przelewy, lokaty z podatkiem, koperty z przenoszeniem, auto-oszczędzanie, eksport/import), bezpieczeństwo (szyfrowanie, YubiKey z atrapą klucza) oraz interfejs uruchamiany bez terminala w kilku rozmiarach okna.

## Migracja ze starej bazy `budget.db`

```bash
python -m src.migrate --old-db sciezka/do/budget.db --user TwojLogin
```

## Licencja

Projekt udostępniany na licencji MIT.
