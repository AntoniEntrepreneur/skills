"""The English tells `tells.py` looks for. Names match TELLS.md."""

# The start of a sentence: of a paragraph or list item, or after a full stop.
START = r"(?:^|(?<=[.!?\u2026] ))"
APOS = "['\u2019]"


def words(*alternatives):
    return r"\b(?:" + "|".join(alternatives) + r")\b"


def tell(name, strength, *match, **options):
    return {"name": name, "strength": strength, "match": list(match), **options}


TELLS = [
    tell(
        "AI vocabulary cluster",
        "S3",
        words(
            r"delv(?:e|es|ed|ing)", r"underscor(?:e|es|ed|ing)", r"showcas(?:e|es|ed|ing)",
            r"intricate(?:ly)?", r"interplay", r"pivotal", r"crucial(?:ly)?", r"robust(?:ness|ly)?",
            r"meticulous(?:ly)?", r"vibrant", r"tapestry", r"testament", r"enhanc(?:e|es|ed|ing|ement|ements)",
            r"foster(?:s|ed|ing)?(?! (?:care|home|parent|child))", r"garner(?:s|ed|ing)?",
            r"bolster(?:s|ed|ing)?", r"enduring", r"valuable", r"align(?:s|ed|ing)? with",
            r"boasts?|boasted|boasting", r"comprehensive(?:ly)?", r"notably", r"insights",
            r"leverag(?:e|es|ed|ing)", r"multifaceted", r"prioriti[sz](?:e|es|ed|ing)", r"quietly",
            r"steady", r"dependable",
        ),
        # "highlight" and "key" only as a verb and an adjective.
        r"(?<!\bthe )(?<!\ba )\bhighlight(?:s|ed|ing)?\b",
        r"\bkey (?:role|moment|factor|aspect|part|component|element|insight|feature|step|point|"
        r"challenge|driver|takeaway|player|area|consideration|benefit|question|difference|ingredient)s?\b",
        r"\b(?:evolving|changing|digital|competitive|political|regulatory|technology|tech|business|"
        r"media|current|modern|AI) landscape\b|\blandscape of\b",
        START + r"Additionally\b",
    ),
    tell(
        "Narrative AI words",
        "S3",
        words(
            "camaraderie", "palpable", "amidst", "solace", "fleeting", "unspoken",
            r"unravel(?:s|l?ed|l?ing)?", r"grappl(?:e|es|ed|ing)", r"pangs?", r"waft(?:s|ed|ing)?",
            "cacophony", r"ignit(?:e|es|ed|ing)",
        ),
    ),
    tell(
        "Significance and legacy",
        "S3",
        r"\b(?:stands?|stood|serves?d?) as (?:a |an )?(?:testament|reminder)\b",
        r"\bis (?:a )?(?:testament|reminder)\b",
        r"\b(?:pivotal|key|vital) (?:role|moment)\b",
        words(
            r"reflects? broader trends", r"setting the stage for", r"mark(?:s|ed|ing)? a (?:\w+ )?shift",
            "evolving landscape", "indelible mark", "deeply rooted", "enduring legacy",
            "contributing to the wider",
        ),
    ),
    tell(
        "Promotional puffery",
        "S2",
        words(
            "nestled", "in the heart of", r"boasts? an?", "rich", "vibrant", "renowned",
            "groundbreaking", "diverse array", "commitment to", "natural beauty",
        ),
    ),
    tell(
        "Stiff synonyms",
        "S2",
        words(
            r"utili[sz](?:e|es|ed|ing)", "authored", r"relocat(?:e|es|ed|ing)", "attempted",
            r"pass(?:ed|es|ing)? away", r"commenc(?:e|es|ed|ing)",
        ),
    ),
    tell("Vague connection words", "S3", words("associated with", "in connection with", "connected to")),
    tell(
        "Abstract generic nouns",
        "S2",
        words("solutions", "stakeholders", "challenges", "aspects", "processes", "areas"),
    ),
    tell(
        "Negative parallelism",
        "S3",
        r"\bnot (?:just|only|merely|simply)\b[^.!?]{1,80}?\bbut\b",
        rf"\b(?:it{APOS}s|it is|this is|that{APOS}s) not (?:just |only |merely |simply )?[^.!?;]{{1,60}}?"
        rf"[,;.\u2014] ?(?:it{APOS}s|it is|but)\b",
        rf"\bisn{APOS}t [^.!?;]{{1,60}}?[,;.\u2014] ?it{APOS}s\b",
        r"\bno [\w -]{1,30}, no [\w -]{1,30}, just\b",
        r"\brather than\b",
    ),
    tell(
        "Stacked negations",
        "S2",
        r"\bNot (?:[\w'\u2019-]+ ?){1,5}[.!] Not (?:[\w'\u2019-]+ ?){1,5}[.!]",
        case=True,
    ),
    tell(
        "Trailing -ing commentary",
        "S3",
        r",\s+(?:highlighting|underscoring|reflecting|symboli[sz]ing|ensuring|contributing to|fostering)\b",
    ),
    tell(
        "Copula avoidance",
        "S3",
        words(
            r"(?:serve[sd]?|stands?|stood|function(?:s|ed)?) as", r"represent(?:s|ed)?",
            r"(?:features|featured|offers|offered) (?:a|an|the|its|two|three|four|five|six|\d+)",
        ),
    ),
    tell(
        "Nominalizations",
        "S2",
        r"\bthe \w+(?:tion|sion|ment) of (?:(?:the|a|an) )?\w+(?:tion|sion|ment)\b",
    ),
    tell(
        "Colon reveal",
        "S2",
        START + r"(?:The|My|Our|One) (?:[\w-]+ ){0,3}(?:change|problem|result|answer|lesson|catch|"
        r"twist|takeaway|part|thing|reason|difference|secret|truth|upshot):(?= )",
    ),
    tell(
        "Faux insight",
        "S2",
        words(
            rf"here{APOS}s what (?:nobody|no one) (?:tells|talks)(?: you)?", "the real problem is",
            "most people miss", "what most people (?:miss|get wrong)",
        ),
    ),
    tell(
        "Interpretive metadiscourse",
        "S2",
        words(
            "this matters more than", rf"(?:it{APOS}s|it is) (?:important|worth) (?:to note|noting|mentioning)",
        ),
    ),
    tell(
        '"Shaped the conversation"',
        "S2",
        words(
            r"spark(?:s|ed|ing)? (?:a )?debate", r"prompt(?:s|ed|ing)? broader reflection",
            r"contribut(?:es|ed|ing) to (?:the )?discussions? (?:of|about|around)",
            r"rais(?:es|ed|ing) (?:important |serious )?questions about",
            r"shap(?:es|ed|ing) the conversation",
        ),
    ),
    tell(
        "Vague attribution",
        "S3",
        words(
            r"experts (?:argue|say|believe|agree|warn|suggest)", r"observers (?:note|say|have noted)",
            r"critics (?:say|argue|claim)", "industry reports", "several sources",
        ),
    ),
    tell(
        "Corrective hedging",
        "S3",
        words(
            r"should be (?:treated|seen|read|viewed) as [^.!?]{1,50}? rather than",
            "does not by itself establish", "should not be confused with",
            "while specific details are limited", "based on available information",
        ),
    ),
    tell(
        "Transition openers",
        "S1",
        START + r"(?:Additionally|Furthermore|Moreover|Consequently|Notably)\b",
    ),
    tell(
        "Recap closer",
        "S3",
        START + r"(?:In summary|In conclusion|Overall|Ultimately|To sum up)\b",
    ),
    tell(
        "Challenges and outlook formula",
        "S3",
        r"\bDespite [^.!?]{1,80}?\bfac(?:es|e|ing) (?:several |many |numerous |significant |some )?challenges\b",
    ),
    tell(
        "Chat residue",
        "S3",
        words(
            "I hope this helps", "great question", "let me know if",
            "would you like (?:me to|a|an|to see)",
        ),
        r"\bCertainly!",
        START + rf"Here(?: is|{APOS}s) (?:a|an|the|your) [^.!?]{{0,60}}?:",
    ),
    tell(
        "Knowledge-cutoff and refusal boilerplate",
        "S3",
        words("as of my last (?:update|training)", "as an AI(?: language model)?"),
    ),
    tell(
        "Procedural self-report",
        "S2",
        words("revised to ensure", "streamlined", "enhanced flow"),
    ),
    tell("Em dash", "S3", "\u2014"),
    tell("Comma-and-period monotony", "S2", "@monotony"),
    tell("Bold-label lists", "S3", r"^\s*(?:[-*+]|\d+[.)])\s+\*\*[^*]+(?::\*\*|\*\*\s*:)", raw=True),
    tell(
        "Markdown where it does not render",
        "S3",
        r"\*\*[^*\s][^*]*\*\*",
        r"^\s*#{1,6} ",
        r"^\s*-{3,}\s*$",
        raw=True,
        plain=True,
    ),
    tell("Excess bold", "S2", r"(?<=[\w,;] )\*\*[^*]+\*\*", raw=True),
    tell("Over-structuring", "S2", "@over-structuring"),
    tell("Title Case Headings", "S2", "@title-case"),
    tell("Emoji decoration", "S2", "@emoji"),
    tell(
        "Leftover scaffolding",
        "S3",
        r"\[(?:Your|Insert|Recipient|Company)\b[^\]]*\]",
        r"\b20\d\d-[xX]{2}-[xX]{2}\b",
        r"(?<![\w.-])example\.com\b|utm_source=chatgpt\.com|\boaicite\b",
        urls=True,
    ),
    tell("Curly quotes mixed with straight", "S1", "@mixed-quotes"),
]
