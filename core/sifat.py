"""Smart Data Control: ma'lumotlar sifatini avtomatik tekshirish va tuzatish.

Tekshiruvlar talaba jadvali bo'yicha olib boriladi:
  * Dublikat       — bir xil F.I.Sh. + tug'ilgan sana; bitta telefon raqami bir nechta talabada.
  * To'ldirilmagan — majburiy bo'lmagan, lekin kerakli maydonlar bo'sh (telefon, manzil, otasining ismi).
  * Bog'lanish     — mantiqiy FK xatolari: grant mavjud bo'lmagan yo'nalishda grant talaba, kurs yo'nalish
                     muddatidan katta, faol bo'lmagan yo'nalishdagi faol talaba.
  * Format         — telefon formati, JShShIR ↔ tug'ilgan sana / jins mosligi, ism-familiya bosh harfi,
                     e-pochta formati.
"""
import re
import time
from collections import defaultdict

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from .models import MalumotMuammo, SifatTekshiruvi, Talaba

TEL_RE = re.compile(r"^\+998 \d{2} \d{3} \d{2} \d{2}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)
T = MalumotMuammo.Turi


def tekshir_hammasi():
    """[(talaba_id, turi, kod, tavsif)] — barcha aniqlangan muammolar."""
    natija = []
    qs = Talaba.objects.select_related("guruh__yonalish").only(
        "id", "familiya", "ism", "otasining_ismi", "jins", "tugilgan_sana", "jshshir", "telefon", "email", "manzil",
        "tolov_turi", "holati", "guruh__kurs", "guruh__yonalish__grant_mavjud", "guruh__yonalish__oqish_muddati",
        "guruh__yonalish__holat", "guruh__yonalish__nomi")
    fish = defaultdict(list)
    tel = defaultdict(list)
    for t in qs.iterator(chunk_size=4000):
        fish[(t.familiya.strip().lower(), t.ism.strip().lower(), t.otasining_ismi.strip().lower(), t.tugilgan_sana)].append(t.id)
        if t.telefon.strip():
            tel[re.sub(r"\D", "", t.telefon)].append(t.id)
        # To'ldirilmagan
        if not t.telefon.strip():
            natija.append((t.id, T.TOLDIRILMAGAN, "tel_bosh", "Telefon raqami kiritilmagan"))
        if not t.manzil.strip():
            natija.append((t.id, T.TOLDIRILMAGAN, "manzil_bosh", "Doimiy manzil kiritilmagan"))
        if not t.otasining_ismi.strip():
            natija.append((t.id, T.TOLDIRILMAGAN, "ota_bosh", "Otasining ismi kiritilmagan"))
        # Bog'lanish
        y = t.guruh.yonalish
        if t.tolov_turi == "grant" and not y.grant_mavjud:
            natija.append((t.id, T.BOGLANISH, "grant_yoq", f"«{y.nomi}» yo'nalishida grant o'rni mavjud emas"))
        if t.guruh.kurs > y.oqish_muddati:
            natija.append((t.id, T.BOGLANISH, "kurs_muddat", f"{t.guruh.kurs}-kurs yo'nalish muddatidan ({y.oqish_muddati} yil) katta"))
        if t.holati == "faol" and y.holat != "faol":
            natija.append((t.id, T.BOGLANISH, "yonalish_yopiq", "Faol talaba yopilgan yo'nalishga biriktirilgan"))
        # Format
        if t.telefon.strip() and not TEL_RE.match(t.telefon):
            natija.append((t.id, T.FORMAT, "tel_format", f"Telefon formati noto'g'ri: «{t.telefon}» (+998 XX XXX XX XX)"))
        if t.jshshir[1:7] != t.tugilgan_sana.strftime("%d%m%y"):
            natija.append((t.id, T.FORMAT, "jshshir_sana", "JShShIR tug'ilgan sana bilan mos emas (2–7 xonalar)"))
        elif t.jshshir[0] in "3456" and (t.jshshir[0] in "35") != (t.jins == "E"):
            natija.append((t.id, T.FORMAT, "jshshir_jins", "JShShIR birinchi raqami jinsga mos emas"))
        if t.familiya[:1].islower() or t.ism[:1].islower():
            natija.append((t.id, T.FORMAT, "ism_harf", "F.I.Sh. bosh harf bilan yozilmagan"))
        if t.email and not EMAIL_RE.match(t.email):
            natija.append((t.id, T.FORMAT, "email_format", "E-pochta formati noto'g'ri"))
    for ids in fish.values():
        if len(ids) > 1:
            for i in ids:
                natija.append((i, T.DUBLIKAT, "dub_fish", f"Shu ma'lumotlar bilan yana {len(ids) - 1} ta yozuv mavjud"))
    for ids in tel.values():
        if len(ids) > 1:
            for i in ids:
                natija.append((i, T.DUBLIKAT, "dub_tel", f"Telefon raqami yana {len(ids) - 1} ta talabada takrorlangan"))
    return natija


@transaction.atomic
def ishga_tushir(user=None):
    """Tekshiruvni bajaradi, muammolar jadvalini yangilaydi va natijani qayd etadi."""
    t0 = time.perf_counter()
    topilgan = tekshir_hammasi()
    kalitlar = {(tid, kod) for tid, _, kod, _ in topilgan}
    mavjud = {(m.talaba_id, m.kod): m for m in MalumotMuammo.objects.all()}
    # Tuzatilgan muammolar o'chiriladi
    eski = [m.pk for k, m in mavjud.items() if k not in kalitlar]
    MalumotMuammo.objects.filter(pk__in=eski).delete()
    yangi = [MalumotMuammo(talaba_id=tid, turi=turi, kod=kod, tavsif=tavsif)
             for tid, turi, kod, tavsif in topilgan if (tid, kod) not in mavjud]
    MalumotMuammo.objects.bulk_create(yangi, batch_size=2000)
    faol = MalumotMuammo.objects.exclude(holat=MalumotMuammo.Holat.TASDIQLANGAN)
    turlar = dict(faol.values_list("turi").annotate(n=Count("id")))
    return SifatTekshiruvi.objects.create(
        vaqt=timezone.now(), jami=Talaba.objects.count(),
        muammoli=faol.values("talaba").distinct().count(),
        dublikat=turlar.get(T.DUBLIKAT, 0), toldirilmagan=turlar.get(T.TOLDIRILMAGAN, 0),
        boglanish=turlar.get(T.BOGLANISH, 0), format=turlar.get(T.FORMAT, 0),
        davomiylik_ms=round((time.perf_counter() - t0) * 1000), bajardi=user)


def telefon_normallash(s):
    d = re.sub(r"\D", "", s or "")
    if len(d) == 9:
        d = "998" + d
    if len(d) == 12 and d.startswith("998"):
        return f"+{d[:3]} {d[3:5]} {d[5:8]} {d[8:10]} {d[10:12]}"
    return None


@transaction.atomic
def avtomatik_tuzat():
    """Xavfsiz tuzatishlar: telefon formatini va ism-familiya bosh harflarini to'g'rilash."""
    soni = 0
    ids = MalumotMuammo.objects.filter(kod__in=["tel_format", "ism_harf"]).values_list("talaba_id", flat=True)
    for t in Talaba.objects.filter(pk__in=list(ids)):
        old = (t.telefon, t.familiya, t.ism, t.otasining_ismi)
        if t.telefon and not TEL_RE.match(t.telefon):
            t.telefon = telefon_normallash(t.telefon) or t.telefon
        t.familiya = t.familiya[:1].upper() + t.familiya[1:]
        t.ism = t.ism[:1].upper() + t.ism[1:]
        if old != (t.telefon, t.familiya, t.ism, t.otasining_ismi):
            t.save(update_fields=["telefon", "familiya", "ism"])
            soni += 1
    return soni


def ai_tahlil():
    """Aqlli tahlil: muammolarning sabablari, tarqalishi va ustuvorligi (qoidalarga asoslangan xulosa)."""
    from django.db.models import Count
    from .models import MalumotMuammo as MM
    from .models import TalabaHarakati
    qs = MM.objects.exclude(holat=MM.Holat.TASDIQLANGAN)
    jami = qs.count()
    if not jami:
        return {"jami": 0, "xulosalar": [], "tuzatiladi": 0}
    import_ids = set(TalabaHarakati.objects.filter(buyruq__raqam__startswith="IMP-").values_list("talaba_id", flat=True))
    natija = []
    ustuvorlik = {"boglanish": ("Yuqori", "red"), "dublikat": ("Yuqori", "red"), "format": ("O'rta", "orange"),
                  "toldirilmagan": ("Past", "blue")}
    sabab = {
        "dub_fish": "Bir shaxs bir necha marta ro'yxatga olingan (qo'lda kiritish yoki takroriy import).",
        "dub_tel": "Bir telefon raqami bir nechta talabaga yozilgan — ota-ona raqami bo'lishi mumkin.",
        "tel_bosh": "Ro'yxatga olishda telefon maydoni majburiy emas.",
        "manzil_bosh": "Manzil (ko'cha, uy) kiritilmagan — faqat tuman tanlangan.",
        "ota_bosh": "Otasining ismi kiritilmagan.",
        "grant_yoq": "Yo'nalishda grant kvotasi yo'q, lekin talaba grant sifatida belgilangan — buyruq tekshirilsin.",
        "kurs_muddat": "Guruh kursi yo'nalishning o'qish muddatidan katta.",
        "yonalish_yopiq": "Talaba yopilgan yo'nalishga biriktirilgan.",
        "tel_format": "Telefon +998 XX XXX XX XX formatida emas (avtomatik tuzatiladi).",
        "jshshir_sana": "JShShIR dagi tug'ilgan sana talaba kartochkasidagi sana bilan mos emas — biri xato kiritilgan.",
        "jshshir_jins": "JShShIR birinchi raqami jinsga mos kelmaydi.",
        "ism_harf": "F.I.Sh. kichik harf bilan yozilgan (avtomatik tuzatiladi).",
        "email_format": "E-pochta formati noto'g'ri.",
    }
    for kod, n in qs.values_list("kod").annotate(n=Count("id")).order_by("-n"):
        mq = qs.filter(kod=kod)
        turi = mq.first().turi
        fak = list(mq.values_list("talaba__guruh__yonalish__kafedra__fakultet__nomi").annotate(c=Count("id")).order_by("-c")[:1])
        imp = mq.filter(talaba_id__in=import_ids).count()
        u, rang = ustuvorlik.get(turi, ("O'rta", "orange"))
        natija.append({
            "kod": kod, "n": n, "ulush": n * 100 / jami, "turi": dict(MM.Turi.choices)[turi], "sabab": sabab.get(kod, ""),
            "fakultet": fak[0][0] if fak else "", "fak_ulush": fak[0][1] * 100 / n if fak else 0,
            "import": imp, "ustuvorlik": u, "rang": rang, "avto": kod in ("tel_format", "ism_harf"),
        })
    return {"jami": jami, "xulosalar": natija,
            "tuzatiladi": sum(x["n"] for x in natija if x["avto"])}
