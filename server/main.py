#!/usr/bin/env python3
"""
NexPanel Official Module: OK Info Channel (id: info_channel, v1.2.0)
- Listens strictly on 127.0.0.1:$NP_MODULE_PORT (managed by NexPanel)
- Reads DB via NexPanel Module SDK (/api/module_sdk/info_channel/sql) — no direct DB credentials needed
- Multi-language support: en, ro, es, de, fr
- Optional custom logo URL via module settings
- Serves:
    GET  /status                   -> current settings, language, active announcement, history, stream URL
    POST /announcement             -> publish new TV announcement (clears user slide cache)
    POST /announcement/activate    -> re-activate an announcement from history
    POST /refresh                  -> clear slide & catalog cache
    POST /events                   -> NexPanel Module API 2 content events -> auto-clear catalog cache
    GET  /preview/1|2|3            -> base64 JPEG previews for the panel UI
    GET  /stream                   -> continuous infinite-loop MPEG-TS per viewer (x-np-viewer or ?user=)
"""

import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

PORT = int(os.environ.get("NP_MODULE_PORT", "18095"))
SECRET = os.environ.get("NP_MODULE_SECRET", "")
PANEL_URL = os.environ.get("NP_PANEL_URL", "http://127.0.0.1:25500").rstrip("/")
MOD_ID = os.environ.get("NP_MODULE_ID", "info_channel")
MOD_DIR = os.environ.get("NP_MODULE_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    SETTINGS = json.loads(os.environ.get("NP_MODULE_SETTINGS", "{}") or "{}")
except Exception:
    SETTINGS = {}

BRAND_NAME = str(SETTINGS.get("brand_name") or "NexPanel TV").strip()
LANG = str(SETTINGS.get("language") or "en").strip().lower()[:2]
LOGO_URL = str(SETTINGS.get("logo_url") or "").strip()
SLIDE_SEC = max(4, min(30, int(SETTINGS.get("slide_seconds") or 8)))
SHOW_MOVIES = bool(SETTINGS.get("show_movies", True))
SHOW_EPISODES = bool(SETTINGS.get("show_episodes", True))

I18N = {
    "en": {
        "welcome_title": "Welcome to {brand}!",
        "welcome_msg": "Enjoy Live HD/FHD channels, latest movies and series updated daily.",
        "acc_header": "ACCOUNT INFORMATION",
        "acc_sub": "{brand}  •  Subscription details & live updates",
        "unlimited": "Unlimited",
        "no_expiry": "No expiration",
        "st_active": "ACTIVE ACCOUNT",
        "st_expired": "SUBSCRIPTION EXPIRED",
        "st_expiring": "EXPIRING SOON",
        "expired_lbl": "EXPIRED",
        "days_left": "{n} days left",
        "c_user": "USERNAME",
        "c_user_sub": "Active IPTV line",
        "c_exp": "EXPIRATION DATE",
        "c_conn": "MAX CONNECTIONS",
        "c_conn_val": "{n} device(s)",
        "c_conn_sub": "Simultaneous streams allowed",
        "ann_prefix": "ANNOUNCEMENT",
        "ann_default_title": "{brand} Notice",
        "ann_default_msg": "All services are operating normally.",
        "foot_1": "Slide 1 / 3  •  Up next: Latest 10 Movies Added",
        "m_title": "LATEST 10 MOVIES ADDED",
        "m_sub": "Now available in the Movies (VOD) section",
        "m_empty": "Movie catalog updated daily",
        "m_new": "NEW",
        "foot_2": "Slide 2 / 3  •  Up next: Latest 10 Series Episodes",
        "e_title": "LATEST 10 EPISODES ADDED",
        "e_sub": "Now available in the Series section",
        "e_empty": "Series updated daily",
        "e_meta": "Season {s} • Ep. {e}",
        "foot_3": "Slide 3 / 3  •  Up next: Account Information",
    },
    "ro": {
        "welcome_title": "Bine ați venit pe {brand}!",
        "welcome_msg": "Canale Live HD/FHD, filme noi și seriale actualizate zilnic.",
        "acc_header": "INFORMAȚII CONT  •  ACCOUNT INFO",
        "acc_sub": "{brand}  •  Detalii abonament & noutăți în timp real",
        "unlimited": "Nelimitat (Unlimited)",
        "no_expiry": "Fără expirare",
        "st_active": "CONT ACTIV  •  ACTIVE",
        "st_expired": "ABONAMENT EXPIRAT  •  EXPIRED",
        "st_expiring": "EXPIRĂ CURÂND  •  EXPIRING SOON",
        "expired_lbl": "EXPIRAT",
        "days_left": "Mai ai {n} zile",
        "c_user": "UTILIZATOR  (USERNAME)",
        "c_user_sub": "Linie activă IPTV",
        "c_exp": "EXPIRARE  (EXPIRES)",
        "c_conn": "CONEXIUNI  (MAX DEVICES)",
        "c_conn_val": "{n} dispozitiv(e)",
        "c_conn_sub": "Conexiuni simultane permise",
        "ann_prefix": "ANUNȚ",
        "ann_default_title": "Anunț {brand}",
        "ann_default_msg": "Toate serviciile funcționează în parametri normali.",
        "foot_1": "Slide 1 / 3  •  Urmează: Ultimele 10 Filme adăugate",
        "m_title": "ULTIMELE 10 FILME ADĂUGATE",
        "m_sub": "Latest 10 Movies Added  •  Disponibile acum în secțiunea VOD",
        "m_empty": "Catalog filme actualizat zilnic",
        "m_new": "NOU",
        "foot_2": "Slide 2 / 3  •  Urmează: Ultimele 10 Episoade Seriale",
        "e_title": "ULTIMELE 10 EPISOADE ADĂUGATE",
        "e_sub": "Latest 10 Series Episodes Added  •  Disponibile în secțiunea Seriale",
        "e_empty": "Seriale actualizate zilnic",
        "e_meta": "Sezon {s} • Ep. {e}",
        "foot_3": "Slide 3 / 3  •  Urmează: Informații Cont",
    },
    "es": {
        "welcome_title": "¡Bienvenido a {brand}!",
        "welcome_msg": "Disfruta de canales en vivo HD/FHD, películas y series actualizadas a diario.",
        "acc_header": "INFORMACIÓN DE LA CUENTA",
        "acc_sub": "{brand}  •  Detalles de suscripción y novedades en vivo",
        "unlimited": "Ilimitado",
        "no_expiry": "Sin vencimiento",
        "st_active": "CUENTA ACTIVA",
        "st_expired": "SUSCRIPCIÓN EXPIRADA",
        "st_expiring": "EXPIRA PRONTO",
        "expired_lbl": "EXPIRADO",
        "days_left": "Quedan {n} días",
        "c_user": "USUARIO",
        "c_user_sub": "Línea IPTV activa",
        "c_exp": "FECHA DE VENCIMIENTO",
        "c_conn": "CONEXIONES MÁX.",
        "c_conn_val": "{n} dispositivo(s)",
        "c_conn_sub": "Conexiones simultáneas permitidas",
        "ann_prefix": "ANUNCIO",
        "ann_default_title": "Aviso {brand}",
        "ann_default_msg": "Todos los servicios funcionan con normalidad.",
        "foot_1": "Slide 1 / 3  •  Siguiente: Últimas 10 Películas",
        "m_title": "ÚLTIMAS 10 PELÍCULAS AÑADIDAS",
        "m_sub": "Disponibles ahora en la sección de Películas (VOD)",
        "m_empty": "Catálogo actualizado a diario",
        "m_new": "NUEVO",
        "foot_2": "Slide 2 / 3  •  Siguiente: Últimos 10 Episodios",
        "e_title": "ÚLTIMOS 10 EPISODIOS AÑADIDOS",
        "e_sub": "Disponibles ahora en la sección de Series",
        "e_empty": "Series actualizadas a diario",
        "e_meta": "Temporada {s} • Ep. {e}",
        "foot_3": "Slide 3 / 3  •  Siguiente: Información de la Cuenta",
    },
    "de": {
        "welcome_title": "Willkommen bei {brand}!",
        "welcome_msg": "Genießen Sie Live-HD/FHD-Kanäle, neue Filme und Serien täglich aktualisiert.",
        "acc_header": "KONTOINFORMATIONEN",
        "acc_sub": "{brand}  •  Abonnementdetails & aktuelle Neuigkeiten",
        "unlimited": "Unbegrenzt",
        "no_expiry": "Kein Ablaufdatum",
        "st_active": "KONTO AKTIV",
        "st_expired": "ABONNEMENT ABGELAUFEN",
        "st_expiring": "LÄUFT BALD AB",
        "expired_lbl": "ABGELAUFEN",
        "days_left": "Noch {n} Tage",
        "c_user": "BENUTZERNAME",
        "c_user_sub": "Aktive IPTV-Linie",
        "c_exp": "ABLAUFDATUM",
        "c_conn": "MAX. VERBINDUNGEN",
        "c_conn_val": "{n} Gerät(e)",
        "c_conn_sub": "Gleichzeitige Streams erlaubt",
        "ann_prefix": "ANKÜNDIGUNG",
        "ann_default_title": "{brand} Hinweis",
        "ann_default_msg": "Alle Dienste laufen einwandfrei.",
        "foot_1": "Slide 1 / 3  •  Nächste: Neueste 10 Filme",
        "m_title": "NEUESTE 10 FILME",
        "m_sub": "Jetzt verfügbar im Bereich Filme (VOD)",
        "m_empty": "Filmkatalog täglich aktualisiert",
        "m_new": "NEU",
        "foot_2": "Slide 2 / 3  •  Nächste: Neueste 10 Serien-Episoden",
        "e_title": "NEUESTE 10 EPISODEN",
        "e_sub": "Jetzt verfügbar im Bereich Serien",
        "e_empty": "Serien täglich aktualisiert",
        "e_meta": "Staffel {s} • Ep. {e}",
        "foot_3": "Slide 3 / 3  •  Nächste: Kontoinformationen",
    },
    "fr": {
        "welcome_title": "Bienvenue sur {brand} !",
        "welcome_msg": "Profitez des chaînes Live HD/FHD, films récents et séries mis à jour chaque jour.",
        "acc_header": "INFORMATIONS DU COMPTE",
        "acc_sub": "{brand}  •  Détails de l'abonnement & actualités en direct",
        "unlimited": "Illimité",
        "no_expiry": "Sans expiration",
        "st_active": "COMPTE ACTIF",
        "st_expired": "ABONNEMENT EXPIRÉ",
        "st_expiring": "EXPIRE BIENTÔT",
        "expired_lbl": "EXPIRÉ",
        "days_left": "{n} jours restants",
        "c_user": "UTILISATEUR",
        "c_user_sub": "Ligne IPTV active",
        "c_exp": "DATE D'EXPIRATION",
        "c_conn": "CONNEXIONS MAX",
        "c_conn_val": "{n} appareil(s)",
        "c_conn_sub": "Flux simultanés autorisés",
        "ann_prefix": "ANNONCE",
        "ann_default_title": "Annonce {brand}",
        "ann_default_msg": "Tous les services fonctionnent normalement.",
        "foot_1": "Slide 1 / 3  •  À suivre : 10 Derniers Films",
        "m_title": "10 DERNIERS FILMS AJOUTÉS",
        "m_sub": "Disponibles maintenant dans la section Films (VOD)",
        "m_empty": "Catalogue mis à jour chaque jour",
        "m_new": "NOUVEAU",
        "foot_2": "Slide 2 / 3  •  À suivre : 10 Derniers Épisodes",
        "e_title": "10 DERNIERS ÉPISODES AJOUTÉS",
        "e_sub": "Disponibles maintenant dans la section Séries",
        "e_empty": "Séries mises à jour chaque jour",
        "e_meta": "Saison {s} • Ép. {e}",
        "foot_3": "Slide 3 / 3  •  À suivre : Informations du Compte",
    },
}

if LANG not in I18N:
    LANG = "en"


def tr(key, **kw):
    s = I18N[LANG].get(key) or I18N["en"].get(key, key)
    return s.format(**kw) if kw else s


FFMPEG = shutil.which("ffmpeg") or "/usr/local/bin/ffmpeg"
CACHE_ROOT = os.path.join(tempfile.gettempdir(), "np_mod_info_channel")
POSTER_CACHE_DIR = os.path.join(CACHE_ROOT, "posters")
SHM_DIR = os.path.join(CACHE_ROOT, "cycles")
LOGO_PATH = os.path.join(MOD_DIR, "server", "logo.png")

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

W, H = 1280, 720
FPS = 25

_lock = threading.Lock()
_user_cache = {}
_catalog_cache = {"ts": 0, "movies_png": None, "episodes_png": None}
_stats = {"content_events": 0, "last_event_at": None}
USER_CACHE_TTL = 120
CATALOG_CACHE_TTL = 600


def sdk_sql(sql, params=None):
    payload = json.dumps({"sql": sql, "params": params or []}).encode("utf-8")
    req = urllib.request.Request(
        f"{PANEL_URL}/api/module_sdk/{MOD_ID}/sql",
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-np-module-secret": SECRET,
        },
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def sdk_log(kind, details):
    try:
        payload = json.dumps({"type": kind, "details": details}).encode("utf-8")
        req = urllib.request.Request(
            f"{PANEL_URL}/api/module_sdk/{MOD_ID}/log",
            data=payload,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "x-np-module-secret": SECRET,
            },
        )
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass


def get_active_announcement():
    try:
        res = sdk_sql("SELECT id, title, message, author, created_at FROM mod_info_channel.announcements WHERE active = true ORDER BY id DESC LIMIT 1")
        rows = res.get("rows") or []
        if rows:
            return rows[0]
    except Exception:
        pass
    return {"id": 0, "title": tr("welcome_title", brand=BRAND_NAME), "message": tr("welcome_msg"), "author": "system"}


def get_announcement_history():
    try:
        res = sdk_sql("SELECT id, title, message, active, author, created_at FROM mod_info_channel.announcements ORDER BY id DESC LIMIT 15")
        return res.get("rows") or []
    except Exception:
        return []


def load_logo():
    if LOGO_URL and LOGO_URL.startswith(("http://", "https://")):
        os.makedirs(POSTER_CACHE_DIR, exist_ok=True)
        h = hashlib.sha1(LOGO_URL.encode("utf-8", errors="ignore")).hexdigest()
        cache_p = os.path.join(POSTER_CACHE_DIR, f"logo_{h}.png")
        try:
            if not os.path.isfile(cache_p):
                req = urllib.request.Request(LOGO_URL, headers={"User-Agent": "NexPanel-InfoChannel/1.2"})
                with urllib.request.urlopen(req, timeout=5) as r:
                    raw = r.read(3 * 1024 * 1024)
                im = Image.open(io.BytesIO(raw)).convert("RGBA")
                im.thumbnail((140, 88), Image.LANCZOS)
                im.save(cache_p, format="PNG")
            return Image.open(cache_p).convert("RGBA")
        except Exception:
            pass
    if os.path.isfile(LOGO_PATH):
        try:
            im = Image.open(LOGO_PATH).convert("RGBA")
            im.thumbnail((140, 88), Image.LANCZOS)
            return im
        except Exception:
            pass
    return None


def fetch_poster_image(poster_url, tw, th):
    if not poster_url:
        return None
    poster_url = str(poster_url).strip()
    os.makedirs(POSTER_CACHE_DIR, exist_ok=True)
    if not poster_url.startswith(("http://", "https://")):
        return None

    h = hashlib.sha1(poster_url.encode("utf-8", errors="ignore")).hexdigest()
    cache_p = os.path.join(POSTER_CACHE_DIR, f"{h}.jpg")
    if os.path.isfile(cache_p):
        try:
            im = Image.open(cache_p).convert("RGBA")
            return ImageOps.fit(im, (tw, th), method=Image.LANCZOS)
        except Exception:
            pass

    try:
        req = urllib.request.Request(poster_url, headers={"User-Agent": "NexPanel-InfoChannel/1.2"})
        with urllib.request.urlopen(req, timeout=4) as r:
            raw = r.read(2 * 1024 * 1024)
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.save(cache_p, format="JPEG", quality=85)
        return ImageOps.fit(im.convert("RGBA"), (tw, th), method=Image.LANCZOS)
    except Exception:
        return None


def rounded_paste(dst, src_rgba, xy, radius=12):
    w, h = src_rgba.size
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    dst.paste(src_rgba, xy, mask)


def make_base(accent_rgb):
    base = Image.new("RGBA", (W, H), (8, 13, 24, 255))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([W // 2 - 480, H // 2 - 340, W // 2 + 480, H // 2 + 280], fill=(*accent_rgb, 36))
    glow = glow.filter(ImageFilter.GaussianBlur(95))
    base = Image.alpha_composite(base, glow)

    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    grd = ImageDraw.Draw(grid)
    for x in range(0, W, 64):
        grd.line([(x, 0), (x, H)], fill=(255, 255, 255, 6), width=1)
    for y in range(0, H, 64):
        grd.line([(0, y), (W, y)], fill=(255, 255, 255, 6), width=1)
    base = Image.alpha_composite(base, grid)

    card = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle([46, 34, W - 46, H - 34], radius=24, fill=(15, 23, 42, 234), outline=(*accent_rgb, 115), width=2)
    cd.rounded_rectangle([W // 2 - 160, 34, W // 2 + 160, 39], radius=3, fill=(*accent_rgb, 235))
    base = Image.alpha_composite(base, card)

    logo = load_logo()
    if logo is not None:
        base.paste(logo, (74, 52), logo)
    return base


def parse_dt(val):
    if not val:
        return None
    s = str(val).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def fetch_user_info(username):
    info = {"username": username, "enabled": True, "expires_at": None, "max_connections": 1}
    if not username or username == "guest":
        return info
    try:
        res = sdk_sql("SELECT username, enabled, expires_at, max_connections FROM lines WHERE username = $1 LIMIT 1", [username])
        rows = res.get("rows") or []
        if rows:
            r = rows[0]
            info["username"] = r.get("username") or username
            info["enabled"] = bool(r.get("enabled", True))
            info["expires_at"] = parse_dt(r.get("expires_at"))
            info["max_connections"] = int(r.get("max_connections") or 1)
    except Exception:
        pass
    return info


def render_account_png(username):
    info = fetch_user_info(username)
    ann = get_active_announcement()
    now = datetime.now(timezone.utc)
    exp = info["expires_at"]

    if exp is None:
        exp_str = tr("unlimited")
        days_str = tr("no_expiry")
        status_txt = tr("st_active")
        accent = (56, 189, 248)
    else:
        delta = (exp - now).days
        exp_str = exp.strftime("%d.%m.%Y  (%H:%M)")
        if delta < 0:
            days_str = tr("expired_lbl")
            status_txt = tr("st_expired")
            accent = (239, 68, 68)
        elif delta <= 7:
            days_str = tr("days_left", n=delta)
            status_txt = tr("st_expiring")
            accent = (250, 204, 21)
        else:
            days_str = tr("days_left", n=delta)
            status_txt = tr("st_active")
            accent = (56, 189, 248)

    base = make_base(accent)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    f_badge = ImageFont.truetype(FONT_BOLD, 17)
    f_h1 = ImageFont.truetype(FONT_BOLD, 36)
    f_sub = ImageFont.truetype(FONT_REG, 19)
    f_lbl = ImageFont.truetype(FONT_REG, 16)
    f_val = ImageFont.truetype(FONT_BOLD, 27)
    f_ann_t = ImageFont.truetype(FONT_BOLD, 21)
    f_ann_m = ImageFont.truetype(FONT_REG, 19)
    f_foot = ImageFont.truetype(FONT_REG, 16)

    d.text((236, 66), tr("acc_header"), font=f_h1, fill=(248, 250, 252, 255))
    d.text((236, 114), tr("acc_sub", brand=BRAND_NAME), font=f_sub, fill=(148, 163, 184, 230))

    bb = d.textbbox((0, 0), status_txt, font=f_badge)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    bx1 = W - 78
    bx0 = bx1 - bw - 34
    by0 = 68
    d.rounded_rectangle([bx0, by0, bx1, by0 + bh + 20], radius=18, fill=(*accent, 36), outline=(*accent, 190), width=2)
    d.text((bx0 + 17, by0 + 9), status_txt, font=f_badge, fill=(*accent, 255))

    cards = [
        (tr("c_user"), info["username"], tr("c_user_sub")),
        (tr("c_exp"), exp_str, days_str),
        (tr("c_conn"), tr("c_conn_val", n=info["max_connections"]), tr("c_conn_sub")),
    ]
    cw, ch = 356, 158
    gap = 28
    start_x = (W - (3 * cw + 2 * gap)) // 2
    cy0 = 192
    for idx, (lbl, val, sub) in enumerate(cards):
        x0 = start_x + idx * (cw + gap)
        d.rounded_rectangle([x0, cy0, x0 + cw, cy0 + ch], radius=18, fill=(30, 41, 59, 212), outline=(255, 255, 255, 34), width=2)
        d.text((x0 + 22, cy0 + 20), lbl, font=f_lbl, fill=(148, 163, 184, 240))
        val_disp = val if len(val) <= 21 else val[:20] + "…"
        d.text((x0 + 22, cy0 + 58), val_disp, font=f_val, fill=(248, 250, 252, 255))
        d.text((x0 + 22, cy0 + 110), sub, font=f_lbl, fill=(*accent, 240))

    ay0, ay1 = 388, 596
    d.rounded_rectangle([start_x, ay0, W - start_x, ay1], radius=18, fill=(*accent, 26), outline=(*accent, 130), width=2)
    ann_title = (ann.get("title") or tr("ann_default_title", brand=BRAND_NAME)).strip()
    ann_msg = (ann.get("message") or tr("ann_default_msg")).strip()
    d.text((start_x + 26, ay0 + 24), f"{tr('ann_prefix')}  •  {ann_title}", font=f_ann_t, fill=(*accent, 255))
    words = ann_msg.split()
    lines, cur = [], ""
    for w_tok in words:
        cand = (cur + " " + w_tok).strip()
        if len(cand) > 86 and cur:
            lines.append(cur)
            cur = w_tok
        else:
            cur = cand
    if cur:
        lines.append(cur)
    for li, ln in enumerate(lines[:3]):
        d.text((start_x + 26, ay0 + 68 + li * 34), ln, font=f_ann_m, fill=(226, 232, 240, 245))

    d.text((start_x, H - 72), tr("foot_1"), font=f_foot, fill=(148, 163, 184, 210))
    now_str = datetime.now().strftime("%d.%m.%Y  %H:%M")
    d.text((W - start_x - 160, H - 72), now_str, font=f_foot, fill=(148, 163, 184, 210))

    return Image.alpha_composite(base, ov).convert("RGB")


def render_poster_grid_png(title_main, title_sub, items, accent, slide_label):
    base = make_base(accent)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    f_h1 = ImageFont.truetype(FONT_BOLD, 33)
    f_sub = ImageFont.truetype(FONT_REG, 18)
    f_badge = ImageFont.truetype(FONT_BOLD, 13)
    f_title = ImageFont.truetype(FONT_BOLD, 14)
    f_meta = ImageFont.truetype(FONT_REG, 12)
    f_foot = ImageFont.truetype(FONT_REG, 15)

    d.text((236, 62), title_main, font=f_h1, fill=(248, 250, 252, 255))
    d.text((236, 106), title_sub, font=f_sub, fill=(148, 163, 184, 230))

    cols = 5
    card_w, card_h, poster_h = 208, 228, 172
    gap_x, gap_y = 20, 18
    sx = (W - (cols * card_w + (cols - 1) * gap_x)) // 2
    sy = 158

    for idx, (name, badge_txt, meta_txt, poster_url) in enumerate(items[:10]):
        c = idx % cols
        r = idx // cols
        x0 = sx + c * (card_w + gap_x)
        y0 = sy + r * (card_h + gap_y)

        d.rounded_rectangle([x0, y0, x0 + card_w, y0 + card_h], radius=14, fill=(24, 34, 52, 235), outline=(255, 255, 255, 36), width=1)
        pw, ph = card_w - 8, poster_h
        px, py = x0 + 4, y0 + 4
        p_img = fetch_poster_image(poster_url, pw, ph)
        if p_img is not None:
            rounded_paste(ov, p_img, (px, py), radius=11)
        else:
            d.rounded_rectangle([px, py, px + pw, py + ph], radius=11, fill=(30, 41, 59, 255))
            d.text((px + pw // 2 - 28, py + ph // 2 - 10), BRAND_NAME[:8], font=f_title, fill=(*accent, 180))

        if badge_txt:
            bb = d.textbbox((0, 0), badge_txt, font=f_badge)
            bw, bh = bb[2] - bb[0], bb[3] - bb[1]
            bx1 = px + pw - 6
            bx0 = bx1 - bw - 14
            by0 = py + 6
            d.rounded_rectangle([bx0, by0, bx1, by0 + bh + 8], radius=8, fill=(8, 13, 24, 215), outline=(*accent, 210), width=1)
            d.text((bx0 + 7, by0 + 3), badge_txt, font=f_badge, fill=(*accent, 255))

        disp = name if len(name) <= 22 else name[:21] + "…"
        d.text((x0 + 10, y0 + poster_h + 10), disp, font=f_title, fill=(248, 250, 252, 255))
        if meta_txt:
            m_disp = meta_txt if len(meta_txt) <= 26 else meta_txt[:25] + "…"
            d.text((x0 + 10, y0 + poster_h + 30), m_disp, font=f_meta, fill=(148, 163, 184, 230))

    d.text((sx, H - 64), slide_label, font=f_foot, fill=(148, 163, 184, 210))
    return Image.alpha_composite(base, ov).convert("RGB")


def get_catalog_pngs():
    now = time.time()
    with _lock:
        if now - _catalog_cache["ts"] < CATALOG_CACHE_TTL and _catalog_cache["movies_png"] and _catalog_cache["episodes_png"]:
            return _catalog_cache["movies_png"], _catalog_cache["episodes_png"]

    movies_items, ep_items = [], []
    try:
        res_m = sdk_sql("""
            SELECT m.name, m.year, m.rating, COALESCE(c.name, '') AS cat, COALESCE(m.poster, '') AS poster
            FROM movies m
            LEFT JOIN categories c ON c.id = m.category_id
            WHERE m.enabled = true
            ORDER BY (CASE WHEN m.poster IS NOT NULL AND m.poster <> '' THEN 0 ELSE 1 END),
                     m.created_at DESC, m.id DESC
            LIMIT 10
        """)
        for r in (res_m.get("rows") or []):
            yr, rat, cat = r.get("year"), r.get("rating"), r.get("cat") or ""
            badge = f"★ {rat}" if rat else (str(yr) if yr else tr("m_new"))
            parts = []
            if yr: parts.append(str(yr))
            if cat: parts.append(cat.replace("===", "").strip())
            movies_items.append((r.get("name") or "Movie", badge, " • ".join(parts) or "VOD", r.get("poster") or ""))

        res_e = sdk_sql("""
            SELECT s.name AS sname, e.season, e.episode, COALESCE(e.title, '') AS etitle, COALESCE(s.poster, '') AS poster
            FROM episodes e
            JOIN series s ON s.id = e.series_id
            WHERE e.enabled = true AND s.enabled = true
            ORDER BY e.created_at DESC, e.id DESC
            LIMIT 10
        """)
        for r in (res_e.get("rows") or []):
            sea, ep = int(r.get("season") or 1), int(r.get("episode") or 1)
            code = f"S{sea:02d}E{ep:02d}"
            meta = r.get("etitle") or tr("e_meta", s=sea, e=ep)
            ep_items.append((r.get("sname") or "Series", code, meta, r.get("poster") or ""))
    except Exception:
        pass

    if not movies_items:
        movies_items = [(tr("m_empty"), "VOD", BRAND_NAME, "")]
    if not ep_items:
        ep_items = [(tr("e_empty"), tr("m_new"), BRAND_NAME, "")]

    m_img = render_poster_grid_png(
        tr("m_title"), tr("m_sub"), movies_items, (250, 204, 21), tr("foot_2")
    )
    e_img = render_poster_grid_png(
        tr("e_title"), tr("e_sub"), ep_items, (168, 85, 247), tr("foot_3")
    )
    with _lock:
        _catalog_cache["ts"] = now
        _catalog_cache["movies_png"] = m_img
        _catalog_cache["episodes_png"] = e_img
    return m_img, e_img


def encode_slides_to_file(imgs, out_path):
    n = len(imgs)
    total_sec = SLIDE_SEC * n
    with tempfile.TemporaryDirectory(prefix="npinfo_") as td:
        cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
        for i, im in enumerate(imgs):
            p = os.path.join(td, f"s{i}.png")
            im.save(p)
            cmd += ["-loop", "1", "-t", str(SLIDE_SEC), "-framerate", str(FPS), "-i", p]
        cmd += ["-f", "lavfi", "-t", str(total_sec), "-i", "anullsrc=r=48000:cl=stereo"]
        fc = "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0,format=yuv420p[v]"
        tmp_out = out_path + ".tmp"
        cmd += [
            "-filter_complex", fc,
            "-map", "[v]", "-map", f"{n}:a",
            "-c:v", "libx264", "-profile:v", "main", "-level", "3.1",
            "-preset", "ultrafast", "-tune", "stillimage", "-crf", "24",
            "-g", str(FPS), "-keyint_min", str(FPS), "-sc_threshold", "0",
            "-c:a", "aac", "-b:a", "48k", "-ar", "48000", "-ac", "2",
            "-f", "mpegts", tmp_out,
        ]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        _, err = p.communicate(timeout=30)
        if p.returncode != 0 or not os.path.isfile(tmp_out):
            raise RuntimeError(f"ffmpeg failed ({p.returncode}): {err.decode(errors='ignore')}")
        os.replace(tmp_out, out_path)
        return out_path


def get_user_cycle_file(username):
    os.makedirs(SHM_DIR, exist_ok=True)
    now = time.time()
    with _lock:
        hit = _user_cache.get(username)
        if hit and now < hit[0] and os.path.isfile(hit[1]):
            return hit[1]
    slides = [render_account_png(username)]
    m_img, e_img = get_catalog_pngs()
    if SHOW_MOVIES:
        slides.append(m_img)
    if SHOW_EPISODES:
        slides.append(e_img)
    safe_u = hashlib.sha1(username.encode("utf-8", errors="ignore")).hexdigest()[:16]
    out_path = os.path.join(SHM_DIR, f"cycle_{safe_u}.ts")
    encode_slides_to_file(slides, out_path)
    with _lock:
        if len(_user_cache) > 500:
            _user_cache.clear()
        _user_cache[username] = (now + USER_CACHE_TTL, out_path)
    return out_path


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(data)

    def _send_preview_json(self, img):
        buf = io.BytesIO()
        img.resize((640, 360), Image.LANCZOS).save(buf, format="JPEG", quality=84)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        self._send_json({"data_url": f"data:image/jpeg;base64,{b64}"})

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)

        if u.path == "/status":
            with _lock:
                ev_count = _stats["content_events"]
                last_ev = _stats["last_event_at"]
            self._send_json({
                "ok": True,
                "port": PORT,
                "brand_name": BRAND_NAME,
                "language": LANG,
                "slide_seconds": SLIDE_SEC,
                "stream_url": f"module://{MOD_ID}/stream",
                "content_events": ev_count,
                "last_event_at": last_ev,
                "announcement": get_active_announcement(),
                "history": get_announcement_history(),
            })
            return

        if u.path == "/preview/1":
            user = (qs.get("user") or ["demo"])[0].strip() or "demo"
            self._send_preview_json(render_account_png(user))
            return
        if u.path == "/preview/2":
            m_img, _ = get_catalog_pngs()
            self._send_preview_json(m_img)
            return
        if u.path == "/preview/3":
            _, e_img = get_catalog_pngs()
            self._send_preview_json(e_img)
            return

        if u.path == "/stream":
            user = ""
            raw_viewer = self.headers.get("x-np-viewer", "")
            if raw_viewer:
                try:
                    vobj = json.loads(raw_viewer)
                    if isinstance(vobj, dict):
                        user = str(vobj.get("username") or "").strip()
                except Exception:
                    pass
            if not user:
                user = (qs.get("user") or ["guest"])[0].strip() or "guest"
            once = (qs.get("once") or ["0"])[0] == "1"
            try:
                cycle_path = get_user_cycle_file(user)
            except Exception as e:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(str(e).encode())
                return

            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

            if once:
                try:
                    with open(cycle_path, "rb") as f:
                        while True:
                            ch = f.read(32768)
                            if not ch:
                                break
                            self.wfile.write(ch)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                return

            cmd = [
                FFMPEG, "-hide_banner", "-loglevel", "error",
                "-re", "-stream_loop", "-1", "-i", cycle_path,
                "-c", "copy", "-mpegts_flags", "+resend_headers",
                "-f", "mpegts", "pipe:1",
            ]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            try:
                while True:
                    ch = proc.stdout.read(188 * 32)
                    if not ch:
                        break
                    self.wfile.write(ch)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(min(length, 16384))
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            body = {}
        raw_author = self.headers.get("x-np-user", "admin")
        try:
            aobj = json.loads(raw_author)
            author = str(aobj.get("username") or "admin") if isinstance(aobj, dict) else str(raw_author)
        except Exception:
            author = str(raw_author)

        if u.path == "/announcement":
            title = str(body.get("title", "")).strip()
            msg = str(body.get("message", "")).strip()
            sdk_sql("UPDATE mod_info_channel.announcements SET active = false WHERE active = true")
            sdk_sql(
                "INSERT INTO mod_info_channel.announcements(title, message, active, author) VALUES ($1, $2, true, $3)",
                [title, msg, author],
            )
            with _lock:
                _user_cache.clear()
            sdk_log("announcement_updated", {"title": title, "by": author})
            self._send_json({"ok": True})
            return

        if u.path == "/announcement/activate":
            aid = int(body.get("id") or 0)
            if aid > 0:
                sdk_sql("UPDATE mod_info_channel.announcements SET active = false WHERE active = true")
                sdk_sql("UPDATE mod_info_channel.announcements SET active = true WHERE id = $1", [aid])
                with _lock:
                    _user_cache.clear()
            self._send_json({"ok": True})
            return

        if u.path == "/refresh":
            with _lock:
                _user_cache.clear()
                _catalog_cache["ts"] = 0
                _catalog_cache["movies_png"] = None
                _catalog_cache["episodes_png"] = None
            self._send_json({"ok": True})
            return

        if u.path == "/events":
            with _lock:
                _user_cache.clear()
                _catalog_cache["ts"] = 0
                _catalog_cache["movies_png"] = None
                _catalog_cache["episodes_png"] = None
                _stats["content_events"] += 1
                _stats["last_event_at"] = datetime.now(timezone.utc).isoformat()
            self._send_json({"ok": True})
            return

        self.send_response(404)
        self.end_headers()


if __name__ == "__main__":
    os.makedirs(POSTER_CACHE_DIR, exist_ok=True)
    os.makedirs(SHM_DIR, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"OK Info Channel module listening on 127.0.0.1:{PORT} (lang={LANG})", flush=True)
    srv.serve_forever()
