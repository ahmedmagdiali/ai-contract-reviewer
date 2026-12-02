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
