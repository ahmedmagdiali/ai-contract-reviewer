"""Deterministic checks for a claim that contradicts the quote it cites.

This is not semantic verification: each rule recognises one narrow, explicit contradiction, and stays
silent whenever the text is more complicated than the rule can read reliably (exceptions, carve-outs,
other liability categories, other parties). A flag means "check this item", never "this is wrong",
and nothing is changed or removed.

Rules:
- `unlimited_claim_capped_quote`: the item says liability is unlimited / uncapped, while its quote
  caps liability ("shall not exceed", "لا تتجاوز", "بحد أقصى") and contains no exception, carve-out
  or unlimited wording. Not raised when the claim is about indemnities, gross negligence, fraud,
  confidentiality, data or IP (often uncapped by a carve-out), or when the claim and the quote name
  different parties (the cap may belong to the other party).

Known limits: a cap and an exception in different sentences of a long quote are read as "has an
exception" (no flag); party roles are matched by a small fixed vocabulary.

Cross-module rule (`missing_clause_flags`, run once all modules have finished):
- `missing_clause_found`: a missing-clauses item names a clause type of which the clauses module
  found a clause with a verified quote. Only types whose presence is close to yes/no are matched
  (force majeure, governing law, disputes, confidentiality, data protection, IP, non-compete).
  Liability, indemnity, termination, payment and assignment are not: their "missing"
  items are usually a missing part of a clause that exists (a cap, mutual indemnities, termination
  for convenience), which is a correct finding. Names that ask for such a part (mutual, indemnity,
  guarantees/bonds) are skipped for the same reason. Warranties are not matched either: models file
  the parties' representations of authority under `warranties`, so "service warranties missing"
  beside such a clause is a correct finding (both flags it raised on the stored analyses were of
  this kind). The clause's category is the model's own, so a flag still means "check this".
"""

import re
import unicodedata

_MARKS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})
# Fields that state what the contract says (explanation and suggested_action are interpretation).
CLAIM_FIELDS = ("title", "description", "summary", "obligation")


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _MARKS.sub("", text).translate(_FOLD)
    return " ".join(re.sub(r"[^\w%]+", " ", text).split())


def _pattern(*alternatives: str) -> re.Pattern[str]:
    return re.compile("|".join(alternatives))


# Written in folded form (أ/إ/آ → ا, ة → ه, ى → ي, ؤ → و).
_LIABILITY = _pattern(r"liabilit", r"liable", r"مسووليه", r"مسوول", r"مسيوليه")
_UNLIMITED = _pattern(
    r"\bunlimited\b", r"\buncapped\b", r"\bno (cap|limit|ceiling|maximum)\b", r"\bwithout (any |a )?(cap|limit|ceiling)\b",
    r"\bnot (capped|limited)\b", r"\bopen ended\b",
    r"غير محدود", r"غير مسقوف", r"(بلا|بدون|دون|من غير) (اي )?(حد|سقف)", r"لا (يوجد|توجد) (لها |له )?(حد|سقف)",
    r"ليس (لها|له) (حد|سقف)", r"مفتوح",
)
_CAP = _pattern(
    r"\b(shall|will|must|does|do) not exceed\b", r"\bnot to exceed\b", r"\bcapped at\b", r"\blimited to\b", r"\bcap of\b",
    r"\bmaximum (aggregate )?liability\b", r"\bin no event\b.{0,80}\bexceed",
    r"لا (تتجاوز|يتجاوز|تزيد|يزيد)", r"بما لا (يتجاوز|تتجاوز|يزيد|تزيد)", r"بحد اقصي", r"الحد الاقصي", r"حد اقصي", r"سقف",
)
_EXCEPTION = _pattern(
    r"\bexcept\b", r"\bexcluding\b", r"\bexclusion", r"\bother than\b", r"\bsave (for|that|in)\b", r"\bunless\b",
    r"\b(does|shall|will) not apply\b", r"\bcarve", r"\bprovided that\b", r"\bnotwithstanding\b", r"\bbut\b",
    r"باستثناء", r"استثناء", r"\bعدا\b", r"لا (يسري|تسري|ينطبق|تنطبق|يشمل|تشمل)", r"\bالا\b", r"غير ان", r"مع مراعاه", r"ما لم",
    r"\bولا\b",
)
# Claims about categories that contracts often leave uncapped on purpose.
_OTHER_CATEGORY = _pattern(
    r"indemn", r"gross negligence", r"wilful", r"willful", r"misconduct", r"fraud", r"confidential", r"\bdata\b",
    r"intellectual property", r"\bip\b", r"infring",
    r"تعويض", r"يعوض", r"الجسيم", r"الغش", r"العمد", r"السريه", r"\bسريه", r"البيانات", r"الملكيه الفكريه",
)
# Party roles; claims and quotes that name disjoint roles are about different parties.
_PARTIES = {
    "supplier": _pattern(r"\bsuppliers?\b", r"\bproviders?\b", r"\bvendors?\b", r"\bcontractors?\b", r"\bconsultants?\b",
                         r"\bsellers?\b", r"\blicensors?\b", r"المزود", r"للمزود", r"المورد", r"مقدم الخدمه", r"المقاول", r"المستشار",
                         r"البايع", r"البائع", r"المرخص\b"),
    "client": _pattern(r"\bclients?\b", r"\bcustomers?\b", r"\bbuyers?\b", r"\bpurchasers?\b", r"\blicensees?\b",
                       r"العميل", r"للعميل", r"المشتري", r"المرخص له"),
    "first_party": _pattern(r"\bfirst party\b", r"\bparty a\b", r"الطرف الاول"),
    "second_party": _pattern(r"\bsecond party\b", r"\bparty b\b", r"الطرف الثاني"),
}


def _parties(text: str) -> set[str]:
    return {role for role, pattern in _PARTIES.items() if pattern.search(text)}


def _unlimited_claim_capped_quote(claim: str, quote: str) -> bool:
    if not (_LIABILITY.search(claim) and _UNLIMITED.search(claim)):
        return False
    if _OTHER_CATEGORY.search(claim):
        return False
    if not (_CAP.search(quote) and _LIABILITY.search(quote)):
        return False
    if _EXCEPTION.search(quote) or _UNLIMITED.search(quote):
        return False
    claimed, quoted = _parties(claim), _parties(quote)
    return not (claimed and quoted and not claimed & quoted)


def review_flags(item: dict) -> list[str]:
    """Contradictions between a verified quote and the item's own claim, as flag codes."""
    quote = item.get("source_text")
    if not isinstance(quote, str):
        return []
    claim = _fold(" ".join(str(item[field]) for field in CLAIM_FIELDS if isinstance(item.get(field), str)))
    folded_quote = _fold(quote)
    flags = []
    if _unlimited_claim_capped_quote(claim, folded_quote):
        flags.append("unlimited_claim_capped_quote")
    return flags


# Missing-clause names, folded; each maps to the clause category it asks for.
_MISSING_CATEGORY = {
    "force_majeure": _pattern(r"force majeure", r"قوه قاهره", r"القوه القاهره"),
    "governing_law": _pattern(r"governing law", r"applicable law", r"choice of law", r"القانون الواجب التطبيق", r"القانون الحاكم",
                              r"القانون المطبق"),
    "dispute_resolution": _pattern(r"dispute", r"arbitration", r"النزاعات", r"المنازعات", r"الخلافات", r"التحكيم"),
    "confidentiality": _pattern(r"confidential", r"non disclosure", r"\bnda\b", r"السريه", r"\bسريه", r"عدم الافصاح"),
    "data_protection": _pattern(r"data protection", r"privacy", r"personal data", r"\bdpa\b", r"حمايه البيانات",
                                r"البيانات الشخصيه", r"الخصوصيه", r"خصوصيه"),
    "intellectual_property": _pattern(r"intellectual property", r"\bip\b", r"الملكيه الفكريه"),
    "non_compete": _pattern(r"non compet", r"عدم المنافسه", r"منع المنافسه"),
}
# A missing part of a clause that may well exist, rather than the clause itself.
_PART_OF_CLAUSE = _pattern(
    r"indemn", r"mutual", r"reciprocal", r"guarantee", r"\bbonds?\b", r"تعويض", r"متبادل", r"مالي",
)


def missing_clause_flags(outputs: dict[str, dict | None]) -> None:
    """Flags missing-clauses items whose clause type the clauses module found (in place).

    A flagged item gets `review_flags: ["missing_clause_found"]` and `found_pages`, the pages of the
    verified clauses of that type. `outputs` maps module name to its grounded output.
    """
    missing = (outputs.get("missing_clauses") or {}).get("missing")
    clauses = (outputs.get("clauses") or {}).get("clauses")
    if not missing or not clauses:
        return
    found: dict[str, set[int]] = {}
    for clause in clauses:
        if isinstance(clause, dict) and clause.get("source_verified") and isinstance(clause.get("category"), str):
            pages = found.setdefault(clause["category"], set())
            if isinstance(clause.get("page_number"), int):
                pages.add(clause["page_number"])
    for item in missing:
        if not isinstance(item, dict) or not isinstance(item.get("clause"), str):
            continue
        name = _fold(item["clause"])
        if _PART_OF_CLAUSE.search(name):
            continue
        categories = [category for category, pattern in _MISSING_CATEGORY.items() if pattern.search(name)]
        hits = [category for category in categories if category in found]
        if hits:
            item["review_flags"] = [*item.get("review_flags", []), "missing_clause_found"]
            item["found_pages"] = sorted({page for category in hits for page in found[category]})
