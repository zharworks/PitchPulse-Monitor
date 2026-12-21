"""
PitchPulse Football Monitor — Real-Time Backend Server
Pure Python Standard Library (tanpa pip install) -> jalan langsung di Termux Android & PC.

Fitur:
- Proxy & cache TTL otomatis ke ESPN Soccer Public API untuk 9 kompetisi:
  Top 5 Liga, UCL, UEL, WCL, dan Liga 1 Indonesia (BRI Super League)
- Streaming skor live real-time via Server-Sent Events (/api/stream) tiap 20 detik
- Fallback data seed musim 2026-27 (offline / rate-limit safe)
- Peta logo resmi 500x500 PNG + auto-download lokal + generator crest SVG on-the-fly
- Info klub, struktur manajemen/staf kepelatihan & daftar skuad lengkap
- Mesin prediksi pertandingan Bivariate Independent Poisson (/api/predict)

Jalankan:
  python server.py --port 8080
Lalu buka di Chrome: http://127.0.0.1:8080
"""

import argparse
import datetime
import html
import json
import math
import mimetypes
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
CLUBS_ASSETS = os.path.join(ASSETS_DIR, "clubs")
LEAGUES_ASSETS = os.path.join(ASSETS_DIR, "leagues")

os.makedirs(CLUBS_ASSETS, exist_ok=True)
os.makedirs(LEAGUES_ASSETS, exist_ok=True)

mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/json", ".json")

GSTATIC = "https://ssl.gstatic.com/onebox/media/sports/logos/optimized/"

# URL logo resmi 500x500 PNG terverifikasi (dicocokkan dengan nama klub yang dinormalisasi)
VERIFIED_LOGOS = {
    # Premier League (20 klub)
    "arsenal": GSTATIC + "4us2nCgl6kgZc0t3hpW75Q_500x500.png",
    "aston villa": GSTATIC + "uyNNelfnFvCEnsLrUL-j2Q_500x500.png",
    "bournemouth": GSTATIC + "IcOt-hrK04B-RlRwI3R0yA_500x500.png",
    "brentford": GSTATIC + "QOUce0WQBYqnkSmN6_TxGA_500x500.png",
    "brighton": GSTATIC + "EKIe0e-ZIphOcfQAwsuEEQ_500x500.png",
    "chelsea": GSTATIC + "fhBITrIlbQxhVB6IjxUO6Q_500x500.png",
    "coventry": GSTATIC + "KHpmY4tIwqiutl8Cfl0MAw_500x500.png",
    "crystal palace": GSTATIC + "8piQOzndGmApKYTcvyN9vA_500x500.png",
    "everton": GSTATIC + "C3J47ea36cMBc4XPbp9aaA_500x500.png",
    "fulham": GSTATIC + "Gh7_5p3n364p4vxeM8FhNg_500x500.png",
    "hull city": GSTATIC + "riiyZbb1JHuFQgZ3831jUQ_500x500.png",
    "ipswich": GSTATIC + "56vquJBk5U16Dng7txLXCw_500x500.png",
    "leeds": GSTATIC + "5dqfOKpjjW6EwTAx_FysKQ_500x500.png",
    "liverpool": GSTATIC + "nGfV05dipbAc7zzojivKew_500x500.png",
    "manchester city": GSTATIC + "z44l-a0W1v5FmgPnemV6Xw_500x500.png",
    "manchester united": GSTATIC + "udQ6ns69PctCv143h-GeYw_500x500.png",
    "newcastle": GSTATIC + "96CcNNQ0AYDAbssP0V9LuQ_500x500.png",
    "nottingham forest": GSTATIC + "Zr6FbE-8pDH7UBpWCO8U9A_500x500.png",
    "sunderland": GSTATIC + "CQFeTfHrtxqgr3VKWtTwfA_500x500.png",
    "tottenham": GSTATIC + "k3Q_mKE98Dnohrcea0JFgQ_500x500.png",
    # UCL (31 tambahan)
    "real madrid": GSTATIC + "Th4fAVAZeCJWRcKoLW7koA_500x500.png",
    "barcelona": GSTATIC + "paYnEE8hcrP96neHRNofhQ_500x500.png",
    "atletico madrid": GSTATIC + "pEqmA7CL-VRo4Llq3rwIPA_500x500.png",
    "real betis": GSTATIC + "XDClkrMKtkm3UTP2YKN6oQ_500x500.png",
    "villarreal": GSTATIC + "WKH7Ak5cYD6Qm1EEqXzmVw_500x500.png",
    "inter milan": GSTATIC + "l2-icwsMhIvsbRw8AwC1yg_500x500.png",
    "internazionale": GSTATIC + "l2-icwsMhIvsbRw8AwC1yg_500x500.png",
    "roma": GSTATIC + "BQdP4jUBFJfG7U_JBsFIMg_500x500.png",
    "napoli": GSTATIC + "ueX_32AIja-hLmJSHpUuFg_500x500.png",
    "como": GSTATIC + "13phr148I8nZgDiw1df0dQ_500x500.png",
    "bayern": GSTATIC + "-_cmntP5q_pHL7g5LfkRiw_500x500.png",
    "dortmund": GSTATIC + "FZnTSH2rbHFos4BnlWAItw_500x500.png",
    "leipzig": GSTATIC + "R7-Lqc_SDxd97uWgoeUQ-g_500x500.png",
    "stuttgart": GSTATIC + "Mb7ftPNxpqXK9QE8744byg_500x500.png",
    "paris saint-germain": GSTATIC + "mcpMspef1hwHwi9qrfp4YQ_500x500.png",
    "psg": GSTATIC + "mcpMspef1hwHwi9qrfp4YQ_500x500.png",
    "lille": GSTATIC + "D2AQe8qoyPIP4K8MzLvwuA_500x500.png",
    "lens": GSTATIC + "TUvwItKazVFpgThEhhlN1Q_500x500.png",
    "porto": GSTATIC + "QkkllEKwkj60jEVtOEZWAg_500x500.png",
    "sporting cp": GSTATIC + "-PPQu5xhZzd2nn2VwEaXFg_500x500.png",
    "feyenoord": GSTATIC + "36g41WN3WdjCRsSFiurazw_500x500.png",
    "psv": GSTATIC + "FylTPR72JXIGFzqwQocSAQ_500x500.png",
    "galatasaray": GSTATIC + "XjWqAG8vQD_B6ffzIOan6g_500x500.png",
    "fenerbahce": GSTATIC + "am1hqNcHXX7QHNzqOjT6qw_500x500.png",
    "club brugge": GSTATIC + "5FQBXpID1LAQJb0BOnmTpw_500x500.png",
    "bodo/glimt": GSTATIC + "LP_MW8fDEgJarq60qjdyvA_500x500.png",
    "viking": GSTATIC + "1z47bdpzXrZK9K4wu-8MVw_500x500.png",
    "lask": GSTATIC + "qq1stza-ORAmIqpXD-IaUA_500x500.png",
    "slavia praha": GSTATIC + "gfoznySB_HVFREKTmomtlg_500x500.png",
    "slovan bratislava": GSTATIC + "At_RY6yVgrmSW0hTKQ6X6Q_500x500.png",
    "shakhtar": GSTATIC + "3rx1dndeeE1gb97w6et-GA_500x500.png",
    "aek athen": GSTATIC + "AsO4CJclxhZUbsowELZRTw_500x500.png",
    "sabah": GSTATIC + "v6mEQSNxXxroXdqhpR3rdQ_500x500.png",
    # UEL (33 tambahan)
    "ac milan": GSTATIC + "0E1JciuKLW0EbG48I5cFRQ_500x500.png",
    "juventus": GSTATIC + "Y5vu3UZBApWMe4i66MimpA_500x500.png",
    "leverkusen": GSTATIC + "0zIcXiwD_JGY482DFC28Lw_500x500.png",
    "hoffenheim": GSTATIC + "zlO6wgTW2QB30eOypHGxDg_500x500.png",
    "marseille": GSTATIC + "WnFwNAD9wIdfewRHSq79WQ_500x500.png",
    "lyon": GSTATIC + "SrKK55dUkCxe4mJsyshfCg_500x500.png",
    "rennais": GSTATIC + "guI8eg4hoTyIp6rO1opjxA_500x500.png",
    "celta": GSTATIC + "wpdhixHP_sloegfP0UlwAw_500x500.png",
    "real sociedad": GSTATIC + "w8tb1aeBfVZIj9tZXf7eZg_500x500.png",
    "benfica": GSTATIC + "nFwABZ-4n_A3BGXT9A7Adg_500x500.png",
    "torreense": GSTATIC + "o7J4HSqLU_3kP8BoUKsZkg_500x500.png",
    "az alkmaar": GSTATIC + "Lhhh1mbsrqH2K1AfXFazrQ_500x500.png",
    "nijmegen": GSTATIC + "z6E6BNnp8PjBXtfAiZ6yNg_500x500.png",
    "anderlecht": GSTATIC + "nS8-epK4BE-qZHtK5M9Ejg_500x500.png",
    "union saint-gilloise": GSTATIC + "6X2ZgFpkGODBF70ZiTGKrw_500x500.png",
    "celtic": GSTATIC + "2d1R7XIFALAHj2A9ECBJeA_500x500.png",
    "besiktas": GSTATIC + "WCOIffPMnmzgN_ZwQwsj3g_500x500.png",
    "olympiakos": GSTATIC + "FqnQ9nu7UDiSgnXKohdIgg_500x500.png",
    "ofi crete": GSTATIC + "ezuzu6wyOo9NJQs3rET2XA_500x500.png",
    "salzburg": GSTATIC + "vQhr4NoE_4Yg1IhUZvbRNw_500x500.png",
    "sturm graz": GSTATIC + "A5aNjxC7AJ2C__lAkU9Plg_500x500.png",
    "sparta praha": GSTATIC + "fVL-ka8BmNfPNZWDYElVLw_500x500.png",
    "viktoria plzen": GSTATIC + "dnvPJ6VYR1VLNuX5PbJs6A_500x500.png",
    "lech poznan": GSTATIC + "llb7BEhclH9k0ioe8rTU_Q_500x500.png",
    "jagiellonia": GSTATIC + "AjR_YaBdXnYeNt36YIvMog_500x500.png",
    "dinamo zagreb": GSTATIC + "izGdPix_nDr8lff08dKicA_500x500.png",
    "ferencvaros": GSTATIC + "LrmKpl-VKgGyE5F3HK7Quw_500x500.png",
    "levski sofia": GSTATIC + "N-qUcR8Qj7BHaPZFfFCKtA_500x500.png",
    "celje": GSTATIC + "aJC0yT_e1TKoQnRIbC8qYg_500x500.png",
    "lillestrom": GSTATIC + "MEtt5nmxvSjxKpUnhpn17w_500x500.png",
    "hapoel be'er sheva": GSTATIC + "q_9HJ9ZnqqLHaw2MaA-Glg_500x500.png",
    "omonia": GSTATIC + "_2KHYX9Tp4eId6vblz7-lg_500x500.png",
    "ararat-armenia": GSTATIC + "V7OOV2ZUfT1hBGq5AGnDsQ_500x500.png",
    # WCL tambahan
    "inter milan (wanita)": GSTATIC + "gpWqqaYc9yESzfkfspryoA_500x500.png",
    "real madrid femenino": GSTATIC + "wHU2LUw4ApkPyemQp1-XFA_500x500.png",
    "paris fc": GSTATIC + "6L0HPrdS4FdFbafBX80QuQ_500x500.png",
    "hacken": GSTATIC + "jvVi7dvQD0lG7tGamE7TTw_500x500.png",
    "koge": GSTATIC + "4aO5OVxbxV52hF8ssVfYWw_500x500.png",
    "servette": GSTATIC + "CcmxuZ6ZIaAA0QQC2EpKGg_500x500.png",
}

LEAGUES = [
    {"id": "epl", "slug": "eng.1", "name": "Premier League", "short": "EPL", "country": "Inggris", "accent": "#8b5cf6", "slots": 20, "season": "2026-27", "zones": {"ucl": 4, "uel": 5, "uecl": 6, "rel": 18}},
    {"id": "laliga", "slug": "esp.1", "name": "La Liga", "short": "LAL", "country": "Spanyol", "accent": "#f97316", "slots": 20, "season": "2026-27", "zones": {"ucl": 4, "uel": 5, "uecl": 6, "rel": 18}},
    {"id": "seriea", "slug": "ita.1", "name": "Serie A", "short": "SA", "country": "Italia", "accent": "#3b82f6", "slots": 20, "season": "2026-27", "zones": {"ucl": 4, "uel": 5, "uecl": 6, "rel": 18}},
    {"id": "bundesliga", "slug": "ger.1", "name": "Bundesliga", "short": "BUN", "country": "Jerman", "accent": "#ef4444", "slots": 18, "season": "2026-27", "zones": {"ucl": 4, "uel": 5, "uecl": 6, "rel": 16}},
    {"id": "ligue1", "slug": "fra.1", "name": "Ligue 1", "short": "L1", "country": "Prancis", "accent": "#06b6d4", "slots": 18, "season": "2026-27", "zones": {"ucl": 3, "uel": 4, "uecl": 5, "rel": 16}},
    {"id": "ucl", "slug": "uefa.champions", "name": "UEFA Champions League", "short": "UCL", "country": "Eropa", "accent": "#6366f1", "slots": 36, "season": "2026-27", "zones": {"ucl": 8, "playoff": 24}},
    {"id": "uel", "slug": "uefa.europa", "name": "UEFA Europa League", "short": "UEL", "country": "Eropa", "accent": "#ea580c", "slots": 36, "season": "2026-27", "zones": {"uel": 8, "playoff": 24}},
    {"id": "wcl", "slug": "uefa.wchampions", "name": "UEFA Women's Champions League", "short": "WCL", "country": "Eropa", "accent": "#ec4899", "slots": 18, "season": "2026-27", "zones": {"ucl": 4, "playoff": 12}},
    {"id": "liga1", "slug": "idn.1", "name": "Liga 1 Indonesia (Super League)", "short": "ID1", "country": "Indonesia", "accent": "#10b981", "slots": 18, "season": "2026-27", "zones": {"ucl": 1, "uecl": 2, "rel": 16}},
]

LEAGUE_MAP = {lg["id"]: lg for lg in LEAGUES}

# Seed profil klub terverifikasi 2026-27 (info stadion, manajer, kapten, sponsor, pemilik)
SEED_CLUB_META = {
    "arsenal": {"name": "Arsenal", "league": "epl", "stadium": "Emirates Stadium", "capacity": "60.704", "manager": "Mikel Arteta", "captain": "Martin Odegaard", "sponsor": "Adidas / Emirates", "color": "#dc2626"},
    "aston villa": {"name": "Aston Villa", "league": "epl", "stadium": "Villa Park", "capacity": "36.887", "manager": "Unai Emery", "captain": "John McGinn", "sponsor": "Adidas / Visit Rwanda", "color": "#7c2d12"},
    "bournemouth": {"name": "AFC Bournemouth", "league": "epl", "stadium": "Dean Court", "capacity": "12.357", "manager": "Marco Rose", "captain": "Adam Smith", "sponsor": "Hummel / Vitality", "color": "#b91c1c"},
    "brentford": {"name": "Brentford", "league": "epl", "stadium": "Brentford Community Stadium", "capacity": "17.250", "manager": "Keith Andrews", "captain": "Nathan Collins", "sponsor": "Joma / Indeed", "color": "#dc2626"},
    "brighton": {"name": "Brighton & Hove Albion", "league": "epl", "stadium": "Falmer Stadium", "capacity": "32.176", "manager": "Fabian Hurzeler", "captain": "Lewis Dunk", "sponsor": "Nike / American Express", "color": "#2563eb"},
    "chelsea": {"name": "Chelsea", "league": "epl", "owner": "BlueCo", "stadium": "Stamford Bridge", "capacity": "40.044", "manager": "Xabi Alonso", "captain": "Reece James", "sponsor": "Nike / USDC", "color": "#1d4ed8"},
    "coventry": {"name": "Coventry City", "league": "epl", "stadium": "Coventry Building Society Arena", "capacity": "32.609", "manager": "Frank Lampard", "captain": "Matt Grimes", "sponsor": "Hummel / Monzo", "color": "#0284c7"},
    "crystal palace": {"name": "Crystal Palace", "league": "epl", "stadium": "Selhurst Park", "capacity": "25.194", "manager": "Thomas Frank", "captain": "Dean Henderson", "sponsor": "Macron / Temporal", "color": "#1d4ed8"},
    "everton": {"name": "Everton", "league": "epl", "stadium": "Hill Dickinson Stadium", "capacity": "52.769", "manager": "David Moyes", "captain": "James Tarkowski", "sponsor": "Castore / CMC Markets", "color": "#1e40af"},
    "fulham": {"name": "Fulham", "league": "epl", "stadium": "Craven Cottage", "capacity": "28.107", "manager": "Alvaro Arbeloa", "captain": "Tom Cairney", "sponsor": "Adidas / Clickhouse", "color": "#334155"},
    "hull city": {"name": "Hull City", "league": "epl", "stadium": "MKM Stadium", "capacity": "24.983", "manager": "Sergej Jakirovic", "captain": "Lewie Coyle", "sponsor": "Oxen / Corendon Airlines", "color": "#d97706"},
    "ipswich": {"name": "Ipswich Town", "league": "epl", "stadium": "Portman Road", "capacity": "30.056", "manager": "Kosong (Gary O'Neil keluar 20 Des 2026)", "captain": "Dara O'Shea", "sponsor": "Umbro / Halo", "color": "#2563eb"},
    "leeds": {"name": "Leeds United", "league": "epl", "stadium": "Elland Road", "capacity": "37.633", "manager": "Daniel Farke", "captain": "Ethan Ampadu", "sponsor": "Adidas / Red Bull", "color": "#eab308"},
    "liverpool": {"name": "Liverpool", "league": "epl", "stadium": "Anfield", "capacity": "61.276", "manager": "Andoni Iraola", "captain": "Virgil van Dijk", "sponsor": "Adidas / Standard Chartered", "color": "#b91c1c"},
    "manchester city": {"name": "Manchester City", "league": "epl", "owner": "City Football Group", "chairman": "Khaldoon Al Mubarak", "stadium": "Etihad Stadium", "capacity": "61.038", "manager": "Enzo Maresca", "captain": "Ruben Dias", "sponsor": "Puma / Etihad Airways", "color": "#38bdf8"},
    "manchester united": {"name": "Manchester United", "league": "epl", "stadium": "Old Trafford", "capacity": "74.158", "manager": "Mauricio Pochettino", "captain": "Bruno Fernandes", "sponsor": "Adidas / Snapdragon", "color": "#dc2626"},
    "newcastle": {"name": "Newcastle United", "league": "epl", "stadium": "St James' Park", "capacity": "52.729", "manager": "Matthias Jaissle", "captain": "Dan Burn", "sponsor": "Adidas / KNOX Hydrate", "color": "#111827"},
    "nottingham forest": {"name": "Nottingham Forest", "league": "epl", "stadium": "City Ground", "capacity": "31.212", "manager": "Oliver Glasner", "captain": "Ryan Yates", "sponsor": "Adidas / Marex", "color": "#dc2626"},
    "sunderland": {"name": "Sunderland", "league": "epl", "stadium": "Stadium of Light", "capacity": "48.095", "manager": "Regis Le Bris", "captain": "Granit Xhaka", "sponsor": "Hummel", "color": "#dc2626"},
    "tottenham": {"name": "Tottenham Hotspur", "league": "epl", "stadium": "Tottenham Hotspur Stadium", "capacity": "62.850", "manager": "Roberto De Zerbi", "captain": "Micky van de Ven", "sponsor": "Nike / AIA", "color": "#1e3a8a"},
    # La Liga
    "real madrid": {"name": "Real Madrid", "league": "laliga", "stadium": "Santiago Bernabeu", "capacity": "83.186", "manager": "Jose Mourinho", "captain": "Federico Valverde", "sponsor": "Adidas / Emirates", "color": "#e2e8f0"},
    "barcelona": {"name": "Barcelona", "league": "laliga", "stadium": "Spotify Camp Nou", "capacity": "62.652 (105.000 penuh)", "manager": "Hansi Flick", "captain": "Raphinha", "sponsor": "Nike / Spotify", "color": "#1d4ed8"},
    "atletico madrid": {"name": "Atletico Madrid", "league": "laliga", "stadium": "Riyadh Air Metropolitano", "capacity": "70.813", "manager": "Diego Simeone", "captain": "Koke", "sponsor": "Nike / Riyadh Air", "color": "#dc2626"},
    "real betis": {"name": "Real Betis", "league": "laliga", "stadium": "La Cartuja de Sevilla", "capacity": "70.000", "manager": "Manuel Pellegrini", "captain": "Isco", "sponsor": "Hummel / Gree Electric", "color": "#16a34a"},
    "real sociedad": {"name": "Real Sociedad", "league": "laliga", "stadium": "Reale Arena", "capacity": "39.313", "manager": "Pellegrino Matarazzo", "captain": "Mikel Oyarzabal", "sponsor": "Joma / Baghdadi Capital", "color": "#2563eb"},
    # Serie A
    "lazio": {"name": "Lazio", "league": "seriea", "stadium": "Stadio Olimpico", "capacity": "70.634", "manager": "Gennaro Gattuso", "captain": "Mattia Zaccagni", "sponsor": "-", "color": "#38bdf8"},
    "inter milan": {"name": "Inter Milan", "league": "seriea", "stadium": "Giuseppe Meazza", "capacity": "75.710", "manager": "Cristian Chivu", "captain": "Lautaro Martinez", "sponsor": "-", "color": "#1d4ed8"},
    "como": {"name": "Como", "league": "seriea", "stadium": "Giuseppe Sinigaglia", "capacity": "13.602", "manager": "Cesc Fabregas", "captain": "Lucas Da Cunha", "sponsor": "-", "color": "#0284c7"},
    "juventus": {"name": "Juventus", "league": "seriea", "stadium": "Allianz Stadium", "capacity": "41.507", "manager": "Luciano Spalletti", "captain": "Manuel Locatelli", "sponsor": "-", "color": "#1e293b"},
    "atalanta": {"name": "Atalanta", "league": "seriea", "stadium": "New Balance Arena", "capacity": "23.439", "manager": "Maurizio Sarri", "captain": "Ederson", "sponsor": "-", "color": "#1d4ed8"},
    "fiorentina": {"name": "Fiorentina", "league": "seriea", "stadium": "Artemio Franchi", "capacity": "43.118", "manager": "Paolo Vanoli", "captain": "David De Gea", "sponsor": "-", "color": "#7c3aed"},
    # Bundesliga
    "bayer leverkusen": {"name": "Bayer Leverkusen", "league": "bundesliga", "stadium": "BayArena", "capacity": "30.210", "manager": "Carles Martinez Novell", "captain": "-", "sponsor": "-", "color": "#dc2626"},
    "rb leipzig": {"name": "RB Leipzig", "league": "bundesliga", "stadium": "Red Bull Arena", "capacity": "47.800", "manager": "Martin Demichelis", "captain": "-", "sponsor": "-", "color": "#dc2626"},
    # Liga 1 Indonesia
    "dewa united": {"name": "Dewa United Banten", "league": "liga1", "stadium": "Banten International Stadium", "capacity": "30.000", "manager": "Osmar Loss", "captain": "Ricky Kambuaya", "sponsor": "-", "color": "#f59e0b"},
    "persija": {"name": "Persija Jakarta", "league": "liga1", "stadium": "Jakarta International Stadium", "capacity": "82.000", "manager": "Shin Tae-yong", "captain": "Rizky Ridho", "sponsor": "-", "color": "#dc2626"},
    "persib": {"name": "Persib Bandung", "league": "liga1", "stadium": "Gelora Bandung Lautan Api", "capacity": "37.654", "manager": "Igor Tolic", "captain": "Marc Klok", "sponsor": "-", "color": "#1d4ed8"},
    "bali united": {"name": "Bali United", "league": "liga1", "stadium": "Kapten I Wayan Dipta", "capacity": "18.000", "manager": "Johnny Jansen", "captain": "Ricky Fajrin", "sponsor": "-", "color": "#dc2626"},
    "madura united": {"name": "Madura United", "league": "liga1", "stadium": "Gelora Ratu Pamelingan", "capacity": "7.372", "manager": "Ze Gomes", "captain": "Lulinha", "sponsor": "-", "color": "#dc2626"},
    "borneo": {"name": "Borneo FC Samarinda", "league": "liga1", "stadium": "Segiri", "capacity": "12.979", "manager": "Joaquin Gomez", "captain": "Juan Villa", "sponsor": "-", "color": "#ea580c"},
    "arema": {"name": "Arema FC", "league": "liga1", "stadium": "Kanjuruhan", "capacity": "21.708", "manager": "Andre Caldas", "captain": "Johan Alfarizi", "sponsor": "-", "color": "#1d4ed8"},
    "persebaya": {"name": "Persebaya Surabaya", "league": "liga1", "stadium": "Gelora Bung Tomo", "capacity": "46.806", "manager": "Uston Nawawi (caretaker)", "captain": "F. Rivera", "sponsor": "-", "color": "#16a34a"},
}

# Seed struktur staf & skuad lengkap 2026-27 (Chelsea & Man City)
SEED_ROSTERS = {
    "chelsea": {
        "structure": [
            {"tier": 1, "role": "Pemilik", "holder": "BlueCo"},
            {"tier": 2, "role": "Manajer / Pelatih Kepala", "holder": "Xabi Alonso"},
            {"tier": 3, "role": "Asisten Manajer & Pelatih", "holder": "Sebastian Parrilla, Alberto Encinas, Calum McFarlane"},
            {"tier": 3, "role": "Pelatih Bola Mati", "holder": "Austin MacPhee"},
            {"tier": 3, "role": "Pelatih Fisik & Conditioning", "holder": "Ismael Camenforte"},
            {"tier": 3, "role": "Pelatih Teknis", "holder": "Benat Labaien"},
            {"tier": 4, "role": "Kepala Pelatih Kiper Global", "holder": "Ben Roberts"},
            {"tier": 4, "role": "Analis Teknis", "holder": "Bernardo Cueva"},
        ],
        "players": [
            {"jersey": "1", "name": "Emiliano Martinez", "group": "GK", "pos": "GK", "dob": "2 Sep 1992", "from": "Aston Villa (2026)", "contract": "2029", "apps": 11, "goals": 0},
            {"jersey": "28", "name": "Teddy Sharman-Lowe", "group": "GK", "pos": "GK", "dob": "30 Mar 2003", "from": "Burton Albion (2020)", "contract": "2028", "apps": 0, "goals": 0},
            {"jersey": "39", "name": "Mike Penders", "group": "GK", "pos": "GK", "dob": "31 Jul 2005", "from": "Genk (2025)", "contract": "2032", "apps": 7, "goals": 0},
            {"jersey": "44", "name": "Gabriel Slonina", "group": "GK", "pos": "GK", "dob": "12 Mei 2004", "from": "Chicago Fire (2022)", "contract": "2028", "apps": 0, "goals": 0},
            {"jersey": "2", "name": "Marco Palestra", "group": "DF", "pos": "RB", "dob": "3 Mar 2005", "from": "Atalanta (2026)", "contract": "2033", "apps": 9, "goals": 0},
            {"jersey": "3", "name": "Wesley Fofana", "group": "DF", "pos": "CB", "dob": "17 Des 2000", "from": "Leicester City (2022)", "contract": "2029", "apps": 82, "goals": 2},
            {"jersey": "5", "name": "Maxence Lacroix", "group": "DF", "pos": "CB", "dob": "6 Apr 2000", "from": "Crystal Palace (2026)", "contract": "2032", "apps": 11, "goals": 0},
            {"jersey": "6", "name": "Levi Colwill", "group": "DF", "pos": "CB", "dob": "26 Feb 2003", "from": "Akademi (2021)", "contract": "2029", "apps": 95, "goals": 5},
            {"jersey": "21", "name": "Jorrel Hato", "group": "DF", "pos": "LB", "dob": "7 Mar 2006", "from": "Ajax (2025)", "contract": "2032", "apps": 43, "goals": 2},
            {"jersey": "24", "name": "Reece James (C)", "group": "DF", "pos": "RB", "dob": "8 Des 1999", "from": "Akademi (2018)", "contract": "2032", "apps": 235, "goals": 16},
            {"jersey": "27", "name": "Malo Gusto", "group": "DF", "pos": "RB", "dob": "19 Mei 2003", "from": "Lyon (2023)", "contract": "2030", "apps": 148, "goals": 3},
            {"jersey": "29", "name": "Pep Chavarria", "group": "DF", "pos": "LB", "dob": "10 Apr 1998", "from": "Rayo Vallecano (2026)", "contract": "2031", "apps": 15, "goals": 0},
            {"jersey": "30", "name": "Aaron Anselmino", "group": "DF", "pos": "CB", "dob": "29 Apr 2005", "from": "Boca Juniors (2024)", "contract": "2031", "apps": 1, "goals": 0},
            {"jersey": "34", "name": "Josh Acheampong", "group": "DF", "pos": "RB / CB", "dob": "5 Mei 2006", "from": "Akademi (2024)", "contract": "2029", "apps": 60, "goals": 2},
            {"jersey": "37", "name": "Olutayo Subuloye", "group": "DF", "pos": "CB", "dob": "18 Des 2007", "from": "Akademi (2026)", "contract": "2030", "apps": 0, "goals": 0},
            {"jersey": "4", "name": "Valentin Barco", "group": "MF", "pos": "CM", "dob": "23 Jul 2004", "from": "Strasbourg (2026)", "contract": "2033", "apps": 9, "goals": 1},
            {"jersey": "10", "name": "Cole Palmer", "group": "MF", "pos": "AM / RW", "dob": "6 Mei 2002", "from": "Manchester City (2023)", "contract": "2034", "apps": 148, "goals": 60},
            {"jersey": "14", "name": "Jordan Henderson", "group": "MF", "pos": "CM", "dob": "17 Jun 1990", "from": "Brentford (2026)", "contract": "2028", "apps": 10, "goals": 2},
            {"jersey": "17", "name": "Morgan Rogers", "group": "MF", "pos": "AM / LW", "dob": "26 Jul 2002", "from": "Aston Villa (2026)", "contract": "2033", "apps": 18, "goals": 7},
            {"jersey": "25", "name": "Moises Caicedo", "group": "MF", "pos": "DM", "dob": "2 Nov 2001", "from": "Brighton (2023)", "contract": "2033", "apps": 160, "goals": 9},
            {"jersey": "31", "name": "Reggie Watson", "group": "MF", "pos": "CM", "dob": "26 Jan 2010", "from": "Akademi (2026)", "contract": "2028", "apps": 1, "goals": 0},
            {"jersey": "32", "name": "Mahdi Nicoll-Jazuli", "group": "MF", "pos": "CM", "dob": "6 Jan 2010", "from": "Akademi (2026)", "contract": "2028", "apps": 1, "goals": 0},
            {"jersey": "45", "name": "Romeo Lavia", "group": "MF", "pos": "DM", "dob": "6 Jan 2004", "from": "Southampton (2023)", "contract": "2030", "apps": 58, "goals": 1},
            {"jersey": "7", "name": "Pedro Neto", "group": "FW", "pos": "RW / LW", "dob": "9 Mar 2000", "from": "Wolves (2024)", "contract": "2032", "apps": 121, "goals": 23},
            {"jersey": "9", "name": "Joao Pedro", "group": "FW", "pos": "ST", "dob": "26 Sep 2001", "from": "Brighton (2025)", "contract": "2034", "apps": 60, "goals": 28},
            {"jersey": "11", "name": "Jamie Gittens", "group": "FW", "pos": "LW / RW", "dob": "4 Agu 2004", "from": "Borussia Dortmund (2025)", "contract": "2032", "apps": 29, "goals": 1},
            {"jersey": "18", "name": "Danny Welbeck", "group": "FW", "pos": "ST", "dob": "26 Nov 1990", "from": "Brighton (2026)", "contract": "2028", "apps": 16, "goals": 3},
            {"jersey": "22", "name": "Emmanuel Emegha", "group": "FW", "pos": "ST", "dob": "3 Feb 2003", "from": "Strasbourg (2026)", "contract": "2033", "apps": 7, "goals": 4},
            {"jersey": "23", "name": "Geovany Quenda", "group": "FW", "pos": "RW", "dob": "30 Apr 2007", "from": "Sporting CP (2026)", "contract": "2034", "apps": 8, "goals": 0},
            {"jersey": "41", "name": "Estevao", "group": "FW", "pos": "RW", "dob": "24 Apr 2007", "from": "Palmeiras (2025)", "contract": "2033", "apps": 50, "goals": 10},
        ],
    },
    "manchester city": {
        "structure": [
            {"tier": 1, "role": "Pemilik", "holder": "City Football Group"},
            {"tier": 1, "role": "Chairman", "holder": "Khaldoon Al Mubarak"},
            {"tier": 2, "role": "Manajer", "holder": "Enzo Maresca"},
            {"tier": 3, "role": "Stadion", "holder": "Etihad Stadium (61.038)"},
            {"tier": 3, "role": "Kapten Tim", "holder": "Ruben Dias"},
        ],
        "players": [
            {"jersey": "1", "name": "Gianluigi Donnarumma (VC)", "group": "GK", "pos": "GK", "dob": "25 Feb 1999", "from": "PSG (2025)", "contract": "2030", "apps": None, "goals": 0},
            {"jersey": "13", "name": "Marcus Bettinelli", "group": "GK", "pos": "GK", "dob": "24 Mei 1992", "from": "Chelsea (2025)", "contract": "2027", "apps": None, "goals": 0},
            {"jersey": "28", "name": "Geronimo Rulli", "group": "GK", "pos": "GK", "dob": "20 Mei 1992", "from": "Marseille (2026)", "contract": "2028", "apps": None, "goals": 0},
            {"jersey": "3", "name": "Ruben Dias (C)", "group": "DF", "pos": "CB", "dob": "14 Mei 1997", "from": "Benfica (2020)", "contract": "2029", "apps": None, "goals": None},
            {"jersey": "6", "name": "Marc Guehi (VC)", "group": "DF", "pos": "CB", "dob": "13 Jul 2000", "from": "Crystal Palace (2026)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "21", "name": "Rayan Ait-Nouri", "group": "DF", "pos": "LB", "dob": "6 Jun 2001", "from": "Wolves (2025)", "contract": "2030", "apps": None, "goals": None},
            {"jersey": "22", "name": "Vitor Reis", "group": "DF", "pos": "CB / RB", "dob": "12 Jan 2006", "from": "Palmeiras (2025)", "contract": "2029", "apps": None, "goals": None},
            {"jersey": "24", "name": "Josko Gvardiol", "group": "DF", "pos": "CB / LB", "dob": "23 Jan 2002", "from": "RB Leipzig (2023)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "27", "name": "Matheus Nunes", "group": "DF", "pos": "RB / CM", "dob": "27 Agu 1998", "from": "Wolves (2023)", "contract": "2028", "apps": None, "goals": None},
            {"jersey": "45", "name": "Abdukodir Khusanov", "group": "DF", "pos": "CB / RB", "dob": "29 Feb 2004", "from": "Lens (2025)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "61", "name": "Kaden Braithwaite", "group": "DF", "pos": "CB", "dob": "8 Feb 2008", "from": "Akademi (2025)", "contract": "2030", "apps": None, "goals": None},
            {"jersey": "82", "name": "Rico Lewis", "group": "DF", "pos": "RB / CM", "dob": "21 Nov 2004", "from": "Akademi (2022)", "contract": "2030", "apps": None, "goals": None},
            {"jersey": "5", "name": "Elliot Anderson", "group": "MF", "pos": "CM / DM", "dob": "6 Nov 2002", "from": "Nottingham Forest (2026)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "8", "name": "Mateo Kovacic", "group": "MF", "pos": "CM / DM", "dob": "6 Mei 1994", "from": "Chelsea (2023)", "contract": "2027", "apps": None, "goals": None},
            {"jersey": "10", "name": "Rayan Cherki", "group": "MF", "pos": "AM / RW", "dob": "17 Agu 2003", "from": "Lyon (2025)", "contract": "2030", "apps": None, "goals": None},
            {"jersey": "17", "name": "Enzo Fernandez", "group": "MF", "pos": "AM / CM / DM", "dob": "17 Jan 2001", "from": "Chelsea (2026)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "32", "name": "Ayyoub Bouaddi", "group": "MF", "pos": "CM / DM", "dob": "2 Okt 2007", "from": "Lille (2026)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "33", "name": "Nico O'Reilly", "group": "MF", "pos": "CM / LB / AM", "dob": "21 Mar 2005", "from": "Akademi (2022)", "contract": "2030", "apps": None, "goals": None},
            {"jersey": "47", "name": "Phil Foden", "group": "MF", "pos": "AM / LW / RW", "dob": "28 Mei 2000", "from": "Akademi (2017)", "contract": "2030", "apps": None, "goals": None},
            {"jersey": "7", "name": "Iliman Ndiaye", "group": "FW", "pos": "LW / RW", "dob": "6 Mar 2000", "from": "Everton (2026)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "9", "name": "Erling Haaland (VC)", "group": "FW", "pos": "ST", "dob": "21 Jul 2000", "from": "Borussia Dortmund (2022)", "contract": "2034", "apps": None, "goals": 21},
            {"jersey": "11", "name": "Jeremy Doku", "group": "FW", "pos": "LW / RW", "dob": "27 Mei 2002", "from": "Rennes (2023)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "37", "name": "Allan", "group": "FW", "pos": "RW / RB", "dob": "19 Apr 2004", "from": "Palmeiras (2026)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "42", "name": "Antoine Semenyo", "group": "FW", "pos": "LW / RW", "dob": "7 Jan 2000", "from": "Bournemouth (2026)", "contract": "2031", "apps": None, "goals": None},
            {"jersey": "56", "name": "Ryan McAidoo", "group": "FW", "pos": "RW", "dob": "24 Jun 2008", "from": "Akademi (2025)", "contract": "2030", "apps": None, "goals": None},
            {"jersey": "75", "name": "Floyd Samba", "group": "FW", "pos": "AM / ST", "dob": "15 Jan 2009", "from": "Akademi (2026)", "contract": "2031", "apps": None, "goals": None},
        ],
    },
}

# Seed klasemen ringkas per 21 Des 2026 (dipakai saat ESPN offline/rate-limited)
SEED_STANDINGS = {
    "epl": [
        (1, "Arsenal", 16, 11, 4, 1, 32, 11, 21, 37),
        (2, "Manchester City", 16, 9, 4, 3, 35, 18, 17, 31),
        (3, "Brighton & Hove Albion", 16, 9, 3, 4, 28, 19, 9, 30),
        (4, "Liverpool", 16, 8, 5, 3, 29, 20, 9, 29),
        (5, "Leeds United", 16, 8, 3, 5, 25, 20, 5, 27),
        (6, "Brentford", 16, 7, 4, 5, 24, 21, 3, 25),
    ],
    "seriea": [
        (1, "Lazio", 16, 13, 3, 0, 40, 15, 25, 42),
        (2, "Inter Milan", 16, 11, 4, 1, 48, 25, 23, 37),
        (3, "AC Milan", 16, 10, 5, 1, 32, 16, 16, 35),
        (4, "Roma", 16, 10, 3, 3, 41, 17, 24, 33),
        (5, "Como", 16, 10, 3, 3, 26, 14, 12, 33),
        (6, "Juventus", 16, 8, 3, 5, 27, 17, 10, 27),
        (7, "Frosinone", 16, 8, 3, 5, 37, 32, 5, 27),
        (8, "Bologna", 16, 7, 4, 5, 22, 18, 4, 25),
        (9, "Atalanta", 16, 6, 5, 5, 30, 29, 1, 23),
        (10, "Napoli", 16, 5, 6, 5, 22, 18, 4, 21),
    ],
    "bundesliga": [
        (1, "Bayer Leverkusen", 14, 9, 4, 1, 36, 20, 16, 31),
        (2, "SC Freiburg", 14, 9, 3, 2, 30, 15, 15, 30),
        (3, "Borussia Dortmund", 14, 9, 3, 2, 23, 13, 10, 30),
        (4, "Bayern Munich", 14, 8, 5, 1, 34, 13, 21, 29),
        (5, "RB Leipzig", 14, 7, 4, 3, 38, 23, 15, 25),
        (6, "FC Augsburg", 14, 6, 3, 5, 34, 27, 7, 21),
    ],
    "ligue1": [
        (1, "Paris Saint-Germain F.C.", 14, 11, 2, 1, 31, 12, 19, 35),
        (2, "Olympique de Marseille", 14, 9, 0, 5, 29, 18, 11, 26),
        (3, "Paris FC", 14, 7, 3, 4, 21, 13, 8, 24),
        (4, "Olympique Lyonnais", 14, 7, 2, 5, 20, 15, 5, 23),
        (5, "AS Monaco FC", 14, 6, 5, 3, 21, 18, 3, 23),
        (6, "Stade Rennais FC", 14, 7, 2, 5, 32, 30, 2, 23),
        (7, "LOSC Lille", 14, 6, 4, 4, 16, 13, 3, 22),
    ],
    "liga1": [
        (1, "Dewa United Banten", 15, 10, 3, 2, 31, 15, 16, 33),
        (2, "Persija Jakarta", 15, 10, 2, 3, 29, 11, 18, 32),
        (3, "Persita Tangerang", 15, 9, 4, 2, 30, 18, 12, 31),
        (4, "Persib Bandung", 14, 9, 1, 4, 32, 19, 13, 28),
        (5, "Bali United", 15, 8, 2, 5, 35, 19, 16, 26),
        (6, "Madura United", 15, 7, 3, 5, 21, 16, 5, 24),
        (7, "Bhayangkara Presisi Lampung", 15, 5, 8, 2, 17, 16, 1, 23),
        (8, "Java United FC", 15, 6, 5, 4, 22, 17, 5, 21),
        (9, "Borneo FC Samarinda", 14, 6, 2, 6, 16, 16, 0, 20),
        (10, "Persik Kediri", 15, 6, 2, 7, 24, 25, -1, 20),
        (11, "PSM Makassar", 16, 4, 7, 5, 19, 25, -6, 19),
        (12, "Arema FC", 15, 5, 3, 7, 28, 33, -5, 18),
        (13, "Isenmulang Kalteng", 16, 5, 4, 7, 15, 26, -11, 17),
        (14, "Garudayaksa FC", 15, 5, 2, 8, 17, 33, -16, 17),
        (15, "PSIM Yogyakarta", 15, 4, 3, 8, 16, 22, -6, 15),
        (16, "Persebaya Surabaya", 15, 3, 5, 7, 12, 18, -6, 14),
        (17, "PSS Sleman", 15, 3, 2, 10, 22, 33, -11, 11),
        (18, "Persijap Jepara", 15, 0, 2, 13, 10, 34, -24, 2),
    ],
}

SEED_MATCHES = [
    {"id": "seed_epl_1", "leagueId": "epl", "home": "Chelsea", "away": "Aston Villa", "homeScore": 0, "awayScore": 0, "status": "NOT_STARTED", "clock": "22 Des 03:00 WIB", "venue": "Stamford Bridge"},
    {"id": "seed_ucl_1", "leagueId": "ucl", "home": "Arsenal", "away": "Real Madrid", "homeScore": 2, "awayScore": 1, "status": "LIVE", "clock": "67'", "venue": "Emirates Stadium"},
    {"id": "seed_id1_1", "leagueId": "liga1", "home": "Persib Bandung", "away": "Persija Jakarta", "homeScore": 1, "awayScore": 1, "status": "DONE", "clock": "FT", "venue": "GBLA"},
]

_CACHE = {}
_LOCK = threading.Lock()


def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s[:48] or "club"


def initials_of(name):
    words = [w for w in re.split(r"[\s\-_/]+", str(name).strip()) if w]
    if not words:
        return "FC"
    if len(words) == 1:
        return words[0][:3].upper()
    return (words[0][0] + words[1][0] + (words[2][0] if len(words) > 2 else "")).upper()[:3]


def match_verified_logo(name, is_women=False):
    n = str(name).lower()
    if is_women:
        for key in ("inter milan (wanita)", "real madrid femenino", "paris fc", "hacken", "koge", "servette"):
            if key.split(" (")[0] in n:
                return VERIFIED_LOGOS[key]
    for key, url in VERIFIED_LOGOS.items():
        if key in n:
            return url
    return None


def match_seed_meta(name):
    n = str(name).lower()
    for key, meta in SEED_CLUB_META.items():
        if key in n:
            return meta
    return {}


def make_svg_badge(label, color_hex="#10b981", is_league=False):
    safe_label = html.escape(initials_of(label) if not is_league else str(label).upper()[:4])
    bg = color_hex if re.match(r"^#[0-9a-fA-F]{6}$", str(color_hex)) else "#10b981"
    if is_league:
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" width="96" height="96">'
            '<rect width="96" height="96" rx="22" fill="#0f172a" stroke="' + bg + '" stroke-width="5"/>'
            '<circle cx="48" cy="48" r="30" fill="' + bg + '" fill-opacity="0.18"/>'
            '<text x="48" y="56" text-anchor="middle" fill="#f8fafc" font-family="system-ui,sans-serif" '
            'font-size="24" font-weight="800">' + safe_label + '</text></svg>'
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" width="96" height="96">'
        '<path d="M48 6 L84 20 V48 C84 70 67 84 48 91 C29 84 12 70 12 48 V20 Z" '
        'fill="' + bg + '" stroke="#e2e8f0" stroke-width="4"/>'
        '<path d="M48 14 L76 25 V48 C76 65 62 77 48 82 C34 77 20 65 20 48 V25 Z" '
        'fill="#0f172a" fill-opacity="0.32"/>'
        '<text x="48" y="56" text-anchor="middle" fill="#ffffff" font-family="system-ui,sans-serif" '
        'font-size="24" font-weight="800">' + safe_label + '</text></svg>'
    )


def get_cached(key, ttl_sec, loader):
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and now - hit["ts"] < ttl_sec:
            return hit["val"]
    val = loader()
    with _LOCK:
        _CACHE[key] = {"ts": now, "val": val}
    return val


def invalidate_cache(prefix=None):
    with _LOCK:
        if not prefix:
            _CACHE.clear()
        else:
            for k in list(_CACHE.keys()):
                if k.startswith(prefix):
                    _CACHE.pop(k, None)


def http_get_json(url, timeout=10):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 PitchPulseMonitor/2.0",
            "Accept": "application/json",
        },
    )
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return json.loads(resp.read().decode("utf-8"))


def to_wib_label(iso_str):
    if not iso_str:
        return "-"
    try:
        dt = datetime.datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        wib = dt.astimezone(datetime.timezone(datetime.timedelta(hours=7)))
        return wib.strftime("%d %b %H:%M WIB")
    except Exception:
        return str(iso_str)


def club_logo_for(name, espn_logo=None, league_id="epl"):
    local_slug = slugify(name)
    local_png = os.path.join(CLUBS_ASSETS, local_slug + ".png")
    if os.path.isfile(local_png):
        return f"/assets/clubs/{local_slug}.png"
    verified = match_verified_logo(name, is_women=(league_id == "wcl"))
    if verified:
        return verified
    if espn_logo:
        return espn_logo
    return f"/assets/clubs/{local_slug}.svg"


def fetch_espn_scoreboard(league):
    slug = league["slug"]
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard"
    raw = http_get_json(url, timeout=10)
    events = raw.get("events", [])
    matches = []
    for ev in events:
        comps = ev.get("competitions", [])
        if not comps:
            continue
        comp = comps[0]
        competitors = comp.get("competitors", [])
        home = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0] if competitors else {})
        away = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1] if len(competitors) > 1 else {})
        h_team = home.get("team", {})
        a_team = away.get("team", {})
        st_type = (comp.get("status") or ev.get("status") or {}).get("type", {})
        state = st_type.get("state", "pre")
        if state == "in":
            status = "LIVE"
            clock = (comp.get("status") or ev.get("status") or {}).get("displayClock") or st_type.get("shortDetail") or "LIVE"
        elif state == "post" or st_type.get("completed"):
            status = "DONE"
            clock = st_type.get("shortDetail") or "FT"
        else:
            status = "NOT_STARTED"
            clock = to_wib_label(ev.get("date"))
        h_name = h_team.get("shortDisplayName") or h_team.get("displayName") or "Home"
        a_name = a_team.get("shortDisplayName") or a_team.get("displayName") or "Away"
        matches.append({
            "id": str(ev.get("id", slugify(h_name + "-" + a_name))),
            "leagueId": league["id"],
            "leagueShort": league["short"],
            "home": h_name,
            "away": a_name,
            "homeId": str(h_team.get("id", slugify(h_name))),
            "awayId": str(a_team.get("id", slugify(a_name))),
            "homeLogo": club_logo_for(h_name, h_team.get("logo"), league["id"]),
            "awayLogo": club_logo_for(a_name, a_team.get("logo"), league["id"]),
            "homeScore": int(home["score"]) if str(home.get("score", "")).isdigit() else 0,
            "awayScore": int(away["score"]) if str(away.get("score", "")).isdigit() else 0,
            "status": status,
            "clock": clock,
            "venue": (comp.get("venue") or {}).get("fullName", "-"),
            "source": "ESPN Live",
        })
    return matches


def get_scoreboard(league_id="all"):
    targets = LEAGUES if league_id == "all" else [LEAGUE_MAP[league_id]]
    all_matches = []
    live_ok = 0
    for lg in targets:
        try:
            items = get_cached(f"sb:{lg['id']}", 20, lambda l=lg: fetch_espn_scoreboard(l))
            if items:
                live_ok += 1
            all_matches.extend(items)
        except Exception:
            pass
    if not all_matches:
        for m in SEED_MATCHES:
            if league_id == "all" or m["leagueId"] == league_id:
                lg = LEAGUE_MAP[m["leagueId"]]
                all_matches.append({
                    **m,
                    "leagueShort": lg["short"],
                    "homeId": slugify(m["home"]),
                    "awayId": slugify(m["away"]),
                    "homeLogo": club_logo_for(m["home"], None, m["leagueId"]),
                    "awayLogo": club_logo_for(m["away"], None, m["leagueId"]),
                    "source": "Seed 2026-27",
                })
    # Prioritaskan pertandingan LIVE di atas
    order = {"LIVE": 0, "NOT_STARTED": 1, "DONE": 2}
    all_matches.sort(key=lambda x: (order.get(x["status"], 9), x.get("leagueId", "")))
    return {"matches": all_matches, "live_leagues_ok": live_ok, "mode": "live" if live_ok > 0 else "seed"}


def _stat_val(stats, *names):
    for s in stats:
        if s.get("name") in names:
            v = s.get("value")
            if v is not None:
                return int(round(float(v)))
    return 0


def zone_for_rank(rank, league):
    z = league.get("zones", {})
    if "ucl" in z and rank <= z["ucl"]:
        return "ucl"
    if "uel" in z and rank <= z["uel"]:
        return "uel"
    if "uecl" in z and rank <= z["uecl"]:
        return "uecl"
    if "playoff" in z and rank <= z["playoff"]:
        return "playoff"
    if "rel" in z and rank >= z["rel"]:
        return "rel"
    return ""


def fetch_espn_standings(league):
    slug = league["slug"]
    url = f"https://site.web.api.espn.com/apis/v2/sports/soccer/{slug}/standings"
    raw = http_get_json(url, timeout=12)
    children = raw.get("children") or []
    entries = []
    if children:
        for ch in children:
            st = ch.get("standings", {})
            entries.extend(st.get("entries", []))
    else:
        entries = raw.get("standings", {}).get("entries", [])
    rows = []
    for idx, entry in enumerate(entries, start=1):
        team = entry.get("team", {})
        stats = entry.get("stats", [])
        logos = team.get("logos") or []
        espn_logo = logos[0].get("href") if logos else None
        name = team.get("displayName") or team.get("shortDisplayName") or "Club"
        played = _stat_val(stats, "gamesPlayed")
        wins = _stat_val(stats, "wins")
        draws = _stat_val(stats, "ties", "draws")
        losses = _stat_val(stats, "losses")
        gf = _stat_val(stats, "pointsFor")
        ga = _stat_val(stats, "pointsAgainst")
        gd = _stat_val(stats, "pointDifferential") or (gf - ga)
        pts = _stat_val(stats, "points")
        rank = _stat_val(stats, "rank") or idx
        rows.append({
            "pos": rank,
            "clubId": str(team.get("id", slugify(name))),
            "club": name,
            "logo": club_logo_for(name, espn_logo, league["id"]),
            "played": played,
            "w": wins,
            "d": draws,
            "l": losses,
            "gf": gf,
            "ga": ga,
            "gd": gd,
            "pts": pts,
            "zone": zone_for_rank(rank, league),
        })
    rows.sort(key=lambda r: (r["pos"], -r["pts"], -r["gd"]))
    return rows


def get_standings(league_id):
    lg = LEAGUE_MAP.get(league_id)
    if not lg:
        return {"error": "Liga tidak ditemukan"}
    try:
        rows = get_cached(f"st:{league_id}", 300, lambda: fetch_espn_standings(lg))
        if rows:
            return {"league": lg, "rows": rows, "source": "ESPN Live"}
    except Exception:
        pass
    seed_rows = SEED_STANDINGS.get(league_id, [])
    rows = []
    for pos, club, p, w, d, l, gf, ga, gd, pts in seed_rows:
        rows.append({
            "pos": pos,
            "clubId": slugify(club),
            "club": club,
            "logo": club_logo_for(club, None, league_id),
            "played": p,
            "w": w,
            "d": d,
            "l": l,
            "gf": gf,
            "ga": ga,
            "gd": gd,
            "pts": pts,
            "zone": zone_for_rank(pos, lg),
        })
    return {"league": lg, "rows": rows, "source": "Seed 2026-27"}


def fetch_espn_teams(league):
    slug = league["slug"]
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/teams?limit=50"
    raw = http_get_json(url, timeout=12)
    teams = []
    for sp in raw.get("sports", []):
        for lg_item in sp.get("leagues", []):
            for wrapper in lg_item.get("teams", []):
                t = wrapper.get("team", {})
                logos = t.get("logos") or []
                espn_logo = logos[0].get("href") if logos else None
                name = t.get("displayName") or t.get("name") or "Club"
                meta = match_seed_meta(name)
                venue = t.get("venue") or {}
                teams.append({
                    "id": str(t.get("id", slugify(name))),
                    "name": name,
                    "short": t.get("shortDisplayName") or name,
                    "leagueId": league["id"],
                    "leagueName": league["name"],
                    "logo": club_logo_for(name, espn_logo, league["id"]),
                    "stadium": meta.get("stadium") or venue.get("fullName") or "-",
                    "capacity": meta.get("capacity") or (str(venue.get("capacity")) if venue.get("capacity") else "-"),
                    "manager": meta.get("manager") or "Sync Roster Live",
                    "captain": meta.get("captain") or "-",
                    "sponsor": meta.get("sponsor") or "-",
                    "owner": meta.get("owner") or "-",
                    "color": "#" + t["color"] if t.get("color") else meta.get("color", league["accent"]),
                })
    return teams


def get_teams(league_id="all"):
    targets = LEAGUES if league_id == "all" else [LEAGUE_MAP[league_id]] if league_id in LEAGUE_MAP else []
    results = []
    seen = set()
    sources = set()
    for lg in targets:
        try:
            items = get_cached(f"teams:{lg['id']}", 3600, lambda l=lg: fetch_espn_teams(l))
            if items:
                sources.add("ESPN Live")
                for it in items:
                    key = (it["leagueId"], it["id"])
                    if key not in seen:
                        seen.add(key)
                        results.append(it)
                continue
        except Exception:
            pass
        # Fallback seed klub untuk liga ini
        sources.add("Seed 2026-27")
        for key, meta in SEED_CLUB_META.items():
            if meta.get("league") == lg["id"]:
                cid = slugify(meta["name"])
                if (lg["id"], cid) not in seen:
                    seen.add((lg["id"], cid))
                    results.append({
                        "id": cid,
                        "name": meta["name"],
                        "short": meta["name"],
                        "leagueId": lg["id"],
                        "leagueName": lg["name"],
                        "logo": club_logo_for(meta["name"], None, lg["id"]),
                        "stadium": meta.get("stadium", "-"),
                        "capacity": meta.get("capacity", "-"),
                        "manager": meta.get("manager", "-"),
                        "captain": meta.get("captain", "-"),
                        "sponsor": meta.get("sponsor", "-"),
                        "owner": meta.get("owner", "-"),
                        "color": meta.get("color", lg["accent"]),
                    })
    results.sort(key=lambda c: c["name"].lower())
    return {"clubs": results, "count": len(results), "source": " + ".join(sorted(sources)) or "Seed 2026-27"}


def _map_pos_group(pos_text):
    t = str(pos_text).upper()
    if any(k in t for k in ("GK", "GOAL")):
        return "GK"
    if any(k in t for k in ("DF", "DEF", "BACK", "CB", "LB", "RB")):
        return "DF"
    if any(k in t for k in ("MF", "MID", "CM", "DM", "AM")):
        return "MF"
    return "FW"


def fetch_espn_roster(league_id, team_id):
    lg = LEAGUE_MAP[league_id]
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg['slug']}/teams/{urllib.parse.quote(str(team_id))}/roster"
    raw = http_get_json(url, timeout=12)
    players = []
    athletes = raw.get("athletes") or []
    for entry in athletes:
        items = entry.get("items") if isinstance(entry, dict) and "items" in entry else [entry]
        for a in items:
            if not isinstance(a, dict):
                continue
            pos_obj = a.get("position") or {}
            pos_abbr = pos_obj.get("abbreviation") or pos_obj.get("name") or "-"
            dob = to_wib_label(a.get("dateOfBirth")).replace(" 00:00 WIB", "").replace(" 07:00 WIB", "")
            cit = a.get("citizenship") or (a.get("birthPlace") or {}).get("country") or "-"
            players.append({
                "jersey": str(a.get("jersey", "-")),
                "name": a.get("fullName") or a.get("displayName") or "Player",
                "group": _map_pos_group(pos_abbr),
                "pos": pos_abbr,
                "dob": dob if dob != "-" else f"Usia {a['age']}" if a.get("age") else "-",
                "from": cit,
                "contract": "-",
                "apps": None,
                "goals": None,
            })
    coaches = raw.get("coach") or []
    coach_names = [f"{c.get('firstName', '')} {c.get('lastName', '')}".strip() for c in coaches if isinstance(c, dict)]
    return {"players": players, "coaches": [n for n in coach_names if n]}


def get_club_detail(league_id, club_id):
    teams_resp = get_teams(league_id)
    club = next((c for c in teams_resp["clubs"] if str(c["id"]) == str(club_id) or slugify(c["name"]) == slugify(club_id)), None)
    if not club:
        lg = LEAGUE_MAP.get(league_id, LEAGUES[0])
        display = str(club_id).replace("-", " ").title()
        meta = match_seed_meta(display)
        club = {
            "id": str(club_id),
            "name": meta.get("name", display),
            "short": meta.get("name", display),
            "leagueId": lg["id"],
            "leagueName": lg["name"],
            "logo": club_logo_for(display, None, lg["id"]),
            "stadium": meta.get("stadium", "-"),
            "capacity": meta.get("capacity", "-"),
            "manager": meta.get("manager", "-"),
            "captain": meta.get("captain", "-"),
            "sponsor": meta.get("sponsor", "-"),
            "owner": meta.get("owner", "-"),
            "color": meta.get("color", lg["accent"]),
        }

    # Cek apakah ada roster seed terverifikasi (Chelsea / Man City)
    seed_key = next((k for k in SEED_ROSTERS if k in club["name"].lower()), None)
    players = []
    structure = []
    roster_source = "Seed 2026-27"

    if str(club["id"]).isdigit() and league_id in LEAGUE_MAP:
        try:
            live = get_cached(f"roster:{league_id}:{club['id']}", 21600, lambda: fetch_espn_roster(league_id, club["id"]))
            if live.get("players"):
                players = live["players"]
                roster_source = "ESPN Live"
                if live.get("coaches"):
                    club["manager"] = ", ".join(live["coaches"])
        except Exception:
            pass

    if seed_key:
        sr = SEED_ROSTERS[seed_key]
        structure = list(sr["structure"])
        if not players:
            players = list(sr["players"])
            roster_source = "Seed 2026-27"
    else:
        structure = [
            {"tier": 1, "role": "Pemilik / Governance", "holder": club.get("owner") or "Dewan Klub"},
            {"tier": 2, "role": "Pelatih Kepala / Manajer", "holder": club.get("manager") or "-"},
            {"tier": 3, "role": "Kapten Tim", "holder": club.get("captain") or "-"},
            {"tier": 3, "role": "Stadion & Kapasitas", "holder": f"{club.get('stadium', '-')} ({club.get('capacity', '-')})"},
            {"tier": 4, "role": "Apparel / Sponsor Utama", "holder": club.get("sponsor") or "-"},
        ]

    pos_counts = {"GK": 0, "DF": 0, "MF": 0, "FW": 0}
    for p in players:
        g = p.get("group", "MF")
        pos_counts[g] = pos_counts.get(g, 0) + 1

    return {
        **club,
        "structure": structure,
        "players": players,
        "posCounts": pos_counts,
        "playerCount": len(players),
        "rosterSource": roster_source,
    }


def poisson_pmf(lam, k):
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def club_rates_from_standings(club_name):
    target = club_name.lower()
    for lg in LEAGUES:
        st = get_standings(lg["id"])
        for row in st.get("rows", []):
            if target in row["club"].lower() or row["club"].lower() in target:
                played = max(1, row["played"])
                return {
                    "att": max(0.4, row["gf"] / played),
                    "def": max(0.4, row["ga"] / played),
                    "logo": row["logo"],
                    "pts": row["pts"],
                    "played": row["played"],
                }
    return {"att": 1.45, "def": 1.25, "logo": club_logo_for(club_name), "pts": 0, "played": 0}


def predict_poisson(home_name, away_name):
    hr = club_rates_from_standings(home_name)
    ar = club_rates_from_standings(away_name)
    avg_g = 1.38
    lam_h = max(0.25, min(4.2, (hr["att"] * ar["def"] / avg_g) * 1.12))
    lam_a = max(0.20, min(3.8, (ar["att"] * hr["def"] / avg_g)))
    ph = [poisson_pmf(lam_h, i) for i in range(7)]
    pa = [poisson_pmf(lam_a, j) for j in range(7)]
    norm = max(1e-9, sum(ph) * sum(pa))
    p_home = p_draw = p_away = p_o25 = p_btts = 0.0
    matrix = []
    scorelines = []
    for i in range(7):
        row = []
        for j in range(7):
            p = (ph[i] * pa[j]) / norm
            pct = round(p * 100.0, 2)
            row.append(pct)
            if i > j:
                p_home += p
            elif i == j:
                p_draw += p
            else:
                p_away += p
            if i + j >= 3:
                p_o25 += p
            if i >= 1 and j >= 1:
                p_btts += p
            scorelines.append({"score": f"{i}-{j}", "prob": pct})
        matrix.append(row)
    scorelines.sort(key=lambda x: x["prob"], reverse=True)
    return {
        "home": {"name": home_name, "logo": hr["logo"], "xg": round(lam_h, 2), "pts": hr["pts"]},
        "away": {"name": away_name, "logo": ar["logo"], "xg": round(lam_a, 2), "pts": ar["pts"]},
        "prob": {
            "homeWin": round(p_home * 100.0, 1),
            "draw": round(p_draw * 100.0, 1),
            "awayWin": round(p_away * 100.0, 1),
            "over25": round(p_o25 * 100.0, 1),
            "under25": round((1.0 - p_o25) * 100.0, 1),
            "btts": round(p_btts * 100.0, 1),
        },
        "topScorelines": scorelines[:6],
        "matrix": [r[:5] for r in matrix[:5]],
    }


def download_all_assets():
    """Simpan badge SVG untuk 9 liga + unduh logo PNG 500x500 klub ke folder assets/."""
    saved_leagues = 0
    saved_clubs = 0
    failed_clubs = 0

    for lg in LEAGUES:
        path = os.path.join(LEAGUES_ASSETS, f"{lg['id']}.svg")
        with open(path, "w", encoding="utf-8") as f:
            f.write(make_svg_badge(lg["short"], lg["accent"], is_league=True))
        saved_leagues += 1

    unique_urls = {}
    for key, url in VERIFIED_LOGOS.items():
        unique_urls[slugify(key)] = url

    ctx = ssl.create_default_context()
    for slug, url in unique_urls.items():
        dest = os.path.join(CLUBS_ASSETS, f"{slug}.png")
        if os.path.isfile(dest) and os.path.getsize(dest) > 512:
            saved_clubs += 1
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 PitchPulse/2.0"})
            with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                raw = resp.read()
            if len(raw) > 256:
                with open(dest, "wb") as f:
                    f.write(raw)
                saved_clubs += 1
            else:
                failed_clubs += 1
        except Exception:
            failed_clubs += 1

    return {"ok": True, "leagues_svg": saved_leagues, "clubs_png": saved_clubs, "clubs_failed": failed_clubs}


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _serve_asset(self, rel_path):
        # Contoh: /assets/leagues/epl.svg atau /assets/clubs/arsenal.svg|.png
        full = os.path.realpath(os.path.join(BASE_DIR, rel_path.lstrip("/")))
        if full.startswith(os.path.realpath(ASSETS_DIR) + os.sep) and os.path.isfile(full):
            ctype, _ = mimetypes.guess_type(full)
            with open(full, "rb") as f:
                raw = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(raw)
            return

        # Generator SVG on-the-fly jika file belum diunduh
        m_lg = re.match(r"^/assets/leagues/([a-z0-9\-]+)\.svg$", rel_path)
        if m_lg:
            lid = m_lg.group(1)
            lg = LEAGUE_MAP.get(lid, {"short": lid[:4], "accent": "#10b981"})
            svg = make_svg_badge(lg["short"], lg["accent"], is_league=True).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(svg)))
            self.end_headers()
            self.wfile.write(svg)
            return

        m_cb = re.match(r"^/assets/clubs/([a-z0-9\-]+)\.svg$", rel_path)
        if m_cb:
            slug = m_cb.group(1)
            meta = match_seed_meta(slug.replace("-", " "))
            svg = make_svg_badge(slug.replace("-", " "), meta.get("color", "#1e293b"), is_league=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(svg)))
            self.end_headers()
            self.wfile.write(svg)
            return

        self._send_json({"error": "Asset tidak ditemukan"}, 404)

    def _serve_static(self, rel_path):
        if rel_path in ("", "/"):
            rel_path = "/index.html"
        cleaned = urllib.parse.unquote(rel_path).lstrip("/")
        full = os.path.realpath(os.path.join(BASE_DIR, cleaned))
        if not full.startswith(os.path.realpath(BASE_DIR) + os.sep) or not os.path.isfile(full):
            self._send_json({"error": "File tidak ditemukan"}, 404)
            return
        ctype, _ = mimetypes.guess_type(full)
        with open(full, "rb") as f:
            raw = f.read()
        self.send_response(200)
        self.send_header("Content-Type", (ctype or "application/octet-stream") + ("; charset=utf-8" if str(ctype).startswith(("text/", "application/javascript")) else ""))
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(raw)

    def _handle_sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            while True:
                payload = get_scoreboard("all")
                payload["server_time"] = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).strftime("%H:%M:%S WIB")
                msg = f"event: live\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                self.wfile.write(msg.encode("utf-8"))
                self.wfile.flush()
                time.sleep(20)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path.startswith("/assets/"):
            self._serve_asset(path)
            return
        if path == "/api/stream":
            self._handle_sse()
            return
        if path == "/api/leagues":
            items = [{**lg, "asset": f"/assets/leagues/{lg['id']}.svg"} for lg in LEAGUES]
            self._send_json({"leagues": items, "count": len(items)})
            return
        if path == "/api/live":
            lid = qs.get("league", ["all"])[0]
            self._send_json(get_scoreboard(lid))
            return
        if path.startswith("/api/standings/"):
            lid = path.split("/api/standings/", 1)[1].strip("/")
            self._send_json(get_standings(lid))
            return
        if path == "/api/teams":
            lid = qs.get("league", ["all"])[0]
            self._send_json(get_teams(lid))
            return
        if path.startswith("/api/club/"):
            parts = path.split("/api/club/", 1)[1].strip("/").split("/")
            if len(parts) == 2:
                self._send_json(get_club_detail(parts[0], urllib.parse.unquote(parts[1])))
            else:
                self._send_json({"error": "Gunakan /api/club/{leagueId}/{clubId}"}, 400)
            return
        if path == "/api/predict":
            home = qs.get("home", ["Arsenal"])[0]
            away = qs.get("away", ["Manchester City"])[0]
            self._send_json(predict_poisson(home, away))
            return

        self._serve_static(path)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/sync":
            invalidate_cache("sb:")
            invalidate_cache("st:")
            sb = get_scoreboard("all")
            self._send_json({"ok": True, "mode": sb["mode"], "matches": len(sb["matches"]), "live_leagues_ok": sb["live_leagues_ok"]})
            return
        if path == "/api/download-assets":
            self._send_json(download_all_assets())
            return
        self._send_json({"error": "Endpoint POST tidak tersedia"}, 404)

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")


def main():
    parser = argparse.ArgumentParser(description="PitchPulse Real-Time Football Monitor")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    # Pastikan SVG logo ke-9 liga tersedia sejak awal
    for lg in LEAGUES:
        p = os.path.join(LEAGUES_ASSETS, f"{lg['id']}.svg")
        if not os.path.isfile(p):
            with open(p, "w", encoding="utf-8") as f:
                f.write(make_svg_badge(lg["short"], lg["accent"], is_league=True))

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print(f"PitchPulse aktif di http://{args.host}:{args.port}")
    print("Tekan Ctrl+C untuk berhenti.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")


if __name__ == "__main__":
    main()
