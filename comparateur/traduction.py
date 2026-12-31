"""Traduction français/anglais -> chinois des recherches, pour Taobao, JD et Pinduoduo.

1. Requête déjà en chinois : envoyée telle quelle.
2. Glossaire intégré (gratuit, instantané) : les expressions sont traduites, les marques et les
   références (iPhone, 128gb, xiaomi…) passent sans changement.
3. Mots inconnus : si COMPARATEUR_TRADUCTION_EN_LIGNE=1, appel gratuit à MyMemory
   (api.mymemory.translated.net, ~5 000 caractères/jour sans compte), délai 2 s, résultat en cache.
"""
from __future__ import annotations

import os
import re
import unicodedata

import requests

# Expressions d'abord (les plus longues gagnent), puis mots seuls. Formes sans accents, minuscules.
GLOSSAIRE = {
    # électronique
    "ecouteurs bluetooth": "蓝牙耳机", "ecouteurs sans fil": "无线耳机", "ecouteur": "耳机", "ecouteurs": "耳机",
    "casque audio": "头戴式耳机", "casque": "耳机", "earbuds": "耳机", "headphones": "耳机", "earphones": "耳机",
    "enceinte bluetooth": "蓝牙音箱", "enceinte": "音箱", "speaker": "音箱",
    "telephone": "手机", "smartphone": "手机", "portable": "手机", "phone": "手机",
    "coque": "手机壳", "case": "手机壳", "protection ecran": "钢化膜", "film protecteur": "钢化膜",
    "chargeur rapide": "快充充电器", "chargeur": "充电器", "charger": "充电器",
    "cable usb": "数据线", "cable": "数据线", "batterie externe": "充电宝", "power bank": "充电宝",
    "ordinateur portable": "笔记本电脑", "laptop": "笔记本电脑", "ordinateur": "电脑", "tablette": "平板电脑",
    "tablet": "平板电脑", "clavier": "键盘", "keyboard": "键盘", "souris": "鼠标", "mouse": "鼠标",
    "ecran": "显示器", "moniteur": "显示器", "monitor": "显示器", "imprimante": "打印机",
    "montre connectee": "智能手表", "smartwatch": "智能手表", "montre": "手表", "watch": "手表",
    "camera": "摄像头", "webcam": "摄像头", "appareil photo": "相机", "drone": "无人机",
    "television": "电视", "tv": "电视", "console": "游戏机", "manette": "游戏手柄",
    "cle usb": "U盘", "disque dur": "硬盘", "carte memoire": "内存卡", "routeur": "路由器",
    "lampe led": "LED灯", "lampe de bureau": "台灯", "lampe": "灯", "ampoule": "灯泡", "lumiere": "灯",
    # maison
    "aspirateur robot": "扫地机器人", "aspirateur": "吸尘器", "cafetiere": "咖啡机", "machine a cafe": "咖啡机",
    "bouilloire": "电水壶", "friteuse a air": "空气炸锅", "air fryer": "空气炸锅", "mixeur": "搅拌机",
    "ventilateur": "风扇", "climatiseur": "空调", "chauffage": "取暖器", "seche cheveux": "吹风机",
    "fer a repasser": "电熨斗", "poele": "平底锅", "casserole": "锅", "couteau": "刀", "tasse": "杯子",
    "bouteille": "水杯", "gourde": "水杯", "draps": "床单", "oreiller": "枕头", "couette": "被子",
    "rideau": "窗帘", "tapis": "地毯", "chaise": "椅子", "bureau": "书桌", "table": "桌子", "canape": "沙发",
    "etagere": "置物架", "rangement": "收纳",
    # mode
    "robe d'ete": "夏季连衣裙", "robe": "连衣裙", "dress": "连衣裙", "jupe": "半身裙", "chemise": "衬衫",
    "t shirt": "T恤", "tshirt": "T恤", "tee shirt": "T恤", "pull": "毛衣", "sweat": "卫衣", "hoodie": "卫衣",
    "veste": "外套", "manteau": "大衣", "doudoune": "羽绒服", "jean": "牛仔裤", "jeans": "牛仔裤",
    "pantalon": "裤子", "short": "短裤", "chaussures de sport": "运动鞋", "baskets": "运动鞋",
    "sneakers": "运动鞋", "chaussures": "鞋", "bottes": "靴子", "sandales": "凉鞋", "sac a main": "手提包",
    "sac a dos": "双肩包", "sac": "包", "portefeuille": "钱包", "lunettes de soleil": "太阳镜",
    "lunettes": "眼镜", "casquette": "帽子", "chapeau": "帽子", "echarpe": "围巾", "ceinture": "腰带",
    "maillot de bain": "泳衣", "pyjama": "睡衣", "chaussettes": "袜子", "bijoux": "首饰", "collier": "项链",
    "bague": "戒指", "boucles d'oreilles": "耳环", "bracelet": "手链",
    "femme": "女", "homme": "男", "enfant": "儿童", "bebe": "婴儿", "fille": "女童", "garcon": "男童",
    # beauté, sport, bricolage, divers
    "creme": "面霜", "parfum": "香水", "maquillage": "化妆品", "rouge a levres": "口红",
    "brosse a dents electrique": "电动牙刷", "brosse a dents": "牙刷", "rasoir": "剃须刀",
    "velo": "自行车", "trottinette electrique": "电动滑板车", "trottinette": "滑板车", "tapis de yoga": "瑜伽垫",
    "halteres": "哑铃", "tente": "帐篷", "perceuse sans fil": "无线电钻", "perceuse": "电钻",
    "visseuse": "电动螺丝刀", "outils": "工具", "jouet": "玩具", "jouets": "玩具", "peluche": "毛绒玩具",
    "lego": "乐高", "poussette": "婴儿推车", "croquettes": "猫粮", "litiere": "猫砂",
    # qualificatifs
    "sans fil": "无线", "wireless": "无线", "bluetooth": "蓝牙", "etanche": "防水", "waterproof": "防水",
    "pliable": "折叠", "electrique": "电动", "rechargeable": "充电", "noir": "黑色", "blanc": "白色",
    "noire": "黑色", "blanche": "白色", "rouge": "红色", "bleue": "蓝色", "verte": "绿色", "grise": "灰色", "bleu": "蓝色", "rose": "粉色", "vert": "绿色", "gris": "灰色", "grand": "大", "petit": "小",
    "pas cher": "便宜", "original": "正品", "pour": "", "de": "", "avec": "", "et": "", "en": "", "le": "",
    "la": "", "les": "", "un": "", "une": "", "des": "", "du": "", "for": "", "with": "", "the": "",
}
_CLES = sorted(GLOSSAIRE, key=len, reverse=True)
_cache_en_ligne: dict = {}


def _sans_accents(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def contient_chinois(t: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", t))


def _glossaire(requete: str) -> tuple[str, list[str]]:
    reste = " " + re.sub(r"[^a-z0-9' ]+", " ", _sans_accents(requete)) + " "
    morceaux = []
    for cle in _CLES:
        motif = f" {cle} "
        while motif in reste:
            pos = reste.index(motif)
            morceaux.append((pos, GLOSSAIRE[cle]))
            reste = reste[:pos] + " " + "\0" * (len(cle)) + " " + reste[pos + len(motif):]
    inconnus = [m for m in reste.split() if "\0" not in m and m]
    # les mots inconnus restent à leur place (marques, modèles, tailles)
    for m in inconnus:
        morceaux.append((reste.index(f" {m} "), m))
        reste = reste.replace(f" {m} ", " " + "\0" * len(m) + " ", 1)
    morceaux.sort()
    texte = " ".join(t for _, t in morceaux if t)
    vrais_inconnus = [m for m in inconnus if not re.search(r"\d", m) and len(m) > 2]
    return texte, vrais_inconnus


def _en_ligne(texte: str) -> str | None:
    if texte in _cache_en_ligne:
        return _cache_en_ligne[texte]
    try:
        r = requests.get("https://api.mymemory.translated.net/get",
                         params={"q": texte, "langpair": "fr|zh-CN"}, timeout=2)
        traduit = r.json().get("responseData", {}).get("translatedText")
    except Exception:
        traduit = None
    if traduit and contient_chinois(traduit):
        _cache_en_ligne[texte] = traduit
        return traduit
    return None


def vers_chinois(requete: str) -> str:
    """Toujours une réponse, même partielle : la recherche ne doit jamais échouer à cause d'elle."""
    if contient_chinois(requete):
        return requete
    texte, inconnus = _glossaire(requete)
    if inconnus and os.environ.get("COMPARATEUR_TRADUCTION_EN_LIGNE") == "1":
        en_ligne = _en_ligne(requete)
        if en_ligne:
            return en_ligne
    return texte or requete
