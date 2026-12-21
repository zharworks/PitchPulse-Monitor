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
  python pitchpulse_full.py --port 8080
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



# === FRONTEND TERTANAM (1 FILE STANDALONE) ===
EMBEDDED_INDEX_HTML = r"""<!DOCTYPE html>
<html lang="id" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PitchPulse — Pemantau & Analisis Sepak Bola Real-Time</title>
  <link rel="stylesheet" href="styles.css" />
</head>
<body>
  <header class="topbar">
    <div class="container topbar-inner">
      <div class="brand">
        <div class="brand-logo" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2">
            <circle cx="12" cy="12" r="9" />
            <path d="M12 3v4l4 3-1.5 5h-5L8 10l4-3" />
          </svg>
        </div>
        <div>
          <h1>PitchPulse Monitor</h1>
          <p class="brand-sub">Top 5 Liga • UCL • UEL • WCL • Liga 1 Indonesia</p>
        </div>
      </div>

      <div class="topbar-actions">
        <span id="liveStatusBadge" class="status-pill status-connecting">
          <span class="pulse-dot"></span> Menghubungkan...
        </span>
        <span id="clockWib" class="clock-pill">--:--:-- WIB</span>
        <button id="downloadAssetsBtn" class="btn btn-ghost btn-sm" type="button" title="Simpan PNG/SVG logo ke folder assets/">
          Unduh Aset
        </button>
        <button id="syncBtn" class="btn btn-primary btn-sm" type="button">
          Sync Live
        </button>
        <button id="themeToggle" class="icon-btn" type="button" aria-label="Ganti tema">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2">
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
          </svg>
        </button>
      </div>
    </div>

    <div class="league-strip">
      <div class="container league-nav" id="leagueNav" role="tablist" aria-label="Pilih kompetisi"></div>
    </div>
  </header>

  <main class="container main">
    <!-- Ringkasan Cepat -->
    <section class="kpi-grid" aria-label="Statistik ringkas">
      <div class="kpi-card">
        <span class="kpi-label">Kompetisi Aktif</span>
        <strong id="kpiLeagues" class="kpi-val">9</strong>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Pertandingan Live</span>
        <strong id="kpiLive" class="kpi-val text-live">0</strong>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Klub Termuat</span>
        <strong id="kpiClubs" class="kpi-val">0</strong>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Sumber Data</span>
        <strong id="kpiSource" class="kpi-val kpi-val-sm">Inisialisasi</strong>
      </div>
    </section>

    <!-- Tab Navigasi & Filter -->
    <section class="toolbar">
      <div class="nav-tabs" role="tablist">
        <button class="nav-tab active" data-tab="matches" type="button">Live &amp; Jadwal</button>
        <button class="nav-tab" data-tab="standings" type="button">Klasemen</button>
        <button class="nav-tab" data-tab="clubs" type="button">Klub &amp; Skuad</button>
        <button class="nav-tab" data-tab="predict" type="button">Prediksi Poisson</button>
      </div>

      <div class="filter-controls">
        <input id="globalSearch" class="input" type="search" placeholder="Cari klub, stadion, atau pemain..." />
        <select id="matchStatusFilter" class="select" aria-label="Filter status pertandingan">
          <option value="all">Semua Status</option>
          <option value="LIVE">LIVE</option>
          <option value="NOT_STARTED">Akan Datang</option>
          <option value="DONE">Selesai</option>
        </select>
      </div>
    </section>

    <!-- View 1: Live & Jadwal -->
    <section id="view-matches" class="tab-view active">
      <div id="matchesBanner" class="info-banner" hidden></div>
      <div id="matchesGrid" class="match-grid"></div>
    </section>

    <!-- View 2: Klasemen -->
    <section id="view-standings" class="tab-view" hidden>
      <div class="panel">
        <div class="panel-head">
          <h2 id="standingsMeta">Klasemen Kompetisi</h2>
          <div id="standingsLegend" class="legend">
            <span class="lg-chip lg-ucl">UCL</span>
            <span class="lg-chip lg-uel">UEL</span>
            <span class="lg-chip lg-uecl">UECL / Play-off</span>
            <span class="lg-chip lg-rel">Degradasi</span>
          </div>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th class="sort-th" data-sort="pos">#</th>
                <th>Klub</th>
                <th class="sort-th num" data-sort="played">M</th>
                <th class="sort-th num" data-sort="w">Mn</th>
                <th class="sort-th num" data-sort="d">S</th>
                <th class="sort-th num" data-sort="l">K</th>
                <th class="sort-th num" data-sort="gf">GM</th>
                <th class="sort-th num" data-sort="ga">GK</th>
                <th class="sort-th num" data-sort="gd">SG</th>
                <th class="sort-th num" data-sort="pts">Poin</th>
              </tr>
            </thead>
            <tbody id="standingsBody"></tbody>
          </table>
        </div>
      </div>
    </section>

    <!-- View 3: Klub & Skuad -->
    <section id="view-clubs" class="tab-view" hidden>
      <div class="section-meta">
        <span id="clubsCountLabel">Memuat daftar klub...</span>
      </div>
      <div id="clubsGrid" class="clubs-grid"></div>
    </section>

    <!-- View 4: Prediksi Poisson -->
    <section id="view-predict" class="tab-view" hidden>
      <div class="panel predict-panel">
        <h2>Kalkulator Probabilitas Pertandingan (Poisson)</h2>
        <p class="muted">Menghitung ekspektasi gol (xG estimasi), peluang 1X2, Over/Under 2.5, BTTS, dan heatmap skor dari rata-rata gol serangan/pertahanan klasemen aktif.</p>
        <div class="predict-form">
          <div class="field">
            <label for="predHomeSelect">Tim Kandang</label>
            <select id="predHomeSelect" class="select"></select>
          </div>
          <span class="vs-badge">VS</span>
          <div class="field">
            <label for="predAwaySelect">Tim Tandang</label>
            <select id="predAwaySelect" class="select"></select>
          </div>
          <button id="predRunBtn" class="btn btn-primary" type="button">Analisis Peluang</button>
        </div>
        <div id="predResult" class="pred-result"></div>
      </div>
    </section>
  </main>

  <!-- Slide-over Club Detail Drawer -->
  <div id="clubDrawerBackdrop" class="drawer-backdrop" hidden>
    <aside id="clubDrawer" class="drawer" role="dialog" aria-modal="true" aria-labelledby="drawerClubName">
      <div class="drawer-head">
        <div class="drawer-title-wrap">
          <img id="drawerBadge" class="drawer-badge" src="" alt="" />
          <div>
            <h2 id="drawerClubName">Nama Klub</h2>
            <p id="drawerClubMeta" class="muted"></p>
          </div>
        </div>
        <button id="drawerCloseBtn" class="icon-btn" type="button" aria-label="Tutup profil klub">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2">
            <line x1="18" y1="6" x2="6" y2="18" />
            <line x1="6" y1="6" x2="18" y2="18" />
          </svg>
        </button>
      </div>
      <div id="drawerBody" class="drawer-body"></div>
    </aside>
  </div>

  <div id="toast" class="toast" role="status" aria-live="polite"></div>

  <script src="app.js"></script>
</body>
</html>"""

EMBEDDED_STYLES_CSS = r""":root {
  --bg: #090e14;
  --surface: #111822;
  --surface-2: #182231;
  --border: #253347;
  --text: #eef4fa;
  --muted: #8fa3ba;
  --accent: #10b981;
  --accent-hover: #059669;
  --live: #ef4444;
  --ucl: #6366f1;
  --uel: #f97316;
  --uecl: #14b8a6;
  --rel: #ef4444;
  --shadow: 0 18px 46px rgba(0, 0, 0, 0.45);
  --radius: 14px;
  --font: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}

[data-theme="light"] {
  --bg: #f1f5f9;
  --surface: #ffffff;
  --surface-2: #e2e8f0;
  --border: #cbd5e1;
  --text: #0f172a;
  --muted: #475569;
  --shadow: 0 14px 30px rgba(15, 23, 42, 0.12);
}

*, *::before, *::after { box-sizing: border-box; }
[hidden] { display: none !important; }

html, body {
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--font);
  line-height: 1.45;
  -webkit-font-smoothing: antialiased;
}

.container {
  width: min(1280px, 100% - 2rem);
  margin-inline: auto;
}

.muted { color: var(--muted); font-size: 0.85rem; margin: 0.2rem 0 0; }
.text-live { color: var(--live); }

/* Header & League Strip */
.topbar {
  position: sticky;
  top: 0;
  z-index: 40;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}

.topbar-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.8rem;
  padding-block: 0.75rem;
  flex-wrap: wrap;
}

.brand { display: flex; align-items: center; gap: 0.7rem; }
.brand-logo {
  width: 40px; height: 40px;
  border-radius: 11px;
  display: grid; place-items: center;
  background: rgba(16, 185, 129, 0.15);
  color: var(--accent);
  border: 1px solid rgba(16, 185, 129, 0.35);
  flex-shrink: 0;
}
.brand h1 { margin: 0; font-size: 1.05rem; font-weight: 800; letter-spacing: -0.02em; }
.brand-sub { margin: 0; font-size: 0.74rem; color: var(--muted); }

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  flex-wrap: wrap;
}

.status-pill, .clock-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.38rem;
  font-size: 0.74rem;
  font-weight: 700;
  padding: 0.3rem 0.65rem;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface-2);
  white-space: nowrap;
}

.status-live { color: #34d399; border-color: rgba(16, 185, 129, 0.4); }
.status-seed { color: #fbbf24; border-color: rgba(245, 158, 11, 0.4); }

.pulse-dot {
  width: 8px; height: 8px; border-radius: 50%;
  background: currentColor;
  animation: pulse 1.4s infinite ease-in-out;
}

@keyframes pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.35; transform: scale(0.82); }
}

.league-strip {
  border-top: 1px solid var(--border);
  background: var(--bg);
}

.league-nav {
  display: flex;
  gap: 0.45rem;
  overflow-x: auto;
  padding-block: 0.55rem;
  scrollbar-width: thin;
}

.league-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.35rem 0.72rem;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--muted);
  font-size: 0.8rem;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: all 0.15s ease;
}

.league-pill img { width: 18px; height: 18px; object-fit: contain; border-radius: 4px; }
.league-pill:hover { color: var(--text); border-color: var(--accent); }
.league-pill.active {
  background: var(--accent);
  color: #032217;
  border-color: var(--accent);
}

/* Buttons & Inputs */
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 0.35rem;
  border: 1px solid transparent; border-radius: 10px;
  font: inherit; font-size: 0.84rem; font-weight: 700;
  padding: 0.48rem 0.9rem; cursor: pointer;
}
.btn-sm { padding: 0.36rem 0.72rem; font-size: 0.76rem; }
.btn-primary { background: var(--accent); color: #042116; }
.btn-primary:hover { background: var(--accent-hover); color: #fff; }
.btn-ghost { background: var(--surface-2); color: var(--text); border-color: var(--border); }
.btn-ghost:hover { border-color: var(--accent); }
.btn:disabled { opacity: 0.55; cursor: wait; }

.icon-btn {
  width: 34px; height: 34px; border-radius: 9px;
  border: 1px solid var(--border); background: var(--surface-2); color: var(--text);
  display: grid; place-items: center; cursor: pointer;
}

.input, .select {
  height: 38px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--bg);
  color: var(--text);
  padding: 0 0.75rem;
  font: inherit;
  font-size: 0.84rem;
  outline: none;
}
.input:focus, .select:focus { border-color: var(--accent); }

/* Main & KPIs */
.main { padding-block: 1.2rem 3rem; display: flex; flex-direction: column; gap: 1rem; }

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.75rem;
}

.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 0.85rem 1rem;
  display: flex; flex-direction: column; gap: 0.2rem;
}
.kpi-label { font-size: 0.75rem; color: var(--muted); font-weight: 600; }
.kpi-val { font-size: 1.4rem; font-weight: 800; }
.kpi-val-sm { font-size: 0.96rem; padding-top: 0.2rem; color: var(--accent); }

/* Toolbar */
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 0.65rem;
}

.nav-tabs { display: flex; gap: 0.3rem; flex-wrap: wrap; }
.nav-tab {
  border: 0; background: transparent; color: var(--muted);
  font: inherit; font-size: 0.84rem; font-weight: 700;
  padding: 0.44rem 0.85rem; border-radius: 9px; cursor: pointer;
}
.nav-tab.active { background: var(--surface-2); color: var(--text); }

.filter-controls { display: flex; gap: 0.5rem; flex: 1 1 280px; justify-content: flex-end; }
.filter-controls .input { flex: 1; min-width: 170px; max-width: 300px; }

.info-banner {
  margin-bottom: 0.8rem;
  padding: 0.65rem 0.9rem;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.12);
  border: 1px solid rgba(245, 158, 11, 0.35);
  color: #fde68a;
  font-size: 0.82rem;
}

/* Matches Grid */
.match-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
  gap: 0.8rem;
}

.match-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 0.9rem;
  display: flex; flex-direction: column; gap: 0.7rem;
  transition: border-color 0.15s ease;
}
.match-card.is-live { border-color: rgba(239, 68, 68, 0.55); }
.match-card:hover { border-color: var(--accent); }

.match-head {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 0.74rem; color: var(--muted); font-weight: 700;
}

.match-status {
  padding: 0.16rem 0.5rem; border-radius: 999px; font-size: 0.7rem; font-weight: 800;
  background: var(--surface-2); color: var(--text);
}
.match-status.LIVE { background: rgba(239, 68, 68, 0.2); color: #f87171; }
.match-status.DONE { color: var(--muted); }

.match-teams { display: flex; flex-direction: column; gap: 0.5rem; }
.team-row {
  display: grid; grid-template-columns: 26px 1fr auto;
  align-items: center; gap: 0.6rem;
  cursor: pointer;
}
.team-row img { width: 26px; height: 26px; object-fit: contain; }
.team-name { font-weight: 700; font-size: 0.92rem; }
.team-score { font-size: 1.15rem; font-weight: 800; min-width: 24px; text-align: right; }

.match-foot {
  border-top: 1px solid var(--border);
  padding-top: 0.5rem;
  font-size: 0.74rem; color: var(--muted);
  display: flex; justify-content: space-between; gap: 0.5rem;
}

/* Panels & Standings Table */
.panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  overflow: hidden;
}
.panel-head {
  display: flex; justify-content: space-between; align-items: center;
  padding: 0.9rem 1.05rem; border-bottom: 1px solid var(--border);
  gap: 0.7rem; flex-wrap: wrap;
}
.panel-head h2 { margin: 0; font-size: 1rem; }

.legend { display: flex; gap: 0.4rem; flex-wrap: wrap; }
.lg-chip {
  font-size: 0.68rem; font-weight: 700; padding: 0.16rem 0.48rem;
  border-radius: 6px; border-left: 3px solid; background: var(--surface-2);
}
.lg-ucl { border-color: var(--ucl); }
.lg-uel { border-color: var(--uel); }
.lg-uecl { border-color: var(--uecl); }
.lg-rel { border-color: var(--rel); }

.table-wrap { overflow-x: auto; }
.data-table { width: 100%; border-collapse: collapse; font-size: 0.85rem; }
.data-table th, .data-table td {
  padding: 0.62rem 0.75rem;
  border-bottom: 1px solid var(--border);
  text-align: left; white-space: nowrap;
}
.data-table th { background: var(--surface-2); color: var(--muted); font-size: 0.76rem; }
.data-table th.sort-th { cursor: pointer; user-select: none; }
.data-table th.sort-th:hover { color: var(--text); }
.data-table .num { text-align: center; }

.stand-row { cursor: pointer; border-left: 4px solid transparent; transition: background 0.12s; }
.stand-row:hover { background: var(--surface-2); }
.stand-row.zone-ucl { border-left-color: var(--ucl); }
.stand-row.zone-uel { border-left-color: var(--uel); }
.stand-row.zone-uecl, .stand-row.zone-playoff { border-left-color: var(--uecl); }
.stand-row.zone-rel { border-left-color: var(--rel); }

.club-cell { display: flex; align-items: center; gap: 0.55rem; font-weight: 700; }
.club-cell img { width: 24px; height: 24px; object-fit: contain; }

/* Clubs Grid */
.section-meta { font-size: 0.82rem; color: var(--muted); margin-bottom: 0.65rem; }
.clubs-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 0.8rem;
}

.club-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 0.9rem;
  display: flex; flex-direction: column; gap: 0.6rem;
  cursor: pointer;
  transition: transform 0.14s ease, border-color 0.14s ease;
}
.club-card:hover { transform: translateY(-2px); border-color: var(--accent); }
.club-card-top { display: flex; align-items: center; gap: 0.75rem; }
.club-card-top img { width: 46px; height: 46px; object-fit: contain; flex-shrink: 0; }
.club-card h3 { margin: 0; font-size: 0.92rem; }
.club-meta-line { font-size: 0.74rem; color: var(--muted); }
.club-card-foot {
  border-top: 1px solid var(--border); padding-top: 0.5rem;
  font-size: 0.74rem; color: var(--muted);
  display: flex; justify-content: space-between;
}

/* Predictor */
.predict-panel { padding: 1.15rem; }
.predict-panel h2 { margin: 0; font-size: 1.05rem; }
.predict-form {
  display: flex; align-items: flex-end; gap: 0.7rem;
  flex-wrap: wrap; margin-top: 1rem;
}
.field { display: flex; flex-direction: column; gap: 0.3rem; flex: 1 1 200px; }
.field label { font-size: 0.76rem; color: var(--muted); font-weight: 700; }
.vs-badge { font-weight: 800; color: var(--accent); padding-bottom: 0.55rem; }

.pred-result { margin-top: 1.2rem; display: flex; flex-direction: column; gap: 1rem; }
.prob-bar {
  height: 30px; border-radius: 9px; overflow: hidden; display: flex;
  font-size: 0.78rem; font-weight: 800;
}
.prob-h { background: #10b981; color: #022014; display: grid; place-items: center; }
.prob-d { background: #64748b; color: #fff; display: grid; place-items: center; }
.prob-a { background: #3b82f6; color: #fff; display: grid; place-items: center; }

.pred-cards {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 0.65rem;
}
.pred-stat {
  background: var(--bg); border: 1px solid var(--border); border-radius: 10px;
  padding: 0.7rem; text-align: center;
}
.pred-stat span { display: block; font-size: 0.72rem; color: var(--muted); }
.pred-stat strong { font-size: 1.15rem; }

.heatmap { border-collapse: collapse; width: 100%; max-width: 420px; font-size: 0.78rem; }
.heatmap th, .heatmap td { border: 1px solid var(--border); padding: 0.42rem; text-align: center; }

/* Drawer */
.drawer-backdrop {
  position: fixed; inset: 0; z-index: 60;
  background: rgba(4, 8, 12, 0.74); backdrop-filter: blur(5px);
  display: flex; justify-content: flex-end;
}
.drawer {
  width: min(680px, 100%); height: 100%;
  background: var(--surface); border-left: 1px solid var(--border);
  display: flex; flex-direction: column; box-shadow: var(--shadow);
}
.drawer-head {
  display: flex; justify-content: space-between; align-items: center; gap: 0.8rem;
  padding: 1rem 1.15rem; border-bottom: 1px solid var(--border);
}
.drawer-title-wrap { display: flex; align-items: center; gap: 0.75rem; }
.drawer-badge { width: 52px; height: 52px; object-fit: contain; }
.drawer-head h2 { margin: 0; font-size: 1.12rem; }
.drawer-body {
  padding: 1rem 1.15rem 2rem; overflow-y: auto;
  display: flex; flex-direction: column; gap: 1.1rem;
}

.info-grid {
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.55rem;
}
.info-box {
  background: var(--bg); border: 1px solid var(--border); border-radius: 10px; padding: 0.6rem 0.75rem;
}
.info-box span { display: block; font-size: 0.7rem; color: var(--muted); }
.info-box strong { font-size: 0.85rem; }

.struct-list { display: flex; flex-direction: column; gap: 0.4rem; }
.struct-item {
  display: flex; justify-content: space-between; gap: 0.6rem;
  padding: 0.5rem 0.7rem; border-radius: 9px;
  background: var(--bg); border: 1px solid var(--border); font-size: 0.82rem;
}
.struct-role { color: var(--muted); }

.pos-bars { display: flex; flex-direction: column; gap: 0.35rem; }
.pos-row { display: grid; grid-template-columns: 36px 1fr 30px; align-items: center; gap: 0.5rem; font-size: 0.78rem; }
.pos-track { height: 10px; background: var(--bg); border-radius: 999px; overflow: hidden; }
.pos-fill { height: 100%; background: var(--accent); border-radius: 999px; }

.pos-filters { display: flex; gap: 0.35rem; flex-wrap: wrap; align-items: center; margin-bottom: 0.5rem; }
.pos-chip {
  padding: 0.25rem 0.58rem; border-radius: 999px; font-size: 0.74rem; font-weight: 700;
  border: 1px solid var(--border); background: var(--bg); color: var(--muted); cursor: pointer;
}
.pos-chip.active { background: var(--accent); color: #032217; border-color: var(--accent); }

/* Toast */
.toast {
  position: fixed; bottom: 1.2rem; left: 50%; transform: translateX(-50%) translateY(16px);
  background: #0f172a; color: #f8fafc; border: 1px solid var(--accent);
  padding: 0.52rem 1rem; border-radius: 999px; font-size: 0.82rem; font-weight: 700;
  opacity: 0; pointer-events: none; transition: all 0.2s ease; z-index: 80;
}
.toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }

.empty-box {
  background: var(--surface); border: 1px dashed var(--border);
  border-radius: var(--radius); padding: 2rem; text-align: center; color: var(--muted);
}

@media (max-width: 768px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .info-grid { grid-template-columns: 1fr; }
  .filter-controls { justify-content: stretch; }
  .filter-controls .input { max-width: none; }
}"""

EMBEDDED_APP_JS = r"""(() => {
  'use strict';

  const state = {
    leagues: [],
    activeLeague: 'all',
    activeTab: 'matches',
    matches: [],
    standingsRows: [],
    standingsSort: { key: 'pos', dir: 'asc' },
    clubs: [],
    search: '',
    matchStatus: 'all',
    mode: 'connecting',
    drawerPos: 'ALL',
    drawerClub: null,
    sse: null,
    pollTimer: null,
  };

  const el = {
    liveStatusBadge: document.getElementById('liveStatusBadge'),
    clockWib: document.getElementById('clockWib'),
    downloadAssetsBtn: document.getElementById('downloadAssetsBtn'),
    syncBtn: document.getElementById('syncBtn'),
    themeToggle: document.getElementById('themeToggle'),
    leagueNav: document.getElementById('leagueNav'),
    kpiLeagues: document.getElementById('kpiLeagues'),
    kpiLive: document.getElementById('kpiLive'),
    kpiClubs: document.getElementById('kpiClubs'),
    kpiSource: document.getElementById('kpiSource'),
    globalSearch: document.getElementById('globalSearch'),
    matchStatusFilter: document.getElementById('matchStatusFilter'),
    matchesBanner: document.getElementById('matchesBanner'),
    matchesGrid: document.getElementById('matchesGrid'),
    standingsMeta: document.getElementById('standingsMeta'),
    standingsBody: document.getElementById('standingsBody'),
    clubsCountLabel: document.getElementById('clubsCountLabel'),
    clubsGrid: document.getElementById('clubsGrid'),
    predHomeSelect: document.getElementById('predHomeSelect'),
    predAwaySelect: document.getElementById('predAwaySelect'),
    predRunBtn: document.getElementById('predRunBtn'),
    predResult: document.getElementById('predResult'),
    clubDrawerBackdrop: document.getElementById('clubDrawerBackdrop'),
    drawerCloseBtn: document.getElementById('drawerCloseBtn'),
    drawerBadge: document.getElementById('drawerBadge'),
    drawerClubName: document.getElementById('drawerClubName'),
    drawerClubMeta: document.getElementById('drawerClubMeta'),
    drawerBody: document.getElementById('drawerBody'),
    toast: document.getElementById('toast'),
  };

  let toastTimer = null;

  function safeGet(k, fallback) {
    try { const v = localStorage.getItem(k); return v !== null ? v : fallback; }
    catch { return fallback; }
  }
  function safeSet(k, v) {
    try { localStorage.setItem(k, v); } catch { /* ignore */ }
  }

  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function slugify(text) {
    return String(text || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'club';
  }

  function showToast(msg) {
    el.toast.textContent = msg;
    el.toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.toast.classList.remove('show'), 2400);
  }

  function imgFallbackAttr(name) {
    return `onerror="this.onerror=null;this.src='/assets/clubs/${esc(slugify(name))}.svg';"`;
  }

  function updateClock() {
    try {
      const now = new Date().toLocaleTimeString('id-ID', {
        timeZone: 'Asia/Jakarta', hour: '2-digit', minute: '2-digit', second: '2-digit',
      });
      el.clockWib.textContent = `${now.replace(/\./g, ':')} WIB`;
    } catch {
      el.clockWib.textContent = new Date().toTimeString().slice(0, 8) + ' WIB';
    }
  }

  function setStatus(mode, label) {
    state.mode = mode;
    el.liveStatusBadge.className = `status-pill ${mode === 'live' ? 'status-live' : 'status-seed'}`;
    el.liveStatusBadge.innerHTML = `<span class="pulse-dot"></span> ${esc(label)}`;
    el.kpiSource.textContent = mode === 'live' ? 'ESPN Live (SSE)' : 'Seed 2026-27';
  }

  async function apiGet(url) {
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  async function loadLeagues() {
    const data = await apiGet('/api/leagues');
    state.leagues = data.leagues || [];
    el.kpiLeagues.textContent = state.leagues.length;

    const pills = [
      `<button class="league-pill active" data-league="all" type="button">Semua Liga</button>`,
      ...state.leagues.map(
        (lg) => `<button class="league-pill" data-league="${esc(lg.id)}" type="button">
          <img src="${esc(lg.asset)}" alt="" />${esc(lg.short)}
        </button>`
      ),
    ];
    el.leagueNav.innerHTML = pills.join('');
    el.leagueNav.querySelectorAll('.league-pill').forEach((btn) => {
      btn.addEventListener('click', () => selectLeague(btn.dataset.league));
    });
  }

  async function selectLeague(leagueId) {
    state.activeLeague = leagueId;
    el.leagueNav.querySelectorAll('.league-pill').forEach((b) => {
      b.classList.toggle('active', b.dataset.league === leagueId);
    });
    renderMatches();
    if (state.activeTab === 'standings') await loadStandings();
    if (state.activeTab === 'clubs') await loadClubs();
  }

  function switchTab(tab) {
    state.activeTab = tab;
    document.querySelectorAll('.nav-tab').forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
    document.querySelectorAll('.tab-view').forEach((v) => (v.hidden = v.id !== `view-${tab}`));
    if (tab === 'matches') renderMatches();
    if (tab === 'standings') loadStandings();
    if (tab === 'clubs') loadClubs();
    if (tab === 'predict') populatePredictor();
  }

  function renderMatches() {
    const q = state.search.trim().toLowerCase();
    const list = state.matches.filter((m) => {
      if (state.activeLeague !== 'all' && m.leagueId !== state.activeLeague) return false;
      if (state.matchStatus !== 'all' && m.status !== state.matchStatus) return false;
      if (q && !`${m.home} ${m.away} ${m.venue} ${m.leagueShort}`.toLowerCase().includes(q)) return false;
      return true;
    });

    const liveTotal = state.matches.filter((m) => m.status === 'LIVE').length;
    el.kpiLive.textContent = liveTotal;

    if (state.mode === 'seed') {
      el.matchesBanner.hidden = false;
      el.matchesBanner.textContent = 'Koneksi API live sedang tidak tersedia/kosong. Menampilkan data seed musim 2026-27 sementara.';
    } else {
      el.matchesBanner.hidden = true;
    }

    if (!list.length) {
      el.matchesGrid.innerHTML = `<div class="empty-box">Tidak ada pertandingan yang cocok dengan filter saat ini.</div>`;
      return;
    }

    el.matchesGrid.innerHTML = list.map((m) => {
      const hScore = m.status === 'NOT_STARTED' ? '-' : esc(m.homeScore);
      const aScore = m.status === 'NOT_STARTED' ? '-' : esc(m.awayScore);
      return `<article class="match-card${m.status === 'LIVE' ? ' is-live' : ''}">
        <div class="match-head">
          <span>${esc(m.leagueShort || m.leagueId.toUpperCase())}</span>
          <span class="match-status ${esc(m.status)}">${esc(m.clock)}</span>
        </div>
        <div class="match-teams">
          <div class="team-row" data-league="${esc(m.leagueId)}" data-club="${esc(m.homeId || m.home)}">
            <img src="${esc(m.homeLogo)}" alt="" ${imgFallbackAttr(m.home)} />
            <span class="team-name">${esc(m.home)}</span>
            <span class="team-score">${hScore}</span>
          </div>
          <div class="team-row" data-league="${esc(m.leagueId)}" data-club="${esc(m.awayId || m.away)}">
            <img src="${esc(m.awayLogo)}" alt="" ${imgFallbackAttr(m.away)} />
            <span class="team-name">${esc(m.away)}</span>
            <span class="team-score">${aScore}</span>
          </div>
        </div>
        <div class="match-foot">
          <span>${esc(m.venue || '-')}</span>
          <span>${esc(m.source || '')}</span>
        </div>
      </article>`;
    }).join('');

    el.matchesGrid.querySelectorAll('.team-row').forEach((row) => {
      row.addEventListener('click', () => openClubDrawer(row.dataset.league, row.dataset.club));
    });
  }

  async function loadStandings() {
    const lid = state.activeLeague === 'all' ? 'epl' : state.activeLeague;
    el.standingsMeta.textContent = 'Memuat klasemen...';
    try {
      const data = await apiGet(`/api/standings/${encodeURIComponent(lid)}`);
      state.standingsRows = data.rows || [];
      el.standingsMeta.textContent = `${data.league.name} (${data.league.season}) — ${data.source}`;
      renderStandingsRows();
    } catch (err) {
      el.standingsBody.innerHTML = `<tr><td colspan="10">Gagal memuat klasemen: ${esc(err.message)}</td></tr>`;
    }
  }

  function renderStandingsRows() {
    const { key, dir } = state.standingsSort;
    const q = state.search.trim().toLowerCase();
    const rows = state.standingsRows
      .filter((r) => !q || r.club.toLowerCase().includes(q))
      .slice()
      .sort((a, b) => {
        const av = a[key] ?? 0;
        const bv = b[key] ?? 0;
        return dir === 'asc' ? av - bv : bv - av;
      });

    if (!rows.length) {
      el.standingsBody.innerHTML = `<tr><td colspan="10" style="text-align:center;color:var(--muted);">Belum ada data klasemen untuk kompetisi ini.</td></tr>`;
      return;
    }

    const lid = state.activeLeague === 'all' ? 'epl' : state.activeLeague;
    el.standingsBody.innerHTML = rows.map((r) => {
      const zClass = r.zone ? `zone-${r.zone}` : '';
      return `<tr class="stand-row ${esc(zClass)}" data-league="${esc(lid)}" data-club="${esc(r.clubId)}">
        <td>${esc(r.pos)}</td>
        <td>
          <div class="club-cell">
            <img src="${esc(r.logo)}" alt="" ${imgFallbackAttr(r.club)} />
            <span>${esc(r.club)}</span>
          </div>
        </td>
        <td class="num">${esc(r.played)}</td>
        <td class="num">${esc(r.w)}</td>
        <td class="num">${esc(r.d)}</td>
        <td class="num">${esc(r.l)}</td>
        <td class="num">${esc(r.gf)}</td>
        <td class="num">${esc(r.ga)}</td>
        <td class="num">${r.gd > 0 ? '+' : ''}${esc(r.gd)}</td>
        <td class="num"><strong>${esc(r.pts)}</strong></td>
      </tr>`;
    }).join('');

    el.standingsBody.querySelectorAll('.stand-row').forEach((tr) => {
      tr.addEventListener('click', () => openClubDrawer(tr.dataset.league, tr.dataset.club));
    });
  }

  async function loadClubs() {
    el.clubsCountLabel.textContent = 'Memuat daftar klub...';
    const data = await apiGet(`/api/teams?league=${encodeURIComponent(state.activeLeague)}`);
    state.clubs = data.clubs || [];
    el.kpiClubs.textContent = state.clubs.length;
    renderClubs();
    populatePredictor();
  }

  function renderClubs() {
    const q = state.search.trim().toLowerCase();
    const list = state.clubs.filter((c) => {
      if (!q) return true;
      return `${c.name} ${c.stadium} ${c.manager} ${c.leagueName}`.toLowerCase().includes(q);
    });
    el.clubsCountLabel.textContent = `Menampilkan ${list.length} klub (klik kartu untuk info stadion, struktur staf & daftar pemain)`;

    if (!list.length) {
      el.clubsGrid.innerHTML = `<div class="empty-box">Klub tidak ditemukan.</div>`;
      return;
    }

    el.clubsGrid.innerHTML = list.map((c) => `
      <article class="club-card" data-league="${esc(c.leagueId)}" data-club="${esc(c.id)}">
        <div class="club-card-top">
          <img src="${esc(c.logo)}" alt="" ${imgFallbackAttr(c.name)} />
          <div>
            <h3>${esc(c.name)}</h3>
            <div class="club-meta-line">${esc(c.leagueName)}</div>
          </div>
        </div>
        <div class="club-meta-line">${esc(c.stadium)} (${esc(c.capacity)})</div>
        <div class="club-card-foot">
          <span>${esc(c.manager)}</span>
          <span>Lihat Skuad &rarr;</span>
        </div>
      </article>
    `).join('');

    el.clubsGrid.querySelectorAll('.club-card').forEach((card) => {
      card.addEventListener('click', () => openClubDrawer(card.dataset.league, card.dataset.club));
    });
  }

  async function openClubDrawer(leagueId, clubId) {
    el.clubDrawerBackdrop.hidden = false;
    document.body.style.overflow = 'hidden';
    el.drawerClubName.textContent = 'Memuat profil klub...';
    el.drawerClubMeta.textContent = '';
    el.drawerBody.innerHTML = `<div class="empty-box">Menarik struktur &amp; daftar pemain...</div>`;
    state.drawerPos = 'ALL';

    try {
      const club = await apiGet(`/api/club/${encodeURIComponent(leagueId)}/${encodeURIComponent(clubId)}`);
      state.drawerClub = club;
      el.drawerBadge.src = club.logo;
      el.drawerBadge.onerror = () => { el.drawerBadge.onerror = null; el.drawerBadge.src = `/assets/clubs/${slugify(club.name)}.svg`; };
      el.drawerClubName.textContent = club.name;
      el.drawerClubMeta.textContent = `${club.leagueName} • ${club.stadium} • Roster: ${club.rosterSource}`;
      renderDrawerContent();
    } catch (err) {
      el.drawerBody.innerHTML = `<div class="empty-box">Gagal memuat data klub: ${esc(err.message)}</div>`;
    }
  }

  function renderDrawerContent() {
    const club = state.drawerClub;
    if (!club) return;
    const totalP = Math.max(1, club.playerCount || 1);
    const pc = club.posCounts || { GK: 0, DF: 0, MF: 0, FW: 0 };

    const structHtml = (club.structure || []).map((s) => `
      <div class="struct-item">
        <span class="struct-role">${esc(s.role)}</span>
        <strong>${esc(s.holder)}</strong>
      </div>
    `).join('');

    const filteredPlayers = (club.players || []).filter(
      (p) => state.drawerPos === 'ALL' || p.group === state.drawerPos
    );

    const playerRows = filteredPlayers.map((p) => `
      <tr>
        <td class="num">${esc(p.jersey)}</td>
        <td><strong>${esc(p.name)}</strong></td>
        <td class="num">${esc(p.pos)}</td>
        <td>${esc(p.dob)}</td>
        <td>${esc(p.from)}</td>
        <td class="num">${esc(p.contract)}</td>
        <td class="num">${p.apps !== null && p.apps !== undefined ? esc(p.apps) : '-'} / ${p.goals !== null && p.goals !== undefined ? esc(p.goals) : '-'}</td>
      </tr>
    `).join('');

    el.drawerBody.innerHTML = `
      <section>
        <h3>Profil Klub</h3>
        <div class="info-grid">
          <div class="info-box"><span>Stadion (Kapasitas)</span><strong>${esc(club.stadium)} (${esc(club.capacity)})</strong></div>
          <div class="info-box"><span>Manajer / Pelatih</span><strong>${esc(club.manager)}</strong></div>
          <div class="info-box"><span>Kapten</span><strong>${esc(club.captain)}</strong></div>
          <div class="info-box"><span>Apparel / Sponsor</span><strong>${esc(club.sponsor)}</strong></div>
        </div>
      </section>

      <section>
        <h3>Struktur Manajemen &amp; Staf</h3>
        <div class="struct-list">${structHtml}</div>
      </section>

      <section>
        <h3>Distribusi Posisi Skuad (${club.playerCount} Pemain)</h3>
        <div class="pos-bars">
          ${['GK', 'DF', 'MF', 'FW'].map((g) => {
            const pct = Math.round(((pc[g] || 0) / totalP) * 100);
            return `<div class="pos-row"><span><strong>${g}</strong></span><div class="pos-track"><div class="pos-fill" style="width:${pct}%"></div></div><span>${pc[g] || 0}</span></div>`;
          }).join('')}
        </div>
      </section>

      <section>
        <h3>Daftar Pemain</h3>
        <div class="pos-filters">
          ${['ALL', 'GK', 'DF', 'MF', 'FW'].map((g) =>
            `<button class="pos-chip${state.drawerPos === g ? ' active' : ''}" data-pos="${g}" type="button">${g}</button>`
          ).join('')}
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr><th class="num">#</th><th>Pemain</th><th class="num">Pos</th><th>Tgl Lahir</th><th>Asal / Negara</th><th class="num">Kontrak</th><th class="num">M / G</th></tr>
            </thead>
            <tbody>${playerRows || '<tr><td colspan="7" style="text-align:center;color:var(--muted);">Belum ada data pemain dari API untuk klub ini.</td></tr>'}</tbody>
          </table>
        </div>
      </section>
    `;

    el.drawerBody.querySelectorAll('.pos-chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.drawerPos = btn.dataset.pos;
        renderDrawerContent();
      });
    });
  }

  function closeDrawer() {
    el.clubDrawerBackdrop.hidden = true;
    document.body.style.overflow = '';
  }

  function populatePredictor() {
    const names = Array.from(new Set(
      state.clubs.map((c) => c.name).concat([
        'Arsenal', 'Manchester City', 'Liverpool', 'Chelsea',
        'Real Madrid', 'Barcelona', 'Inter Milan', 'Lazio',
        'Bayern Munich', 'Bayer Leverkusen', 'Paris Saint-Germain F.C.',
        'Dewa United Banten', 'Persija Jakarta', 'Persib Bandung',
      ])
    )).sort();
    const opts = names.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
    if (!el.predHomeSelect.innerHTML || el.predHomeSelect.options.length < names.length) {
      const prevH = el.predHomeSelect.value || 'Arsenal';
      const prevA = el.predAwaySelect.value || 'Manchester City';
      el.predHomeSelect.innerHTML = opts;
      el.predAwaySelect.innerHTML = opts;
      el.predHomeSelect.value = names.includes(prevH) ? prevH : names[0];
      el.predAwaySelect.value = names.includes(prevA) ? prevA : (names[1] || names[0]);
    }
  }

  async function runPrediction() {
    const h = el.predHomeSelect.value;
    const a = el.predAwaySelect.value;
    el.predResult.innerHTML = `<div class="empty-box">Menghitung distribusi Poisson...</div>`;
    try {
      const data = await apiGet(`/api/predict?home=${encodeURIComponent(h)}&away=${encodeURIComponent(a)}`);
      const p = data.prob;
      const heatRows = data.matrix.map((row, i) => `
        <tr><th>${i}</th>${row.map((val) => {
          const alpha = Math.min(0.85, val / 18);
          return `<td style="background:rgba(16,185,129,${alpha.toFixed(2)})">${val}%</td>`;
        }).join('')}</tr>
      `).join('');

      el.predResult.innerHTML = `
        <div class="prob-bar">
          <div class="prob-h" style="width:${p.homeWin}%">${esc(data.home.name)} ${p.homeWin}%</div>
          <div class="prob-d" style="width:${p.draw}%">Seri ${p.draw}%</div>
          <div class="prob-a" style="width:${p.awayWin}%">${esc(data.away.name)} ${p.awayWin}%</div>
        </div>
        <div class="pred-cards">
          <div class="pred-stat"><span>xG Est. ${esc(data.home.name)}</span><strong>${data.home.xg}</strong></div>
          <div class="pred-stat"><span>xG Est. ${esc(data.away.name)}</span><strong>${data.away.xg}</strong></div>
          <div class="pred-stat"><span>Over 2.5 Gol</span><strong>${p.over25}%</strong></div>
          <div class="pred-stat"><span>BTTS (Kedua Tim Gol)</span><strong>${p.btts}%</strong></div>
          <div class="pred-stat"><span>Skor Paling Mungkin</span><strong>${esc(data.topScorelines[0].score)} (${data.topScorelines[0].prob}%)</strong></div>
        </div>
        <div>
          <h4>Heatmap Probabilitas Skor (Baris: ${esc(data.home.name)} | Kolom: ${esc(data.away.name)})</h4>
          <table class="heatmap">
            <thead><tr><th>H\\A</th><th>0</th><th>1</th><th>2</th><th>3</th><th>4</th></tr></thead>
            <tbody>${heatRows}</tbody>
          </table>
        </div>
      `;
    } catch (err) {
      el.predResult.innerHTML = `<div class="empty-box">Gagal menghitung prediksi: ${esc(err.message)}</div>`;
    }
  }

  function applyLivePayload(payload) {
    state.matches = payload.matches || [];
    setStatus(payload.mode === 'live' ? 'live' : 'seed', payload.mode === 'live' ? 'LIVE SSE' : 'SEED 2026-27');
    if (state.activeTab === 'matches') renderMatches();
  }

  function startRealtimeStream() {
    if (state.sse) state.sse.close();
    try {
      const es = new EventSource('/api/stream');
      es.addEventListener('live', (e) => applyLivePayload(JSON.parse(e.data)));
      es.onerror = () => {
        es.close();
        if (!state.pollTimer) {
          state.pollTimer = setInterval(async () => {
            try { applyLivePayload(await apiGet('/api/live?league=all')); } catch { /* ignore */ }
          }, 25000);
        }
      };
      state.sse = es;
    } catch {
      state.pollTimer = setInterval(async () => {
        try { applyLivePayload(await apiGet('/api/live?league=all')); } catch { /* ignore */ }
      }, 25000);
    }
  }

  function bindEvents() {
    document.querySelectorAll('.nav-tab').forEach((btn) => {
      btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    el.globalSearch.addEventListener('input', (e) => {
      state.search = e.target.value;
      if (state.activeTab === 'matches') renderMatches();
      if (state.activeTab === 'standings') renderStandingsRows();
      if (state.activeTab === 'clubs') renderClubs();
    });

    el.matchStatusFilter.addEventListener('change', (e) => {
      state.matchStatus = e.target.value;
      renderMatches();
    });

    document.querySelectorAll('.sort-th').forEach((th) => {
      th.addEventListener('click', () => {
        const key = th.dataset.sort;
        if (state.standingsSort.key === key) {
          state.standingsSort.dir = state.standingsSort.dir === 'asc' ? 'desc' : 'asc';
        } else {
          state.standingsSort = { key, dir: key === 'pos' ? 'asc' : 'desc' };
        }
        renderStandingsRows();
      });
    });

    el.syncBtn.addEventListener('click', async () => {
      el.syncBtn.disabled = true;
      try {
        const res = await fetch('/api/sync', { method: 'POST' });
        const data = await res.json();
        applyLivePayload(await apiGet('/api/live?league=all'));
        showToast(`Sinkronisasi selesai (${data.matches} laga, mode: ${data.mode})`);
      } catch (err) {
        showToast(`Sync gagal: ${err.message}`);
      } finally {
        el.syncBtn.disabled = false;
      }
    });

    el.downloadAssetsBtn.addEventListener('click', async () => {
      el.downloadAssetsBtn.disabled = true;
      showToast('Mengunduh aset logo PNG/SVG ke folder assets/...');
      try {
        const res = await fetch('/api/download-assets', { method: 'POST' });
        const data = await res.json();
        showToast(`Aset tersimpan: ${data.leagues_svg} liga SVG, ${data.clubs_png} klub PNG`);
      } catch (err) {
        showToast(`Gagal unduh aset: ${err.message}`);
      } finally {
        el.downloadAssetsBtn.disabled = false;
      }
    });

    el.themeToggle.addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = next;
      safeSet('pp_theme', next);
    });

    el.predRunBtn.addEventListener('click', runPrediction);
    el.drawerCloseBtn.addEventListener('click', closeDrawer);
    el.clubDrawerBackdrop.addEventListener('click', (e) => {
      if (e.target === el.clubDrawerBackdrop) closeDrawer();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !el.clubDrawerBackdrop.hidden) closeDrawer();
    });
  }

  async function init() {
    document.documentElement.dataset.theme = safeGet('pp_theme', 'dark');
    bindEvents();
    updateClock();
    setInterval(updateClock, 1000);
    await loadLeagues();
    try { applyLivePayload(await apiGet('/api/live?league=all')); } catch { setStatus('seed', 'SEED 2026-27'); }
    loadClubs();
    startRealtimeStream();
  }

  init();
})();"""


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
        if rel_path in ("", "/", "/index.html"):
            raw = EMBEDDED_INDEX_HTML.encode("utf-8")
            ctype = "text/html; charset=utf-8"
        elif rel_path == "/styles.css":
            raw = EMBEDDED_STYLES_CSS.encode("utf-8")
            ctype = "text/css; charset=utf-8"
        elif rel_path == "/app.js":
            raw = EMBEDDED_APP_JS.encode("utf-8")
            ctype = "application/javascript; charset=utf-8"
        else:
            cleaned = urllib.parse.unquote(rel_path).lstrip("/")
            full_path = os.path.realpath(os.path.join(BASE_DIR, cleaned))
            if not full_path.startswith(os.path.realpath(BASE_DIR) + os.sep) or not os.path.isfile(full_path):
                self._send_json({"error": "File tidak ditemukan"}, 404)
                return
            ctype_guess, _ = mimetypes.guess_type(full_path)
            ctype = (ctype_guess or "application/octet-stream") + (
                "; charset=utf-8" if str(ctype_guess).startswith(("text/", "application/javascript")) else ""
            )
            with open(full_path, "rb") as f:
                raw = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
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
