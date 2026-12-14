"""Localized deterministic AI assistant templates for all 22 supported languages.

Strictly preserves all numeric measurements, CRS codes, plot names, and planning-only legal
meanings while framing explanations in the user's preferred language.
"""

from typing import Any

from app.core.i18n import get_language_spec

# Per-language structured UI/explanation labels for deterministic grounded replies
ASSISTANT_LOCALE_STRINGS: dict[str, dict[str, str]] = {
    "te": {
        "header": "ప్రాజెక్ట్ గణాంకాలు & విశ్లేషణ",
        "site": "స్థలం & యజమానులు",
        "layout": "తాజా లేఅవుట్",
        "voting": "ఓటింగ్ స్థితి",
        "missing": "లోపించిన వివరాలు",
        "survey": "సర్వే తనిఖీలు",
        "action_pending": "నిర్ధారణ పెండింగ్‌లో ఉంది: మార్పును అమలు చేయడానికి దిగువ 'Confirm & Execute' క్లిక్ చేయండి.",
        "disclaimer": (
            "గమనిక: అన్ని కొలతలు జ్యామితి & ఫెయిర్‌నెస్ ఇంజిన్‌ల నుండి మాత్రమే వస్తాయి. "
            "Smart Division ప్రణాళిక సహాయం మాత్రమే అందిస్తుంది—చట్టపరమైన హక్కు బదిలీ లేదా అధికారిక సర్వే ధృవీకరణ కాదు."
        ),
    },
    "hi": {
        "header": "परियोजना सारांश एवं विश्लेषण",
        "site": "भूमि और सह-स्वामी",
        "layout": "नवीनतम लेआउट",
        "voting": "मतदान स्थिति",
        "missing": "अधूरी जानकारी जांच",
        "survey": "सर्वेक्षण जांच",
        "action_pending": "पुष्टि लंबित है: इसे लागू करने के लिए नीचे 'Confirm & Execute' पर क्लिक करें।",
        "disclaimer": (
            "नोट: सभी गणनाएँ ज्यामिति और फेयरनेस इंजन द्वारा की जाती हैं। "
            "Smart Division केवल योजना सहायता प्रदान करता है—यह कानूनी स्वामित्व प्रमाणन या "
            "वैधानिक सर्वेक्षण नहीं है।"
        ),
    },
    "ta": {
        "header": "திட்ட சுருக்கம் மற்றும் பகுப்பாய்வு",
        "site": "நிலம் மற்றும் உரிமையாளர்கள்",
        "layout": "சமீபத்திய வடிவமைப்பு",
        "voting": "வாக்களிப்பு நிலை",
        "missing": "விடுபட்ட தகவல்கள்",
        "survey": "அளவீட்டு சோதனைகள்",
        "action_pending": (
            "உறுதிப்படுத்தல் நிலுவையில் உள்ளது: செயல்படுத்த கீழே உள்ள 'Confirm & Execute' ஐக் கிளிக் செய்க."
        ),
        "disclaimer": (
            "குறிப்பு: அனைத்து அளவுகளும் வடிவியல் இயந்திரத்தால் கணக்கிடப்படுகின்றன. "
            "Smart Division திட்டமிடல் உதவி மட்டுமே—சட்டப்பூர்வ உரிமை சான்றிதழ் அல்ல."
        ),
    },
    "kn": {
        "header": "ಯೋಜನೆಯ ಸಾರಾಂಶ ಮತ್ತು ವಿಶ್ಲೇಷಣೆ",
        "site": "ಭೂಮಿ ಮತ್ತು ಮಾಲೀಕರು",
        "layout": "ಇತ್ತೀಚಿನ ವಿನ್ಯಾಸ",
        "voting": "ಮತದಾನ ಸ್ಥಿತಿ",
        "missing": "ಬಾಕಿ ಇರುವ ಮಾಹಿತಿ",
        "survey": "ಸರ್ವೆ ಪರಿಶೀಲನೆಗಳು",
        "action_pending": "ದೃಢೀಕರಣ ಬಾಕಿಯಿದೆ: ಅನ್ವಯಿಸಲು ಕೆಳಗಿನ 'Confirm & Execute' ಕ್ಲಿಕ್ ಮಾಡಿ.",
        "disclaimer": (
            "ಸೂಚನೆ: ಎಲ್ಲಾ ಅಳತೆಗಳು ಜ್ಯಾಮಿತಿ ಎಂಜಿನ್‌ನಿಂದ ಬರುತ್ತವೆ. "
            "Smart Division ಯೋಜನಾ ಸಹಾಯವನ್ನು ಮಾತ್ರ ನೀಡುತ್ತದೆ—ಕಾನೂನು ಹಕ್ಕು ಪ್ರಮಾಣೀಕರಣವಲ್ಲ."
        ),
    },
    "ml": {
        "header": "പ്രോജക്റ്റ് സംഗ്രഹവും വിശകലനവും",
        "site": "ഭൂമിയും ഉടമകളും",
        "layout": "ഏറ്റവും പുതിയ ലേഔട്ട്",
        "voting": "വോട്ടിംഗ് നില",
        "missing": "കുറവുള്ള വിവരങ്ങൾ",
        "survey": "സർവേ പരിശോധനകൾ",
        "action_pending": "സ്ഥിരീകരണം കാത്തിരിക്കുന്നു: നടപ്പിലാക്കാൻ താഴെയുള്ള 'Confirm & Execute' ക്ലിക്ക് ചെയ്യുക.",
        "disclaimer": (
            "കുറിപ്പ്: എല്ലാ അളവുകളും ജ്യോമെട്രി എഞ്ചിനിൽ നിന്നാണ്. "
            "Smart Division ആസൂത്രണ സഹായം മാത്രമാണ്—നിയമപരമായ ഉടമസ്ഥാവകാശ സർട്ടിഫിക്കറ്റല്ല."
        ),
    },
    "bn": {
        "header": "প্রকল্পের সারাংশ ও বিশ্লেষণ",
        "site": "জমি ও সহ-মালিকবৃন্দ",
        "layout": "সর্বশেষ লেআউট",
        "voting": "ভোটের অবস্থা",
        "missing": "অনুপস্থিত তথ্যের তালিকা",
        "survey": "সার্ভে যাচাইকরণ",
        "action_pending": "নিশ্চিতকরণ বাকি: কার্যকর করতে নিচে 'Confirm & Execute' ক্লিক করুন।",
        "disclaimer": (
            "দ্রষ্টব্য: সমস্ত পরিমাপ জ্যামিতি ইঞ্জিন থেকে গণনা করা হয়। "
            "Smart Division শুধুমাত্র পরিকল্পনার সহায়তা দেয়—আইনি মালিকানা বা সরকারি সার্ভে নয়।"
        ),
    },
    "mr": {
        "header": "प्रकल्प सारांश आणि विश्लेषण",
        "site": "जमीन व सह-मालक",
        "layout": "ताजा आराखडा",
        "voting": "मतदान स्थिती",
        "missing": "अपूर्ण माहिती तपासणी",
        "survey": "मोजणी तपासणी",
        "action_pending": "मंजुरी प्रलंबित आहे: लागू करण्यासाठी खाली 'Confirm & Execute' क्लिक करा.",
        "disclaimer": (
            "टीप: सर्व मोजमापे भूमिती इंजिनद्वारे मोजली जातात. "
            "Smart Division केवळ नियोजन सहाय्य देते—कायदेशीर मालकी प्रमाणपत्र नाही."
        ),
    },
    "gu": {
        "header": "પ્રોજેક્ટ સારાંશ અને વિશ્લેષણ",
        "site": "જમીન અને સહ-માલિકો",
        "layout": "તાજેતરનું લેઆઉટ",
        "voting": "મતદાન સ્થિતિ",
        "missing": "ખૂટતી માહિતીની તપાસ",
        "survey": "સર્વે તપાસ",
        "action_pending": "પુષ્ટિ બાકી છે: લાગુ કરવા નીચે 'Confirm & Execute' ક્લિક કરો.",
        "disclaimer": (
            "નોંધ: બધા માપ ભૂમિતિ એન્જિન દ્વારા ગણવામાં આવે છે. "
            "Smart Division માત્ર આયોજન સહાય પૂરી પાડે છે—કાનૂની માલિકીનું પ્રમાણપત્ર નથી."
        ),
    },
    "pa": {
        "header": "ਪ੍ਰੋਜੈਕਟ ਸਾਰ ਅਤੇ ਵਿਸ਼ਲੇਸ਼ਣ",
        "site": "ਜ਼ਮੀਨ ਅਤੇ ਸਹਿ-ਮਾਲਕ",
        "layout": "ਤਾਜ਼ਾ ਲੇਆਉਟ",
        "voting": "ਵੋਟਿੰਗ ਸਥਿਤੀ",
        "missing": "ਅਧੂਰੀ ਜਾਣਕਾਰੀ ਜਾਂਚ",
        "survey": "ਸਰਵੇ ਜਾਂਚ",
        "action_pending": "ਪੁਸ਼ਟੀ ਬਾਕੀ ਹੈ: ਲਾਗੂ ਕਰਨ ਲਈ ਹੇਠਾਂ 'Confirm & Execute' ਦਬਾਓ।",
        "disclaimer": (
            "ਨੋਟ: ਸਾਰੇ ਮਾਪ ਜਿਓਮੈਟਰੀ ਇੰਜਣ ਤੋਂ ਆਉਂਦੇ ਹਨ। "
            "Smart Division ਸਿਰਫ਼ ਯੋਜਨਾ ਸਹਾਇਤਾ ਦਿੰਦਾ ਹੈ—ਕਾਨੂੰਨੀ ਮਾਲਕੀ ਪ੍ਰਮਾਣ ਨਹੀਂ।"
        ),
    },
    "or": {
        "header": "ପ୍ରକଳ୍ପ ସାରାଂଶ ଏବଂ ବିଶ୍ଳେଷଣ",
        "site": "ଜମି ଏବଂ ମାଲିକମାନେ",
        "layout": "ସର୍ବଶେଷ ଲେଆଉଟ୍",
        "voting": "ଭୋଟିଂ ସ୍ଥିତି",
        "missing": "ଅନୁପସ୍ଥିତ ତଥ୍ୟ ଯାଞ୍ଚ",
        "survey": "ସର୍ଭେ ଯାଞ୍ଚ",
        "action_pending": "ନିଶ୍ଚିତକରଣ ବାକି ଅଛି: ଲାଗୁ କରିବାକୁ ତଳେ 'Confirm & Execute' କ୍ଲିକ୍ କରନ୍ତୁ।",
        "disclaimer": (
            "ଟିପ୍ପଣୀ: ସମସ୍ତ ମାପ ଜ୍ୟାମିତି ଇଞ୍ଜିନରୁ ଗଣନା କରାଯାଏ। "
            "Smart Division କେବଳ ଯୋଜନା ସହାୟତା ଦିଏ—ଆଇନଗତ ମାଲିକାନା ପ୍ରମାଣପତ୍ର ନୁହେଁ।"
        ),
    },
    "as": {
        "header": "প্ৰকল্পৰ সাৰাংশ আৰু বিশ্লেষণ",
        "site": "মাটি আৰু অংশীদাৰসকল",
        "layout": "শেহতীয়া লেআউট",
        "voting": "ভোটদানৰ অৱস্থা",
        "missing": "অসম্পূৰ্ণ তথ্যৰ তালিকা",
        "survey": "জৰীপ পৰীক্ষা",
        "action_pending": "অনুমোদন বাকী আছে: কাৰ্যকৰী কৰিবলৈ তলৰ 'Confirm & Execute' ক্লিক কৰক।",
        "disclaimer": (
            "টোকা: সকলো জোখ জ্যামিতি ইঞ্জিনৰ দ্বাৰা গণনা কৰা হয়। "
            "Smart Division কেৱল পৰিকল্পনা সহায়তা দিয়ে—আইনী মালিকীস্বত্ব নহয়।"
        ),
    },
    "sa": {
        "header": "परियोजनासारांशः विश्लेषणं च",
        "site": "भूमिः स्वामिनश्च",
        "layout": "नूतनः विन्यासः",
        "voting": "मतदानस्थितिः",
        "missing": "न्यूनसूचनासूची",
        "survey": "भूमापनपरीक्षणम्",
        "action_pending": "पुष्टीकरणं प्रतीक्षते: अनुप्रयोक्तुम् अधः 'Confirm & Execute' नुदतु।",
        "disclaimer": (
            "टिप्पणी: सर्वाणि मापनानि ज्यामितियन्त्रेण कृतानि। "
            "Smart Division योजनासाहाय्याय एव—विधिकस्वामित्वप्रमाणाय न।"
        ),
    },
    "ur": {
        "header": "منصوبے کا خلاصہ اور تجزیہ",
        "site": "زمین اور شریک مالکان",
        "layout": "تازہ ترین لے آؤٹ",
        "voting": "ووٹنگ کی صورتحال",
        "missing": "نامکمل معلومات کی جانچ",
        "survey": "سروے کی جانچ",
        "action_pending": (
            "تصدیق زیر التوا ہے: لاگو کرنے کے لیے نیچے 'Confirm & Execute' پر کلک کریں۔"
        ),
        "disclaimer": (
            "نوٹ: تمام پیمائشیں جیومیٹری انجن سے حاصل کی گئی ہیں۔ "
            "Smart Division صرف منصوبہ بندی میں مدد فراہم کرتا ہے—یہ قانونی ملکیت کی سند یا "
            "سرکاری سروے نہیں ہے۔"
        ),
    },
    "es": {
        "header": "Resumen y análisis del proyecto",
        "site": "Terreno y copropietarios",
        "layout": "Diseño más reciente",
        "voting": "Estado de votación",
        "missing": "Lista de datos faltantes",
        "survey": "Controles topográficos",
        "action_pending": (
            "Confirmación pendiente: haga clic abajo en 'Confirm & Execute' para aplicar."
        ),
        "disclaimer": (
            "Nota: Todas las mediciones provienen del motor geométrico y de equidad. "
            "Smart Division ofrece solo apoyo de planificación—no certificación legal de propiedad."
        ),
    },
    "fr": {
        "header": "Résumé et analyse du projet",
        "site": "Terrain et copropriétaires",
        "layout": "Dernier plan généré",
        "voting": "État du vote",
        "missing": "Informations manquantes",
        "survey": "Contrôles d'arpentage",
        "action_pending": (
            "Confirmation en attente : cliquez ci-dessous sur 'Confirm & Execute' pour appliquer."
        ),
        "disclaimer": (
            "Remarque : Toutes les mesures proviennent du moteur géométrique. "
            "Smart Division fournit uniquement une aide à la planification, sans valeur "
            "de titre légal."
        ),
    },
    "de": {
        "header": "Projektübersicht & Analyse",
        "site": "Grundstück & Eigentümer",
        "layout": "Aktueller Entwurf",
        "voting": "Abstimmungsstatus",
        "missing": "Fehlende Projektangaben",
        "survey": "Vermessungsprüfungen",
        "action_pending": "Bestätigung ausstehend: Klicken Sie unten auf 'Confirm & Execute'.",
        "disclaimer": (
            "Hinweis: Alle Maße stammen aus der Geometrie-Engine. Smart Division dient nur "
            "der Vorplanung und ersetzt keine amtliche Vermessung oder "
            "Eigentumsübertragung."
        ),
    },
    "zh": {
        "header": "项目摘要与分析",
        "site": "地块与共有人",
        "layout": "最新划分方案",
        "voting": "投票状态",
        "missing": "缺失信息检查清单",
        "survey": "测绘核查项",
        "action_pending": "等待确认：请点击下方的 'Confirm & Execute' 以执行更改。",
        "disclaimer": (
            "说明：所有数值均由几何与公平性引擎计算。"
            "Smart Division 仅用于初步规划辅助，不具备法定产权证明或官方测绘效力。"
        ),
    },
    "ja": {
        "header": "プロジェクト概要と分析",
        "site": "対象地と共有者",
        "layout": "最新レイアウト案",
        "voting": "投票状況",
        "missing": "未入力情報の確認リスト",
        "survey": "測量・調査チェック",
        "action_pending": "承認待ち：適用するには下の 'Confirm & Execute' をクリックしてください。",
        "disclaimer": (
            "注意：すべての数値はジオメトリおよび公平性エンジンで計算されています。"
            "Smart Division は計画支援ツールであり、法的な所有権証明や公式測量の代替では"
            "ありません。"
        ),
    },
    "ar": {
        "header": "ملخص المشروع والتحليل",
        "site": "الأرض والملاك المشاركون",
        "layout": "أحدث مخطط تقسيم",
        "voting": "حالة التصويت",
        "missing": "قائمة البيانات الناقصة",
        "survey": "فحوصات المسح التخطيطي",
        "action_pending": "بانتظار التأكيد: انقر على 'Confirm & Execute' أدناه لتنفيذ التغيير.",
        "disclaimer": (
            "ملاحظة: جميع القياسات صادرة عن محرك الهندسة والعدالة. "
            "توفر Smart Division دعماً تخطيطياً فقط وليست شهادة ملكية قانونية أو مسحاً رسمياً."
        ),
    },
    "pt": {
        "header": "Resumo e análise do projeto",
        "site": "Terreno e coproprietários",
        "layout": "Layout mais recente",
        "voting": "Status da votação",
        "missing": "Lista de dados pendentes",
        "survey": "Verificações topográficas",
        "action_pending": (
            "Confirmação pendente: clique abaixo em 'Confirm & Execute' para aplicar."
        ),
        "disclaimer": (
            "Nota: Todas as medições vêm do motor geométrico. Smart Division oferece apenas "
            "apoio ao planejamento—não certifica título legal de propriedade."
        ),
    },
    "ru": {
        "header": "Сводка и анализ проекта",
        "site": "Участок и совладельцы",
        "layout": "Последний вариант планировки",
        "voting": "Статус голосования",
        "missing": "Список недостающих данных",
        "survey": "Проверки геодезической готовности",
        "action_pending": (
            "Ожидает подтверждения: нажмите 'Confirm & Execute' ниже, чтобы применить."
        ),
        "disclaimer": (
            "Примечание: все расчёты выполняются геометрическим движком. Smart Division "
            "предназначен только для предварительного планирования и не заменяет "
            "юридическое оформление прав."
        ),
    },
}


def format_multilingual_deterministic_reply(
    *,
    target_lang: str,
    english_reply: str,
    ctx: dict[str, Any],
    readiness: dict[str, Any],
    has_pending_action: bool,
) -> str:
    """Wrap verified English computations with accurate localized headers and legal notice."""
    if target_lang == "en" or target_lang not in ASSISTANT_LOCALE_STRINGS:
        return english_reply

    spec = get_language_spec(target_lang)
    loc = ASSISTANT_LOCALE_STRINGS[target_lang]
    project = ctx["project"]
    parcel_ver = ctx.get("parcel_version")
    active_parcel = ctx.get("active_parcel")
    owners = ctx.get("owners", [])
    selected = ctx.get("selected_layout")
    scorecards = ctx.get("scorecards", {})
    tally = ctx["vote_tally"]

    area_str = (
        f"{parcel_ver.area_sqm:,.1f} m² ({parcel_ver.projected_crs})" if parcel_ver else "0.0 m²"
    )
    sv_str = active_parcel.survey_verification_status.value if active_parcel else "pending"

    lines = [
        f"**{loc['header']}** ({spec.native_name}) — **{project.name}** [`{project.status.value}`]",
        (
            f"- **{loc['site']}**: `{area_str}`, `{sv_str}`, "
            f"{len(owners)} owner(s), shares `{readiness['entered_share_total_pct']:.1f}%`"
        ),
    ]

    if selected is not None and selected.id in scorecards:
        summary = scorecards[selected.id]["project_summary"]
        lines.append(
            f"- **{loc['layout']}**: `{selected.name}` v{selected.version} — "
            f"`{selected.status.value}`, `{summary['weighted_soft_score_mean']:.1f}/100`, "
            f"`{summary['mean_frontage_m']:.1f} m`"
        )

    lines.append(
        f"- **{loc['voting']}**: `{tally.consensus_status}` "
        f"({tally.active_valid_vote_count}/{tally.required_approver_count})"
    )

    if readiness["missing_project_info"]:
        lines.append(f"- **{loc['missing']}**: " + " | ".join(readiness["missing_project_info"]))
    if readiness["planning_survey_checks"]:
        lines.append(f"- **{loc['survey']}**: " + " | ".join(readiness["planning_survey_checks"]))
    if has_pending_action:
        lines.append(f"- **{loc['action_pending']}**")

    # Append technical details from baseline when intent returned specialized analysis
    detail_lines = [
        ln
        for ln in english_reply.splitlines()
        if ln.strip()
        and not ln.startswith("Project **")
        and not ln.startswith("- **Site & owners**")
        and not ln.startswith("- **Selected / latest layout")
        and not ln.startswith("- **Layouts**")
        and not ln.startswith("- **Voting status**")
        and not ln.startswith("- **Missing project info")
        and not ln.startswith("- **Planning survey checks")
        and not ln.startswith("_Note:")
    ]
    if detail_lines:
        lines.extend(detail_lines[:6])

    lines.append(f"_{loc['disclaimer']}_")
    return "\n".join(lines)
