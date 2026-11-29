"""Tiny bilingual helpers: the backend writes user-facing sentences in the user's language."""

from __future__ import annotations

from datetime import date, datetime

AR_DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]  # Monday=0
EN_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
EN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

AR_KIND = {"lecture": "محاضرة", "section": "سكشن", "lab": "معمل", "quiz": "كويز", "exam": "امتحان", "personal": "نشاط شخصي", "other": "موعد"}
EN_KIND = {"lecture": "lecture", "section": "section", "lab": "lab", "quiz": "quiz", "exam": "exam", "personal": "personal", "other": "event"}


class L:
    """Language picker: ``L('ar')('عربي', 'English')``."""

    def __init__(self, lang: str):
        self.lang = "en" if lang == "en" else "ar"

    def __call__(self, ar: str, en: str) -> str:
        return ar if self.lang == "ar" else en

    @property
    def is_ar(self) -> bool:
        return self.lang == "ar"

    def kind(self, k: str) -> str:
        return (AR_KIND if self.is_ar else EN_KIND).get(k, k)

    def day_name(self, d: date) -> str:
        return (AR_DAYS if self.is_ar else EN_DAYS)[d.weekday()]

    def date(self, d: date) -> str:
        if self.is_ar:
            return f"{AR_DAYS[d.weekday()]} {d.day} {AR_MONTHS[d.month - 1]}"
        return f"{EN_DAYS[d.weekday()]} {d.day} {EN_MONTHS[d.month - 1]}"

    def time(self, d: datetime) -> str:
        h, m = d.hour, d.minute
        if self.is_ar:
            suffix = "ص" if h < 12 else "م"
            h12 = h % 12 or 12
            return f"{h12}:{m:02d} {suffix}"
        return d.strftime("%H:%M")

    def duration(self, minutes: int) -> str:
        h, m = divmod(int(minutes), 60)
        if self.is_ar:
            parts = []
            if h:
                parts.append("ساعة" if h == 1 else "ساعتين" if h == 2 else f"{h} ساعات")
            if m:
                parts.append(f"{m} دقيقة")
            return " و".join(parts) or "0 دقيقة"
        parts = []
        if h:
            parts.append(f"{h}h")
        if m:
            parts.append(f"{m}min")
        return " ".join(parts) or "0min"
