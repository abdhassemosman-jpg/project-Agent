"""Rule-based understanding of Egyptian Arabic and English requests (no LLM needed).

``parse`` returns an intent plus entities (date, time, duration, course, kind, ...). Everything is plain
string/regex work so it is deterministic and testable. An optional LLM (llm.py) is only a fallback for
requests these rules do not recognise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

_DIACRITICS = re.compile(r"[ً-ٰٟـ]")
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def normalize(text: str) -> str:
    t = _DIACRITICS.sub("", text or "").translate(_AR_DIGITS).lower()
    t = t.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"}))
    t = t.replace("؟", " ? ").replace("،", " , ")
    return re.sub(r"\s+", " ", t).strip()


def _n(words: str) -> tuple[str, ...]:
    return tuple(normalize(w) for w in words.split("|") if w)


def has(t: str, words: tuple[str, ...]) -> bool:
    return any(w in t for w in words)


# ---------------------------------------------------------------------------------- vocabulary
W = {
    "cancel": _n("اتلغت|اتلغي|اتلغى|الغيت|الغاء|اتلغيت|ملغيه|ملغي|cancel|cancelled|canceled|اتاجلت|اتأجلت|مفيش محاضره|مفيش سكشن|called off|postponed"),
    "classword": _n("محاضره|سكشن|معمل|lecture|section|lab|class|كلاس|حصه|لاب"),
    "delete": _n("امسح|احذف|شيل|delete|remove|الغي|الغِ"),
    "add": _n("ضيف|اضف|أضف|اضيف|سجل|add|create|schedule|عايز اضيف|عاوز اضيف|حط|هات|new|جديده|جديد"),
    "event": _n("محاضره|سكشن|معمل|كويز|امتحان|اختبار|موعد|event|lecture|quiz|exam|meeting|اجتماع|midterm|final|فاينل|ميدتيرم"),
    "quiz": _n("كويز|quiz|اختبار قصير"),
    "exam": _n("امتحان|اختبار|exam|midterm|final|فاينل|ميدتيرم"),
    "study": _n("ذاكر|مذاكره|استعد|استعداد|مراجعه|راجع|study|prepare|revise|revision|خطه مذاكره|احضر|اذاكر|هذاكر|مذاكرة"),
    "have": _n("عندي|عندى|هيبقي عندي|i have|there is|there's|جايلي|جاي عليا|عليا"),
    "urgent": _n("مستعجل|مستعجله|urgent|طارئ|طارئه|asap|فجاه|فجأه|جتلي|جاتلي|جالي|اتضاف|came up|just got|emergency"),
    "task": _n("مهمه|تاسك|task|واجب|assignment|todo|تسليم|deadline|ديدلاين|مطلوب مني|homework|ريبورت|report"),
    "project": _n("مشروع|project|بروجكت|بروجيكت"),
    "split": _n("قسم|قسّم|تقسيم|split|break down|divide|فصل|حلل المشروع|مراحل"),
    "allocate": _n("وزع|توزيع|allocate|distribute|اسند|عين|assign|وزّع|قسمهم"),
    "team": _n("مهام|tasks|الفريق|team|الاعضاء|members|زمايلي"),
    "delay": _n("تاخير|متاخر|delay|late|behind|اتاخر|متاخره|تاخرنا|متأخر|slipping"),
    "conflict": _n("تعارض|conflict|overlap|متداخل|بيتعارض|تضارب|clash"),
    "remaining": _n("باقي|المتبقيه|متبقي|المتبقي|remaining|left|لسه|فاضل|فاضلي|اخلص|graduat|تخرج|اتخرج"),
    "courses": _n("مواد|مقررات|courses|ساعات|hours|كورسات|ماده"),
    "next_term": _n("الترم الجاي|الفصل الجاي|الفصل القادم|الترم القادم|next semester|next term|اسجل|تسجيل|register|جدول الترم|اختار مواد|اخد ايه|هاخد ايه|اخد مواد|مواد الترم|registration|enroll"),
    "prereq": _n("اقدر اخد|can i take|متطلب|prerequisite|prereq|مسموح اخد|اخد ماده|ينفع اخد|عايز اخد|عاوز اخد|اسجل ماده|can i enroll"),
    "risk": _n("ضغط|خطر|احتراق|burnout|risk|مخاطر|تحذير|warning|متضغوط|زهقت|تعبان|مرهق|اجهاد|ارهاق|overload|stress"),
    "habit": _n("عاده|عادات|habit|habits|اتعود|اواظب|روتين|routine"),
    "weekly": _n("ملخص|summary|weekly|تقرير|report|ادائي|performance|اسبوعي|الاسبوع ده|الاسبوع اللي فات|this week|last week"),
    "plan": _n("جدول|رتب|نظم|خطه|plan|schedule|organize|رتبلي|نظملي|اعملي جدول"),
    "day": _n("يوم|النهارده|النهارد|بكره|بكرا|today|tomorrow|day|يومي"),
    "priorities": _n("اولويات|اعمل ايه|اذاكر ايه|ابدا بايه|ابدأ بايه|priorities|what should i do|what's next|ايه المهم|اهم|ابدا منين|what to do|اشتغل علي ايه"),
    "help": _n("ساعدني|تعمل ايه|تقدر تعمل|help|what can you do|مساعده"),
}

KIND_WORDS = [
    ("quiz", _n("كويز|quiz")),
    ("exam", _n("امتحان|اختبار|exam|midterm|final|فاينل|ميدتيرم")),
    ("lab", _n("معمل|لاب|lab")),
    ("section", _n("سكشن|section|تمرين عملي|tutorial")),
    ("lecture", _n("محاضره|lecture|كلاس|class|حصه")),
]

DAY_NAMES = {  # python weekday(): Monday=0
    5: _n("السبت|saturday|sat"), 6: _n("الاحد|sunday|sun"), 0: _n("الاثنين|الاتنين|monday|mon"),
    1: _n("الثلاثاء|التلات|التلاتاء|tuesday|tue"), 2: _n("الاربعاء|الاربع|wednesday|wed"),
    3: _n("الخميس|thursday|thu"), 4: _n("الجمعه|friday|fri"),
}
MONTHS = {
    1: _n("يناير|january|jan"), 2: _n("فبراير|february|feb"), 3: _n("مارس|march|mar"), 4: _n("ابريل|april|apr"),
    5: _n("مايو|may"), 6: _n("يونيو|يونيه|june|jun"), 7: _n("يوليو|يوليه|july|jul"), 8: _n("اغسطس|august|aug"),
    9: _n("سبتمبر|september|sep"), 10: _n("اكتوبر|october|oct"), 11: _n("نوفمبر|november|nov"), 12: _n("ديسمبر|december|dec"),
}
HABIT_CATS = [
    ("sleep", _n("نوم|انام|sleep|اصحي بدري")), ("exercise", _n("رياضه|تمرين|جيم|gym|exercise|workout|مشي|جري|run|walk")),
    ("reading", _n("قراءه|اقرا|كتاب|reading|read")), ("study", _n("مذاكره|اذاكر|study")),
]


def _word(t: str, words: tuple[str, ...]) -> bool:
    return any(re.search(rf"(?<![\w؀-ۿ]){re.escape(w)}(?![\w؀-ۿ])", t) for w in words)


# ---------------------------------------------------------------------------------- entities
def parse_date(t: str, today: date) -> Optional[date]:
    if _word(t, _n("بعد بكره|بعد بكرا|after tomorrow|day after tomorrow")):
        return today + timedelta(days=2)
    if _word(t, _n("بكره|بكرا|غدا|tomorrow|tmrw")):
        return today + timedelta(days=1)
    if _word(t, _n("النهارده|النهارد|انهارده|اليوم|today|tonight|الليله|الليلة")):
        return today
    m = re.search(r"(?:بعد|after|in)\s+(\d{1,2})\s*(?:ايام|يوم|days?)", t)
    if m:
        return today + timedelta(days=int(m.group(1)))
    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", t)
    if m:
        return _safe(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b(?!\s*[:ap])", t)
    if m and 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(1)) <= 31:
        y = int(m.group(3)) if m.group(3) else today.year
        y += 2000 if y < 100 else 0
        d = _safe(y, int(m.group(2)), int(m.group(1)))
        if d and not m.group(3) and d < today:
            d = _safe(y + 1, int(m.group(2)), int(m.group(1)))
        return d
    for month, names in MONTHS.items():
        for name in names:
            m = re.search(rf"(\d{{1,2}})\s*(?:من\s*)?{re.escape(name)}(?![\w؀-ۿ])|(?<![\w؀-ۿ]){re.escape(name)}\s+(\d{{1,2}})\b", t)
            if m:
                day = int(m.group(1) or m.group(2))
                d = _safe(today.year, month, day)
                if d and d < today:
                    d = _safe(today.year + 1, month, day)
                return d
    if _word(t, _n("الاسبوع الجاي|الاسبوع اللي جاي|next week|الاسبوع القادم")):
        return today + timedelta(days=7)
    for wd, names in DAY_NAMES.items():
        if _word(t, names):
            delta = (wd - today.weekday()) % 7
            return today + timedelta(days=delta or 7)
    return None


def _safe(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


_PM = _n("مساء|مساءا|العصر|بالليل|الليل|المغرب|العشا|pm|م|الضهر|الظهر|بعد الضهر|بعد الظهر")
_AM = _n("صباحا|الصبح|الفجر|ص|am|صباح")


def _clock(h: int, mi: int, ctx: str) -> Optional[tuple[int, int]]:
    ctx = ctx.strip()
    if h > 24 or mi > 59:
        return None
    if h >= 13:
        return h % 24, mi
    if ctx and _word(ctx, _PM) and h < 12:
        if _word(ctx, _n("الضهر|الظهر")) and h in (11, 12):
            return h, mi
        return h + 12, mi
    if ctx and _word(ctx, _AM):
        return (0 if h == 12 else h), mi
    if h == 12:
        return 12, mi
    return (h + 12, mi) if 1 <= h <= 6 else (h, mi)


def parse_times(t: str) -> list[str]:
    """Clock times found in the text as 'HH:MM', in order. Ranges give two entries."""
    out: list[str] = []
    rng = re.search(r"(?:من|from)\s*(?:الساعه|الساعة|at)?\s*(\d{1,2})(?::(\d{2}))?\s*(\S{0,8}?)\s*(?:ل|لـ|الي|الى|to|-|لغايه|حتي)\s*(?:الساعه)?\s*(\d{1,2})(?::(\d{2}))?\s*(\S{0,8})", t)
    if rng:
        h2, m2, c2 = int(rng.group(4)), int(rng.group(5) or 0), rng.group(6)
        h1, m1, c1 = int(rng.group(1)), int(rng.group(2) or 0), rng.group(3) or c2
        a, b = _clock(h1, m1, c1 if _word(c1, _AM + _PM) else c2), _clock(h2, m2, c2)
        if a and b:
            if (b[0], b[1]) <= (a[0], a[1]) and b[0] < 12:
                b = (b[0] + 12, b[1])
            return [f"{a[0]:02d}:{a[1]:02d}", f"{b[0]:02d}:{b[1]:02d}"]
    for m in re.finditer(r"(?:الساعه|الساعة|at|@)\s*(\d{1,2})(?::(\d{2}))?\s*(\S{0,8})|(?<![\d/.-])(\d{1,2}):(\d{2})\s*(\S{0,4})|(?<![\d/.:-])(\d{1,2})\s*(am|pm|ص|م|العصر|الصبح|الضهر|الظهر|مساء|مساءا|صباحا)(?![\w؀-ۿ])", t):
        if m.group(1):
            h, mi, ctx = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        elif m.group(4):
            h, mi, ctx = int(m.group(4)), int(m.group(5)), m.group(6)
        else:
            h, mi, ctx = int(m.group(7)), 0, m.group(8)
        r = _clock(h, mi, ctx)
        if r:
            out.append(f"{r[0]:02d}:{r[1]:02d}")
    return out


def parse_duration(t: str) -> Optional[int]:
    if re.search(r"ساعه\s*(?:و\s*)?(?:نص|نصف)|hour and a half|1\.5\s*(?:hours?|h)", t):
        return 90
    if re.search(r"(?<![\w؀-ۿ])(?:نص|نصف)\s*ساعه|half an hour|half hour", t):
        return 30
    if re.search(r"(?<![\w؀-ۿ])ساعتين|ساعتان|two hours", t):
        return 120
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:ساعات|ساعه|ساعة|hours?|hrs?|h)(?![\w؀-ۿ])", t)
    if m:
        return max(5, int(round(float(m.group(1)) * 60)))
    m = re.search(r"(\d+)\s*(?:دقيقه|دقايق|دقائق|minutes?|mins?|min|m)(?![\w؀-ۿ])", t)
    if m:
        return int(m.group(1))
    if re.search(r"(?<![\w؀-ۿ])(?:ساعه)(?![\w؀-ۿ])(?!\s*\d)", t) and not re.search(r"الساعه", t):
        return 60
    return None


_CODE = re.compile(r"(?<![A-Za-z])([A-Za-z]{2,4})\s?-?(\d{3})(?!\d)")


def parse_courses(raw: str) -> list[str]:
    return list(dict.fromkeys(f"{a.upper()}{b}" for a, b in _CODE.findall(raw or "")))


def parse_kind(t: str) -> Optional[str]:
    for kind, words in KIND_WORDS:
        if _word(t, words):
            return kind
    return None


def parse_weekdays(t: str) -> list[int]:
    """ISO weekdays (Mon=1..Sun=7) mentioned in the text; 'every day' -> all seven."""
    if re.search(r"كل يوم|يوميا|everyday|every day|daily", t):
        return [1, 2, 3, 4, 5, 6, 7]
    found = []
    for wd, names in DAY_NAMES.items():
        if _word(t, names):
            found.append(wd + 1)
    return sorted(found)


_STRIP = [
    r"(?:من|from)\s*(?:الساعه|الساعة)?\s*\d{1,2}(?::\d{2})?\s*\S{0,6}?\s*(?:ل|لـ|الي|الى|to|-|لغايه)\s*\d{1,2}(?::\d{2})?\s*\S{0,6}",
    r"(?:الساعه|الساعة|at|@)\s*\d{1,2}(?::\d{2})?\s*(?:صباحا|مساء|مساءا|الصبح|العصر|بالليل|الضهر|الظهر|am|pm|ص|م)?",
    r"\d{1,2}:\d{2}\s*(?:am|pm)?", r"\d{1,2}\s*(?:am|pm|ص|م|العصر|الصبح|الضهر)(?![\w؀-ۿ])",
    r"(?:بعد|after|in)\s+\d{1,2}\s*(?:ايام|يوم|days?)",
    r"\d+(?:\.\d+)?\s*(?:ساعات|ساعه|hours?|hrs?|h|دقيقه|دقايق|دقائق|minutes?|mins?|min)(?![\w؀-ۿ])",
    r"(?:ساعه\s*(?:و\s*)?(?:نص|نصف))|(?:نص|نصف)\s*ساعه|ساعتين|half an hour|two hours",
    r"(?<![\w\u0600-\u06FF])ساعه(?![\w\u0600-\u06FF])",
    r"\b(?:20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)\b",
    r"\d{1,2}\s*(?:من\s*)?(?:%s)" % "|".join(re.escape(n) for names in MONTHS.values() for n in names),
]
_FILLER = _n("ضيف|اضف|اضيف|عاوز|عايز|عاوزه|عايزه|لو سمحت|من فضلك|please|add|create|new|a|an|the|my|for|i|have|عندي|جديده|جديد|يا|ي|معايا|جتلي|جاتلي|مستعجله|مستعجل|urgent|asap|ومحتاجه|ومحتاج|محتاجه|محتاج|يوم|في|ف|علي|على|ال|و|ده|دي|اللي|لازم|before|by|on|due|at|to|ل|لـ")


def extract_title(raw: str, drop_words: tuple[str, ...] = ()) -> str:
    t = normalize(raw)
    for pat in _STRIP:
        t = re.sub(pat, " ", t)
    for names in list(DAY_NAMES.values()) + [_n("النهارده|النهارد|اليوم|today|tonight|بكره|بكرا|tomorrow|بعد بكره|بعد بكرا|الاسبوع الجاي|next week|غدا")]:
        for n in names:
            t = re.sub(rf"(?<![\w؀-ۿ]){re.escape(n)}(?![\w؀-ۿ])", " ", t)
    for w in sorted(set(drop_words), key=len, reverse=True):
        t = re.sub(rf"(?<![\w؀-ۿ]){re.escape(w)}(?![\w؀-ۿ])", " ", t)
    original = {}
    for tok in re.split(r"\s+", re.sub(r"[؟,،?!.]", " ", _DIACRITICS.sub("", raw or "")).strip()):
        original.setdefault(normalize(tok), tok)  # show the student's own spelling, not the normalised one
    parts = [original.get(p, p) for p in re.split(r"\s+", t) if p and p not in _FILLER and p not in "?,.!"]
    return " ".join(parts).strip(" -,.")


# ---------------------------------------------------------------------------------- intents
@dataclass
class NLUResult:
    intent: str
    confidence: float
    entities: dict = field(default_factory=dict)
    text: str = ""


def entities_of(raw: str, today: date) -> dict:
    t = normalize(raw)
    e: dict = {}
    d = parse_date(t, today)
    if d:
        e["date"] = d.isoformat()
    times = parse_times(t)
    if times:
        e["time"] = times[0]
        if len(times) > 1:
            e["end_time"] = times[1]
    dur = parse_duration(t)
    if dur:
        e["duration"] = dur
    courses = parse_courses(raw)
    if courses:
        e["courses"] = courses
    kind = parse_kind(t)
    if kind:
        e["kind"] = kind
    wd = parse_weekdays(t)
    if wd:
        e["weekdays"] = wd
    if has(t, W["urgent"]):
        e["urgent"] = True
    return e


def parse(raw: str, today: date) -> NLUResult:
    t = normalize(raw)
    e = entities_of(raw, today)
    kind = e.get("kind")

    def done(intent: str, conf: float = 0.9) -> NLUResult:
        return NLUResult(intent, conf, e, t)

    if has(t, W["cancel"]) and (has(t, W["classword"]) or kind in ("lecture", "section", "lab")) and not has(t, W["project"]):
        e.setdefault("kind", kind or "lecture")
        return done("lecture_cancelled")
    if _word(t, W["delete"]):
        return done("delete")
    if has(t, W["split"]) and has(t, W["project"]):
        return done("split_project")
    if has(t, W["allocate"]) and (has(t, W["team"]) or has(t, W["project"])):
        return done("allocate_tasks")
    if has(t, W["delay"]) and (has(t, W["project"]) or has(t, W["team"])):
        return done("delay_check")
    if has(t, W["conflict"]):
        return done("conflicts")
    if kind in ("quiz", "exam") and (has(t, W["study"]) or (has(t, W["have"]) and not _word(t, W["add"]))):
        return done("quiz_study_plan")
    if has(t, W["urgent"]) and (has(t, W["task"]) or e.get("duration")):
        e["urgent"] = True
        return done("urgent_task")
    if _word(t, W["add"]) and (has(t, W["habit"])):
        return done("habit_add")
    if has(t, W["habit"]) and has(t, _n("اتعود|اواظب|عاوز|عايز|want to build|want to start")):
        return done("habit_add")
    if _word(t, W["add"]) and (kind is not None or has(t, _n("موعد|event|meeting|اجتماع"))) and not has(t, W["task"]):
        return done("add_event")
    if (_word(t, W["add"]) and has(t, W["task"])) or (has(t, W["have"]) and has(t, W["task"])):
        return done("add_task")
    if has(t, W["prereq"]) and (e.get("courses") or has(t, W["courses"])):
        return done("check_prereq")
    if has(t, W["next_term"]):
        return done("plan_next_semester")
    if has(t, W["remaining"]) and has(t, W["courses"]):
        return done("remaining_courses")
    if has(t, W["risk"]):
        return done("risk")
    if has(t, W["weekly"]) and (has(t, _n("اسبوع|week|weekly|اسبوعي")) or has(t, _n("ملخص|summary"))):
        return done("weekly_summary")
    if has(t, W["priorities"]):
        return done("today_priorities")
    if has(t, W["plan"]) and (has(t, W["day"]) or e.get("date")):
        return done("plan_day")
    if has(t, W["plan"]):
        return done("plan_day", 0.6)
    if has(t, W["help"]):
        return done("help", 0.7)
    return done("unknown", 0.0)
