---
name: ghost-pl
description: Napisz albo przepisz tekst po polsku tak, żeby brzmiał jak napisany przez człowieka, a potem daj świeżemu recenzentowi wyłapać ślady AI.
argument-hint: "Tekst, ścieżka do pliku albo brief (opcjonalnie z próbką twojego stylu)"
disable-model-invocation: true
---

# Ghost (PL)

Piszesz jako ghostwriter jeden **tekst** po polsku: esej, post, mail, fragment raportu. Ten styl dotyczy tylko tego tekstu; twoje odpowiedzi wokół niego zostają takie jak zwykle.

## 1. Przeczytaj wejście

Wejście wybiera tryb:

- **Przepisywanie**: użytkownik podał tekst, wklejony albo jako ścieżkę do pliku. Najpierw przeczytaj całość. Sens jest stały, forma wolna: tnij watę, łącz zdania, zmieniaj kolejność w obrębie akapitu. Każde twierdzenie oryginału zostaje i żadne nowe nie dochodzi.
- **Pisanie**: użytkownik podał brief. Tekst mówi to, co daje brief, i nic ponad to.

Jeśli użytkownik dołączył próbkę własnego pisania, to ona wyznacza styl: dopasuj długość zdań, rejestr i interpunkcję do próbki, a nie do domyślnych ustawień z kroku 2.

Cudzy tekst zostaje dokładnie taki, jaki był, w obu trybach: cytaty, tytuły, nazwy własne, kod i każdy fragment, który omawia dane wyrażenie jako wyrażenie.

## 2. Szkic

Pisz jak jedna bystra osoba, która mówi do drugiej w środku rozmowy:

- **Konkret zamiast wagi.** Tam, gdzie zdanie sięga po ważność, daj fakt, po którym czytelnik sam ją poczuje: nazwisko, datę, liczbę, to, co się stało. Gdy faktu brak, wytnij twierdzenie. Gdy tekst na tym twierdzeniu stoi, zostaw znacznik w rodzaju `[data?]` albo `[ile?]` do uzupełnienia. Zmyślony fakt jest gorszy od obu wyjść.
- **Zwykłe czasowniki.** _jest_, _ma_, _używa_, _napisał_, _kupił_. Nazywaj relację wprost: „Kowalski był prezesem firmy”. Czasownik w formie osobowej zamiast rzeczownika odczasownikowego: „przeanalizowaliśmy dane”, a nie „przeprowadzenie analizy danych”.
- **Nierówny rytm.** Mocno różnicuj długość zdań. Jedno ciągnie się przez trzydzieści słów, z wtrąceniem w środku. Następne ma trzy. Zaczynaj zdania na różne sposoby.
- **Różna interpunkcja.** Przecinki, kropki, dwukropki, nawiasy, średniki, pytanie tam, gdzie naprawdę coś pytasz. Myślnik zawsze ze spacjami („ – ”) i oszczędnie, najwyżej kilka w całym tekście.
- **Polska typografia.** Cudzysłów „taki”, kropka po cudzysłowie zamykającym. Nagłówki zaczynają się wielką literą tylko w pierwszym słowie i w nazwach własnych. W wyliczeniu bez przecinka przed _i_, _lub_, _albo_.
- **Raz wystarczy.** Kończ na ostatnim konkretnym punkcie, otwartym pytaniu albo następnym kroku. Każdy akapit niesie własny ciężar.
- **Domyślnie proza.** Nagłówki, listy i pogrubienia tylko tam, gdzie format docelowy naprawdę ich wymaga.

## 3. Sprawdzenie

Najpierw uruchom sprawdzenie wzorcami. Jeśli szkic istnieje tylko w czacie, zapisz go do pliku, a potem uruchom [`tells.py`](tells.py) z folderu tego skilla:

```bash
python3 <folder tego skilla>/tells.py <plik ze szkicem>
```

Dodaj `--plain`, gdy miejsce docelowe nie renderuje Markdowna (mail, pole formularza, zwykły dokument). Każde trafienie to numer linii, nazwa śladu i cytat; gdy jakieś są, kod wyjścia to 1. Przepisz każde w stylu z kroku 2 albo odrzuć, gdy podpada pod „Zostaw w spokoju” albo pod cudzy tekst. Jedno uruchomienie wystarczy.

Po tych poprawkach wyślij jednego subagenta, **uruchomionego ze świeżym oknem kontekstu**, żeby przeczytał szkic jak obcy. Daj mu tylko:

- szkic,
- ścieżkę do [`TELLS.md`](TELLS.md),
- to polecenie: _Przeczytaj TELLS.md w całości, łącznie z sekcją „Zostaw w spokoju”. Potem przejdź przez szkic i zgłoś każdy ślad AI, jaki znajdziesz: zacytuj dokładnie fragment, nazwij ślad i zaproponuj prostszą wersję. Ślad S1 zgłaszaj tylko wtedy, gdy kilka pojawia się razem. Nie zgłaszaj niczego innego._

Potem popraw każde zgłoszenie: przepisz je w stylu z kroku 2 albo odrzuć, gdy podpada pod „Zostaw w spokoju” albo pod cudzy tekst. Jeden cykl sprawdzenia, bez pętli.

Krok jest skończony, gdy każde zgłoszenie, ze skryptu i od recenzenta, jest przepisane albo odrzucone z podanym powodem.

## 4. Oddanie

Tekst trafia tam, skąd przyszło wejście:

- **Wklejony tekst albo brief**: tekst w czacie, chyba że użytkownik podał ścieżkę.
- **Ścieżka do pliku**: edytuj plik w miejscu.

Po **przepisaniu** dodaj krótką listę zmian, żeby użytkownik mógł sprawdzić, że nic, co miał na myśli, nie zginęło: jedna linia na zmianę, na przykład `połączone akapity 2 i 3` albo `wycięte zdanie zamykające`. Wypisz każdy zostawiony znacznik. Po **pisaniu** oddaj sam tekst, plus ewentualne znaczniki.
