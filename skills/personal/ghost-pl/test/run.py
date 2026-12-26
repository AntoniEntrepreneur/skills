#!/usr/bin/env python3
"""Tests for ghost-pl's tells.py, driven through its command line.

The shared part is tested in ghost's test/run.py, which also fails when the two
copies of tells.py differ. This covers the Polish patterns.
"""

import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / "tells.py"

failures = []


def check(name, condition, detail=""):
    if condition:
        print(f"ok   {name}")
    else:
        failures.append(name)
        print(f"FAIL {name}\n     {detail}")


def run(*args, stdin=None, env=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})},
    )


def scan(text, *args, env=None):
    return run(*args, "-", stdin=text, env=env)


def names(result):
    """The tell names in the report."""
    return set(re.findall(r"^[^\n]*?:\d+: (.+?) \(S[123]\): ", result.stdout, re.M))


def diacritics():
    text = "Zażółć gęślą jaźń.\n\nŚwietny, przełomowy pomysł.\n"
    expected = '<stdin>:3: Napompowane przymiotniki (S3): "przełomowy"'
    result = scan(text)
    check("a word with diacritics is found and quoted", expected in result.stdout, result.stdout + result.stderr)
    result = scan(unicodedata.normalize("NFD", text))
    check("decomposed diacritics are found too", expected in result.stdout, result.stdout)
    result = scan(text, env={"LANG": "C", "LC_ALL": "C", "PYTHONUTF8": "0"})
    check("the locale does not matter", expected in result.stdout, result.stdout + result.stderr)
    result = scan("PRZEŁOMOWY.\n")
    check("capitals with diacritics are found", result.returncode == 1, result.stdout)
    result = scan("Kupił łóżko w Łodzi.\n")
    check("plain Polish prose exits 0", result.returncode == 0, result.stdout)


# tell -> (texts that match, near misses)
CASES = {
    "Napompowane przymiotniki": (["To kluczowe.", "Strategiczny plan."], ["Klucz leży na stole."]),
    "„Odgrywa kluczową rolę”, „stanowi kluczowy element”": (
        ["Sen odgrywa ważną rolę.", "To stanowi kluczowy element planu."],
        ["Odgrywał rolę Hamleta.", "Drewno stanowi opał."],
    ),
    "Odchrząkiwanie na początku": (["Warto zauważyć, że pada."], ["Warto tam pojechać."]),
    "„W dzisiejszych czasach” i krewni": (["W dzisiejszym dynamicznym świecie nic."], ["W dzisiejszym meczu padł gol."]),
    "Urzędniczy rejestr": (
        ["W celu sprawdzenia piszę.", "Niniejszy dokument.", "Celem poprawienia wyniku.", "Dokonał zakupu.",
         "Posiadamy i posiada możliwość."],
        ["Jego celem jest Kraków.", "Celujemy w maj.", "Dokończył zakupy."],
    ),
    "Kalki z angielskiego": (
        ["Chcemy adresować ten problem.", "Dedykowany zespół.", "W oparciu o dane. Po pierwsze, po drugie."],
        ["Trzeba zaadresować kopertę.", "W oparciu o dane."],
    ),
    "„Oraz” zamiast „i”": (["Ala oraz Ola."], ["Orazio i Ola."]),
    "„Dzięki temu...” na początku zdania": (["Dzięki temu wygraliśmy."], ["Wygraliśmy dzięki temu."]),
    "Wzmacniacze-wypełniacze": (["Niezwykle miło.", "Konkretne efekty."], ["Konkret był jeden."]),
    "Ogólne rzeczowniki": (["Nowe procesy i obszary."], ["Ten proces trwa."]),
    "Otwieracze modeli": (
        ["Wyobraź sobie las. Oto on."],
        ["Wyobraź sobie las.", "Był tu, a oto i ona. Mówi: wyobraź sobie."],
    ),
    "Paralelizm przeczący": (
        ["Nie tylko tani, ale i szybki.", "To nie błąd, to funkcja.", "To coś więcej niż praca."],
        ["Nie tylko on.", "To nie działa."],
    ),
    "Zanegowana wyliczanka": (["Nie raport. Nie dashboard. System."], ["Nie raport. Mail."]),
    "Zrównoważone pary": (
        ["Z jednej strony tanio. Z drugiej strony wolno.", "Zarówno Ala, jak i Ola.", "Wszystko od kuchni po garaż."],
        ["Z jednej strony stołu.", "Od rana po mieście chodzi pies."],
    ),
    "Uogólniająca synteza": (["To wpisuje się w trend."], ["Wpisał się do księgi."]),
    "Rzeczowniki odczasownikowe": (["Przeprowadzenie analizy trwało."], ["Przeprowadziliśmy analizę."]),
    "Łańcuchy dopełniaczy": (["Brak możliwości uruchomienia auta."], ["Możliwości są duże."]),
    "Ciężkie imiesłowy": (["Biorąc pod uwagę koszt."], ["Biorą pod uwagę koszt."]),
    "Mgła bezosobowa": (
        ["Zadanie zostało wykonane.", "Dokonano zmian.", "Należy czekać."],
        ["Dom należy do Ewy.", "Został w domu."],
    ),
    "Ujawnienie po dwukropku": (["Największa zmiana: system się uczy.", "Efekt: cisza."], ["Lista zmian: dwie."]),
    "Fałszywa głębia": (["Prawdziwy problem polega na tym."], ["Problem jest prawdziwy."]),
    "Metakomentarz": (["Jak widać, działa.", "Innymi słowy, nie."], ["Nie widać jak."]),
    "Mglista atrybucja": (["Eksperci twierdzą, że tak."], ["Dwóch ekspertów z AGH twierdzi inaczej."]),
    "Puste asekuracje": (["To zależy od wielu czynników."], ["To zależy od pogody."]),
    "Wyliczanie „po pierwsze, po drugie”": (
        ["Po pierwsze koszt, po drugie czas."],
        ["Po pierwsze koszt.", "Po pierwszym dniu i po drugim."],
    ),
    "Szablonowe zakończenia": (["Podsumowując, było dobrze."], ["Trwa podsumowanie roku."]),
    "Formuła „wyzwania i perspektywy”": (
        ["Mimo sukcesów firma stoi przed wieloma wyzwaniami."],
        ["Mimo deszczu firma stoi."],
    ),
    "Resztki czatu": (["Mam nadzieję, że to pomoże!"], ["Mam nadzieję, że przyjedziesz."]),
    "Sprawozdanie z procedury": (["Poprawiono tekst."], ["Poprawiono drogę."]),
    "Myślnik bez spacji": (
        ["Kot\u2014pies.", "Kot\u2013 pies.", "Kot \u2013pies."],
        ["Kot \u2013 pies.", "Lata 2005\u20132008.", "\u2013 Tak \u2013 odparł."],
    ),
    "Za dużo myślników": (["A \u2013 b \u2013 c \u2013 d."], ["A \u2013 b \u2013 c."]),
    "Monotonia przecinków i kropek": (
        ["Wstał. Zjadł. Wyszedł. Wrócił. Umył się. Zasnął."],
        ["Wstał. Zjadł: jajko. Wyszedł. Wrócił. Umył się. Zasnął."],
    ),
    "Cudzysłów angielski": (
        ["Film \"Rejs\" trwa.", "Film \u201cRejs\u201d trwa."],
        ["Film \u201eRejs\u201d trwa.", "Film \u201eRejs\u201c i \u201eMiś\u201c."],
    ),
    "Kropka w cudzysłowie": (["Napisał \u201enie.\u201d"], ["Napisał \u201enie\u201d."]),
    "Wielkie Litery W Nagłówkach": (
        ["## Jak Budować Silny Zespół\n## Nasze Główne Wartości"],
        ["## Jak budować silny zespół\n## Praca w Nowym Sączu"],
    ),
    "Przecinek seryjny": (
        ["Jabłka, gruszki, i śliwki. Koty, psy, lub myszy."],
        ["Jabłka, gruszki i śliwki. Koty, psy lub myszy.", "Jabłka, gruszki, i śliwki."],
    ),
    "Listy z pogrubioną etykietą": (["- **Termin:** maj."], ["- **Nigdy** tego nie rób."]),
    "Markdown tam, gdzie się nie renderuje": (["To **ważne**."], ["2 ** 8 to 256."]),
    "Nadmiar pogrubień i emoji": (["To jest **bardzo ważne** dzisiaj.", "- \U0001F680 Start"], ["**Uwaga.** Gorące."]),
    "Nadmiar struktury": (["## Raz\n\nKrótko.\n\n## Dwa\n\nTeż."], ["## Raz\n\nKrótko."]),
    "Akronim w nawiasie przy każdej nazwie": (
        ["Unia Europejska (UE) i Narodowy Bank Polski (NBP)."],
        ["Unia Europejska (UE) rośnie."],
    ),
    "Pozostałości szablonu": (
        ["Pozdrawiam, [Twoje imię]", "Termin: 2025-xx-xx.", "Pisz na a@example.com dziś."],
        ["Było to [data?].", "Zobacz [stronę](https://example.com/a)."],
    ),
}


def patterns():
    listed = run("--list").stdout.splitlines()
    text = (SKILL / "TELLS.md").read_text(encoding="utf-8")
    marked = re.findall(r"^- \*\*(.+?)\*\* \(S[123], skrypt[,)]", text, re.M)
    check(
        "TELLS.md marks exactly the tells the script looks for",
        sorted(listed) == sorted(marked) and listed,
        f"only in script: {set(listed) - set(marked)}; only in TELLS.md: {set(marked) - set(listed)}",
    )
    check(
        "every tell has a case",
        set(listed) == set(CASES),
        f"no case: {set(listed) - set(CASES)}; no tell: {set(CASES) - set(listed)}",
    )
    for tell, (hits, misses) in CASES.items():
        flags = ["--plain"] if tell == "Markdown tam, gdzie się nie renderuje" else []
        for text in hits:
            result = scan(text + "\n", *flags)
            check(f"{tell}: matches {text!r}", tell in names(result), result.stdout + result.stderr)
        for text in misses:
            result = scan(text + "\n", *flags)
            check(f"{tell}: passes {text!r}", tell not in names(result), result.stdout + result.stderr)


diacritics()
patterns()
if failures:
    print(f"\n{len(failures)} failed")
    sys.exit(1)
print("\nall passed")
