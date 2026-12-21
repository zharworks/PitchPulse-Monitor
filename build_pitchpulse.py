#!/usr/bin/env python3
"""
Membangun PitchPulse dari 4 file sumber yang sudah ada menjadi:
  1. pitchpulse_full.py           (1 file full standalone, HTML/CSS/JS tertanam)
  2. pitchpulse_4files/
       ├── server.py
       ├── index.html
       ├── styles.css
       └── app.js

Jalankan:
  python build_pitchpulse.py
"""

import os
import sys

OUT_DIR_4 = "pitchpulse_4files"
OUT_FULL = "pitchpulse_full.py"


def pick_file(candidates):
    for name in candidates:
        if os.path.isfile(name):
            return name
    raise FileNotFoundError(
        f"File tidak ditemukan. Pastikan salah satu file ini ada di folder saat ini: {candidates}"
    )


def read_utf8(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n").replace("\r", "\n")


def write_utf8(path, content):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)


def to_py_literal(text):
    cleaned = text.rstrip("\n")
    if '"""' not in cleaned and not cleaned.endswith(('"', "\\")):
        return 'r"""' + cleaned + '"""'
    if "'''" not in cleaned and not cleaned.endswith(("'", "\\")):
        return "r'''" + cleaned + "'''"
    return repr(text)


def patch_js(js_src):
    applied = []

    # 1. Cegah potensi loop onerror pada badge drawer
    old_err = "el.drawerBadge.onerror = () => { el.drawerBadge.src = `/assets/clubs/${slugify(club.name)}.svg`; };"
    new_err = (
        "el.drawerBadge.onerror = () => { "
        "el.drawerBadge.onerror = null; "
        "el.drawerBadge.src = `/assets/clubs/${slugify(club.name)}.svg`; "
        "};"
    )
    if old_err in js_src:
        js_src = js_src.replace(old_err, new_err, 1)
        applied.append("guard onerror drawerBadge")

    # 2. Perbarui dropdown prediksi jika daftar klub selesai dimuat belakangan
    old_pop = (
        "    if (!el.predHomeSelect.innerHTML) {\n"
        "      el.predHomeSelect.innerHTML = opts;\n"
        "      el.predAwaySelect.innerHTML = opts;\n"
        "      el.predHomeSelect.value = 'Arsenal';\n"
        "      el.predAwaySelect.value = 'Manchester City';\n"
        "    }"
    )
    new_pop = (
        "    if (!el.predHomeSelect.innerHTML || el.predHomeSelect.options.length < names.length) {\n"
        "      const prevH = el.predHomeSelect.value || 'Arsenal';\n"
        "      const prevA = el.predAwaySelect.value || 'Manchester City';\n"
        "      el.predHomeSelect.innerHTML = opts;\n"
        "      el.predAwaySelect.innerHTML = opts;\n"
        "      el.predHomeSelect.value = names.includes(prevH) ? prevH : names[0];\n"
        "      el.predAwaySelect.value = names.includes(prevA) ? prevA : (names[1] || names[0]);\n"
        "    }"
    )
    if old_pop in js_src:
        js_src = js_src.replace(old_pop, new_pop, 1)
        applied.append("refresh opsi populatePredictor")

    # 3. Tambahkan try/catch pada runPrediction
    start_marker = "  async function runPrediction() {"
    end_marker = "\n  function applyLivePayload(payload) {"
    if start_marker in js_src and end_marker in js_src:
        s_idx = js_src.index(start_marker)
        e_idx = js_src.index(end_marker, s_idx)
        new_run_pred = r'''  async function runPrediction() {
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
'''
        js_src = js_src[:s_idx] + new_run_pred + js_src[e_idx:]
        applied.append("try/catch runPrediction")

    return js_src, applied


def build_full_py(server_src, html_src, css_src, js_src):
    full = server_src.replace(
        "python server.py --port 8080",
        "python pitchpulse_full.py --port 8080",
        1,
    )

    embedded_block = (
        "\n# === FRONTEND TERTANAM (1 FILE STANDALONE) ===\n"
        f"EMBEDDED_INDEX_HTML = {to_py_literal(html_src)}\n\n"
        f"EMBEDDED_STYLES_CSS = {to_py_literal(css_src)}\n\n"
        f"EMBEDDED_APP_JS = {to_py_literal(js_src)}\n\n\n"
    )

    handler_marker = "class Handler(BaseHTTPRequestHandler):"
    if handler_marker not in full:
        raise ValueError("Marker 'class Handler(BaseHTTPRequestHandler):' tidak ditemukan di file Python.")
    full = full.replace(handler_marker, embedded_block + handler_marker, 1)

    start_static = "    def _serve_static(self, rel_path):"
    end_static = "    def _handle_sse(self):"
    if start_static not in full or end_static not in full:
        raise ValueError("Blok _serve_static / _handle_sse tidak ditemukan di file Python.")

    s_idx = full.index(start_static)
    e_idx = full.index(end_static, s_idx)

    new_serve_static = '''    def _serve_static(self, rel_path):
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

'''
    return full[:s_idx] + new_serve_static + full[e_idx:]


def main():
    try:
        py_in = pick_file(["app_2.py", "server.py", "app.py"])
        html_in = pick_file(["index_5.html", "index.html"])
        css_in = pick_file(["style.css", "styles.css"])
        js_in = pick_file(["script.js", "app.js"])

        print(f"Membaca: {py_in}, {html_in}, {css_in}, {js_in}")
        server_src = read_utf8(py_in)
        html_src = read_utf8(html_in)
        css_src = read_utf8(css_in)
        js_raw = read_utf8(js_in)

        js_src, applied = patch_js(js_raw)
        full_src = build_full_py(server_src, html_src, css_src, js_src)

        # Validasi sintaks Python sebelum menyimpan
        compile(server_src, "server.py", "exec")
        compile(full_src, OUT_FULL, "exec")

        # 1. Simpan 4 file terpisah yang sudah sinkron namanya
        write_utf8(os.path.join(OUT_DIR_4, "server.py"), server_src)
        write_utf8(os.path.join(OUT_DIR_4, "index.html"), html_src)
        write_utf8(os.path.join(OUT_DIR_4, "styles.css"), css_src)
        write_utf8(os.path.join(OUT_DIR_4, "app.js"), js_src)

        # 2. Simpan 1 file full standalone
        write_utf8(OUT_FULL, full_src)

        print(f"Selesai! Patch JS aktif: {', '.join(applied) if applied else 'tidak ada'}")
        print(f"  - 1 file full : {OUT_FULL} ({os.path.getsize(OUT_FULL):,} byte)")
        print(f"  - 4 file rapi : {OUT_DIR_4}/ (server.py, index.html, styles.css, app.js)")
    except Exception as exc:
        print(f"GAGAL: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
