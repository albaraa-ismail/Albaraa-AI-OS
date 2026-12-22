import json
import re
from concurrent.futures import ThreadPoolExecutor

import httpx
import pendulum
from bs4 import BeautifulSoup
from hijridate import Gregorian

from core.config import get_system_prompt_with_constraints
from core.core_ai import ai_ask, ai_ask_json, sb

try:
    from ddgs import DDGS
except ImportError:
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        DDGS = None

try:
    import wikipediaapi
except ImportError:
    wikipediaapi = None

try:
    import yfinance as yf
except ImportError:
    yf = None

try:
    import arxiv
except ImportError:
    arxiv = None

try:
    from semanticscholar import SemanticScholar
except ImportError:
    SemanticScholar = None

try:
    import trafilatura
except ImportError:
    trafilatura = None

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

ACADEMIC_TRIGGERS = (
    "بحث", "علمي", "دراسة", "ورقة", "أكاديمي", "اكاديمي", "مراجع", "تخرج",
    "منهجية", "دراسات سابقة", "أدبيات", "paper", "arxiv", "research", "thesis", "literature",
)

EXCEL_TRIGGERS = (
    "اكسل", "إكسل", "excel", "جدول", "بيانات", "ميزانية", "مبيعات", "مخزون", "حسابات", "مؤشرات", "kpi",
)

PPTX_TRIGGERS = (
    "بوربوينت", "عرض تقديمي", "شرائح", "pptx", "powerpoint", "عرض", "تقديم",
)

TECH_APP_TRIGGERS = (
    "كود", "برمجة", "بايثون", "python", "api", "github", "render", "docker", "sql",
    "موقع", "تطبيق", "برنامج", "نظام", "أتمتة", "معمارية", "هندسة", "خوارزمية", "وكيل", "وكلاء",
)

def _today_stamp() -> str:
    now = pendulum.now("Asia/Riyadh")
    h = Gregorian(now.year, now.month, now.day).to_hijri()
    return f"{h.day}/{h.month}/{h.year}هـ ({now.format('YYYY-MM-DD')}م)"

def _scrape_url(url: str, max_chars: int = 6000) -> str:
    valid_prefixes = ("http" + ":", "https" + ":")
    if not url or not url.startswith(valid_prefixes):
        return ""
    try:
        with httpx.Client(timeout=6.0, follow_redirects=True, headers=HEADERS) as client:
            res = client.get(url)
            if res.status_code != 200 or "text/html" not in res.headers.get("content-type", ""):
                return ""
            html_body = res.text

        if trafilatura is not None:
            extracted = trafilatura.extract(html_body, include_comments=False, include_tables=True)
            if extracted and len(extracted.strip()) > 120:
                return extracted.strip()[:max_chars]

        soup = BeautifulSoup(html_body, "lxml")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        text = " ".join(soup.get_text(" ", strip=True).split())
        return text[:max_chars]
    except Exception:
        return ""

class ResearchAgent:
    """الرفيق التقني ومحرك المعرفة الشامل: يدعم البحوث الكبرى (40+ صفحة)، الإكسل، البوربوينت، المواقع، والبرامج."""

    def __init__(self) -> None:
        self.wiki_ar = wikipediaapi.Wikipedia(user_agent="AlbaraaTechCopilot/4.0", language="ar") if wikipediaapi else None
        self.wiki_en = wikipediaapi.Wikipedia(user_agent="AlbaraaTechCopilot/4.0", language="en") if wikipediaapi else None

    def search_web(self, query: str, max_results: int = 6, region: str = "sa-ar") -> list[dict[str, str]]:
        if DDGS is None:
            return []
        try:
            with DDGS() as ddgs:
                raw = list(ddgs.text(query, region=region, max_results=max_results))
                if not raw:
                    raw = list(ddgs.text(query, max_results=max_results))
                return [
                    {
                        "title": str(item.get("title", "")).strip(),
                        "href": str(item.get("href", "")).strip(),
                        "body": str(item.get("body", "")).strip(),
                    }
                    for item in raw
                    if item.get("href")
                ]
        except Exception as exc:
            print(f"Search Err: {exc}", flush=True)
            return []

    def _fetch_wikipedia(self, query: str) -> str:
        if not self.wiki_ar:
            return ""
        try:
            clean_q = re.sub(r"\b(?:ما هو|ما هي|من هو|من هي|تعريف|معلومات عن|نبذة عن|شرح)\b", "", query).strip()
            if len(clean_q) < 2:
                return ""
            page = self.wiki_ar.page(clean_q)
            if not page.exists() and self.wiki_en:
                page = self.wiki_en.page(clean_q)
            if page.exists() and page.summary:
                return f"📖 [موسوعة ويكيبيديا - {page.title}]:\n{page.summary[:2000]}"
        except Exception:
            pass
        return ""
    def _fetch_market_snapshot(self, query: str) -> str:
        if yf is None:
            return ""
        low = query.lower()
        tickers = {}
        if any(k in low for k in ("ذهب", "gold")):
            tickers["الذهب (Gold)"] = "GC=F"
        if any(k in low for k in ("نفط", "بترول", "oil", "برنت")):
            tickers["نفط برنت (Brent)"] = "BZ=F"
        if any(k in low for k in ("بيتكوين", "bitcoin", "btc", "عملات رقمية")):
            tickers["بيتكوين (BTC)"] = "BTC-USD"
        if any(k in low for k in ("أرامكو", "ارامكو", "aramco")):
            tickers["أرامكو السعودية (2222.SR)"] = "2222.SR"
        if any(k in low for k in ("الراجحي", "alrajhi")):
            tickers["مصرف الراجحي (1120.SR)"] = "1120.SR"
        if any(k in low for k in ("تاسي", "تداول", "tasi")):
            tickers["مؤشر تاسي (TASI)"] = "^TASI.SR"
        if any(k in low for k in ("دولار", "ريال", "usd", "sar")):
            tickers["الدولار مقابل الريال"] = "SAR=X"

        if not tickers:
            return ""
        lines = []
        for label, sym in list(tickers.items())[:3]:
            try:
                hist = yf.Ticker(sym).history(period="1d")
                if not hist.empty:
                    price = round(float(hist["Close"].iloc[-1]), 2)
                    lines.append(f"• {label}: {price}")
            except Exception:
                continue
        return "📈 [بيانات الأسواق الحية]:\n" + "\n".join(lines) if lines else ""

    def _fetch_academic_papers(self, query: str, limit_per_source: int = 6) -> list[dict[str, str]]:
        papers: list[dict[str, str]] = []
        en_q = ai_ask(
            query,
            "Extract 4 to 6 precise English academic search keywords only (no punctuation):",
            mode="fast",
        ).strip()
        en_q = re.sub(r"[^a-zA-Z0-9\s]", "", en_q).strip() or "Artificial Intelligence Multi-Agent Systems"

        if arxiv is not None:
            try:
                client = arxiv.Client()
                search = arxiv.Search(query=en_q, max_results=limit_per_source, sort_by=arxiv.SortCriterion.Relevance)
                for r in client.results(search):
                    yr = str(r.published.year) if r.published else "2026"
                    authors = ", ".join(a.name for a in (r.authors or [])[:3]) or "Unknown Author"
                    papers.append({
                        "source": "ArXiv",
                        "title": r.title.strip(),
                        "authors": authors,
                        "year": yr,
                        "url": r.entry_id or "",
                        "abstract": (r.summary or "").replace("\n", " ").strip()[:2500],
                    })
            except Exception:
                pass
        if SemanticScholar is not None:
            try:
                sch = SemanticScholar(timeout=10)
                results = sch.search_paper(en_q, limit=limit_per_source)
                for item in results:
                    if item.title and item.year:
                        authors = ", ".join(a.name for a in (item.authors or [])[:3] if getattr(a, "name", None)) or "Unknown Author"
                        papers.append({
                            "source": "SemanticScholar",
                            "title": item.title.strip(),
                            "authors": authors,
                            "year": str(item.year),
                            "url": item.url or "",
                            "abstract": (item.abstract or "").replace("\n", " ").strip()[:2500],
                        })
            except Exception:
                pass

        return papers
    def _enrich_sources(self, sources: list[dict[str, str]], top_n: int = 4) -> list[dict[str, str]]:
        top_urls = [s["href"] for s in sources[:top_n]]
        with ThreadPoolExecutor(max_workers=top_n) as pool:
            extracted = list(pool.map(lambda u: _scrape_url(u, max_chars=6000), top_urls))
        for idx, content in enumerate(extracted):
            if len(content) > 150:
                sources[idx]["full_text"] = content
        return sources

    def build_long_thesis(self, topic: str, chapters_count: int = 3, project_id: str = "") -> str:
        """بناء بحث أكاديمي ضخم (40+ صفحة) من ثلاثة فصول رئيسية مع تطبيق القيود الصارمة والحفظ التراكمي."""
        papers = self._fetch_academic_papers(topic, limit_per_source=6)
        refs_context = "\n\n".join(
            f"[{i}] ({p['authors']}, {p['year']}) - {p['title']}\nالرابط: {p['url']}\nالملخص العلمي الكامل: {p['abstract']}"
            for i, p in enumerate(papers, 1)
        )

        outline_sys = get_system_prompt_with_constraints(
            "أنت بروفيسور ومشرف أكاديمي متخصص في هيكلة الرسائل العلمية وفق خطة الفصول الثلاثة المعتمدة.",
            is_academic=True,
        )
        outline_prompt = (
            f"صمم خطة بحث أكاديمي ضخم (مستهدف 40+ صفحة) حول: {topic}\n"
            f"قسّم البحث إلى {chapters_count} فصول رئيسية فقط (يُمنع الزيادة عن {chapters_count} فصول)، وتحت كل فصل 4 مباحث تفصيلية.\n"
            'أرجع JSON فقط بهذا الهيكل: {"title": "عنوان البحث", "chapters": [{"name": "الفصل الأول: ...", "sections": ["المبحث 1...", "المبحث 2...", "المبحث 3...", "المبحث 4..."]}]}'
        )
        plan = ai_ask_json(outline_prompt, outline_sys)
        chapters = (plan or {}).get("chapters") or [
            {"name": "الفصل الأول: الإطار العام للدراسة", "sections": ["مقدمة الدراسة", "مشكلة الدراسة وأسئلتها", "أهداف وأهمية الدراسة", "منهجية الدراسة وحدودها"]},
            {"name": "الفصل الثاني: الإطار النظري والدراسات السابقة", "sections": ["المفاهيم الأساسية", "تحليل الدراسات السابقة", "المقارنة المنهجية", "الفجوة البحثية"]},
            {"name": "الفصل الثالث: التحليل والنتائج والخاتمة", "sections": ["التحليل التطبيقي", "مناقشة النتائج", "التوصيات المستقبلية", "الخاتمة"]},
        ]

        section_sys = get_system_prompt_with_constraints(
            "أنت باحث أكاديمي تكتب فصلاً من أطروحة علمية كبرى. اكتب بتحليل عميق، فقرات مترابطة، وتوثيق صارم من المراجع المرفقة دون اختصار أو حذف.",
            is_academic=True,
        )

        pid = project_id or f"thesis_{int(pendulum.now().timestamp())}"
        full_sections: list[str] = [f"# {(plan or {}).get('title', topic)}\n\n"]

        for ch_idx, ch in enumerate(chapters, 1):
            ch_name = ch.get("name", f"الفصل {ch_idx}")
            full_sections.append(f"\n## {ch_name}\n")
            for sec_name in ch.get("sections", []):
                sec_prompt = (
                    f"موضوع البحث الكلي: {topic}\n"
                    f"الفصل الحالي: {ch_name}\n"
                    f"المبحث المطلوب كتابته الآن بالتفصيل الأكاديمي المعمق (800 إلى 1000 كلمة): {sec_name}\n\n"
                    f"المراجع العلمية المتاحة (استخدمها حصراً في التوثيق بصيغة (المؤلف، السنة)):\n{refs_context}"
                )
                sec_text = ai_ask(
                    sec_prompt,
                    section_sys,
                    temperature=0.3,
                    mode="arabic",
                ) or ""
                block = f"### {sec_name}\n\n{sec_text}\n"
                full_sections.append(block)
                sb("POST", "self_learning_logs", {
                    "user_role": f"thesis_chunk:{pid}",
                    "lesson_learned": block,
                    "is_active": True,
                })

        if papers:
            apa_list = "\n".join(
                f"{i}. {p['authors']} ({p['year']}). *{p['title']}*. {p['source']}. {p['url']}"
                for i, p in enumerate(papers, 1)
            )
            full_sections.append(f"\n## قائمة المراجع العلمية (APA)\n\n{apa_list}")

        return "\n".join(full_sections)
    def _research_for_excel(self, query: str, evidence: str) -> str:
        """محرك هندسة البيانات والجداول الحقيقية لبرامج Excel ولوحات المؤشرات."""
        prompt = (
            f"الطلب: {query}\n\nالبيانات الحية المستخرجة:\n{evidence}\n\n"
            "بصفتك مهندس بيانات ومحلل مالي خبير في Excel، استخرج وصمم هيكل بيانات متكامل يشمل:\n"
            "1. الجداول الرئيسية بأرقام حقيقية وموثقة (أو تقديرات معيارية دقيقة مبنية على السوق السعودي والعالمي).\n"
            "2. المعادلات الحسابية المقترحة (SUM, AVERAGE, IF, XLOOKUP, نسب النمو).\n"
            "3. مؤشرات الأداء الرئيسية (KPIs) والرسوم البيانية المناسبة لكل جدول."
        )
        return ai_ask(prompt, "أنت خبير هندسة بيانات وبناء أنظمة Excel متقدمة.", temperature=0.2, mode="arabic")

    def _research_for_pptx(self, query: str, evidence: str) -> str:
        """محرك هندسة العروض التقديمية الاحترافية (10-14 شريحة غنية بالحقائق)."""
        prompt = (
            f"موضوع العرض التقديمي: {query}\n\nالمصادر والحقائق المجمعة:\n{evidence}\n\n"
            "صمم محتوى عرض تقديمي تنفيذي متكامل مكون من 12 شريحة، بحيث تحتوي كل شريحة على:\n"
            "- عنوان جذاب ومختصر.\n"
            "- 4 نقاط مركزة مدعومة بالأرقام والإحصاءات الحقيقية من المصادر.\n"
            "- مقترح بصري (رسم بياني، جدول مقارنة، أو أيقونة توضيحية)."
        )
        return ai_ask(prompt, "أنت مستشار استراتيجي ومصمم عروض تقديمية تنفيذية.", temperature=0.25, mode="arabic")

    def _research_for_tech_app(self, query: str, evidence: str) -> str:
        """محرك الرفيق التقني لبناء البرامج، المواقع، الأنظمة، وحل المشاكل البرمجية."""
        prompt = (
            f"المهمة التقنية / البرمجية: {query}\n\nأحدث التوثيقات والمصادر الهندسية:\n{evidence}\n\n"
            "بصفتك كبير مهندسي برمجيات ومعماري أنظمة (Tech Lead)، قدّم حلاً هندسياً متكاملاً يشمل:\n"
            "1. المعمارية التقنية المقترحة وأفضل المكتبات الحديثة لعام 2026.\n"
            "2. خطوات التنفيذ والربط العملي.\n"
            "3. الأكواد البرمجية الكاملة والجاهزة للتشغيل الفوري دون اختصار أو حذف."
        )
        return ai_ask(prompt, "أنت رفيق تقني ومهندس برمجيات متكامل (Full-Stack & AI Architect).", temperature=0.2, mode="coding")

    def deep_research(self, query: str, max_results: int = 6) -> str:
        low = query.lower()
        is_long_thesis = any(k in low for k in (
            "40 ورقة", "أربعين ورقة", "اربعين ورقة", "40 صفحة", "أربعين صفحة", "اربعين صفحة",
            "بحث شامل", "بحث متكامل", "أطروحة", "رسالة", "فصول",
        ))
        if is_long_thesis:
            return self.build_long_thesis(query, chapters_count=3)

        is_excel = any(k in low for k in EXCEL_TRIGGERS)
        is_pptx = any(k in low for k in PPTX_TRIGGERS)
        is_tech = any(k in low for k in TECH_APP_TRIGGERS)
        is_academic = any(k in low for k in ACADEMIC_TRIGGERS)

        en_query = ai_ask(
            query,
            "Translate this request into a precise English search query for data, docs, or papers (max 8 words):",
            mode="fast",
        ).strip() or query

        with ThreadPoolExecutor(max_workers=4) as executor:
            f_web_ar = executor.submit(self.search_web, query, max_results, "sa-ar")
            f_web_en = executor.submit(self.search_web, en_query, max_results, "wt-wt")
            f_wiki = executor.submit(self._fetch_wikipedia, query)
            f_mkt = executor.submit(self._fetch_market_snapshot, query)
            f_sci = executor.submit(self._fetch_academic_papers, query, 5) if is_academic else None

            sources = f_web_ar.result() + f_web_en.result()
            wiki_ctx = f_wiki.result()
            mkt_ctx = f_mkt.result()
            papers = f_sci.result() if f_sci else []

        sci_ctx = ""
        if papers:
            sci_ctx = "🔬 [الدراسات والأوراق العلمية المحكّمة]:\n" + "\n\n".join(
                f"• ({p['authors']}, {p['year']}) — {p['title']}\nالرابط: {p['url']}\nالملخص: {p['abstract'][:1500]}"
                for p in papers
            )

        extra_blocks = [b for b in (mkt_ctx, wiki_ctx, sci_ctx) if b]

        if not sources and not extra_blocks:
            sys_fallback = get_system_prompt_with_constraints(
                f"التاريخ اليوم: {_today_stamp()}. أجب بعمق واحترافية باللغة العربية:",
                is_academic=is_academic,
            )
            return ai_ask(query, sys_fallback, mode="arabic")

        enriched = self._enrich_sources(sources, top_n=4) if sources else []
        web_evidence = "\n\n".join(
            f"[{i}] {s['title']}\nالرابط: {s['href']}\nالمقتطف: {s['body']}\n"
            + (f"المحتوى الكامل المستخرج: {s['full_text']}" if s.get("full_text") else "")
            for i, s in enumerate(enriched, 1)
        )
        full_evidence = "\n\n".join(extra_blocks + ([web_evidence] if web_evidence else []))

        if is_excel:
            synthesis = self._research_for_excel(query, full_evidence)
        elif is_pptx:
            synthesis = self._research_for_pptx(query, full_evidence)
        elif is_tech and not is_academic:
            synthesis = self._research_for_tech_app(query, full_evidence)
        else:
            base_sys = (
                f"أنت باحث أكاديمي ومدقق مراجع علمية. التاريخ الفعلي اليوم: {_today_stamp()}.\n"
                "اكتب تحليلاً أكاديمياً رصيناً ومفصلاً يعتمد حصرياً على المصادر والأوراق العلمية المرفقة، مع توثيق كل فكرة بصيغة (المؤلف، السنة) أو رقم المرجع [1]."
            )
            sys_prompt = get_system_prompt_with_constraints(base_sys, is_academic=is_academic)
            synthesis = ai_ask(
                f"الطلب: {query}\n\nالمصادر والأوراق العلمية المجمعة:\n{full_evidence}",
                sys_prompt,
                temperature=0.25,
                mode="arabic",
            )

        citations = "\n".join(f"• [{i}] {s['title']} — {s['href']}" for i, s in enumerate(enriched, 1))
        if papers:
            citations += "\n" + "\n".join(f"• ({p['authors']}, {p['year']}) {p['title']} — {p['url']}" for p in papers)
        footer = f"\n\n🔗 *المصادر والمراجع الموثقة:*\n{citations}" if citations else ""
        return f"📚 *نتائج الاستقصاء والهندسة الذكية ({_today_stamp()}):*\n\n{synthesis}{footer}"
