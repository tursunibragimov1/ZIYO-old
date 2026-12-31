"""Ready-made presentation themes for ZIYO+ slides.

Each theme is a small set of colors and a simple name. Users pick one by name
in Telegram or in the Mini App; the PPTX builder turns it into a styled deck.
"""
from typing import Any

SLIDE_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "navy",
        "name": "Ko'k Professional",
        "emoji": "💼",
        "desc": "Ish, hisobot va himoya uchun jiddiy ko'k dizayn",
        "bg": "#0B1F3A", "surface": "#13325A", "accent": "#22D3EE", "accent2": "#F59E0B",
        "title": "#F8FAFC", "body": "#D7E3F4", "muted": "#93A7C4", "dark": True,
    },
    {
        "id": "obsidian",
        "name": "Qora Zamonaviy",
        "emoji": "🌑",
        "desc": "Qorong'u fon, yorqin urg'u — texnologiya va IT mavzulari",
        "bg": "#0C1322", "surface": "#162033", "accent": "#14B8A6", "accent2": "#F59E0B",
        "title": "#F8FAFC", "body": "#CBD5E1", "muted": "#8FA3BD", "dark": True,
    },
    {
        "id": "light",
        "name": "Oq Minimal",
        "emoji": "⚪",
        "desc": "Toza oq fon — universitet va akademik taqdimotlar",
        "bg": "#FFFFFF", "surface": "#F1F5F9", "accent": "#0D9488", "accent2": "#F97316",
        "title": "#0F172A", "body": "#334155", "muted": "#64748B", "dark": False,
    },
    {
        "id": "sunrise",
        "name": "Quyoshli Iliq",
        "emoji": "🌅",
        "desc": "Iliq krem va apelsin rang — gumanitar fanlar, san'at",
        "bg": "#FFF7ED", "surface": "#FFEDD5", "accent": "#EA580C", "accent2": "#0F766E",
        "title": "#1C1917", "body": "#44403C", "muted": "#78716C", "dark": False,
    },
    {
        "id": "forest",
        "name": "Yashil Tabiat",
        "emoji": "🌿",
        "desc": "Chuqur yashil — biologiya, ekologiya, tabiiy fanlar",
        "bg": "#0B2A1E", "surface": "#123D2C", "accent": "#84CC16", "accent2": "#FDE047",
        "title": "#F7FEE7", "body": "#D1FAE5", "muted": "#86B8A0", "dark": True,
    },
    {
        "id": "ocean",
        "name": "Moviy Okean",
        "emoji": "🌊",
        "desc": "Ochiq moviy fon — umumiy mavzular va fan darslari",
        "bg": "#EFF6FF", "surface": "#DBEAFE", "accent": "#2563EB", "accent2": "#06B6D4",
        "title": "#0B2559", "body": "#1E3A8A", "muted": "#64748B", "dark": False,
    },
    {
        "id": "berry",
        "name": "Binafsha Ijodiy",
        "emoji": "🎨",
        "desc": "Binafsha va pushti — taqdimotlar, loyihalar, tadbirlar",
        "bg": "#2E1065", "surface": "#4C1D95", "accent": "#F472B6", "accent2": "#FBBF24",
        "title": "#FAF5FF", "body": "#E9D5FF", "muted": "#C4B5FD", "dark": True,
    },
    {
        "id": "mono",
        "name": "Qora-oq Akademik",
        "emoji": "🖤",
        "desc": "Qat'iy qora-oq uslub — ilmiy konferensiya va dissertatsiya",
        "bg": "#FFFFFF", "surface": "#F4F4F5", "accent": "#111827", "accent2": "#DC2626",
        "title": "#09090B", "body": "#27272A", "muted": "#71717A", "dark": False,
    },
    {
        "id": "clinical",
        "name": "Tibbiyot",
        "emoji": "🏥",
        "desc": "Toza oq va firuza — tibbiyot mavzulari",
        "bg": "#F8FAFC", "surface": "#E0F2F1", "accent": "#0D9488", "accent2": "#E11D48",
        "title": "#0F172A", "body": "#334155", "muted": "#64748B", "dark": False,
    },
    {
        "id": "legal",
        "name": "Yuridik",
        "emoji": "⚖️",
        "desc": "Qorong'u va oltin — huquq va sud mavzulari",
        "bg": "#111625", "surface": "#1C2438", "accent": "#D97706", "accent2": "#F5B916",
        "title": "#FBF8F1", "body": "#D6D3D1", "muted": "#A8A29E", "dark": True,
    },
    {
        "id": "aurora",
        "name": "Aurora Neon",
        "emoji": "✨",
        "desc": "Tungi binafsha va neon moviy — zamonaviy texnologiya taqdimotlari",
        "bg": "#0A0F1F", "surface": "#151E36", "accent": "#38BDF8", "accent2": "#A78BFA",
        "title": "#F8FAFC", "body": "#D6E4F7", "muted": "#93A3BF", "dark": True,
    },
    {
        "id": "coral",
        "name": "Coral Yengil",
        "emoji": "🪸",
        "desc": "Ochiq fon, marjon urg'u — ijodiy loyihalar va g'oyalar",
        "bg": "#FFF8F5", "surface": "#FFE9E1", "accent": "#E1495E", "accent2": "#1D4E89",
        "title": "#2A1215", "body": "#4B3A3D", "muted": "#8C7A7E", "dark": False,
    },
    {
        "id": "editorial",
        "name": "Jurnal Uslubi",
        "emoji": "📰",
        "desc": "Krem va qora matn — maqola, hisobot, portfolio uchun",
        "bg": "#FBF7EF", "surface": "#F1E9DA", "accent": "#1F2937", "accent2": "#C2410C",
        "title": "#171717", "body": "#374151", "muted": "#6B7280", "dark": False,
    },
]

DEFAULT_TEMPLATE_ID = "navy"
_ALIASES = {"default": "navy", "teal": "obsidian", "clinical_light": "clinical", "legal_amber": "legal"}


def get_template(template_id: str | None) -> dict[str, Any]:
    key = (template_id or DEFAULT_TEMPLATE_ID).strip().lower()
    key = _ALIASES.get(key, key)
    for tpl in SLIDE_TEMPLATES:
        if tpl["id"] == key:
            return tpl
    return SLIDE_TEMPLATES[0]


def template_label(template_id: str | None) -> str:
    tpl = get_template(template_id)
    return f"{tpl['emoji']} {tpl['name']}"


def public_templates() -> list[dict[str, Any]]:
    keys = ("id", "name", "emoji", "desc", "bg", "surface", "accent", "accent2", "title", "body", "dark")
    return [{k: t[k] for k in keys} for t in SLIDE_TEMPLATES]
