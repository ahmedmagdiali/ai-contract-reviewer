"""Synthetic contracts for benchmarking (no customer data). Facts are known, so answers can be checked."""

EN_CLAUSES = [
    ("1. PARTIES AND DEFINITIONS", "This Master Services Agreement (the \"Agreement\") is made between Acme Software LLC, a company registered in Riyadh (the \"Provider\"), and Gulf Trading Co., a company registered in Jeddah (the \"Client\"). \"Services\" means the software maintenance, hosting and support services described in Schedule A. \"Business Day\" means a day other than Friday, Saturday or a public holiday in the Kingdom of Saudi Arabia. \"Confidential Information\" means all non-public information disclosed by either party."),
    ("2. SCOPE OF SERVICES", "The Provider shall deliver the Services in accordance with Schedule A and the Service Levels in Schedule B. The Provider shall assign a dedicated account manager within 10 Business Days of the Effective Date. Any change to the scope of Services requires a written change request signed by both parties. The Provider may subcontract hosting services only with the Client's prior written consent, which shall not be unreasonably withheld."),
    ("3. TERM AND RENEWAL", "This Agreement starts on 1 January 2027 (the \"Effective Date\") and continues for an initial term of 24 months. It renews automatically for successive 12-month periods unless either party gives written notice of non-renewal at least 90 days before the end of the then-current term."),
    ("4. FEES AND PAYMENT", "The Client shall pay a monthly fee of USD 4,000 for the Services. The Provider shall invoice monthly in advance. The Client shall pay each undisputed invoice within 30 days of receipt. The Provider may increase fees once per renewal period by no more than 5%, with 60 days written notice."),
    ("5. LATE PAYMENT", "Amounts not paid when due bear interest at 2% per month until paid. If any undisputed amount remains unpaid for more than 45 days after its due date, the Provider may suspend the Services after giving 10 Business Days written notice."),
    ("6. SERVICE LEVELS AND CREDITS", "The Provider shall ensure monthly availability of at least 99.5%. If availability falls below 99.5%, the Client is entitled to a service credit of 5% of the monthly fee; below 98%, a credit of 10%. Service credits are the Client's sole and exclusive remedy for availability failures. Critical incidents must receive a response within 4 hours."),
    ("7. CONFIDENTIALITY", "Each party shall keep the other party's Confidential Information confidential and use it only to perform this Agreement. These obligations survive for 5 years after termination. Disclosure required by law is permitted with prompt notice to the other party where lawful."),
    ("8. INTELLECTUAL PROPERTY", "The Provider retains all intellectual property rights in its software and tools. Deliverables created specifically for the Client become the Client's property upon full payment of the related fees. The Provider grants the Client a non-exclusive licence to use the software during the term."),
    ("9. DATA PROTECTION", "The Provider shall process personal data only on the Client's documented instructions and in compliance with the Personal Data Protection Law. The Provider shall notify the Client of any personal data breach within 72 hours of becoming aware of it."),
    ("10. LIABILITY", "The Provider's total liability under this Agreement is limited to the fees paid by the Client in the 12 months preceding the claim. Neither party is liable for indirect or consequential losses. The Client shall indemnify the Provider against all third-party claims arising from the Client's use of the Services, without limit."),
    ("11. TERMINATION", "Either party may terminate this Agreement for convenience with 60 days written notice. Either party may terminate immediately by written notice if the other party commits a material breach that is not remedied within 30 days of notice. On termination the Client shall pay all fees due up to the termination date."),
    ("12. GENERAL", "This Agreement is governed by the laws of the Kingdom of Saudi Arabia. Disputes shall be resolved by arbitration in Riyadh. Neither party may assign this Agreement without the other's consent. The Provider shall maintain professional liability insurance of at least USD 1,000,000. SCHEDULE B NOTE: invoices are payable within 45 days of receipt."),
]

AR_CLAUSES = [
    ("المادة 1: الأطراف والتعريفات", "أُبرمت هذه الاتفاقية بين شركة أكمي للبرمجيات المحدودة، المسجلة في الرياض (\"المزوّد\")، وشركة الخليج للتجارة، المسجلة في جدة (\"العميل\"). يُقصد بـ\"الخدمات\" خدمات صيانة البرمجيات والاستضافة والدعم الموضحة في الملحق (أ). ويُقصد بـ\"يوم العمل\" أي يوم عدا الجمعة والسبت والعطلات الرسمية في المملكة العربية السعودية."),
    ("المادة 2: نطاق الخدمات", "يلتزم المزوّد بتقديم الخدمات وفقاً للملحق (أ) ومستويات الخدمة الواردة في الملحق (ب). ويعيّن المزوّد مدير حساب مخصصاً خلال 10 أيام عمل من تاريخ السريان. ولا يجوز تعديل نطاق الخدمات إلا بطلب تغيير مكتوب يوقعه الطرفان."),
    ("المادة 3: المدة والتجديد", "يسري هذا العقد اعتباراً من 1 يناير 2027 لمدة أولية قدرها 24 شهراً، ويتجدد تلقائياً لفترات متتالية مدة كل منها 12 شهراً ما لم يُخطر أحد الطرفين الآخر كتابياً بعدم التجديد قبل 90 يوماً على الأقل من نهاية المدة السارية."),
    ("المادة 4: الرسوم والدفع", "يدفع العميل رسوماً شهرية قدرها 15,000 ريال سعودي مقابل الخدمات. ويصدر المزوّد الفواتير شهرياً مقدماً. ويلتزم العميل بسداد كل فاتورة غير متنازع عليها خلال 30 يوماً من استلامها. ويجوز للمزوّد زيادة الرسوم مرة واحدة في كل فترة تجديد بما لا يتجاوز 5% بإشعار كتابي مدته 60 يوماً."),
    ("المادة 5: التأخر في السداد", "تستحق على المبالغ غير المسددة في مواعيدها فائدة بنسبة 2% شهرياً حتى السداد. وإذا ظل أي مبلغ غير متنازع عليه دون سداد لأكثر من 45 يوماً بعد تاريخ استحقاقه، جاز للمزوّد تعليق الخدمات بعد إشعار كتابي مدته 10 أيام عمل."),
    ("المادة 6: مستويات الخدمة والتعويضات", "يضمن المزوّد توافر الخدمة بنسبة لا تقل عن 99.5% شهرياً. وإذا انخفض التوافر عن 99.5% استحق العميل خصماً قدره 5% من الرسوم الشهرية، وإذا انخفض عن 98% استحق خصماً قدره 10%. وتُعد هذه الخصومات التعويض الوحيد والحصري للعميل عن انقطاع الخدمة."),
    ("المادة 7: السرية", "يلتزم كل طرف بالحفاظ على سرية المعلومات السرية للطرف الآخر وعدم استخدامها إلا لتنفيذ هذا العقد. وتستمر هذه الالتزامات لمدة 5 سنوات بعد انتهاء العقد."),
    ("المادة 8: الملكية الفكرية", "يحتفظ المزوّد بجميع حقوق الملكية الفكرية في برمجياته وأدواته. وتنتقل ملكية المخرجات المعدة خصيصاً للعميل إليه عند سداد الرسوم المتعلقة بها كاملة."),
    ("المادة 9: حماية البيانات", "يعالج المزوّد البيانات الشخصية وفقاً لتعليمات العميل الموثقة ونظام حماية البيانات الشخصية، ويُخطر العميل بأي اختراق للبيانات الشخصية خلال 72 ساعة من علمه به."),
    ("المادة 10: المسؤولية", "تقتصر المسؤولية الإجمالية للمزوّد بموجب هذا العقد على الرسوم التي دفعها العميل خلال الاثني عشر شهراً السابقة للمطالبة. ويلتزم العميل بتعويض المزوّد عن جميع مطالبات الغير الناشئة عن استخدامه للخدمات دون حد أقصى."),
    ("المادة 11: الإنهاء", "يجوز لأي من الطرفين إنهاء هذا العقد دون سبب بإشعار كتابي مدته 60 يوماً. ويجوز لأي طرف الإنهاء فوراً إذا ارتكب الطرف الآخر إخلالاً جوهرياً لم يُعالَج خلال 30 يوماً من إخطاره."),
    ("المادة 12: أحكام عامة", "يخضع هذا العقد لأنظمة المملكة العربية السعودية، وتُحل النزاعات بالتحكيم في الرياض. ويلتزم المزوّد بالاحتفاظ بتأمين مسؤولية مهنية لا يقل عن 4,000,000 ريال. ملاحظة الملحق (ب): تُسدد الفواتير خلال 45 يوماً من استلامها."),
]


def pages_from(clauses, repeat: int = 1, filler: str = ""):
    """One clause per page (page N = clause N), optionally padded to reach realistic page sizes."""
    pages = []
    for r in range(repeat):
        for heading, body in clauses:
            label = heading if r == 0 else f"{heading} (ANNEX {r})"
            pages.append(f"{label}\n{body}\n{filler}")
    return pages


EN_FILLER = (
    "Each party shall perform its obligations under this clause in good faith, with reasonable skill and care, and in "
    "accordance with good industry practice. Notices under this clause shall be in writing and delivered by hand, "
    "courier or email to the addresses set out in the schedule of contacts, and are effective on receipt. "
) * 4
AR_FILLER = (
    "يلتزم كل طرف بتنفيذ التزاماته بموجب هذه المادة بحسن نية وبالعناية والمهارة المعقولتين ووفقاً لأفضل الممارسات المهنية. "
    "وتكون الإشعارات بموجب هذه المادة مكتوبة وتُسلَّم باليد أو بالبريد السريع أو البريد الإلكتروني إلى العناوين الواردة في ملحق جهات الاتصال. "
) * 4

EN_MEDIUM = pages_from(EN_CLAUSES, 1, EN_FILLER)        # 12 pages, under the 60,000-char budget: whole contract sent
AR_MEDIUM = pages_from(AR_CLAUSES, 1, AR_FILLER)        # 12 pages, Arabic
EN_LONG = pages_from(EN_CLAUSES, 4, EN_FILLER * 2)      # 48 pages, over budget: keyword-narrowed
