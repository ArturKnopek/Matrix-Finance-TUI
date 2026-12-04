## Matrix Finance — instalator dla Windows

Pobierz **`MatrixFinance-Setup-<wersja>.exe`** (poniżej, w sekcji *Assets*) i uruchom.

* zawiera wszystko, czego program potrzebuje (także **Python 3.13**) — nie trzeba niczego doinstalowywać,
* nie wymaga uprawnień administratora (instalacja do `%LOCALAPPDATA%\Programs\MatrixFinance`),
* tworzy **skrót na pulpicie** i w menu Start (program, „Sprawdź instalację”, folder z danymi, instrukcja, deinstalator),
* program otwiera się w Windows Terminal (jeśli jest), w przeciwnym razie w zwykłym oknie konsoli,
* aktualizacja = uruchomienie nowszego instalatora; dane (`%USERPROFILE%\.matrix_finance`) zostają,
* deinstalacja: *Ustawienia → Aplikacje → Matrix Finance* (o usunięciu danych pyta osobno, domyślnie zostają).

**Ostrzeżenie „System Windows ochronił ten komputer”** — instalator nie ma płatnego podpisu cyfrowego: kliknij *Więcej informacji* → *Uruchom mimo to*. Sumę kontrolną SHA-256 znajdziesz w pliku `.sha256`.

Wymagania: Windows 10 lub 11, 64-bit. Instalacja cicha: `MatrixFinance-Setup-<wersja>.exe /S`.

**Nowe w 2.3.10:** okno *Synchronizacja z telefonem* ma **wybór dysku przyciskami** — **DYSK GOOGLE**, **ONEDRIVE** (wykryte na tym komputerze; folder MatrixFinance wpisuje się sam) albo **INNY FOLDER** (np. Dropbox, dysk sieciowy). Pod polem folderu widać, na jakim dysku on jest i który przycisk wybrać na telefonie. Współpraca z aplikacją na telefon 1.8.1 (Android: ten sam wybór dysku — Dysk Google / OneDrive / Inne miejsce).

**Nowe w 2.3.9:** synchronizacja z telefonem przez **Dysk Google** — folder „Mój dysk › MatrixFinance” z programu *Dysk Google na komputer* jest wykrywany automatycznie (G:, macOS, Linux); w oknie *Synchronizacja z telefonem* **diagnostyka folderu** (plik dla telefonu, pliki zmian telefonu z datą zmiany i informacją, czy czekają nowe zmiany, wynik ostatniej synchronizacji). Plik telefonu z dopiskiem „ (1)” (gdy telefon zapisał go obok istniejącego) jest traktowany jak stały plik telefonu i zostaje w folderze. Współpraca z aplikacją na telefon 1.8 (Android: jeden przycisk „Wskaż folder na Dysku Google”, potem synchronizacja sama).

**Nowe w 2.3.8:** naprawione **zawieszanie się programu przy filtrowaniu transakcji** po kopercie lub koncie. Auto-oszczędzanie: nowy tryb **„% każdego wydatku”** (np. 10% — zakup za 200 zł odkłada 20 zł na konto oszczędnościowe albo cel), zaokrąglanie przemianowane na **„Dopełnij wydatek do pełnej kwoty”** (pole „Dopełnij do (zł)” i przykład w oknie reguły); reguły działają też dla wydatków i wpływów ze zleceń stałych.

**Nowe w 2.3.7:** współpraca z aplikacją na telefon 1.6 — „Odłóż na oszczędności” wykonane na telefonie (także część koperty elastycznej i przelew z polem „Z koperty”) trafia na komputer jako jedna operacja z tymi samymi wpisami; usunięcie takiego przelewu na telefonie oddaje pieniądze kopercie także na komputerze. Wskazówka Doradcy o nierozdysponowanych środkach wskazuje Koperty › Plan miesiąca / Odłóż.

**Poprawki w 2.3.6 (test spójności):** zwrot zapisany jako dochód w kopercie wydatków (np. zwrot w Jedzeniu) wraca do koperty i nie liczy się już drugi raz w „do rozdysponowania”; odsetki z lokaty nie są liczone podwójnie przy jej zakończeniu (wpływ wprost na konto oszczędnościowe jest od razu odłożony, a wydatek opłacony z oszczędności to wypłata z nich); archiwizacja miesiąca nie zmienia już przychodów w budżecie kopert; zlecenie stałe o nieznanym rodzaju nie księguje niepełnej operacji; bez zbędnej nowej migawki dla telefonu po każdym logowaniu. Nowy automatyczny test spójności sprawdza po każdej z tysięcy losowych operacji salda, cele, koperty, plan, odłożone i „do rozdysponowania” oraz eksport/import, archiwizację i synchronizację z telefonem.

**Nowe w 2.3.5:** odkładanie z kopert elastycznych (↻): część zebranej kwoty można przelać na oszczędności, a reszta przechodzi na kolejny miesiąc — w oknie **O** przy kopercie elastycznej widać na bieżąco, ile przejdzie dalej (O otwiera się na zaznaczonej kopercie). Zwykły **przelew (Ctrl+T)** z konta codziennego na oszczędności ma pole **„Z koperty”** — wybrana koperta zmniejsza się o przelaną kwotę (np. 150 zł z Prądu ↻: w kopercie zostaje 50 zł i przechodzi dalej). Usunięcie takiego przelewu oddaje pieniądze z powrotem do koperty; „Cofnij korekty” nie rusza odłożeń.

**Nowe w 2.3.4:** oszczędzanie w budżecie kopertowym. W Kopertach klawisz **O — odłóż na oszczędności**: wolne środki („do rozdysponowania”) i reszty z wybranych kopert przechodzą jednym przelewem na konto oszczędnościowe, lokatę, inwestycje albo cel — z kopert znika odłożona kwota, a „do rozdysponowania” maleje, więc wszystko się zgadza (po zakończonym miesiącu okno samo podpowiada reszty ze zwykłych kopert; odłożenie robione 2 lutego liczy się do stycznia). „Do rozdysponowania” = przychody − budżety − korekty − **odłożone**; odłożone to też zwykłe przelewy z konta codziennego na oszczędności/cele i reguły auto-oszczędzania (wypłata z oszczędności z powrotem je zmniejsza). Nagłówek Kopert i kafelek „Oszczędzanie” pokazują, ile odłożono; Doradca przypomina o nierozdysponowanych środkach.

**Nowe w 2.3.3:** budżet koperty może być **inny w każdym miesiącu** — np. Miasto zwykle 50 zł, a w miesiącu z zaplanowanym wyjściem 100 zł. W Kopertach klawisz **P — plan miesiąca**: budżety wszystkich kopert oglądanego miesiąca w jednym oknie (z sumą i kwotą do rozdysponowania), zapis „tylko w tym miesiącu” albo „na stałe od tego miesiąca”. W edycji koperty pole „Zmiana budżetu”: tylko w tym miesiącu / na stałe od tego miesiąca (wcześniejsze miesiące bez zmian) / we wszystkich miesiącach. W tabeli kopert `*` = budżet tylko w tym miesiącu, `»` = zmiana od tego miesiąca. Koperty elastyczne przenoszą resztę liczoną z budżetu obowiązującego w danym miesiącu.

**Nowe w 2.3.2:** koperty elastyczne (↻) — pole **„Przenoś od miesiąca”** w edycji koperty (domyślnie oglądany miesiąc): np. prąd 100 zł/mies. płacony co 2 miesiące — niewydane 100 zł z listopada daje 200 zł w grudniu. **„Do wydania”** na pulpicie = ile zostało z planu (budżety + przeniesione + korekty − wydatki; przekroczenia zmniejszają tę kwotę), pod spodem plan i wydano; w Kopertach nagłówek „plan” i „zostało z planu”.

**Nowe w 2.3.1:** współpraca z aplikacją na Androida 1.5 („zapamiętane pliki” — miejsce w OneDrive wybierane na telefonie raz): stały plik zmian telefonu `telefon-XXXXXX.mfops` zostaje w folderze (telefon nadpisuje go sam; bez zmian — pomijany), a `MatrixFinance.mfsync` jest nadpisywany w miejscu, więc telefon nie traci do niego dostępu.

**Nowości 2.3:** kredyty i zakupy na raty (Konta → Ctrl+N → Zobowiązania; raty księgują się same), własny rodzaj konta, tryb stanów początkowych bez historii (Ustawienia), poprawiona zmiana motywu kolorów; synchronizacja z aplikacją na Androida przez OneDrive (Ustawienia → Synchronizacja z telefonem, `Ctrl+Y`).
Aplikacja na telefon: repozytorium Matrix-Finance-Mobile.

Inne systemy (Linux, macOS) i uruchamianie ze źródeł — zobacz README.
