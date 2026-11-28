"""Biznes-mantiq: kontingent ko'rsatkichlari va buyruqlarni bajarish."""
from django.db import transaction
from django.db.models import Count, Q

from .models import Buyruq, Fakultet, KontingentArxivi, OquvYili, Talaba, TalabaHarakati, Yonalish

# Kontingentga kiruvchi holatlar (universitet ro'yxatidagi talabalar)
KONTINGENT = [Talaba.Holati.FAOL, Talaba.Holati.TATILDA]


def kontingent_qs():
    return Talaba.objects.filter(holati__in=KONTINGENT)


def fakultet_talabalari(yil=None):
    """[(fakultet, talabalar_soni, grant_soni)] — joriy yil uchun jonli, o'tgan yillar uchun arxivdan."""
    if yil is None or yil.joriy:
        f = "kafedralar__yonalishlar__guruhlar__talabalar"
        qs = Fakultet.objects.annotate(
            soni=Count(f, filter=Q(**{f + "__holati__in": KONTINGENT})),
            grant=Count(f, filter=Q(**{f + "__holati__in": KONTINGENT, f + "__tolov_turi": "grant"})),
        ).order_by("id")
        return [(x, x.soni, x.grant) for x in qs]
    arx = {a.fakultet_id: a for a in KontingentArxivi.objects.filter(oquv_yili=yil)}
    return [(x, arx[x.id].talabalar_soni if x.id in arx else 0, arx[x.id].grant_soni if x.id in arx else 0)
            for x in Fakultet.objects.order_by("id")]


def yillik_dinamika(oxirgi=5, maydon="talabalar_soni"):
    """Oxirgi N o'quv yili bo'yicha jami talabalar (yoki yo'nalishlar) soni."""
    yillar = list(OquvYili.objects.order_by("-boshlanish")[:oxirgi])[::-1]
    natija = []
    for y in yillar:
        if y.joriy:
            if maydon == "talabalar_soni":
                v = kontingent_qs().count()
            else:
                v = Yonalish.objects.filter(holat="faol").count()
        else:
            v = sum(KontingentArxivi.objects.filter(oquv_yili=y).values_list(maydon, flat=True))
        natija.append((y.nomi, v))
    return natija


def osish_foizi(joriy, oldingi):
    if not oldingi:
        return None
    return (joriy - oldingi) * 100 / oldingi


@transaction.atomic
def buyruqni_bajarish(*, turi, raqam, sana, talabalar, yangi_guruh=None, yangi_tolov="", izoh=""):
    """Buyruq yaratadi va har bir talaba uchun harakat yozuvini qo'shib, talabani yangilaydi."""
    yil = OquvYili.objects.filter(boshlanish__lte=sana, tugash__gte=sana).first() or OquvYili.objects.get(joriy=True)
    buyruq = Buyruq.objects.create(raqam=raqam, sana=sana, turi=turi, oquv_yili=yil, izoh=izoh)
    yangi_holat = {
        "tatil": Talaba.Holati.TATILDA,
        "tiklash": Talaba.Holati.FAOL,
        "chetlatish": Talaba.Holati.CHETLATILGAN,
        "bitirish": Talaba.Holati.BITIRGAN,
    }.get(turi)
    for t in talabalar:
        h = TalabaHarakati(talaba=t, buyruq=buyruq, eski_guruh=t.guruh, eski_holat=t.holati, eski_tolov=t.tolov_turi)
        if yangi_guruh and turi in ("kurs", "guruh", "otkazish", "tiklash"):
            t.guruh = yangi_guruh
            h.yangi_guruh = yangi_guruh
        if yangi_tolov and turi in ("tolov", "otkazish", "tiklash"):
            t.tolov_turi = yangi_tolov
            h.yangi_tolov = yangi_tolov
        if yangi_holat:
            t.holati = yangi_holat
            h.yangi_holat = yangi_holat
        t.save()
        h.save()
    return buyruq


def keyingi_talaba_id(guruh, yil=None):
    """U + qabul yili (2 xona) + fakultet tartib raqami (2 xona) + 4 xonali tartib."""
    yy = (yil or guruh.qabul_yili.nomi[:4])[-2:]
    fk = guruh.yonalish.kafedra.fakultet_id
    prefix = f"U{yy}{fk:02d}"
    last = (Talaba.objects.filter(talaba_id__startswith=prefix).order_by("-talaba_id")
            .values_list("talaba_id", flat=True).first())
    n = int(last[-4:]) + 1 if last else 1
    return f"{prefix}{n:04d}"
