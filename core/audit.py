"""Audit jurnali: kim, qachon, nimani o'zgartirgani (Security Center / O'zgarishlar tarixi).

Joriy foydalanuvchi so'rov davomida thread-local o'zgaruvchida saqlanadi (AuditMiddleware),
model signallari (pre_save/post_save/post_delete) orqali o'zgarishlar qayd etiladi.
"""
import threading
from datetime import date, datetime
from decimal import Decimal

from django.db.models.fields.files import FieldFile
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_delete, post_save, pre_save

_local = threading.local()
KUZATILADI = {"Talaba", "Guruh", "Fakultet", "Kafedra", "Yonalish", "Buyruq", "Xodim", "Fan", "DarsJadvali",
              "TizimSozlamalari", "User", "Group"}
OTKAZ = {"last_login", "password", "yaratilgan"}


def ochir(holat=True):
    """Ommaviy yozishlarda (seed) auditni o'chirish."""
    _local.ochiq = not holat


def _faol():
    return getattr(_local, "ochiq", True)


def joriy():
    return getattr(_local, "user", None), getattr(_local, "ip", None)


def qurilma(ua):
    ua = ua or ""
    if "iPad" in ua or "Tablet" in ua:
        return "Planshet"
    if "Mobi" in ua or "Android" in ua or "iPhone" in ua:
        return "Telefon"
    if any(k in ua for k in ("Windows", "Macintosh", "X11", "Linux", "CrOS")):
        return "Kompyuter"
    return "Boshqa"


def _ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    return (fwd.split(",")[0] if fwd else request.META.get("REMOTE_ADDR")) or None


class AuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _local.user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
        _local.ip = _ip(request)
        _local.ua = request.META.get("HTTP_USER_AGENT", "")
        try:
            return self.get_response(request)
        finally:
            _local.user = _local.ip = _local.ua = None


def _qiymat(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, FieldFile):
        return v.name or ""
    return v


def _maydonlar(obj):
    return {f.attname: _qiymat(getattr(obj, f.attname)) for f in obj._meta.concrete_fields if f.attname not in OTKAZ}


def yoz(amal, obyekt=None, user=None, login="", ozgarishlar=None, ip=None, obyekt_turi=""):
    from .models import AuditLog
    u, i = joriy()
    user = user or u
    if isinstance(obyekt, str):  # model emas — faqat nomi
        nom, obyekt = obyekt, None
        return _yarat(user, login, amal, obyekt_turi, "", nom, ozgarishlar, ip or i)
    ua = getattr(_local, "ua", None)
    AuditLog.objects.create(
        foydalanuvchi=user if user and user.pk else None, login=login or (user.username if user else ""),
        amal=amal, obyekt_turi=obyekt_turi or (obyekt._meta.verbose_name if obyekt is not None else ""),
        obyekt_id=str(obyekt.pk) if obyekt is not None and obyekt.pk else "",
        obyekt=str(obyekt)[:200] if obyekt is not None else "", ozgarishlar=ozgarishlar or {}, ip=ip or i,
        qurilma=qurilma(ua) if ua else "")


def _yarat(user, login, amal, turi, oid, nom, ozg, ip):
    from .models import AuditLog
    return AuditLog.objects.create(foydalanuvchi=user if user and user.pk else None,
                                   login=login or (user.username if user else ""), amal=amal, obyekt_turi=turi,
                                   obyekt_id=oid, obyekt=nom[:200], ozgarishlar=ozg or {}, ip=ip,
                                   qurilma=qurilma(getattr(_local, "ua", None)) if getattr(_local, "ua", None) else "")


def _pre_save(sender, instance, **kw):
    if not _faol() or sender.__name__ not in KUZATILADI or not instance.pk:
        return
    try:
        instance._audit_eski = _maydonlar(sender.objects.get(pk=instance.pk))
    except sender.DoesNotExist:
        pass


def _post_save(sender, instance, created, **kw):
    if not _faol() or sender.__name__ not in KUZATILADI:
        return
    if created:
        yoz("yaratish", instance)
        return
    eski = getattr(instance, "_audit_eski", None)
    if eski is None:
        return
    yangi = _maydonlar(instance)
    farq = {k: [eski.get(k), v] for k, v in yangi.items() if eski.get(k) != v}
    if farq:
        yoz("ozgartirish", instance, ozgarishlar=farq)


def _post_delete(sender, instance, **kw):
    if _faol() and sender.__name__ in KUZATILADI:
        yoz("ochirish", instance)


def _kirdi(sender, request, user, **kw):
    _local.ua = request.META.get("HTTP_USER_AGENT", "")
    yoz("kirish", user=user, ip=_ip(request), obyekt_turi="Sessiya")


def _chiqdi(sender, request, user, **kw):
    if user:
        yoz("chiqish", user=user, ip=_ip(request), obyekt_turi="Sessiya")


def _xato(sender, credentials, request=None, **kw):
    yoz("xato_kirish", login=credentials.get("username", "")[:150], ip=_ip(request) if request else None,
        obyekt_turi="Sessiya")


def ulash():
    pre_save.connect(_pre_save, dispatch_uid="audit_pre")
    post_save.connect(_post_save, dispatch_uid="audit_post")
    post_delete.connect(_post_delete, dispatch_uid="audit_del")
    user_logged_in.connect(_kirdi, dispatch_uid="audit_in")
    user_logged_out.connect(_chiqdi, dispatch_uid="audit_out")
    user_login_failed.connect(_xato, dispatch_uid="audit_fail")
