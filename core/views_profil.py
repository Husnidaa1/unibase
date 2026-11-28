"""Talabaning raqamli profili (2.0): baholar va GPA, ta'lim yo'li, hujjatlar, qarindoshlar, izohlar, QR ID."""
import io
from collections import Counter, defaultdict
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import audit
from . import services as S
from .models import (AuditLog, Baho, Davomat, DarsJadvali, Izoh, MalumotMuammo, OquvYili, Qarindosh, Talaba,
                     TalabaHujjat)
from .views import _ruxsat_yoq

__all__ = ["talaba_detail", "talaba_rasm", "hujjat_yukla", "hujjat_fayl", "hujjat_ochir", "qarindosh_qosh",
           "qarindosh_ochir", "izoh_qosh", "talaba_qr", "talaba_tekshir"]

TOKEN_SALT = "unibase.talaba-id"


def akademik(talaba):
    """Semestrlar bo'yicha GPA (kredit bilan o'lchangan), o'zlashtirish va qarzlar."""
    baholar = list(Baho.objects.filter(talaba=talaba).select_related("fan").order_by("semestr", "fan__nomi"))
    sem = defaultdict(list)
    for b in baholar:
        sem[b.semestr].append(b)

    def gpa(bs):
        kr = sum(b.fan.kredit for b in bs)
        return round(sum(b.gpa * b.fan.kredit for b in bs) / kr, 2) if kr else None

    topshirilgan = sum(1 for b in baholar if b.topshirildi)
    return {
        "baholar": baholar, "semestrlar": [(s, bs, gpa(bs)) for s, bs in sorted(sem.items())],
        "gpa": gpa(baholar), "jami": len(baholar), "topshirilgan": topshirilgan, "qarz": len(baholar) - topshirilgan,
        "ozlashtirish": round(sum(b.ball for b in baholar) / len(baholar)) if baholar else None,
        "kredit": sum(b.fan.kredit for b in baholar if b.topshirildi),
    }


def talim_yoli(t):
    """Qabuldan bitirishgacha bosqichlar."""
    g, y = t.guruh, t.guruh.yonalish
    joriy = OquvYili.objects.filter(joriy=True).first()
    ent = (joriy.boshlanish.year if joriy else timezone.localdate().year) - g.kurs + 1  # qabul yili
    qadam = [{"nom": "Qabul qilindi", "sana": t.royxatga_olingan.strftime("%d.%m.%Y"), "holat": "done", "ikonka": "check"}]
    for k in range(1, y.oqish_muddati + 1):
        if k < g.kurs:
            qadam.append({"nom": f"{k}-kurs yakuni", "sana": f"30.06.{ent + k}", "holat": "done", "ikonka": "check"})
        elif k == g.kurs:
            qadam.append({"nom": f"{k}-kurs (hozirgi)", "sana": f"{ent + k - 1} – {ent + k}", "holat": "on", "ikonka": "cap"})
        else:
            qadam.append({"nom": f"{k}-kurs", "sana": f"{ent + k - 1} – {ent + k}", "holat": "", "ikonka": "clock"})
    qadam.append({"nom": "Bitirish", "sana": f"30.06.{ent + y.oqish_muddati}", "holat": "done" if t.holati == "bitirgan" else "",
                  "ikonka": "cap"})
    return qadam, f"30.06.{ent + y.oqish_muddati}"


def _davomat(t):
    yil = OquvYili.objects.filter(joriy=True).first()
    bosh, oxir = yil.boshlanish, min(timezone.localdate(), yil.tugash)
    kunlar = Counter(date.fromordinal(bosh.toordinal() + i).isoweekday() for i in range(max(0, (oxir - bosh).days + 1)))
    fanlar = {}
    for d in DarsJadvali.objects.filter(guruh=t.guruh).select_related("fan", "oqituvchi"):
        f = fanlar.setdefault(d.fan_id, {"fan": d.fan, "oqituvchi": d.oqituvchi, "otildi": 0, "qoldirdi": 0, "sababli": 0, "soat": 0})
        f["otildi"] += kunlar[d.hafta_kuni]
        f["soat"] += 1
    qold = Davomat.objects.filter(talaba=t, sana__range=(bosh, oxir)).select_related("dars__fan")
    for q in qold:
        if q.dars.fan_id in fanlar:
            fanlar[q.dars.fan_id]["qoldirdi"] += 1
            fanlar[q.dars.fan_id]["sababli"] += q.sababli
    for f in fanlar.values():
        f["foiz"] = (f["otildi"] - f["qoldirdi"]) * 100 / f["otildi"] if f["otildi"] else 100
    jami = sum(f["otildi"] for f in fanlar.values())
    q = sum(f["qoldirdi"] for f in fanlar.values())
    return {"fanlar": sorted(fanlar.values(), key=lambda f: f["foiz"]), "foiz": (jami - q) * 100 / jami if jami else 100,
            "jami": jami, "qoldirgan": q, "sababli": sum(f["sababli"] for f in fanlar.values()),
            "songgi": qold.order_by("-sana")[:10]}


@login_required
def talaba_detail(request, pk):
    t = get_object_or_404(Talaba.objects.select_related("guruh__yonalish__kafedra__fakultet", "guruh__kurator",
                                                        "guruh__qabul_yili", "tuman__viloyat"), pk=pk)
    tab = request.GET.get("tab", "umumiy")
    ak = akademik(t)
    yol, bitirish = talim_yoli(t)
    harakatlar = list(t.harakatlar.select_related("buyruq", "eski_guruh", "yangi_guruh").order_by("-buyruq__sana", "-id"))
    ozgarishlar = list(AuditLog.objects.filter(obyekt_turi="Talaba", obyekt_id=str(t.pk)).select_related("foydalanuvchi")[:30])
    # Umumiy o'zgarishlar lentasi: buyruqlar + audit
    lenta = [{"vaqt": timezone.make_aware(timezone.datetime.combine(h.buyruq.sana, timezone.datetime.min.time())),
              "nom": h.buyruq.get_turi_display(),
              "izoh": (f"{h.eski_guruh} → {h.yangi_guruh}" if h.eski_guruh and h.yangi_guruh and h.eski_guruh != h.yangi_guruh
                       else f"Buyruq №{h.buyruq.raqam}"), "rang": "green" if h.buyruq.turi == "qabul" else "blue", "ikonka": "file"}
             for h in harakatlar]
    for a in ozgarishlar:
        izoh = "; ".join(f"{k}: {v[0] or '∅'} → {v[1] or '∅'}" for k, v in (a.ozgarishlar or {}).items()
                         if isinstance(v, list) and len(v) == 2)[:140]
        lenta.append({"vaqt": a.vaqt, "nom": f"{a.get_amal_display()} ({a.login or 'tizim'})", "izoh": izoh or a.obyekt,
                      "rang": "violet" if a.amal == "ozgartirish" else "orange", "ikonka": "pencil"})
    lenta.sort(key=lambda x: x["vaqt"], reverse=True)
    oxirgi_sem = ak["semestrlar"][-1] if ak["semestrlar"] else None
    ctx = {
        "t": t, "tab": tab, "ak": ak, "yol": yol, "bitirish": bitirish, "oxirgi_sem": oxirgi_sem,
        "gpa_ch": [{"s": f"{s}-sem", "g": g} for s, _, g in ak["semestrlar"]],
        "harakatlar": harakatlar, "ozgarishlar": ozgarishlar, "lenta": lenta[:30],
        "dv": _davomat(t) if tab in ("umumiy", "davomat") else None,
        "hujjatlar": t.hujjatlar.select_related("yuklagan"), "hujjat_turlari": TalabaHujjat.Turi.choices,
        "qarindoshlar": t.qarindoshlar.all(), "qarindosh_turlari": Qarindosh.Kim.choices,
        "izohlar": t.izohlar.select_related("muallif"),
        "muammolar": t.muammolar.exclude(holat=MalumotMuammo.Holat.TASDIQLANGAN),
        "tatil": t.harakatlar.filter(buyruq__turi="tatil").exists(),
        "yosh": (timezone.localdate() - t.tugilgan_sana).days // 365,
        "tengdosh": Talaba.objects.filter(guruh=t.guruh, holati__in=S.KONTINGENT).count(),
        "token": signing.dumps(t.pk, salt=TOKEN_SALT),
    }
    return render(request, "core/talaba_detail.html", ctx)


@require_POST
@login_required
def talaba_rasm(request, pk):
    if r := _ruxsat_yoq(request, "core.change_talaba"):
        return r
    t = get_object_or_404(Talaba, pk=pk)
    f = request.FILES.get("rasm")
    if not f or not f.content_type.startswith("image/") or f.size > 3 * 1024 * 1024:
        messages.error(request, "Rasm (JPG/PNG, 3 MB gacha) tanlang.")
    else:
        t.rasm.save(f"{t.talaba_id}_{f.name}", f, save=True)
        messages.success(request, "Rasm yangilandi.")
    return redirect("talaba_detail", pk)


@require_POST
@login_required
def hujjat_yukla(request, pk):
    if r := _ruxsat_yoq(request, "core.change_talaba"):
        return r
    t = get_object_or_404(Talaba, pk=pk)
    f = request.FILES.get("fayl")
    turi = request.POST.get("turi", "boshqa")
    ruxsat = (".pdf", ".jpg", ".jpeg", ".png", ".docx")
    if not f or not f.name.lower().endswith(ruxsat) or f.size > 10 * 1024 * 1024:
        messages.error(request, "PDF, JPG, PNG yoki DOCX fayl (10 MB gacha) tanlang.")
    else:
        h = TalabaHujjat.objects.create(talaba=t, turi=turi if turi in dict(TalabaHujjat.Turi.choices) else "boshqa",
                                        nomi=request.POST.get("nomi") or f.name, fayl=f, yuklagan=request.user)
        audit.yoz("yaratish", obyekt_turi="Talaba hujjati", obyekt=f"{t.fish}: {h.nomi}")
        messages.success(request, f"«{h.nomi}» yuklandi.")
    return redirect(reverse("talaba_detail", args=[pk]) + "?tab=hujjatlar")


@login_required
def hujjat_fayl(request, pk):
    h = get_object_or_404(TalabaHujjat, pk=pk)
    return FileResponse(h.fayl.open("rb"), as_attachment=True, filename=h.fayl.name.split("/")[-1])


@require_POST
@login_required
def hujjat_ochir(request, pk):
    h = get_object_or_404(TalabaHujjat, pk=pk)
    if r := _ruxsat_yoq(request, "core.change_talaba"):
        return r
    tid = h.talaba_id
    h.fayl.delete(save=False)
    h.delete()
    audit.yoz("ochirish", obyekt_turi="Talaba hujjati", obyekt=h.nomi)
    return redirect(reverse("talaba_detail", args=[tid]) + "?tab=hujjatlar")


@require_POST
@login_required
def qarindosh_qosh(request, pk):
    if r := _ruxsat_yoq(request, "core.change_talaba"):
        return r
    t = get_object_or_404(Talaba, pk=pk)
    fish = request.POST.get("fish", "").strip()
    kim = request.POST.get("kim")
    if fish and kim in dict(Qarindosh.Kim.choices):
        Qarindosh.objects.create(talaba=t, kim=kim, fish=fish[:150], telefon=request.POST.get("telefon", "")[:20],
                                 ish_joyi=request.POST.get("ish_joyi", "")[:150])
        audit.yoz("yaratish", obyekt_turi="Qarindosh", obyekt=f"{t.fish}: {fish}")
    return redirect(reverse("talaba_detail", args=[pk]) + "?tab=qarindoshlar")


@require_POST
@login_required
def qarindosh_ochir(request, pk):
    q = get_object_or_404(Qarindosh, pk=pk)
    if r := _ruxsat_yoq(request, "core.change_talaba"):
        return r
    tid = q.talaba_id
    q.delete()
    return redirect(reverse("talaba_detail", args=[tid]) + "?tab=qarindoshlar")


@require_POST
@login_required
def izoh_qosh(request, pk):
    t = get_object_or_404(Talaba, pk=pk)
    matn = request.POST.get("matn", "").strip()
    if matn:
        Izoh.objects.create(talaba=t, muallif=request.user, matn=matn[:2000])
    return redirect(reverse("talaba_detail", args=[pk]) + "?tab=izohlar")


@login_required
def talaba_qr(request, pk):
    """Raqamli talaba ID: QR kod imzolangan tekshirish havolasini o'z ichiga oladi (SVG yoki ?png=1)."""
    import qrcode
    import qrcode.image.svg
    t = get_object_or_404(Talaba, pk=pk)
    url = request.build_absolute_uri(reverse("talaba_tekshir", args=[signing.dumps(t.pk, salt=TOKEN_SALT)]))
    if request.GET.get("yukla"):
        img = qrcode.make(url, box_size=12, border=2)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        r = HttpResponse(buf.getvalue(), content_type="image/png")
        r["Content-Disposition"] = f'attachment; filename="{t.talaba_id}_qr.png"'
        return r
    img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=1)
    buf = io.BytesIO()
    img.save(buf)
    return HttpResponse(buf.getvalue(), content_type="image/svg+xml")


def talaba_tekshir(request, token):
    """Ochiq sahifa: QR kod orqali talabalik maqomini tekshirish (shaxsiy ma'lumotlarsiz)."""
    try:
        pk = signing.loads(token, salt=TOKEN_SALT)
    except signing.BadSignature:
        raise Http404
    t = get_object_or_404(Talaba.objects.select_related("guruh__yonalish__kafedra__fakultet"), pk=pk)
    return render(request, "core/talaba_tekshir.html", {"t": t, "vaqt": timezone.localtime()})
