#!/usr/bin/env python3
"""
shmoo_to_html.py  –  Convert a shmoo datalog (text) to a colour-coded HTML report.

CLI usage
---------
  python shmoo_to_html.py input.log              # output: input.html
  python shmoo_to_html.py input.log report.html  # explicit output path
  python shmoo_to_html.py -                      # stdin → stdout
  python shmoo_to_html.py input.log -            # stdout

GUI usage
---------
  python shmoo_to_html.py --gui
  python shmoo_to_html.py            (no args also launches GUI)
"""

import re
import math
import os
import sys
import string
import argparse
from datetime import date as _date

# ─────────────────────────────────────────────────────────────────────────────
# COLOUR MAP  –  two-colour scheme: green = pass, red = all failures
# ─────────────────────────────────────────────────────────────────────────────
_PASS_COLOUR = ('#1a6b30', '#b0ffb8')   # green
_FAIL_COLOUR = ('#9a1520', '#ffd0d4')   # red
_DEFAULT_COLOUR = ('#2a2a3a', '#a0a0c0')

# Keep COLOURS dict so the rest of the code (key, legend badges, JS map) works
# unchanged – all failure symbols map to the same red.
COLOURS = {'.': _PASS_COLOUR}
for _ch in string.ascii_letters + string.digits:
    COLOURS[_ch] = _FAIL_COLOUR


def _cell_style(ch: str) -> str:
    bg, fg = _PASS_COLOUR if ch == '.' else _FAIL_COLOUR
    return f'background:{bg};color:{fg}'


# ─────────────────────────────────────────────────────────────────────────────
# PARSER
# ─────────────────────────────────────────────────────────────────────────────

def _frange(start: float, stop: float, step: float):
    """Inclusive float range that avoids floating-point accumulation errors."""
    n = round((stop - start) / step)
    return [round(start + i * step, 15) for i in range(n + 1)]


def _si_parts(value: float):
    """Return (scaled_value, si_prefix) so that 1 ≤ |scaled| < 1000."""
    if value == 0:
        return 0.0, ''
    abs_v = abs(value)
    for mult, pfx in [(1e12, 'p'), (1e9, 'n'), (1e6, 'μ'), (1e3, 'm'),
                      (1.0, ''), (1e-3, 'k'), (1e-6, 'M'), (1e-9, 'G')]:
        scaled = abs_v * mult
        if 1.0 <= scaled < 1000.0:
            return value * mult, pfx
    return value, ''


def _fmt_val(v: float, unit: str) -> str:
    """Human-readable value+unit string, e.g. '8 ns', '0.42 V'."""
    if unit == 'V':
        return f'{v:.2f} V' if abs(v) >= 1 else f'{v:.3f} V'
    if unit == 's':
        scaled, pfx = _si_parts(v)
        num = str(int(scaled)) if scaled == int(scaled) else f'{scaled:.3g}'
        return f'{num} {pfx}s'
    # fallback
    return str(int(v)) if v == int(v) else f'{v:.4g}'


def _fmt_hdr(v: float, unit: str, mult: float = 1.0) -> str:
    """Short header string (number only, no unit label)."""
    if unit == 'V':
        return f'{v:.3f}' if v != int(v) else str(int(v))
    if unit == 's':
        sv = v * mult
        return str(int(sv)) if sv == int(sv) else f'{sv:.3g}'
    sv = v * mult
    return str(int(sv)) if sv == int(sv) else f'{sv:.4g}'


def _guess_unit(dp_name: str, sample_value: float) -> str:
    name = dp_name.lower()
    voltage_hints = ('vnn', 'vcc', 'vdd', 'vss', 'volt', 'prog', 'bias', 'vref', 'ref_v')
    time_hints    = ('tref', 'time', 'delay', 'clk', 'period', '_pw', 'tco', 'tsu', '_th')
    if any(k in name for k in voltage_hints):
        return 'V'
    if any(k in name for k in time_hints):
        return 's'
    # Guess from magnitude
    if 0.01 <= abs(sample_value) <= 20:
        return 'V'
    if abs(sample_value) < 1e-3:
        return 's'
    return ''


_SWEEP_RE = re.compile(
    r'DevicePlan\s+(\S+?),\s+sweep\s+-dp\s+\S+\s+-v\s+'
    r'([\d.e+\-]+):([\d.e+\-]+):([\d.e+\-]+)',
    re.IGNORECASE,
)
_GRID_RE   = re.compile(r'^\s*([\d.]+(?:[eE][+\-]?\d+)?)\s+([A-Za-z0-9.]+)\s*$')
_LEGEND_RE = re.compile(
    r'([A-Za-z0-9])\s+failed\s*\|\s*"([^"]+)",\s*eid:\s*(\S+),\s*cat:\s*(\S+)'
    r'.*?elt:\s*([^,]+),\s*lbl:\s*([^,]+),\s*sig:\s*(.+)'
)


def parse_datalog(text: str) -> dict:
    """
    Parse a shmoo datalog and return a structured dict with keys:
      y_dp, y_start, y_stop, y_step, y_unit,
      x_dp, x_start, x_stop, x_step, x_unit,
      grid   : list of (row_value_float, [cell_chars])
      legend : list of {letter, code, eid, cat, elt, lbl, sig}
    """
    data = {
        'y_dp': '?', 'y_start': 0.0, 'y_stop': 0.0, 'y_step': 1.0, 'y_unit': '',
        'x_dp': '?', 'x_start': 0.0, 'x_stop': 0.0, 'x_step': 1.0, 'x_unit': '',
        'grid': [],
        'legend': [],
    }
    y_found = False

    for line in text.splitlines():
        # DevicePlan sweep declaration
        m = _SWEEP_RE.search(line)
        if m:
            dp    = m.group(1)
            start = float(m.group(2))
            stop  = float(m.group(3))
            step  = float(m.group(4))
            if not y_found:
                data.update(y_dp=dp, y_start=start, y_stop=stop, y_step=step,
                             y_unit=_guess_unit(dp, start))
                y_found = True
            else:
                data.update(x_dp=dp, x_start=start, x_stop=stop, x_step=step,
                             x_unit=_guess_unit(dp, start))
            continue

        # Shmoo grid row  e.g. "  0.83 DDDDD"
        m = _GRID_RE.match(line)
        if m:
            data['grid'].append((float(m.group(1)), list(m.group(2))))
            continue

        # Legend entry
        m = _LEGEND_RE.search(line)
        if m:
            data['legend'].append({
                'letter': m.group(1).upper(),
                'code':   m.group(2).strip(),
                'eid':    m.group(3).strip(),
                'cat':    m.group(4).strip(),
                'elt':    m.group(5).strip(),
                'lbl':    m.group(6).strip(),
                'sig':    m.group(7).strip(),
            })

    return data


# ─────────────────────────────────────────────────────────────────────────────
# HTML RENDERER
# ─────────────────────────────────────────────────────────────────────────────

_CSS = """\
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: 'Segoe UI', Arial, sans-serif; background: #0d1b2a; color: #d0dde8; padding: 28px 32px; min-height: 100vh; }
h1   { font-size: 1.4rem; font-weight: 600; color: #e8f0f8; margin-bottom: 4px; letter-spacing: .02em; }
.subtitle { font-size: .82rem; color: #5a7a96; margin-bottom: 20px; font-family: monospace; }
.sweep-params { display: flex; gap: 16px; margin-bottom: 28px; flex-wrap: wrap; }
.param-card { background: #132030; border: 1px solid #1e3448; border-radius: 6px; padding: 10px 16px; min-width: 220px; }
.param-card .axis-tag { font-size: .68rem; text-transform: uppercase; letter-spacing: .1em; color: #4a7a9b; margin-bottom: 4px; font-weight: 600; }
.param-card .dp-name  { font-family: monospace; font-size: .92rem; color: #7ec8e3; font-weight: bold; }
.param-card .range-info { font-family: monospace; font-size: .78rem; color: #8090a0; margin-top: 3px; }
.section-label { font-size: .72rem; font-weight: 700; text-transform: uppercase; letter-spacing: .12em; color: #4a7a9b; margin-bottom: 10px; border-bottom: 1px solid #1a2d40; padding-bottom: 5px; }
.shmoo-section { margin-bottom: 36px; overflow-x: auto; }
.shmoo-layout  { display: inline-flex; align-items: stretch; gap: 8px; }
.y-axis-label  { display: flex; align-items: center; justify-content: center; writing-mode: vertical-rl; transform: rotate(180deg); font-size: .74rem; color: #4a7a9b; white-space: nowrap; padding: 0 2px; letter-spacing: .06em; }
.shmoo-and-xaxis { display: flex; flex-direction: column; align-items: flex-start; }
table.shmoo { --cell-w: 52px; --cell-h: 30px; border-collapse: collapse; font-family: monospace; }
table.shmoo th.corner  { background: #0d1b2a; border: 1px solid #1a2d40; color: #4a7a9b; font-size: .72rem; padding: 5px 10px; text-align: center; }
table.shmoo th.col-hdr { background: #132030; border: 1px solid #1a2d40; color: #7090aa; font-size: .75rem; padding: 2px 4px; text-align: center; font-weight: 500; width: var(--cell-w); min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
table.shmoo td.row-hdr { background: #132030; border: 1px solid #1a2d40; color: #7090aa; font-size: .74rem; padding: 4px 10px; text-align: right; white-space: nowrap; font-weight: 500; }
table.shmoo td.cell    { width: var(--cell-w); height: var(--cell-h); text-align: center; font-size: calc(var(--cell-w) * 0.27); font-weight: 700; border: 1px solid #0a151f; cursor: default; transition: filter .12s; overflow: hidden; }
table.shmoo td.cell:hover { filter: brightness(1.3); }
.zoom-toolbar { display: flex; align-items: center; gap: 6px; margin-bottom: 10px; flex-wrap: wrap; }
.zoom-btn { background: #132030; border: 1px solid #1e3448; color: #7ec8e3; padding: 4px 12px; border-radius: 4px; cursor: pointer; font-size: .8rem; font-weight: 600; line-height: 1.4; }
.zoom-btn:hover { background: #1e3448; }
.zoom-btn-fit { background: #1a3a5a; color: #b8ddf8; padding: 4px 14px; }
.zoom-level-label { font-size: .74rem; color: #5a7a96; margin-left: 4px; font-family: monospace; }
.x-axis-label { font-size: .74rem; color: #4a7a9b; text-align: center; margin-top: 6px; width: 100%; letter-spacing: .06em; }
.color-key  { display: flex; flex-direction: column; justify-content: center; gap: 6px; margin-left: 16px; align-self: center; }
.key-item   { display: flex; align-items: center; gap: 8px; font-size: .8rem; }
.key-swatch { width: 28px; height: 22px; border-radius: 4px; display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: .82rem; font-family: monospace; flex-shrink: 0; }
.key-label  { color: #8090a0; }
table.legend { border-collapse: collapse; width: 100%; font-size: .78rem; }
table.legend th { background: #132030; color: #4a7a9b; padding: 8px 12px; text-align: left; border: 1px solid #1e3448; font-weight: 700; text-transform: uppercase; letter-spacing: .08em; font-size: .68rem; }
table.legend td { padding: 8px 12px; border: 1px solid #172535; vertical-align: middle; line-height: 1.4; }
table.legend tbody tr:nth-child(odd)  td { background: #0f1e2d; }
table.legend tbody tr:nth-child(even) td { background: #111c2a; }
table.legend tbody tr:hover td { background: #162840; }
.badge    { display: inline-flex; align-items: center; justify-content: center; width: 26px; height: 26px; border-radius: 5px; font-weight: 700; font-size: .88rem; font-family: monospace; }
.fail-code { font-family: monospace; font-size: .82rem; color: #f0a060; font-weight: 600; }
.mono-sm  { font-family: monospace; font-size: .74rem; color: #8aaabb; max-width: 280px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; display: block; }
.lbl-val  { font-family: monospace; font-size: .76rem; color: #b8d4e8; }
.sig-val  { font-family: monospace; font-size: .76rem; color: #80c8a8; }
.tag      { display: inline-block; font-size: .68rem; font-weight: 700; padding: 1px 6px; border-radius: 3px; text-transform: uppercase; letter-spacing: .06em; }
.tag-pre  { background: #0d3050; color: #7ec8e3; }
.tag-main { background: #3a1a08; color: #f4a261; }
.eid-val  { font-family: monospace; color: #7090aa; }
#shmoo-tooltip { display: none; position: fixed; background: #0e2035; color: #d0e8f8; border: 1px solid #2a5070; border-radius: 7px; padding: 9px 14px; font-size: .78rem; font-family: monospace; pointer-events: none; z-index: 9999; white-space: nowrap; box-shadow: 0 6px 18px rgba(0,0,0,.55); line-height: 1.7; }
#shmoo-tooltip .tt-result { font-size: .82rem; font-weight: 700; margin-bottom: 2px; }
#shmoo-tooltip .tt-row { color: #7ec8e3; }
#shmoo-tooltip .tt-col { color: #f4a261; }
footer { margin-top: 32px; font-size: .72rem; color: #304050; border-top: 1px solid #1a2d40; padding-top: 10px; }
"""

# Tooltip JS – placeholders replaced at render time via str.replace()
_JS_TEMPLATE = """\
(function () {
  var tip     = document.getElementById('shmoo-tooltip');
  var clrs    = __COLOUR_MAP__;
  var lbls    = __LABEL_MAP__;
  var numCols = __NUM_COLS__;
  var table   = document.querySelector('table.shmoo');

  // ── Zoom / fit ─────────────────────────────────────────────────────────────
  // MIN_W: 8px keeps at least 1 cell pixel visible; MAX_W: 120px before layout breaks;
  // DEFAULT_W: 52px matches the original fixed design size.
  var MIN_W = 8, MAX_W = 120, DEFAULT_W = 52;

  function getCellW() {
    var v = parseFloat(getComputedStyle(table).getPropertyValue('--cell-w'));
    return isNaN(v) ? DEFAULT_W : v;
  }
  function setCellW(w) {
    w = Math.max(MIN_W, Math.min(MAX_W, Math.round(w)));
    // Maintain original 30:52 height-to-width aspect ratio from the design.
    var h = Math.max(6, Math.round(w * 30 / 52));
    table.style.setProperty('--cell-w', w + 'px');
    table.style.setProperty('--cell-h', h + 'px');
    var lbl = document.getElementById('zoom-level');
    if (lbl) lbl.textContent = w + 'px';
  }
  function fitGrid() {
    var rowHdr   = table.querySelector('td.row-hdr');
    var rowHdrW  = rowHdr ? rowHdr.offsetWidth : 80;
    var yLbl     = document.querySelector('.y-axis-label');
    var yLblW    = yLbl ? yLbl.offsetWidth + 8 : 24;
    var colorKey = document.querySelector('.color-key');
    var keyW     = colorKey ? colorKey.offsetWidth + 24 : 80;
    // 64px accounts for the body's 32px left+right padding defined in CSS.
    var bodyPad  = parseInt(getComputedStyle(document.body).paddingLeft) * 2 || 64;
    var available = window.innerWidth - bodyPad - rowHdrW - yLblW - keyW - 20;
    setCellW(Math.floor(available / numCols));
  }

  var btnIn    = document.getElementById('btn-zoom-in');
  var btnOut   = document.getElementById('btn-zoom-out');
  var btnFit   = document.getElementById('btn-fit');
  var btnReset = document.getElementById('btn-reset');
  if (btnIn)    btnIn.addEventListener('click',    function() { setCellW(getCellW() + 4); });
  if (btnOut)   btnOut.addEventListener('click',   function() { setCellW(getCellW() - 4); });
  if (btnFit)   btnFit.addEventListener('click',   fitGrid);
  if (btnReset) btnReset.addEventListener('click', function() { setCellW(DEFAULT_W); });

  // Auto-fit on load if grid wider than viewport (32px = single side body padding buffer).
  window.addEventListener('load', function () {
    var layout = document.querySelector('.shmoo-layout');
    if (layout && layout.scrollWidth > document.documentElement.clientWidth - 32) {
      fitGrid();
    }
  });

  // ── Tooltip ────────────────────────────────────────────────────────────────
  document.querySelectorAll('table.shmoo td.cell').forEach(function (cell) {
    cell.addEventListener('mouseenter', function (e) {
      var row    = cell.closest('tr');
      var yVal   = row.querySelector('td.row-hdr').textContent.trim();
      var colIdx = Array.from(row.cells).indexOf(cell);
      var xVal   = table.querySelector('thead tr').cells[colIdx].textContent.trim();
      var ch     = cell.textContent.trim();
      var label  = lbls[ch] || ch;
      var color  = clrs[ch] || '#aaa';
      tip.innerHTML =
        '<div class="tt-result" style="color:' + color + '">' + label + '</div>' +
        '<span class="tt-row">__Y_DP__ = ' + yVal + ' __Y_UNIT__</span><br>' +
        '<span class="tt-col">__X_DP__ = ' + xVal + ' __X_UNIT__</span>';
      tip.style.display = 'block';
    });
    cell.addEventListener('mousemove', function (e) {
      var x = e.clientX + 16, y = e.clientY - 10;
      tip.style.left = (x + tip.offsetWidth  > window.innerWidth  ? e.clientX - tip.offsetWidth  - 8 : x) + 'px';
      tip.style.top  = (y + tip.offsetHeight > window.innerHeight ? e.clientY - tip.offsetHeight - 8 : y) + 'px';
    });
    cell.addEventListener('mouseleave', function () { tip.style.display = 'none'; });
  });
})();
"""


def render_html(data: dict, source_name: str = '') -> str:
    today     = _date.today().strftime('%B %d, %Y')
    src_label = f' &mdash; {os.path.basename(source_name)}' if source_name else ''

    # ── X-axis column headers ────────────────────────────────────────────────
    x_vals = _frange(data['x_start'], data['x_stop'], data['x_step'])
    x_unit = data['x_unit']

    if x_unit == 's' and x_vals:
        _, x_pfx = _si_parts(x_vals[0])
        x_mult   = {'p': 1e12, 'n': 1e9, 'μ': 1e6, 'm': 1e3, '': 1.0}.get(x_pfx, 1.0)
        x_axis_unit_label = f'{x_pfx}s'
    else:
        x_pfx  = ''
        x_mult = 1.0
        x_axis_unit_label = x_unit or ''

    x_col_hdrs = [_fmt_hdr(v, x_unit, x_mult) for v in x_vals]

    # ── Y-axis row formatting ────────────────────────────────────────────────
    y_unit = data['y_unit']
    if y_unit == 's':
        _, y_pfx   = _si_parts(data['y_start'])
        y_mult     = {'p': 1e12, 'n': 1e9, 'μ': 1e6, 'm': 1e3, '': 1.0}.get(y_pfx, 1.0)
        y_axis_unit_label = f'{y_pfx}s'
    else:
        y_pfx  = ''
        y_mult = 1.0
        y_axis_unit_label = y_unit or ''

    def fmt_row_hdr(v):
        return _fmt_hdr(v, y_unit, y_mult)

    # ── Sweep parameter card content ─────────────────────────────────────────
    def fmt_range(start, stop, step, unit):
        n = round((stop - start) / step) + 1
        return (f'{_fmt_val(start, unit)} &rarr; {_fmt_val(stop, unit)}'
                f' &nbsp;|&nbsp; step {_fmt_val(abs(step), unit)}'
                f' &nbsp;|&nbsp; {n} points')

    # ── Colour key (only letters seen in data + always show pass) ────────────
    seen_chars = []
    seen_set   = set()
    for _, cells in data['grid']:
        for c in cells:
            if c not in seen_set:
                seen_set.add(c)
                seen_chars.append(c)
    if '.' not in seen_set:
        seen_chars = ['.'] + seen_chars

    def key_item_html(ch):
        label = 'Pass' if ch == '.' else f'Fail {ch}'
        return (f'<div class="key-item">'
                f'<div class="key-swatch" style="{_cell_style(ch)};border-radius:4px;">{ch}</div>'
                f'<span class="key-label">{label}</span></div>')

    # ── Grid rows ─────────────────────────────────────────────────────────────
    grid_rows_html = []
    for row_val, cells in data['grid']:
        tds = [f'<td class="row-hdr">{fmt_row_hdr(row_val)}</td>']
        for c in cells:
            tds.append(f'<td class="cell" style="{_cell_style(c)}">{c}</td>')
        grid_rows_html.append('<tr>' + ''.join(tds) + '</tr>')

    # ── Column header row ────────────────────────────────────────────────────
    col_hdrs_html = (f'<th class="corner">{y_axis_unit_label} \\ {x_axis_unit_label}</th>'
                     + ''.join(f'<th class="col-hdr">{h}</th>' for h in x_col_hdrs))

    # ── Legend rows ──────────────────────────────────────────────────────────
    def legend_tag(cat):
        cls = 'tag-main' if cat.lower() == 'main' else 'tag-pre'
        return f'<span class="tag {cls}">{cat}</span>'

    legend_rows = []
    for entry in data['legend']:
        ch  = entry['letter']
        bg, fg = COLOURS.get(ch, _DEFAULT_COLOUR)
        badge    = f'<span class="badge" style="background:{bg};color:{fg}">{ch}</span>'
        elt_full = entry['elt']
        elt_disp = (elt_full[:45] + '…') if len(elt_full) > 45 else elt_full
        legend_rows.append(
            f'<tr>'
            f'<td>{badge}</td>'
            f'<td><span class="fail-code">"{entry["code"]}"</span></td>'
            f'<td><span class="eid-val">{entry["eid"]}</span></td>'
            f'<td>{legend_tag(entry["cat"])}</td>'
            f'<td><span class="mono-sm" title="{elt_full}">{elt_disp}</span></td>'
            f'<td><span class="lbl-val">{entry["lbl"]}</span></td>'
            f'<td><span class="sig-val">{entry["sig"]}</span></td>'
            f'</tr>'
        )
    legend_html = (
        '\n      '.join(legend_rows) if legend_rows
        else '<tr><td colspan="7" style="color:#5a7a96;padding:12px">No legend entries found.</td></tr>'
    )

    # ── Build JS ─────────────────────────────────────────────────────────────
    num_cols   = len(x_vals)
    clr_map_js = '{' + ','.join(f'"{k}":"{COLOURS.get(k, _DEFAULT_COLOUR)[0]}"' for k in COLOURS) + '}'
    lbl_map_js = '{' + ','.join(f'"{k}":"{"Pass" if k == "." else "Fail " + k}"' for k in COLOURS) + '}'
    js = (_JS_TEMPLATE
          .replace('__COLOUR_MAP__', clr_map_js)
          .replace('__LABEL_MAP__',  lbl_map_js)
          .replace('__NUM_COLS__',   str(num_cols))
          .replace('__Y_DP__',       data['y_dp'])
          .replace('__X_DP__',       data['x_dp'])
          .replace('__Y_UNIT__',     y_axis_unit_label)
          .replace('__X_UNIT__',     x_axis_unit_label))

    # ── Assemble HTML ────────────────────────────────────────────────────────
    return f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Shmoo Plot Report</title>
  <style>{_CSS}</style>
</head>
<body>

<h1>Shmoo Plot Report</h1>
<p class="subtitle">Generated {today}{src_label}</p>

<div class="sweep-params">
  <div class="param-card">
    <div class="axis-tag">Y-Axis (rows)</div>
    <div class="dp-name">{data['y_dp']}</div>
    <div class="range-info">{fmt_range(data['y_start'], data['y_stop'], data['y_step'], y_unit)}</div>
  </div>
  <div class="param-card">
    <div class="axis-tag">X-Axis (columns)</div>
    <div class="dp-name">{data['x_dp']}</div>
    <div class="range-info">{fmt_range(data['x_start'], data['x_stop'], data['x_step'], x_unit)}</div>
  </div>
</div>

<div class="shmoo-section">
  <div class="section-label">Shmoo Grid</div>
  <div class="zoom-toolbar">
    <button id="btn-zoom-out" class="zoom-btn">&#8722;</button>
    <button id="btn-zoom-in"  class="zoom-btn">&#43;</button>
    <button id="btn-fit"      class="zoom-btn zoom-btn-fit">&#9956; Fit to screen</button>
    <button id="btn-reset"    class="zoom-btn">Reset</button>
    <span class="zoom-level-label">Cell: <span id="zoom-level">52px</span></span>
  </div>
  <div class="shmoo-layout">
    <div class="y-axis-label">{data['y_dp']} ({y_axis_unit_label})</div>
    <div class="shmoo-and-xaxis">
      <table class="shmoo">
        <thead><tr>{col_hdrs_html}</tr></thead>
        <tbody>
          {''.join(grid_rows_html)}
        </tbody>
      </table>
      <div class="x-axis-label">{data['x_dp']} ({x_axis_unit_label})</div>
    </div>
    <div class="color-key">
      {''.join(key_item_html(ch) for ch in seen_chars)}
    </div>
  </div>
</div>

<div class="legend-section">
  <div class="section-label">Result Legend</div>
  <table class="legend">
    <thead>
      <tr>
        <th style="width:42px">Code</th>
        <th style="width:130px">Failure ID</th>
        <th style="width:42px">EID</th>
        <th style="width:68px">Category</th>
        <th>Element (elt)</th>
        <th style="width:240px">Label (lbl)</th>
        <th style="width:150px">Signal (sig)</th>
      </tr>
    </thead>
    <tbody>
      {legend_html}
    </tbody>
  </table>
</div>

<div id="shmoo-tooltip"></div>
<footer>Shmoo Report &mdash; {data['y_dp']} vs {data['x_dp']} &mdash; All data preserved from original datalog</footer>
<script>{js}</script>
</body>
</html>
"""


# ─────────────────────────────────────────────────────────────────────────────
# GUI
# ─────────────────────────────────────────────────────────────────────────────

def launch_gui():
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
        from tkinter.scrolledtext import ScrolledText
    except ImportError:
        print('ERROR: tkinter is not available. Use CLI mode instead.', file=sys.stderr)
        sys.exit(1)

    root = tk.Tk()
    root.title('Shmoo → HTML Converter')
    root.configure(bg='#0d1b2a')
    root.minsize(720, 560)

    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('TFrame',  background='#0d1b2a')
    style.configure('TLabel',  background='#0d1b2a', foreground='#d0dde8', font=('Segoe UI', 9))
    style.configure('TButton', background='#1e3a5a', foreground='#d0e8f8',
                    font=('Segoe UI', 9, 'bold'), borderwidth=0, padding=(10, 5))
    style.map('TButton', background=[('active', '#2a5070')])
    style.configure('Accent.TButton', background='#1a6b30', foreground='#b0ffb8',
                    font=('Segoe UI', 9, 'bold'), padding=(14, 6))
    style.map('Accent.TButton', background=[('active', '#27a048')])
    style.configure('TEntry', fieldbackground='#132030', foreground='#d0dde8',
                    insertcolor='#d0dde8', borderwidth=1)

    main = ttk.Frame(root, padding=(16, 14))
    main.pack(fill=tk.BOTH, expand=True)

    # ── Input label + Open button ─────────────────────────────────────────────
    in_row = ttk.Frame(main)
    in_row.pack(fill=tk.X, pady=(0, 4))
    ttk.Label(in_row, text='Input — paste datalog or load from file:',
              foreground='#7ec8e3').pack(side=tk.LEFT)
    ttk.Button(in_row, text='Open file…', command=lambda: _load_file()).pack(side=tk.RIGHT)

    # ── Text area ─────────────────────────────────────────────────────────────
    txt_in = ScrolledText(
        main, height=18,
        font=('Consolas', 9),
        bg='#0f1e2d', fg='#c8dde8',
        insertbackground='white',
        selectbackground='#1e4060',
        relief='flat', borderwidth=1,
        highlightbackground='#1e3448', highlightthickness=1,
    )
    txt_in.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

    # ── Output path row ───────────────────────────────────────────────────────
    out_row = ttk.Frame(main)
    out_row.pack(fill=tk.X, pady=(0, 10))
    ttk.Label(out_row, text='Output HTML:').pack(side=tk.LEFT, padx=(0, 6))
    default_out = os.path.join(os.path.expanduser('~'), 'Desktop', 'shmoo_report.html')
    out_var = tk.StringVar(value=default_out)
    ttk.Entry(out_row, textvariable=out_var, width=56).pack(side=tk.LEFT, fill=tk.X, expand=True)
    ttk.Button(out_row, text='Browse…', command=lambda: _browse_out()).pack(side=tk.LEFT, padx=(6, 0))

    # ── Generate button + status ──────────────────────────────────────────────
    btn_row = ttk.Frame(main)
    btn_row.pack(fill=tk.X)
    status_var = tk.StringVar(value='Ready.')
    status_lbl = ttk.Label(btn_row, textvariable=status_var, foreground='#5a8a6a')
    status_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)
    ttk.Button(btn_row, text='  Generate HTML', style='Accent.TButton',
               command=lambda: _generate()).pack(side=tk.RIGHT)

    # ── Callbacks ─────────────────────────────────────────────────────────────
    def _load_file():
        path = filedialog.askopenfilename(
            title='Open Shmoo Datalog',
            filetypes=[('Text / Log files', '*.txt *.log *.dat'), ('All files', '*.*')],
        )
        if not path:
            return
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
        except Exception as exc:
            messagebox.showerror('Error', f'Could not read file:\n{exc}')
            return
        txt_in.delete('1.0', tk.END)
        txt_in.insert('1.0', content)
        base = os.path.splitext(path)[0]
        out_var.set(base + '_shmoo.html')
        _set_status(f'Loaded: {os.path.basename(path)}', ok=True)

    def _browse_out():
        path = filedialog.asksaveasfilename(
            title='Save HTML report as…',
            defaultextension='.html',
            filetypes=[('HTML files', '*.html'), ('All files', '*.*')],
        )
        if path:
            out_var.set(path)

    def _set_status(msg, ok=True, error=False):
        status_var.set(msg)
        status_lbl.configure(foreground='#3a9a50' if ok else ('#c04040' if error else '#8090a0'))

    def _generate():
        text = txt_in.get('1.0', tk.END).strip()
        if not text:
            messagebox.showwarning('No input', 'Paste or load a datalog first.')
            return
        out_path = out_var.get().strip()
        if not out_path:
            messagebox.showwarning('No output path', 'Specify an output file path.')
            return
        try:
            parsed = parse_datalog(text)
            html   = render_html(parsed, out_path)
            with open(out_path, 'w', encoding='utf-8') as f:
                f.write(html)
            _set_status(f'Saved \u2192 {out_path}', ok=True)
            if messagebox.askyesno('Done', f'HTML report saved:\n{out_path}\n\nOpen in browser?'):
                import webbrowser
                webbrowser.open(out_path)
        except Exception as exc:
            _set_status(f'Error: {exc}', error=True)
            messagebox.showerror('Generation error', str(exc))

    root.mainloop()


# ─────────────────────────────────────────────────────────────────────────────
# CLI / MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog='shmoo_to_html',
        description='Convert a shmoo datalog to a colour-coded HTML report.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  python shmoo_to_html.py sweep.log
  python shmoo_to_html.py sweep.log report.html
  python shmoo_to_html.py -                      # stdin  → stdout
  python shmoo_to_html.py sweep.log -            # file   → stdout
  python shmoo_to_html.py --gui                  # open GUI window
""",
    )
    parser.add_argument('--gui', action='store_true', help='Launch the graphical interface')
    parser.add_argument('input',  nargs='?', default=None,
                        help='Input file (use - for stdin). Omit to launch GUI.')
    parser.add_argument('output', nargs='?', default=None,
                        help='Output HTML file (use - for stdout). Default: <input>.html')
    args = parser.parse_args()

    # GUI mode if --gui or no arguments
    if args.gui or args.input is None:
        launch_gui()
        return

    # Read input
    if args.input == '-':
        text = sys.stdin.read()
        src  = ''
    else:
        with open(args.input, 'r', encoding='utf-8', errors='replace') as f:
            text = f.read()
        src = args.input

    # Parse & render
    parsed = parse_datalog(text)
    html   = render_html(parsed, src)

    # Determine output path
    if args.output == '-':
        sys.stdout.write(html)
        return
    if args.output:
        out_path = args.output
    elif args.input and args.input != '-':
        out_path = os.path.splitext(args.input)[0] + '.html'
    else:
        out_path = 'shmoo_report.html'

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f'Report written to: {out_path}')


if __name__ == '__main__':
    main()
