# Gmail Wizard - Instrukcja Obsługi

Ten dokument opisuje, jak prawidłowo uruchamiać i konfigurować skrypt `gmail_wizard.py` do automatycznego sortowania nieprzeczytanych wiadomości w Gmailu z wykorzystaniem AI (Gemini).

## 🚀 Jak uruchomić skrypt

Aby uruchomić skrypt, otwórz terminal (np. PowerShell lub Wiersz polecenia), przejdź do folderu ze skryptem i użyj wirtualnego środowiska Pythona.

### Krok 1: Otwórz terminal w folderze projektu
Otwórz terminal w ścieżce:
```powershell
cd C:\Users\glich\GMAIL_WIZ
```

### Krok 2: Uruchom skrypt
Skrypt musi zostać uruchomiony za pomocą interpretera Pythona z wirtualnego środowiska, w którym zainstalowano wszystkie niezbędne biblioteki.

Wpisz poniższą komendę i zatwierdź Enterem:
```powershell
.\venv\Scripts\python.exe gmail_wizard.py
```

Skrypt automatycznie odczyta konfigurację z pliku `.env`, połączy się z Twoim kontem Gmail, pobierze nieprzeczytane wiadomości i rozpocznie ich kategoryzację.

---

## ⚙️ Konfiguracja (Plik `.env`)

Sposób działania skryptu możesz modyfikować, edytując plik `.env` znajdujący się w tym folderze.

*   `DRY_RUN=True`  - **Tryb testowy**. Skrypt analizuje postępy i **tylko wypisuje** w terminalu, co by zrobił. Nie wprowadza żadnych zmian na koncie Gmail.
*   `DRY_RUN=False` - **Tryb produkcyjny**. Skrypt **będzie archiwizował i etykietował** Twoje wiadomości w Gmailu.

*Zmiana tej wartości wymaga ponownego uruchomienia skryptu według instrukcji powyżej.*

---

## 🛡️ Lista zaufanych nadawców (Whitelist)

Jeśli są adresy email, których skrypt **nigdy** nie powinien dotykać (zmieniać etykiet, archiwizować), możesz je dodać do białej listy wewnątrz kodu.

Otwórz plik `gmail_wizard.py` w edytorze tekstu i znajdź sekcję `WHITELIST_SENDERS` (około linii 30), a następnie dopisz wybrane adresy:

```python
WHITELIST_SENDERS = {
    "boss@example.com",
    "wazne_powiadomienia@mojadomena.pl",
    # Dodaj kolejne adresy tutaj...
}
```

---

## 🤖 Automatyzacja (Harmonogram zadań)

Jeśli chcesz, aby skrypt uruchamiał się samoczynnie (np. codziennie o 18:00):
1. Otwórz "Harmonogram zadań" (Task Scheduler) w systemie Windows.
2. Utwórz nowe zadanie podstawowe.
3. W zakładce "Akcja" wybierz "Uruchom program".
4. W polu "Program/skrypt" podaj: `C:\Users\glich\GMAIL_WIZ\venv\Scripts\python.exe`
5. W polu "Dodaj argumenty" podaj: `C:\Users\glich\GMAIL_WIZ\gmail_wizard.py`
6. W polu "Rozpocznij w" podaj: `C:\Users\glich\GMAIL_WIZ`
