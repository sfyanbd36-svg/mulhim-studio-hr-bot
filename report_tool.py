import re
from datetime import datetime

import storage


REPORT_HEADERS = [
    "report_id",
    "platform",
    "page_ref",
    "category",
    "priority",
    "details",
    "reporter_id",
    "reporter_name",
    "status",
    "assigned_to",
    "resolution",
    "created_at",
    "updated_at",
]

storage.register_schema("page_reports", REPORT_HEADERS)


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def detect_platform(page_ref):
    value = (page_ref or "").lower()
    if "t.me/" in value or "telegram." in value:
        return "telegram"
    if "whatsapp" in value or "wa.me/" in value or "chat.whatsapp" in value:
        return "whatsapp"
    if re.match(r"^https?://", value):
        return "website"
    return "multi"


def classify_report(details):
    text = (details or "").lower()
    rules = (
        ("security", ("تهديد", "ابتزاز", "ابتز", "بتز", "احتيال", "سرقة", "threat", "fraud", "scam")),
        ("harassment", ("تحرش", "إساءة", "تهجم", "harass", "abuse", "bullying")),
        ("impersonation", ("انتحال", "مزور", "imperson", "fake")),
        ("spam", ("سبام", "إعلانات مزعجة", "spam", "scam")),
        ("illegal", ("مخدرات", "أسلحة", "porn", "illegal", "مواد غير قانونية")),
    )
    for category, words in rules:
        if any(word in text for word in words):
            return category
    return "other"


def priority_for(category):
    if category in ("security", "illegal"):
        return "critical"
    if category in ("harassment", "impersonation"):
        return "high"
    if category == "spam":
        return "medium"
    return "low"


def create_report(page_ref, details, reporter_id, reporter_name, assigned_to=""):
    timestamp = now_iso()
    category = classify_report(details)
    report = {
        "report_id": str(storage.next_id("page_reports", "report_id")),
        "platform": detect_platform(page_ref),
        "page_ref": (page_ref or "").strip()[:500],
        "category": category,
        "priority": priority_for(category),
        "details": (details or "").strip()[:2000],
        "reporter_id": str(reporter_id),
        "reporter_name": (reporter_name or "").strip()[:200],
        "status": "open",
        "assigned_to": str(assigned_to),
        "resolution": "",
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    storage.insert_rows("page_reports", REPORT_HEADERS, [report])
    return report


def list_reports(status=None, limit=20):
    rows = storage.read_table("page_reports", REPORT_HEADERS)
    if status:
        rows = [row for row in rows if row.get("status") == status]
    return sorted(
        rows,
        key=lambda row: (row.get("priority") != "critical", row.get("created_at", "")),
        reverse=False,
    )[-limit:]


def get_report(report_id):
    for row in storage.read_table("page_reports", REPORT_HEADERS):
        if str(row.get("report_id")) == str(report_id):
            return row
    return None


def update_report(report_id, status, resolution="", assigned_to=None):
    report = get_report(report_id)
    if report is None:
        return False
    values = {
        "status": status,
        "resolution": resolution,
        "updated_at": now_iso(),
    }
    if assigned_to is not None:
        values["assigned_to"] = str(assigned_to)
    return storage.update_rows(
        "page_reports", values, "report_id", str(report_id)
    ) > 0
