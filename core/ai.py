"""UniBase AI — tabiiy tildagi (o'zbekcha) savollarni ma'lumotlar bazasi so'rovlariga aylantiruvchi modul.

Ishlash tartibi:
  1. Savol normallashtiriladi (kichik harf, apostroflar bir xil ko'rinishga keltiriladi).
  2. Savoldan obyektlar (entity) ajratiladi: fakultet, yo'nalish, guruh, kurs, to'lov turi,
     holat, jins, ta'lim shakli, viloyat, talaba ID.
  3. Niyat (intent) aniqlanadi: sanash, kurslar/fakultetlar kesimi, nisbat, yillar bo'yicha
     taqqoslash, reyting, davomat, tavsiyalar, talaba qidirish.
  4. Django ORM orqali SQL so'rov bajariladi va natija matn + diagramma + SQL ko'rinishida qaytariladi.

Modul internetga ulanmasdan ishlaydi (tashqi API talab qilinmaydi).
"""
import re
from urllib.parse import urlencode

from django.db.models import Count, Q

from . import services as S
from .models import (Fakultet, Guruh, KontingentArxivi, OquvYili, Talaba, Tuman, Viloyat, Yonalish)

APOS = str.maketrans({"ʻ": "'", "ʼ": "'", "’": "'", "‘": "'", "`": "'", "´": "'"})

FAK_SINONIM = {
    "IT": ["axborot texnolog", "it fakultet", "it ", " it", "kompyuter", "informatika"],
    "IQ": ["iqtisod"],
    "FL": ["filolog", "til fakultet"],
    "PD": ["pedagog"],
    "TF": ["tabiiy"],
    "TX": ["texnika", "muhandislik fakultet"],
}
HOLAT = [("akademik ta'til", "tatilda"), ("ta'til", "tatilda"), ("chetlat", "chetlatilgan"),
         ("chetlash", "chetlatilgan"), ("haydal", "chetlatilgan"), ("bitir", "bitirgan"), ("faol", "faol")]
JINS = [("qiz", "A"), ("ayol", "A"), ("o'g'il", "E"), ("yigit", "E"), ("erkak", "E")]
SHAKL = ["kunduzgi", "sirtqi", "kechki"]

TEZKOR = [
    "Fakultetlar bo'yicha statistika",
    "Kurslar kesimida talabalar",
    "Grant va kontrakt nisbati",
    "O'tgan yillar bilan taqqoslash",
]
QOSHIMCHA = [
    "Axborot texnologiyalari fakultetida nechta grant asosida o'qiydigan talaba bor?",
    "Iqtisodiyot fakultetida 2-kursda nechta qiz bor?",
    "Akademik ta'tildagi talabalar soni fakultetlar bo'yicha",
    "Eng ko'p talaba qaysi viloyatdan?",
    "Eng katta guruhlar qaysilar?",
    "Sirtqi ta'limda nechta talaba o'qiydi?",
    "Davomat qanday?",
    "Tavsiyalar bering",
]


def norm(s):
    return " " + re.sub(r"\s+", " ", (s or "").translate(APOS).lower()).strip() + " "


def _fakultet(q):
    for f in Fakultet.objects.all():
        keys = FAK_SINONIM.get(f.kod, []) + [f.nomi.lower().split()[0][:6], f.qisqa_nomi.lower()]
        if f.kod != "IT" and any(k and k in q for k in keys):
            return f
        if f.kod == "IT" and any(k in q for k in FAK_SINONIM["IT"]):
            return f
    return None


def _yonalish(q):
    best = None
    for y in Yonalish.objects.only("id", "nomi", "daraja"):
        n = y.nomi.lower().translate(APOS)
        i = q.find(n)
        if len(n) < 5 or i < 0 or q[i + len(n):].lstrip().startswith("fakultet"):
            continue
        # Bir so'zli nomlar ("Statistika", "Tarix") faqat "yo'nalish" so'zi bilan birga ishlatilsa olinadi
        if " " not in n and "yo'nalish" not in q:
            continue
        if best is None or len(n) > len(best.nomi):
            best = y
    return best


def _viloyat(q):
    for v in Viloyat.objects.all():
        n = v.nomi.lower().translate(APOS)
        if n in q:
            return v
    for v in Viloyat.objects.all():
        stem = v.nomi.lower().translate(APOS).split()[0][:6]
        if stem in q and "toshkent" not in stem:
            return v
    return None


def ajrat(savol):
    q = norm(savol)
    e = {"q": q}
    if m := re.search(r"\bu\d{8}\b", q):
        e["talaba_id"] = m.group(0).upper()
    if m := re.search(r"\b([a-z]{2})-(\d{2})-(\d{2})\b", q):
        e["guruh"] = Guruh.objects.filter(nomi__iexact=m.group(0)).first()
    if m := re.search(r"(\d)\s*-?\s*kurs", q):
        e["kurs"] = int(m.group(1))
    if "grant" in q and "kontrakt" not in q:
        e["tolov"] = "grant"
    elif ("kontrakt" in q or "shartnoma" in q) and "grant" not in q:
        e["tolov"] = "kontrakt"
    for k, v in HOLAT:
        if k in q:
            e["holat"] = v
            break
    for k, v in JINS:
        if k in q:
            e["jins"] = v
            break
    for s in SHAKL:
        if s in q:
            e["shakl"] = s
    e["fakultet"] = _fakultet(q)
    e["yonalish"] = _yonalish(q)
    e["viloyat"] = _viloyat(q)
    return e


def _qs(e, holat_default=True):
    qs = Talaba.objects.all()
    if e.get("holat"):
        qs = qs.filter(holati=e["holat"])
    elif holat_default:
        qs = qs.filter(holati__in=S.KONTINGENT)
    if e.get("fakultet"):
        qs = qs.filter(guruh__yonalish__kafedra__fakultet=e["fakultet"])
    if e.get("yonalish"):
        qs = qs.filter(guruh__yonalish=e["yonalish"])
    if e.get("guruh"):
        qs = qs.filter(guruh=e["guruh"])
    if e.get("kurs"):
        qs = qs.filter(guruh__kurs=e["kurs"])
    if e.get("tolov"):
        qs = qs.filter(tolov_turi=e["tolov"])
    if e.get("jins"):
        qs = qs.filter(jins=e["jins"])
    if e.get("shakl"):
        qs = qs.filter(guruh__talim_shakli=e["shakl"])
    if e.get("viloyat"):
        qs = qs.filter(tuman__viloyat=e["viloyat"])
    return qs


def _tavsif(e):
    """Filtrlarning o'qiladigan tavsifi: 'IT fakultetida 2-kursda grant asosida'."""
    q = []
    if e.get("fakultet"):
        q.append(f"<b>{e['fakultet'].nomi}</b>da")
    if e.get("yonalish"):
        q.append(f"«{e['yonalish'].nomi}» yo'nalishida")
    if e.get("guruh"):
        q.append(f"<b>{e['guruh'].nomi}</b> guruhida")
    if e.get("kurs"):
        q.append(f"{e['kurs']}-kursda")
    if e.get("shakl"):
        q.append(f"{e['shakl']} ta'limda")
    if e.get("viloyat"):
        q.append(f"{e['viloyat'].nomi}dan")
    if e.get("tolov"):
        q.append(f"<b>{e['tolov']}</b> asosida o'qiydigan")
    if e.get("holat") and e["holat"] != "faol":
        q.append(dict(Talaba.Holati.choices)[e["holat"]].lower() + " holatidagi")
    if e.get("jins"):
        q.append("qiz" if e["jins"] == "A" else "yigit")
    return " ".join(q)


def _link(e):
    p = {}
    if e.get("fakultet"):
        p["fakultet"] = e["fakultet"].pk
    if e.get("guruh"):
        p["guruh"] = e["guruh"].pk
    if e.get("tolov"):
        p["tolov"] = e["tolov"]
    if e.get("holat"):
        p["holat"] = e["holat"]
    if e.get("shakl"):
        p["shakl"] = e["shakl"]
    return "?" + urlencode(p) if p else ""


def _sql(qs):
    try:
        return str(qs.query)
    except Exception:
        return ""


def _son(n):
    return f"{n:,}".replace(",", " ")


def _foiz(a, b):
    return f"{a * 100 / b:.1f}".replace(".", ",") + "%" if b else "0%"


def kontekst(fakultet=None):
    """O'ng paneldagi kartalar va 'kurslar kesimida' diagramma uchun ma'lumot."""
    e = {"fakultet": fakultet}
    qs = _qs(e)
    jami = qs.count()
    grant = qs.filter(tolov_turi="grant").count()
    kurs = {}
    for k, t, n in qs.values_list("guruh__kurs", "tolov_turi").annotate(n=Count("id")):
        kurs.setdefault(min(k, 4), {"grant": 0, "kontrakt": 0})[t] += n
    kurslar = sorted(kurs)
    return {
        "nomi": fakultet.nomi if fakultet else "Universitet bo'yicha",
        "fakultet": fakultet.pk if fakultet else None,
        "jami": jami, "grant": grant, "kontrakt": jami - grant,
        "grant_f": round(grant * 100 / jami, 1) if jami else 0,
        "labels": [f"{k}-kurs" for k in kurslar],
        "g": [kurs[k]["grant"] for k in kurslar], "k": [kurs[k]["kontrakt"] for k in kurslar],
    }


def javob(savol):
    """Asosiy funksiya: savolga javob lug'atini qaytaradi."""
    r = _javob(savol)
    m = r.get("matn", "")
    if m[:1].islower():
        r["matn"] = m[0].upper() + m[1:]
    return r


def _javob(savol):
    e = ajrat(savol)
    q = e["q"]
    tavsif = _tavsif(e)
    r = {"savol": savol, "fakultet": e["fakultet"].pk if e.get("fakultet") else None, "chart": None,
         "sql": "", "link": _link(e), "sarlavha": "Ma'lumotlar bazasi tahliliga ko'ra:"}

    # 1) Talabani ID bo'yicha topish
    if e.get("talaba_id"):
        t = Talaba.objects.select_related("guruh__yonalish__kafedra__fakultet").filter(talaba_id=e["talaba_id"]).first()
        if not t:
            r["matn"] = f"<b>{e['talaba_id']}</b> ID raqamli talaba topilmadi."
            return r
        r["matn"] = (f"<b>{t.fish}</b> ({t.talaba_id})<br>{t.guruh.yonalish.kafedra.fakultet.nomi}, "
                     f"{t.guruh.yonalish.nomi}, <b>{t.guruh.nomi}</b> guruhi, {t.guruh.kurs}-kurs.<br>"
                     f"To'lov turi: <b>{t.get_tolov_turi_display()}</b>. Holati: <b>{t.get_holati_display()}</b>.")
        r["havola"] = f"/talabalar/{t.pk}/"
        r["fakultet"] = t.guruh.yonalish.kafedra.fakultet_id
        return r

    # 2) Tavsiyalar
    if "tavsiya" in q or "maslahat" in q:
        return _tavsiyalar(r)

    # 3) Davomat
    if "davomat" in q or "qatnash" in q:
        from .reports import davomat_statistikasi
        gq = Guruh.objects.all()
        if e.get("fakultet"):
            gq = gq.filter(yonalish__kafedra__fakultet=e["fakultet"])
        if e.get("guruh"):
            gq = gq.filter(pk=e["guruh"].pk)
        if e.get("kurs"):
            gq = gq.filter(kurs=e["kurs"])
        jami, qold = davomat_statistikasi(gq)
        kim = tavsif or "Universitet bo'yicha"
        r["matn"] = (f"{kim} joriy semestrdagi davomat: <b>{_foiz(jami - qold, jami)}</b>.<br>"
                     f"O'tilgan talaba-darslar: {_son(jami)}, qoldirilgan: <b>{_son(qold)}</b>.")
        r["chart"] = {"type": "doughnut", "labels": ["Qatnashgan", "Qatnashmagan"], "data": [jami - qold, qold]}
        return r

    # 4) Yillar bo'yicha taqqoslash
    if any(k in q for k in ("o'tgan yil", "taqqos", "yillar", "dinamika", "o'sish")):
        yillar = list(OquvYili.objects.order_by("boshlanish"))
        lab, dat = [], []
        for y in yillar:
            if y.joriy:
                n = _qs({"fakultet": e.get("fakultet")}).count()
            else:
                a = KontingentArxivi.objects.filter(oquv_yili=y)
                if e.get("fakultet"):
                    a = a.filter(fakultet=e["fakultet"])
                n = sum(a.values_list("talabalar_soni", flat=True))
            lab.append(y.nomi)
            dat.append(n)
        osish = _foiz(dat[-1] - dat[-2], dat[-2]) if len(dat) > 1 else "—"
        r["matn"] = (f"{tavsif or 'Universitet'} talabalari soni {lab[0]} o'quv yilida {_son(dat[0])} nafar bo'lgan, "
                     f"joriy {lab[-1]} o'quv yilida <b>{_son(dat[-1])} nafar</b>.<br>"
                     f"O'tgan yilga nisbatan o'zgarish: <b>{'+' if dat[-1] >= dat[-2] else ''}{osish}</b>.")
        r["chart"] = {"type": "line", "labels": lab, "data": dat}
        return r

    # 5) Reyting: "eng ko'p / eng katta"
    if "eng " in q:
        if "viloyat" in q or "hudud" in q or "qayerdan" in q:
            rows = list(_qs(e).values_list("tuman__viloyat__nomi").annotate(n=Count("id")).order_by("-n")[:5])
            nom = "viloyat"
        elif "guruh" in q:
            rows = list(_qs(e).values_list("guruh__nomi").annotate(n=Count("id")).order_by("-n")[:5])
            nom = "guruh"
        elif "yo'nalish" in q:
            rows = list(_qs(e).values_list("guruh__yonalish__nomi").annotate(n=Count("id")).order_by("-n")[:5])
            nom = "yo'nalish"
        else:
            rows = list(_qs(e).values_list("guruh__yonalish__kafedra__fakultet__nomi").annotate(n=Count("id")).order_by("-n")[:6])
            nom = "fakultet"
        if not rows:
            r["matn"] = "Mos ma'lumot topilmadi."
            return r
        r["matn"] = (f"Talabalar soni bo'yicha eng katta {nom}: <b>{rows[0][0]}</b> — {_son(rows[0][1])} nafar.<br>"
                     + "<br>".join(f"{i}. {a} — {_son(b)}" for i, (a, b) in enumerate(rows[1:], 2)))
        r["chart"] = {"type": "bar", "labels": [x[0] for x in rows], "data": [x[1] for x in rows]}
        r["sql"] = _sql(_qs(e).values("tuman__viloyat__nomi").annotate(n=Count("id")).order_by("-n")) if nom == "viloyat" else ""
        return r

    # 6) Fakultetlar kesimida
    if not e.get("fakultet") and ("fakultetlar" in q or "fakultet bo'yicha" in q or "statistika" in q):
        qs = _qs(e)
        rows = list(qs.values_list("guruh__yonalish__kafedra__fakultet__nomi").annotate(n=Count("id"))
                    .order_by("guruh__yonalish__kafedra__fakultet_id"))
        jami = sum(n for _, n in rows)
        r["matn"] = (f"{tavsif.capitalize() + ' t' if tavsif else 'T'}alabalar fakultetlar bo'yicha (jami <b>{_son(jami)}</b>):<br>"
                     + "<br>".join(f"• {a}: <b>{_son(b)}</b> ({_foiz(b, jami)})" for a, b in rows))
        r["chart"] = {"type": "bar", "labels": [a.replace(" fakulteti", "") for a, _ in rows], "data": [b for _, b in rows]}
        r["sql"] = _sql(qs.values("guruh__yonalish__kafedra__fakultet__nomi").annotate(n=Count("id")))
        return r

    # 7) Kurslar kesimida
    if "kurs" in q and not e.get("kurs"):
        k = kontekst(e.get("fakultet"))
        r["matn"] = (f"{(e['fakultet'].nomi + 'da') if e.get('fakultet') else 'Universitetda'} talabalar kurslar kesimida:<br>"
                     + "<br>".join(f"• {l}: <b>{_son(g + kk)}</b> (grant {_son(g)}, kontrakt {_son(kk)})"
                                   for l, g, kk in zip(k["labels"], k["g"], k["k"])))
        r["chart"] = {"type": "bar2", "labels": k["labels"], "g": k["g"], "k": k["k"]}
        return r

    # 8) Asosiy: sanash
    qs = _qs(e)
    jami = qs.count()
    r["sql"] = _sql(qs.values("id"))
    if not tavsif:
        tavsif = "Universitetda"
    # Agar to'lov turi so'ralmagan bo'lsa — grant/kontrakt ulushini ham beramiz
    if e.get("tolov"):
        e2 = dict(e, tolov=None)
        umumiy = _qs(e2).count()
        r["matn"] = (f"{tavsif} talabalar soni: <b>{_son(jami)} nafar.</b><br><br>"
                     f"Umumiy talabalar soni: <b>{_son(umumiy)} nafar.</b><br>"
                     f"{e['tolov'].capitalize()} ulushi: <b>{_foiz(jami, umumiy)}</b>.")
        r["chart"] = {"type": "doughnut", "labels": ["Grant", "Kontrakt"],
                      "data": [jami, umumiy - jami] if e["tolov"] == "grant" else [umumiy - jami, jami]}
    else:
        g = qs.filter(tolov_turi="grant").count()
        nisbat = "nisbat" in q or "ulush" in q or "foiz" in q
        r["matn"] = (f"{tavsif} talabalar soni: <b>{_son(jami)} nafar.</b><br><br>"
                     f"Grant asosida: <b>{_son(g)}</b> ({_foiz(g, jami)}), kontrakt asosida: <b>{_son(jami - g)}</b> "
                     f"({_foiz(jami - g, jami)}).")
        if nisbat:
            r["sarlavha"] = "Grant va kontrakt nisbati:"
        r["chart"] = {"type": "doughnut", "labels": ["Grant", "Kontrakt"], "data": [g, jami - g]}
    if not any(e.get(k) for k in ("fakultet", "yonalish", "guruh", "kurs", "tolov", "holat", "jins", "shakl", "viloyat")) \
            and not any(k in q for k in ("talaba", "nisbat", "grant", "kontrakt", "nechta", "soni", "qancha")):
        r["matn"] = ("Savolingizni to'liq tushunmadim. Masalan, quyidagicha so'rang:<br>"
                     "• «IT fakultetida nechta grant talaba bor?»<br>• «2-kursda nechta qiz o'qiydi?»<br>"
                     "• «Eng ko'p talaba qaysi viloyatdan?»<br>• «O'tgan yillar bilan taqqoslash»")
        r["chart"] = None
        r["sarlavha"] = "Yordam"
    return r


def _tavsiyalar(r):
    """Ma'lumotlar asosida avtomatik xulosalar (insights)."""
    tavs = []
    # Akademik ta'til ulushi eng yuqori fakultet
    fq = Fakultet.objects.annotate(
        n=Count("kafedralar__yonalishlar__guruhlar__talabalar", filter=Q(kafedralar__yonalishlar__guruhlar__talabalar__holati__in=S.KONTINGENT)),
        t=Count("kafedralar__yonalishlar__guruhlar__talabalar", filter=Q(kafedralar__yonalishlar__guruhlar__talabalar__holati="tatilda")))
    f = max(fq, key=lambda x: x.t / x.n if x.n else 0)
    tavs.append(f"<b>{f.nomi}</b>da akademik ta'tildagi talabalar ulushi eng yuqori ({_foiz(f.t, f.n)}). "
                f"Sabablarini o'rganish tavsiya etiladi.")
    # Grant ulushi eng past yo'nalish (kamida 100 talaba)
    yq = [y for y in Yonalish.objects.annotate(
        n=Count("guruhlar__talabalar", filter=Q(guruhlar__talabalar__holati__in=S.KONTINGENT)),
        g=Count("guruhlar__talabalar", filter=Q(guruhlar__talabalar__holati__in=S.KONTINGENT, guruhlar__talabalar__tolov_turi="grant")))
        if y.n >= 100 and y.grant_mavjud]
    if yq:
        y = min(yq, key=lambda x: x.g / x.n)
        tavs.append(f"«{y.nomi}» yo'nalishida grant ulushi eng past ({_foiz(y.g, y.n)}). Grant kvotasini qayta ko'rib chiqish mumkin.")
    # Davomati eng past guruh
    from .reports import davomat_guruhlar
    eng = None
    for gid, (jami, q) in davomat_guruhlar(Guruh.objects.all()).items():
        if jami and (eng is None or (jami - q) / jami < eng[1]):
            eng = (Guruh.objects.get(pk=gid), (jami - q) / jami)
    if eng:
        foiz = f"{eng[1] * 100:.1f}".replace(".", ",")
        tavs.append(f"<b>{eng[0].nomi}</b> guruhida davomat eng past ({foiz}%). Kurator bilan ishlash tavsiya etiladi.")
    # Me'yordan katta guruhlar
    katta = Guruh.objects.annotate(n=Count("talabalar", filter=Q(talabalar__holati__in=S.KONTINGENT))).filter(n__gt=40).count()
    if katta:
        tavs.append(f"{katta} ta guruhda talabalar soni 40 nafardan oshgan. Guruhlarni bo'lish masalasini ko'rib chiqing.")
    r["sarlavha"] = "Ma'lumotlar asosidagi tavsiyalar:"
    r["matn"] = "<br>".join(f"{i}. {t}" for i, t in enumerate(tavs, 1))
    return r
