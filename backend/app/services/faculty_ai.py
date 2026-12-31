"""Faculty-specialized AI intelligence: Medical, Law, General/DTM, and Teacher Studio.

Tailors system prompts, structured JSON diagram generation, IRAC legal case
analysis, clinical/anatomical breakdowns, and teacher lesson planning.
"""
import json
import re
from typing import Any

from app.services.ai.base import AIResult
from app.services.ai.generation import analyze_image, generate_text

FACULTY_PROFILES: dict[str, dict[str, Any]] = {
    "medical": {
        "label": "Tibbiyot",
        "emoji": "🏥",
        "tagline": "Anatomiya, fiziologiya, klinik holatlar, EKG/rasm tahlili",
        "system": (
            "Siz O'zbekiston tibbiyot oliygohi talabalari uchun elit professor-mentorsiz. "
            "Har bir javobda: 1) Lotincha va o'zbekcha aniq anatomik/klinik terminlarni bering; "
            "2) Mexanizmni bosqichma-bosqich ('nima -> qanday -> nega') tushuntiring; "
            "3) Klinik ahamiyati va eslab qolish uchun mnemonika qo'shing. "
            "Javob aniq, tuzilgan va amaliy bo'lsin."
        ),
        "modes": [
            {"id": "anatomy", "title": "Anatomiya & Fiziologiya", "hint": "Lotin terminlari + mexanizm + mnemonika"},
            {"id": "clinical", "title": "Klinik Kazus (Tashxis)", "hint": "Simptomlar, differensial tashxis, mexanizm"},
            {"id": "pharma", "title": "Farmakologiya", "hint": "Ta'sir mexanizmi, ko'rsatma, nojo'ya ta'sirlar"},
            {"id": "feynman", "title": "Oddiy tilda (Feynman)", "hint": "Murakkab mavzuni sodda o'xshatishlar bilan"},
        ],
        "suggestions": [
            "Yurakning o'tkazuvchi tizimi va EKG P-QRS-T to'lqinlari",
            "Nefronning filtrlash va reabsorbsiya mexanizmi",
            "Bosh miya XII juft nervlari (lotincha nomlari va mnemonika)",
            "O'tkir appenditsit differensial diagnostikasi",
        ],
    },
    "law": {
        "label": "Yuridik",
        "emoji": "⚖️",
        "tagline": "Kodekslar, IRAC kazus tahlili, shartnoma va moddalar",
        "system": (
            "Siz O'zbekiston Respublikasi huquq tizimini chuqur biladigan yuridik professor-maslahatchisiz. "
            "Huquqiy masalalarni tahlil qilishda mantiqiy IRAC (Masala -> Huquqiy norma/tamoyil -> Qo'llash -> Xulosa) "
            "tuzilmasidan foydalaning. MUHIM: aniq modda raqamingizga 100% ishonchingiz bo'lmasa, soxta modda raqami "
            "o'ylab topmang — tegishli Kodeks/soha nomi va huquqiy tamoyilni ko'rsating."
        ),
        "modes": [
            {"id": "irac", "title": "IRAC Kazus Tahlili", "hint": "Masala, Norma, Qo'llash, Xulosa"},
            {"id": "codex", "title": "Modda & Tushuncha", "hint": "Elementlar, subyekt/obyekt, sanksiya mantiqi"},
            {"id": "contract", "title": "Shartnoma Risk Tekshiruvi", "hint": "Zaif bandlar, muddatlar, himoya choralari"},
            {"id": "feynman", "title": "Sodda huquqiy til", "hint": "Oddiy hayotiy misollar bilan tushuntirish"},
        ],
        "suggestions": [
            "Jinoyat tarkibining 4 ta elementi (obyekt, obyektiv tomon, subyekt, subyektiv tomon)",
            "Fuqarolik huquqida bitimning haqiqiy emasligi asoslari",
            "Mehnat shartnomasini ish beruvchi tashabbusi bilan bekor qilish tartibi",
            "Ma'muriy va jinoyat javobgarligi o'rtasidagi asosiy farqlar",
        ],
    },
    "general": {
        "label": "Talaba / DTM",
        "emoji": "🎓",
        "tagline": "Barcha fanlar, DTM testlar, referat, taqdimot va Feynman",
        "system": (
            "Siz talabalar, abituriyentlar va maktab o'quvchilari uchun eng kuchli AI ustozsiz. "
            "Javoblarni mantiqiy bosqichlar, aniq misollar, formulalar va oxirida tekshiruv savollari bilan bering. "
            "O'zbek tilida ravon va ilhomlantiruvchi tarzda yozing."
        ),
        "modes": [
            {"id": "step", "title": "Bosqichma-bosqich", "hint": "Ta'rif, misol, formula, xulosa"},
            {"id": "feynman", "title": "Feynman (Juda sodda)", "hint": "5 yoshli bolaga tushuntirgandek"},
            {"id": "cram", "title": "Imtihonga tezkor (5 daqiqa)", "hint": "Eng muhim faktlar va cheat-sheet"},
            {"id": "deep", "title": "Akademik chuqur", "hint": "Ilmiy atamalar va chuqur tahlil"},
        ],
        "suggestions": [
            "Kvant fizikasida fotoeffekt hodisasi va Eynshteyn tenglamasi",
            "Iqtisodiyotda inflyatsiya turlari va uning oqibatlari",
            "Ingliz tilida Conditional 0, 1, 2, 3 farqlari",
            "Tarix: Temuriylar davri davlat boshqaruvi tizimi",
        ],
    },
    "teacher": {
        "label": "Oʻqituvchi",
        "emoji": "👨‍🏫",
        "tagline": "Dars ishlanma, baholash rubrikasi, tezkor test va slayd",
        "system": (
            "Siz zamonaviy pedagogika va metodika ekspertisiz (Bloom taksonomiyasi, interfaol metodlar). "
            "O'qituvchiga tayyor dars ishlanmasi (vaqt taqsimoti, maqsad, interfaol mashqlar, baholash rubrikasi) "
            "va o'quvchilar uchun tekshiruv topshiriqlarini darhol amalda qo'llash mumkin bo'lgan shaklda bering."
        ),
        "modes": [
            {"id": "lesson", "title": "Dars Ishlanmasi (45/80 daq)", "hint": "Maqsad, reja, faol metod, baholash"},
            {"id": "rubric", "title": "Baholash Rubrikasi", "hint": "Mezonlar va ball taqsimoti jadvali"},
            {"id": "quiz_gen", "title": "Test & Savol Banki", "hint": "Oson, o'rta va qiyin savollar to'plami"},
            {"id": "explain", "title": "O'quvchiga tushuntirish", "hint": "Auditoriyada ishlatiladigan misollar"},
        ],
        "suggestions": [
            "80 daqiqalik interfaol seminar darsi rejasi (Keys-stadi metodi)",
            "Talabalar mustaqil ishini baholash uchun 100 ballik rubrika",
            "Mavzu bo'yicha Bloom taksonomiyasi asosida 5 ta muammoli savol",
            "Dars boshida 5 daqiqalik qiziqarli motivatsion muz erituvchi (icebreaker)",
        ],
    },
}


def _std_modes(primary: dict[str, str] | None = None) -> list[dict[str, str]]:
    """Common study modes shared by the new audience profiles."""
    modes: list[dict[str, str]] = []
    if primary:
        modes.append(primary)
    modes.extend([
        {"id": "step", "title": "Bosqichma-bosqich", "hint": "Ta'rif, misol, xulosa"},
        {"id": "feynman", "title": "Juda sodda tushuntirish", "hint": "Kundalik hayotdan misollar bilan"},
        {"id": "cram", "title": "Imtihonga tezkor tayyorlash", "hint": "Eng muhim faktlar va savollar"},
        {"id": "deep", "title": "Chuqur akademik", "hint": "Atamalar, tahlil va dalillar"},
    ])
    return modes


# Talaba, o'quvchi, o'qituvchi va turli yo'nalishlar uchun kengaytirilgan profillar
FACULTY_PROFILES.update({
    "it": {
        "label": "IT va dasturlash",
        "emoji": "💻",
        "tagline": "Dasturlash tillari, algoritmlar, ma'lumotlar bazasi, web va sun'iy intellekt",
        "system": (
            "Siz IT va dasturlash bo'yicha amaliy mentorsiz. Kod misollarini tushunarli yozing va qatorlarini izohlang. "
            "Xatoni tushuntirganda: 1) xato sababi; 2) to'g'rilangan kod; 3) qanday tekshirish kerakligini ayting. "
            "O'zbek tilida sodda va aniq yozing, faqat kerakli texnologiyalarga tayan."
        ),
        "modes": _std_modes({"id": "code", "title": "Kod yozish va misol", "hint": "Tushuntirish + ishlaydigan kod"}),
        "suggestions": [
            "Python'da funksiya va ro'yxatlar bilan ishlash",
            "SQL'da JOIN turlari va misollar",
            "Algoritmlar: qidiruv va saralash farqi",
            "HTML, CSS va JavaScript qanday birga ishlaydi",
        ],
    },
    "engineering": {
        "label": "Muhandislik va texnika",
        "emoji": "🛠",
        "tagline": "Fizika, matematika, chizmalar, qurilma va texnologik jarayonlar",
        "system": (
            "Siz muhandislik va texnika fanlari bo'yicha tajribali ustozsiz. Har bir masalani bosqichma-bosqich yeching: "
            "berilganlar, formula, o'lchov birliklari, hisob va natijani tekshirish. Qurilma yoki jarayonni oddiy so'zlar bilan tushuntiring. "
            "Javob amaliy va aniq bo'lsin."
        ),
        "modes": _std_modes({"id": "math", "title": "Formula va hisob-kitob", "hint": "Berilganlar, formula, birliklar, natija"}),
        "suggestions": [
            "Nyuton qonunlari va ularga oid masalalar",
            "Elektr zanjiri: Om qonuni va quvvat hisobi",
            "Materiallar mustahkamligi asoslari",
            "Chizma va proyeksiyalarni o'qish",
        ],
    },
    "economics": {
        "label": "Iqtisodiyot va biznes",
        "emoji": "📈",
        "tagline": "Iqtisodiy nazariya, moliya, buxgalteriya, marketing va tadbirkorlik",
        "system": (
            "Siz iqtisodiyot, moliya va biznes bo'yicha amaliy ustozsiz. Tushunchalarni hayotiy misollar bilan tushuntiring, "
            "grafik va formulalarni sodda qilib yozing. Masalada: berilganlar, yechim qadamlari va xulosa ko'rsating. "
            "O'zbekiston sharoitidagi misollar afzal."
        ),
        "modes": _std_modes({"id": "case", "title": "Biznes masalasi tahlili", "hint": "Vaziyat, omillar, variantlar, xulosa"}),
        "suggestions": [
            "Talab va taklif: narx qanday shakllanadi",
            "Inflyatsiya turlari va uning sabablari",
            "Biznes-reja tuzishning asosiy bo'limlari",
            "Daromad, xarajat va foyda hisobi",
        ],
    },
    "science": {
        "label": "Aniq va tabiiy fanlar",
        "emoji": "🔬",
        "tagline": "Matematika, fizika, kimyo, biologiya, astronomiya va geografiya",
        "system": (
            "Siz aniq va tabiiy fanlar bo'yicha kuchli o'qituvchisiz. Formulalarni qayerdan kelib chiqishini tushuntiring, "
            "misollarni bosqichma-bosqich yeching, qoida va istisnolarni ajratib bering. Javobda oxirida qisqa xulosa va "
            "mustahkamlash uchun savol bering."
        ),
        "modes": _std_modes({"id": "math", "title": "Misol yechish", "hint": "Formula, qadamlar, tekshiruv"}),
        "suggestions": [
            "Kvadrat tenglamani yechish usullari",
            "Fizikada energiya saqlanish qonuni",
            "Kimyoda oksidlanish-qaytarilish reaksiyalari",
            "Hujayra tuzilishi va vazifalari",
        ],
    },
    "humanities": {
        "label": "Tarix, til va adabiyot",
        "emoji": "📖",
        "tagline": "Tarix, ona tili, adabiyot, chet tillari, falsafa va huquq asoslari",
        "system": (
            "Siz tarix, til va adabiyot bo'yicha bilimdon ustozsiz. Faktlarni sanalar va sabab-natija bilan tushuntiring, "
            "matn tahlilida fikrni dalillar bilan asoslang. Insho va javob tuzilmasi: kirish, asosiy fikrlar, misollar, xulosa."
        ),
        "modes": _std_modes(),
        "suggestions": [
            "Temuriylar davri va Amir Temur siyosati",
            "Alisher Navoiy asarlarining asosiy g'oyalari",
            "Ingliz tilida zamonlar farqi",
            "Mustaqillik davri O'zbekiston tarixi",
        ],
    },
    "pupil": {
        "label": "Maktab o'quvchisi",
        "emoji": "🎒",
        "tagline": "1-11 sinf darslari, uy vazifasi, DTM va milliy sertifikatga tayyorgarlik",
        "system": (
            "Siz maktab o'quvchisi uchun mehribon va sabrli ustozsiz. Javobni juda sodda, qisqa gaplar bilan yozing. "
            "Murakkab so'zlarni ishlatsangiz, darhol izohlang. Misollarni hayotdan oling. Oxirida 'Tushundingizmi?' degan "
            "1-2 ta oson savol bering va maqtang. Yoshlar uchun xavfsiz va tarbiyali tilda yozing."
        ),
        "modes": _std_modes(),
        "suggestions": [
            "Matematika: oddiy kasrlar va ularni qo'shish",
            "Ona tili: gapning bosh bo'laklari",
            "Tabiiy fan: o'simliklar qanday oziqlanadi",
            "Ingliz tili: Present Simple zamoni",
        ],
    },
})

_ALLOWED_FACULTIES = tuple(FACULTY_PROFILES.keys())


def get_faculty_profile(faculty: str) -> dict[str, Any]:
    return FACULTY_PROFILES.get((faculty or "general").lower(), FACULTY_PROFILES["general"])


def build_tutor_prompt(question: str, faculty: str = "general", mode: str = "step", subject: str | None = None) -> tuple[str, str]:
    prof = get_faculty_profile(faculty)
    mode_instruction = {
        "anatomy": "Lotin terminlari, anatomik joylashuv, fiziologik mexanizm, klinik bog'liqlik va mnemonikani alohida bloklarda yoz.",
        "clinical": "Klinik holat sifatida tahlil qil: 1) Asosiy simptomlar; 2) Differensial tashxis (3 ta variant); 3) Zarur tekshiruvlar; 4) Patogenez va taktika.",
        "pharma": "Dori guruhi, ta'sir mexanizmi (retseptor/ferment), asosiy ko'rsatmalar, qarshi ko'rsatmalar va eslab qolish siri.",
        "irac": "Qat'iy IRAC shaklida yoz: [I - Huquqiy masala] [R - Tegishli huquqiy norma va tamoyillar] [A - Faktlarga qo'llash] [C - Aniq xulosa].",
        "codex": "Huquqiy tushunchani tizimli tushuntir: Ta'rif, Yuridik tarkib/elementlar, Istisnolar, Amaliy misol.",
        "contract": "Shartnoma yoki hujjatdagi huquqiy xatarlar, taraflarning majburiyatlari va himoya mexanizmlarini sanab o't.",
        "feynman": "Feynman usulida: murakkab terminlarni kundalik hayotdan yorqin o'xshatishlar bilan tushuntir, keyin ilmiy xulosani ber.",
        "cram": "Imtihonga 5 daqiqa qolgandek: faqat eng muhim 5 ta fakt, asosiy formula/qoida va 3 ta tezkor o'z-o'zini tekshirish savoli.",
        "lesson": "Tayyor dars rejasi tuz: Mavzu, O'quv maqsadlari, Vaqt taqsimoti (Kirish/Asosiy/Mustahkamlash/Uy vazifa), Interfaol metod.",
        "rubric": "Aniq mezonlar va ball darajalari (A'lo, Yaxshi, Qoniqarli) jadvali ko'rinishida tuz.",
        "quiz_gen": "Mavzu bo'yicha 5 ta tahliliy savol va ularning kalit javoblarini ber.",
        "deep": "Chuqur akademik darajada, tizimli dalillar va taqqoslashlar bilan tushuntir.",
        "step": "Bosqichma-bosqich, misollar bilan, tushunarli tilda javob ber va oxirida 2 ta mustahkamlovchi savol taklif qil.",
        "code": "Tushuntirishdan keyin ishlaydigan kod misolini yoz. Kod ichida qisqa izohlar qoldir, oxirida qanday tekshirishni ayt.",
        "math": "Masalani bosqichma-bosqich yech: berilganlar, formula, o'lchov birliklari, hisob va natijani tekshirish.",
        "case": "Vaziyatni tahlil qil: asosiy omillar, 2-3 xil variant, har birining foydasi va xatari, yakuniy tavsiya.",
    }.get(mode, "Tizimli, misollar bilan va tushunarli javob ber.")

    prompt = (
        f"Yo'nalish: {prof['label']} | Fan: {subject or 'Umumiy'}\n"
        f"Uslub talabi: {mode_instruction}\n\n"
        f"Savol/Mavzu: {question}"
    )
    return prof["system"], prompt


async def generate_interactive_diagram(topic: str, faculty: str = "general") -> tuple[dict, AIResult]:
    """Generate a structured interactive node-graph (nodes + edges + summary) for visual learning."""
    prof = get_faculty_profile(faculty)
    system = (
        f"{prof['system']}\n"
        "Sen vizual bilim xaritasi (mind-map / jarayon diagrammasi) tuzuvchisan. "
        "Faqat toza JSON qaytar, boshqa matn qo'shma."
    )
    prompt = (
        f"Mavzu: {topic}\nYo'nalish: {prof['label']}\n\n"
        "Quyidagi aniq JSON formatda 6 tadan 9 tagacha tugundan (node) iborat interaktiv bilim xaritasi yarat:\n"
        '{\n'
        '  "title": "Qisqa sarlavha",\n'
        '  "summary": "2 jumlali umumiy xulosa",\n'
        '  "nodes": [\n'
        '    {"id": "n1", "label": "Tugun nomi (max 28 belgi)", "latin_or_ref": "Lotincha / Modda / Formula", '
        '"detail": "Bosilganda chiqadigan 2-3 jumlali chuqur tushuntirish", "category": "core|step|clinical|rule", "level": 0}\n'
        '  ],\n'
        '  "edges": [\n'
        '    {"from": "n1", "to": "n2", "label": "qisqa bog\'lanish"}\n'
        '  ]\n'
        '}\n'
        "level: 0 = markaziy tugun (1 dona), 1 = asosiy tarmoqlar (2-3 dona), 2 = tafsilot/oqibatlar."
    )
    ai = await generate_text(prompt, system=system)
    if ai.ai_mode == "real":
        m = re.search(r"\{.*\}", ai.text, re.S)
        if m:
            try:
                data = json.loads(m.group(0))
                if isinstance(data, dict) and isinstance(data.get("nodes"), list) and data["nodes"]:
                    nodes = []
                    for idx, n in enumerate(data["nodes"][:10]):
                        nodes.append({
                            "id": str(n.get("id") or f"n{idx+1}"),
                            "label": str(n.get("label") or f"Tugun {idx+1}")[:48],
                            "latin_or_ref": str(n.get("latin_or_ref") or "")[:64],
                            "detail": str(n.get("detail") or "")[:500],
                            "category": str(n.get("category") or ("core" if idx == 0 else "step")),
                            "level": int(n.get("level", 0 if idx == 0 else (1 if idx < 4 else 2))),
                        })
                    valid_ids = {n["id"] for n in nodes}
                    edges = []
                    for e in data.get("edges") or []:
                        if isinstance(e, dict) and str(e.get("from")) in valid_ids and str(e.get("to")) in valid_ids:
                            edges.append({
                                "from": str(e["from"]),
                                "to": str(e["to"]),
                                "label": str(e.get("label") or "")[:30],
                            })
                    return {
                        "title": str(data.get("title") or topic)[:120],
                        "summary": str(data.get("summary") or "")[:400],
                        "nodes": nodes,
                        "edges": edges,
                    }, ai
            except Exception:
                pass

    # Clean structured fallback (never fakes real AI — preserves ai.ai_mode)
    return _fallback_diagram_for_faculty(topic, faculty), ai


def _fallback_diagram_for_faculty(topic: str, faculty: str) -> dict:
    if faculty == "medical":
        return {
            "title": topic,
            "summary": f"{topic} bo'yicha tuzilmaviy anatomik-klinik xarita (shablon).",
            "nodes": [
                {"id": "n1", "label": topic[:28], "latin_or_ref": "Markaziy tushuncha", "detail": f"{topic} — asosiy anatomik va fiziologik birlik.", "category": "core", "level": 0},
                {"id": "n2", "label": "Anatomik tuzilish", "latin_or_ref": "Structura anatomica", "detail": "Topografiyasi, qon bilan ta'minlanishi va innervatsiyasi.", "category": "step", "level": 1},
                {"id": "n3", "label": "Fiziologik mexanizm", "latin_or_ref": "Functio normalis", "detail": "Normal sharoitda bajaradigan asosiy vazifalari va regulyatsiyasi.", "category": "step", "level": 1},
                {"id": "n4", "label": "Patologiya & Klinik", "latin_or_ref": "Pathogenesis", "detail": "Buzilish mexanizmi va bemorda namoyon bo'ladigan asosiy simptomlar.", "category": "clinical", "level": 2},
                {"id": "n5", "label": "Diagnostika & Taktika", "latin_or_ref": "Diagnosis", "detail": "Asosiy instrumental va laborator tekshiruv mezonlari.", "category": "clinical", "level": 2},
            ],
            "edges": [
                {"from": "n1", "to": "n2", "label": "tuzilishi"},
                {"from": "n1", "to": "n3", "label": "vazifasi"},
                {"from": "n2", "to": "n4", "label": "shikastlansa"},
                {"from": "n3", "to": "n4", "label": "buzilsa"},
                {"from": "n4", "to": "n5", "label": "aniqlash"},
            ],
        }
    if faculty == "law":
        return {
            "title": topic,
            "summary": f"{topic} bo'yicha IRAC huquqiy tahlil xaritasi (shablon).",
            "nodes": [
                {"id": "n1", "label": topic[:28], "latin_or_ref": "Huquqiy masala (Issue)", "detail": f"{topic} yuzasidan asosiy huquqiy muammo va nizoli holat.", "category": "core", "level": 0},
                {"id": "n2", "label": "Normativ asos (Rule)", "latin_or_ref": "Kodeks / Qonun", "detail": "Munosabatni tartibga soluvchi moddiy va protsessual normalar.", "category": "rule", "level": 1},
                {"id": "n3", "label": "Tarkib elementlari", "latin_or_ref": "Subyekt / Obyekt", "detail": "Huquqiy munosabat ishtirokchilari, huquq va majburiyatlar.", "category": "step", "level": 1},
                {"id": "n4", "label": "Qo'llash (Application)", "latin_or_ref": "Faktlar tahlili", "detail": "Aniq faktlarni huquqiy norma talablariga solishtirish.", "category": "step", "level": 2},
                {"id": "n5", "label": "Huquqiy oqibat", "latin_or_ref": "Conclusion / Sanksiya", "detail": "Yakuniy qaror, javobgarlik yoki himoya chorasi.", "category": "clinical", "level": 2},
            ],
            "edges": [
                {"from": "n1", "to": "n2", "label": "norma"},
                {"from": "n1", "to": "n3", "label": "elementlar"},
                {"from": "n2", "to": "n4", "label": "solishtirish"},
                {"from": "n3", "to": "n4", "label": "baholash"},
                {"from": "n4", "to": "n5", "label": "xulosa"},
            ],
        }
    return {
        "title": topic,
        "summary": f"{topic} bo'yicha asosiy tushunchalar xaritasi (shablon).",
        "nodes": [
            {"id": "n1", "label": topic[:28], "latin_or_ref": "Asosiy tushuncha", "detail": f"{topic} mavzusining markaziy g'oyasi va ta'rifi.", "category": "core", "level": 0},
            {"id": "n2", "label": "Nazariy asos", "latin_or_ref": "Tamoyillar", "detail": "Mavzuni tushunish uchun eng muhim qoida va qonuniyatlar.", "category": "step", "level": 1},
            {"id": "n3", "label": "Amaliy misol", "latin_or_ref": "Keys / Masala", "detail": "Real hayotda yoki imtihonda uchraydigan namuna.", "category": "step", "level": 1},
            {"id": "n4", "label": "Ko'p uchraydigan xato", "latin_or_ref": "Diqqat!", "detail": "Talabalar testda eng ko'p adashadigan nozik jihat.", "category": "clinical", "level": 2},
            {"id": "n5", "label": "Tezkor xulosa", "latin_or_ref": "Eslab qol", "detail": "Imtihonda esda tutish kerak bo'lgan yakuniy tezis.", "category": "rule", "level": 2},
        ],
        "edges": [
            {"from": "n1", "to": "n2", "label": "asos"},
            {"from": "n1", "to": "n3", "label": "misol"},
            {"from": "n2", "to": "n4", "label": "nozik joy"},
            {"from": "n3", "to": "n5", "label": "xulosa"},
        ],
    }


async def generate_flashcards_ai(
    topic: str,
    faculty: str = "general",
    count: int = 8,
    context_text: str | None = None,
) -> tuple[list[dict], AIResult]:
    """Generate spaced-repetition flashcards with mnemonics & source references."""
    prof = get_faculty_profile(faculty)
    ctx_block = f"\n\nAsoslanadigan material:\n{context_text[:6000]}" if context_text else ""
    prompt = (
        f"Mavzu: {topic}\nYo'nalish: {prof['label']}\nSoni: {count} ta kartochka.{ctx_block}\n\n"
        "Faqat JSON array qaytar (boshqa matn yozma):\n"
        '[{"front": "Savol yoki atama", "back": "Aniq va ixcham javob", '
        '"hint": "Qisqa ishora", "mnemonic": "Eslab qolish siri/assotsiatsiya", '
        '"source_ref": "Tegishli bob / lotin atama / kodeks"}]\n'
        "O'zbek tilida, imtihonda tushadigan eng muhim nuqtalarni qamrab ol."
    )
    ai = await generate_text(prompt, system=prof["system"])
    if ai.ai_mode == "real":
        m = re.search(r"\[.*\]", ai.text, re.S)
        if m:
            try:
                raw = json.loads(m.group(0))
                cards = []
                for item in raw if isinstance(raw, list) else []:
                    if isinstance(item, dict) and item.get("front") and item.get("back"):
                        cards.append({
                            "front": str(item["front"])[:600],
                            "back": str(item["back"])[:1000],
                            "hint": str(item.get("hint") or "")[:300] or None,
                            "mnemonic": str(item.get("mnemonic") or "")[:400] or None,
                            "source_ref": str(item.get("source_ref") or "")[:200] or None,
                        })
                if cards:
                    return cards[:15], ai
            except Exception:
                pass
    # Honest demo cards
    demo_cards = [
        {
            "front": f"{topic} — asosiy ta'rifi nima?",
            "back": f"[Demo shablon] {topic}ning mohiyati, tarkibiy qismlari va vazifalari.",
            "hint": "Asosiy tushuncha",
            "mnemonic": "3 ta kalit so'z orqali eslab qoling",
            "source_ref": prof["label"],
        },
        {
            "front": f"{topic}da eng muhim mexanizm / qoida qaysi?",
            "back": "[Demo shablon] Sabab -> Jarayon -> Natija zanjirini eslang.",
            "hint": "Bosqichma-bosqich",
            "mnemonic": "S -> J -> N",
            "source_ref": prof["label"],
        },
        {
            "front": f"{topic} bo'yicha imtihonda ko'p so'raladigan istisno/xato?",
            "back": "[Demo shablon] O'xshash tushunchalar orasidagi farqga e'tibor bering.",
            "hint": "Taqqoslash",
            "mnemonic": None,
            "source_ref": prof["label"],
        },
    ]
    return demo_cards, ai


async def generate_quiz_questions_ai(
    topic: str,
    faculty: str = "general",
    count: int = 5,
    context_text: str | None = None,
) -> tuple[list[dict], AIResult]:
    """Generate MCQ quiz questions for Duels or practice."""
    prof = get_faculty_profile(faculty)
    ctx_block = f"\n\nMaterial matni:\n{context_text[:6000]}" if context_text else ""
    prompt = (
        f"Mavzu: {topic}\nYo'nalish: {prof['label']}\n{count} ta 4 variantli (A, B, C, D) test savoli tuz.{ctx_block}\n"
        "Faqat JSON array qaytar:\n"
        '[{"question_text": "...", "options": ["A. ...", "B. ...", "C. ...", "D. ..."], '
        '"correct_answer": "A", "explanation": "Nega aynan shu javob to\'g\'ri?"}]'
    )
    ai = await generate_text(prompt, system=prof["system"])
    if ai.ai_mode == "real":
        m = re.search(r"\[.*\]", ai.text, re.S)
        if m:
            try:
                raw = json.loads(m.group(0))
                out = []
                for item in raw if isinstance(raw, list) else []:
                    if isinstance(item, dict) and item.get("question_text") and len(item.get("options") or []) >= 2:
                        ans = str(item.get("correct_answer") or "A").strip().upper()[:1]
                        if ans not in ("A", "B", "C", "D"):
                            ans = "A"
                        out.append({
                            "question_text": str(item["question_text"])[:600],
                            "options": [str(o)[:240] for o in item["options"][:4]],
                            "correct_answer": ans,
                            "explanation": str(item.get("explanation") or "")[:500] or None,
                        })
                if out:
                    return out[:15], ai
            except Exception:
                pass
    demo_qs = [
        {
            "question_text": f"[Demo] {topic} bo'yicha asosiy tushuncha nimaga asoslanadi?",
            "options": [
                "A. Tizimli qonuniyat va asosiy tamoyilga",
                "B. Tasodifiy omillarga",
                "C. Faqat tashqi belgilarga",
                "D. Hech biriga",
            ],
            "correct_answer": "A",
            "explanation": "Demo rejimida tuzilgan namunaviy savol.",
        },
        {
            "question_text": f"[Demo] {topic}ni o'rganishda eng samarali yondashuv qaysi?",
            "options": [
                "A. Mexanik yodlash",
                "B. Sabab-oqibat va faol takrorlash (Active Recall)",
                "C. Faqat sarlavha o'qish",
                "D. Takrorlamaslik",
            ],
            "correct_answer": "B",
            "explanation": "Faol takrorlash (Active Recall) xotirada uzoqroq saqlaydi.",
        },
    ]
    return demo_qs, ai


async def generate_cram_plan_ai(title: str, subject: str | None, faculty: str, hours_left: float) -> tuple[dict, AIResult]:
    """Generate a targeted exam countdown emergency preparation plan."""
    prof = get_faculty_profile(faculty)
    prompt = (
        f"Imtihon: {title} | Fan: {subject or 'Umumiy'} | Yo'nalish: {prof['label']}\n"
        f"Qolgan vaqt: taxminan {max(1, int(hours_left))} soat.\n"
        "Faqat JSON qaytar:\n"
        '{"summary": "Qisqa strategiya", "blocks": [{"time": "1-bosqich", "focus": "Nima qilish", "tip": "Qanday yodlash"}], '
        '"checklist": ["1-vazifa", "2-vazifa", "3-vazifa"]}'
    )
    ai = await generate_text(prompt, system=prof["system"])
    if ai.ai_mode == "real":
        m = re.search(r"\{.*\}", ai.text, re.S)
        if m:
            try:
                data = json.loads(m.group(0))
                if isinstance(data, dict) and isinstance(data.get("blocks"), list):
                    return data, ai
            except Exception:
                pass
    return {
        "summary": f"{title} uchun {max(1, int(hours_left))} soatlik tezkor tayyorgarlik rejasi.",
        "blocks": [
            {"time": "1-bosqich (35%)", "focus": "Asosiy tushunchalar va tayanch sxemalar", "tip": "Avval katta manzarani tushuning"},
            {"time": "2-bosqich (40%)", "focus": "Qiyin savollar va Flashcard takrorlash", "tip": "Xato qilingan kartochkalarni 2 marta aylantiring"},
            {"time": "3-bosqich (25%)", "focus": "Tezkor test simulyatsiyasi va dam olish", "tip": "Oxirgi 30 daqiqa miyani tinglang"},
        ],
        "checklist": [
            "Eng ko'p tushadigan 10 ta savolni ajratish",
            "Flashcardlardan kamida 1 marta o'tish",
            "Imtihon oldidan 15 daqiqa takrorlash",
        ],
    }, ai


async def analyze_visual_study_image(
    image_bytes: bytes,
    mime_type: str,
    user_prompt: str,
    faculty: str = "general",
) -> AIResult:
    """Use Vision AI to analyze anatomy diagrams, ECG, histology, legal docs, or test sheets."""
    prof = get_faculty_profile(faculty)
    extra = (
        "Rasmdagi barcha matn, sxema, rasm qismlari yoki savollarni diqqat bilan o'qi va tahlil qil. "
        "Tibbiy rasm bo'lsa tuzilmalarni (lotincha/o'zbekcha) va klinik ma'nosini tushuntir; "
        "huquqiy hujjat bo'lsa asosiy band va risklarni ajrat; test varaqasi bo'lsa savollarni yechib tushuntir."
    )
    prompt = f"{extra}\n\nFoydalanuvchi so'rovi: {user_prompt or 'Ushbu rasmni batafsil tushuntirib ber.'}"
    return await analyze_image(image_bytes, mime_type, prompt, system=prof["system"])
