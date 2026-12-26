"""The Polish tells `tells.py` looks for. Names match TELLS.md."""

# The start of a sentence: of a paragraph or list item, or after a full stop.
START = r"(?:^|(?<=[.!?\u2026] ))"


def words(*alternatives):
    return r"\b(?:" + "|".join(alternatives) + r")\b"


def tell(name, strength, *match, **options):
    return {"name": name, "strength": strength, "match": list(match), **options}


TELLS = [
    tell(
        "Napompowane przymiotniki",
        "S3",
        words(
            r"kluczow\w+", r"istotn\w+", r"znacząc\w+", r"fundamentaln\w+", r"strategiczn\w+",
            r"kompleksow\w+", r"przełomow\w+", r"unikaln\w+", r"niezwykle ważn\w+",
            r"wielowymiarow\w+", r"holistyczn\w+", r"innowacyjn\w+",
        ),
    ),
    tell(
        "„Odgrywa kluczową rolę”, „stanowi kluczowy element”",
        "S3",
        r"\bodgr(?:yw|a)\w*(?: \w+)? (?:kluczow|istotn|ważn|znacząc|zasadnicz)\w+ rol\w+",
        r"\bstanowi\w*(?: \w+)? (?:kluczow|istotn|ważn|nieodłączn|integraln)\w+ (?:element|częś)\w*",
    ),
    tell(
        "Odchrząkiwanie na początku",
        "S3",
        words(
            "warto zauważyć", "warto podkreślić", "należy podkreślić", "należy pamiętać",
            "trzeba zaznaczyć", "co istotne", "ważne jest, (?:aby|żeby|by)", "nie sposób nie wspomnieć",
        ),
    ),
    tell(
        "„W dzisiejszych czasach” i krewni",
        "S2",
        words(
            "w dzisiejszych czasach", r"w dzisiejszym (?:\w+ )?świecie",
            "w dynamicznie zmieniającym się świecie", "w obecnych realiach", "w dobie cyfryzacji",
            "w erze sztucznej inteligencji",
        ),
    ),
    tell(
        "Urzędniczy rejestr",
        "S2",
        words(
            r"niniejsz\w+", r"celem (?=\w+(?:nia|cia)\b)\w+", "w celu", "w ramach", "w zakresie",
            "w przypadku", "z uwagi na", "na skutek", "w związku z powyższym",
            r"dokon(?:a|ać|uje|ują|ujemy|ał\w*|amy|ają)",
            r"(?:realiz\w+|podejm\w+|podjąć|podję\w+) działa\w+",
            r"ule(?:c|ga|gać|gł\w*|gnie) (?:znacznej |dalszej )?(?:poprawie|pogorszeniu|zmianie|zniszczeniu|wydłużeniu)",
            r"posiada\w* możliwość", "w dniu dzisiejszym",
            r"w miesiącu (?:styczniu|lutym|marcu|kwietniu|maju|czerwcu|lipcu|sierpniu|wrześniu|"
            r"październiku|listopadzie|grudniu)",
        ),
    ),
    tell(
        "Kalki z angielskiego",
        "S2",
        words(
            r"(?:za)?adres(?:ować|uje|ujemy|ują|ował\w*) (?:\w+ )?(?:problem|wyzwani|kwesti|potrzeb)\w*",
            r"dedykowan\w+", r"dostarcz\w* (?:\w+ )?wartoś\w+", "na końcu dnia",
        ),
    ),
    tell("Kalki z angielskiego", "S1", words("w oparciu o")),
    tell("„Oraz” zamiast „i”", "S2", words("oraz")),
    tell("„Dzięki temu...” na początku zdania", "S2", START + r"Dzięki temu\b"),
    tell(
        "Wzmacniacze-wypełniacze",
        "S2",
        words(r"niezwykl\w+", r"konkretn\w+", r"realn\w+", r"fascynując\w+", r"wyjątkow\w+"),
    ),
    tell(
        "Ogólne rzeczowniki",
        "S2",
        words(
            r"interesariusz\w*", "rozwiązania(?:mi|ch)?", "rozwiązań", "procesy", "procesów",
            "procesa(?:mi|ch)", "wyzwania(?:mi|ch)?", "wyzwań", "obszary", "obszarów",
            "obszara(?:mi|ch)", "aspekty", "aspektów", "aspekta(?:mi|ch)",
        ),
    ),
    tell(
        "Otwieracze modeli",
        "S1",
        START + r"(?:Niezależnie od tego, czy|Wyobraź sobie|Oto\b|Zacznij od\b|Jako [\w-]+,|"
        r"W tym artykule dowiesz się)",
    ),
    tell(
        "Paralelizm przeczący",
        "S3",
        r"\bnie tylko\b[^.!?]{1,80}?\b(?:ale|lecz)\b",
        r"\bto nie [^.!?;]{1,60}?, (?:to|lecz|tylko)\b",
        r"\bto coś więcej niż\b",
    ),
    tell(
        "Zanegowana wyliczanka",
        "S2",
        r"\bNie(?: [\w-]+){1,2}\. Nie(?: [\w-]+){1,2}\.",
        case=True,
    ),
    tell(
        "Zrównoważone pary",
        "S2",
        r"\bz jednej strony\b.{1,200}?\bz drugiej(?: strony)?\b",
        r"\bzarówno\b[^.!?]{1,80}?\bjak i\b",
        r"\bod [^\W\d]+ po [^\W\d]+(?=[.,;:!?]|$)",
    ),
    tell(
        "Uogólniająca synteza",
        "S2",
        words(
            "wpisuje się w", "pokazuje, jak ważn\\w+", "odzwierciedla potrzebę",
            "(?:jest )?przykładem tego, jak",
        ),
    ),
    tell(
        "Rzeczowniki odczasownikowe",
        "S2",
        words(
            r"(?:wdrożeni(?:e|a|u|em)|realizacj(?:a|i|ę|ą)|przeprowadzeni(?:e|a|u|em)|"
            r"podjęci(?:e|a|u|em)|zwiększeni(?:e|a|u|em)|zapewnieni(?:e|a|u|em)) \w+",
        ),
    ),
    tell(
        "Łańcuchy dopełniaczy",
        "S2",
        r"\b\w+(?:ości|enia|ania|cia|cji) \w+(?:ości|enia|ania|cia|cji)\b",
    ),
    tell(
        "Ciężkie imiesłowy",
        "S2",
        words(
            "mając na uwadze", "biorąc pod uwagę", "uwzględniając", r"dotycząc\w+", r"obejmując\w+",
            r"stanowiąc\w+", r"umożliwiając\w+", r"pozwalając\w+",
        ),
    ),
    tell(
        "Mgła bezosobowa",
        "S2",
        words(
            r"zosta(?:ł|ła|ło|li|ły|nie|ną) \w+(?:an|on|en|ęt|nięt|yt|it)(?:y|a|e)",
            r"(?:jest|są) realizowan\w+", "dokonano", "ustalono", "należy(?! do)", "powinno się",
            "można zauważyć",
        ),
    ),
    tell(
        "Ujawnienie po dwukropku",
        "S2",
        START + r"(?:(?:Największ|Najważniejsz|Najlepsz|Najgorsz|Główn)\w+ [\w-]+|Efekt|Wynik|"
        r"Problem|Wniosek|Rezultat|Haczyk):(?= )",
    ),
    tell(
        "Fałszywa głębia",
        "S2",
        words(
            "oto czego nikt ci nie (?:mówi|powie)", "większość (?:ludzi|osób) nie rozumie",
            "prawdziwy problem polega",
        ),
    ),
    tell(
        "Metakomentarz",
        "S2",
        words(
            "(?:ważniejsz\\w+|ważniejsze), niż się wydaje", "jak widać", "warto zwrócić uwagę",
        ),
        START + r"Innymi słowy\b",
    ),
    tell(
        "Mglista atrybucja",
        "S3",
        words(
            r"eksperci (?:twierdzą|uważają|wskazują|są zgodni|ostrzegają|podkreślają)",
            "obserwatorzy (?:zauważają|wskazują)", "według wielu źródeł",
        ),
    ),
    tell(
        "Puste asekuracje",
        "S2",
        words("zależy od wielu czynników", "(?:może|mogą) przynieść (?:\\w+ )?korzyści"),
    ),
    tell("Wyliczanie „po pierwsze, po drugie”", "S1", words("po (?:pierwsze|drugie|trzecie|czwarte)")),
    tell(
        "Szablonowe zakończenia",
        "S3",
        words(
            "podsumowując", "reasumując", "można stwierdzić", "czas pokaże", "krok w dobrym kierunku",
            "(?:ma|mają) ogromny potencjał", "będzie odgrywać coraz większą rolę",
            "warto śledzić rozwój sytuacji",
        ),
    ),
    tell(
        "Formuła „wyzwania i perspektywy”",
        "S3",
        r"\bMimo\b[^.!?]{1,80}?\b(?:stoi|stoją) (?:przed|w obliczu)\b[^.!?]{0,40}?\bwyzwa\w+",
    ),
    tell(
        "Resztki czatu",
        "S3",
        words(
            "jako model językowy", "nie mam dostępu do", "moja wiedza kończy się",
            "oto poprawiona wersja", "mam nadzieję, że to pomoże", "mogę pomóc w",
        ),
    ),
    tell(
        "Sprawozdanie z procedury",
        "S2",
        words(
            "(?:poprawiono|przeredagowano) tekst", "aby zapewnić przejrzystość",
            "przy zachowaniu (?:tonu|sensu|stylu)",
        ),
    ),
    # An em dash touching a word, or an en dash doing the same. Number ranges pass.
    tell("Myślnik bez spacji", "S3", r"(?<=[^\s\d\x00])[\u2013\u2014]|[\u2013\u2014](?=[^\s\d\x00])"),
    tell("Za dużo myślników", "S2", "@many-dashes"),
    tell("Monotonia przecinków i kropek", "S2", "@monotony"),
    tell("Cudzysłów angielski", "S2", r"\"[^\"]+\"", r"(?<![^\s(])\u201c[^\u201c\u201d\u201e]+\u201d"),
    tell("Kropka w cudzysłowie", "S2", r"(?<!\.)\.[\"\u201d]"),
    tell("Wielkie Litery W Nagłówkach", "S1", "@title-case"),
    tell("Przecinek seryjny", "S1", r"\b\w+, \w+(?: \w+)?, (?:i|oraz|lub|albo) \w+", case=True),
    tell(
        "Listy z pogrubioną etykietą",
        "S3",
        r"^\s*(?:[-*+]|\d+[.)])\s+\*\*[^*]+(?::\*\*|\*\*\s*:)",
        raw=True,
    ),
    tell(
        "Markdown tam, gdzie się nie renderuje",
        "S3",
        r"\*\*[^*\s][^*]*\*\*",
        r"^\s*#{1,6} ",
        r"^\s*-{3,}\s*$",
        raw=True,
        plain=True,
    ),
    tell("Nadmiar pogrubień i emoji", "S2", r"(?<=[\w,;] )\*\*[^*]+\*\*", "@emoji", raw=True),
    tell("Nadmiar struktury", "S2", "@over-structuring"),
    tell("Akronim w nawiasie przy każdej nazwie", "S1", r"\([A-ZĄĆĘŁŃÓŚŹŻ]{2,6}\)", case=True),
    tell(
        "Pozostałości szablonu",
        "S3",
        r"\[(?:Twoje|Twój|Twoja|Imię|Nazwa|Wstaw)\b[^\]]*\]",
        r"\b20\d\d-[xX]{2}-[xX]{2}\b",
        r"(?<![\w.-])example\.com\b|utm_source=chatgpt\.com|\boaicite\b",
        urls=True,
    ),
]
