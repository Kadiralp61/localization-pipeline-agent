"""Kısa menü terimleri için sabit karşılıklar.

Makine çevirisi bağlamsız tek sözcüklerde yanılır ("Load" -> "Yük").
"""

from __future__ import annotations

import re
from typing import Optional

TERMS = {
    "play": "Oyna", "start": "Başla", "start game": "Oyuna Başla", "new game": "Yeni Oyun",
    "continue": "Devam Et", "resume": "Devam Et", "resume game": "Oyuna Dön", "load": "Yükle",
    "load game": "Oyun Yükle", "save": "Kaydet", "save game": "Oyunu Kaydet", "saving": "Kaydediliyor",
    "loading": "Yükleniyor", "autosave": "Otomatik Kayıt", "auto save": "Otomatik Kayıt",
    "quick save": "Hızlı Kayıt", "quick load": "Hızlı Yükle", "q.save": "H.Kayıt", "q.load": "H.Yükle",
    "exit": "Çıkış", "quit": "Çıkış", "exit game": "Oyundan Çık", "quit game": "Oyundan Çık",
    "exit to desktop": "Masaüstüne Çık", "quit to desktop": "Masaüstüne Çık",
    "main menu": "Ana Menü", "return to main menu": "Ana Menüye Dön", "menu": "Menü",
    "options": "Seçenekler", "settings": "Ayarlar", "preferences": "Tercihler", "prefs": "Tercihler",
    "back": "Geri", "return": "Geri Dön", "next": "İleri", "previous": "Önceki", "close": "Kapat",
    "cancel": "İptal", "confirm": "Onayla", "accept": "Kabul Et", "decline": "Reddet",
    "apply": "Uygula", "reset": "Sıfırla", "default": "Varsayılan", "defaults": "Varsayılanlar",
    "yes": "Evet", "no": "Hayır", "ok": "Tamam", "on": "Açık", "off": "Kapalı",
    "enabled": "Açık", "disabled": "Kapalı", "low": "Düşük", "medium": "Orta", "high": "Yüksek",
    "ultra": "Ultra", "very high": "Çok Yüksek", "epic": "Epik", "graphics": "Grafikler",
    "video": "Görüntü", "display": "Ekran", "audio": "Ses", "sound": "Ses", "music": "Müzik",
    "voice": "Seslendirme", "controls": "Kontroller", "controller": "Oyun Kolu", "gamepad": "Oyun Kolu",
    "keyboard": "Klavye", "mouse": "Fare", "gameplay": "Oynanış", "language": "Dil",
    "subtitles": "Altyazılar", "subtitle": "Altyazı", "resolution": "Çözünürlük",
    "fullscreen": "Tam Ekran", "windowed": "Pencere", "window": "Pencere", "borderless": "Kenarlıksız",
    "vsync": "Dikey Eşitleme", "v-sync": "Dikey Eşitleme", "brightness": "Parlaklık",
    "shadows": "Gölgeler", "textures": "Dokular", "effects": "Efektler", "volume": "Ses Düzeyi",
    "master volume": "Ana Ses", "music volume": "Müzik Sesi", "sound volume": "Ses Düzeyi",
    "voice volume": "Seslendirme Düzeyi", "sfx volume": "Efekt Sesi", "sensitivity": "Hassasiyet",
    "mouse sensitivity": "Fare Hassasiyeti", "mute all": "Tümünü Sustur",
    "credits": "Emeği Geçenler", "about": "Hakkında", "help": "Yardım", "pause": "Duraklat",
    "paused": "Duraklatıldı", "history": "Geçmiş", "skip": "Atla", "auto": "Otomatik",
    "retry": "Yeniden Dene", "restart": "Yeniden Başlat", "game over": "Oyun Bitti",
    "victory": "Zafer", "defeat": "Yenilgi", "level": "Seviye", "score": "Puan", "chapter": "Bölüm",
    "inventory": "Envanter", "items": "Eşyalar", "item": "Eşya", "equip": "Kuşan",
    "equipment": "Ekipman", "weapon": "Silah", "weapons": "Silahlar", "armor": "Zırh",
    "skill": "Yetenek", "skills": "Yetenekler", "status": "Durum", "map": "Harita",
    "quest": "Görev", "quests": "Görevler", "objective": "Hedef", "objectives": "Hedefler",
    "journal": "Günlük", "shop": "Dükkân", "buy": "Satın Al", "sell": "Sat", "gold": "Altın",
    "health": "Can", "stamina": "Dayanıklılık", "attack": "Saldır", "guard": "Savun",
    "defend": "Savun", "defense": "Savunma", "escape": "Kaç", "fight": "Dövüş", "use": "Kullan",
    "drop": "Bırak", "open": "Aç", "interact": "Etkileşim", "jump": "Zıpla", "sprint": "Koş",
    "crouch": "Çömel", "reload": "Şarjör Değiştir", "aim": "Nişan Al", "fire": "Ateş Et",
    "easy": "Kolay", "normal": "Normal", "hard": "Zor", "difficulty": "Zorluk",
    "multiplayer": "Çok Oyunculu", "single player": "Tek Oyunculu", "singleplayer": "Tek Oyunculu",
    "host": "Oyun Kur", "join": "Katıl", "invite": "Davet Et", "ready": "Hazır",
    "achievements": "Başarımlar", "delete": "Sil", "empty slot": "Boş Kayıt",
}

_EDGE = re.compile(r"^(\s*)(.*?)([\s:.…!?]*)$", re.DOTALL)


def turkish_upper(text: str) -> str:
    return text.replace("i", "İ").replace("ı", "I").upper()


def lookup(text: str) -> Optional[str]:
    lead, core, tail = _EDGE.match(text).groups()
    value = TERMS.get(core.lower())
    if value is None:
        return None
    if len(core) > 1 and core.isupper() and core != "OK":
        value = turkish_upper(value)
    return lead + value + tail
