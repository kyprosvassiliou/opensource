"""A single-file HTML view of the year: tax position, disposals, open lots.

Built around one Cyprus rule that generic tools get wrong here: losses offset
only crypto disposal gains of the *same* year, and then expire.  There is no
carry-forward.  So the useful question is never "how much unrealised loss do I
hold" but "how much gain is exposed this year" - harvesting beyond that figure
achieves nothing at all.

Prices are typed into the page rather than fetched, so it stays offline.
"""
from __future__ import annotations

import html
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .money import to_cents

ZERO = Decimal("0")


def harvest_headroom(net_gain: Decimal) -> Decimal:
    """Loss worth realising this year. Beyond this, it expires unused."""
    return net_gain if net_gain > ZERO else ZERO


def _positions(result):
    agg: dict[str, dict] = defaultdict(lambda: {"qty": ZERO, "cost": ZERO, "lots": 0})
    for asset, lots in result.open_lots.items():
        for lot in lots:
            a = agg[asset]
            a["qty"] += lot.quantity
            a["cost"] += lot.eur_cost
            a["lots"] += 1
    return sorted(agg.items(), key=lambda kv: -kv[1]["cost"])


def _rows(positions) -> str:
    out = []
    for asset, p in positions:
        a = html.escape(asset)
        out.append(
            f'<tr data-asset="{a}">'
            f"<td>{a}</td>"
            f'<td class="n">{p["qty"]:.8f}</td>'
            f'<td class="n">{to_cents(p["cost"])}</td>'
            f'<td class="n">{p["lots"]}</td>'
            f'<td><input type="number" step="any" placeholder="price"'
            f' data-price-for="{a}" data-qty="{p["qty"]}" data-cost="{p["cost"]}"></td>'
            f'<td class="n val">-</td><td class="n pl">-</td></tr>'
        )
    return "\n".join(out)


def _disposal_rows(result, year: int) -> str:
    out = []
    for d in result.disposals:
        if d.timestamp_utc.year != year:
            continue
        cls = "neg" if d.gain < ZERO else "pos"
        out.append(
            f"<tr><td>{d.timestamp_utc.date()}</td><td>{html.escape(d.asset)}</td>"
            f'<td class="n">{d.quantity:.8f}</td>'
            f'<td class="n">{to_cents(d.eur_proceeds)}</td>'
            f'<td class="n">{to_cents(d.eur_cost)}</td>'
            f'<td class="n {cls}">{to_cents(d.gain)}</td>'
            f"<td>{'20E' if d.in_scope else 'outside 20E'}</td></tr>"
        )
    return "\n".join(out)


def write_dashboard(path: Path, summary, result, classified) -> None:
    positions = _positions(result)
    headroom = harvest_headroom(summary.net_gain)
    income_total = sum(summary.income_by_category.values(), ZERO)
    income_rows = "\n".join(
        f"<tr><td>{html.escape(c)}</td><td class='n'>{to_cents(v)}</td></tr>"
        for c, v in sorted(summary.income_by_category.items())
    ) or "<tr><td colspan='2'>none</td></tr>"
    exc = defaultdict(int)
    for e in result.exceptions:
        exc[e.code] += 1
    exc_rows = "\n".join(
        f"<tr><td>{html.escape(k)}</td><td class='n'>{v}</td></tr>"
        for k, v in sorted(exc.items())
    ) or "<tr><td colspan='2'>none</td></tr>"

    lost_total = sum((l.eur_cost for l in result.lost), ZERO)
    lost_card = (f'<div class="card"><span>Lost, not sold</span>'
                 f'<b>{to_cents(lost_total)}</b></div>') if result.lost else ""
    stamp = "PROVISIONAL" if summary.provisional else "final"
    built = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Cyprus Article 20E &mdash; {summary.year}</title>
<style>
 :root {{ color-scheme: light dark; }}
 body {{ font: 15px/1.5 -apple-system, Segoe UI, Roboto, sans-serif;
        margin: 0 auto; max-width: 1100px; padding: 2rem 1.5rem 4rem; }}
 h1 {{ font-size: 1.5rem; margin: 0 0 .25rem; }}
 .sub {{ opacity: .65; font-size: .85rem; margin-bottom: 2rem; }}
 .cards {{ display: grid; grid-template-columns: repeat(auto-fit,minmax(170px,1fr));
           gap: .75rem; margin-bottom: 2rem; }}
 .card {{ border: 1px solid rgba(128,128,128,.3); border-radius: 10px; padding: .9rem 1rem; }}
 .card b {{ display: block; font-size: 1.45rem; font-variant-numeric: tabular-nums; }}
 .card span {{ font-size: .78rem; opacity: .7; text-transform: uppercase;
               letter-spacing: .04em; }}
 .flag {{ border-color: #c89000; }}
 table {{ border-collapse: collapse; width: 100%; margin: .5rem 0 2rem;
          font-variant-numeric: tabular-nums; }}
 th, td {{ text-align: left; padding: .4rem .6rem; border-bottom: 1px solid rgba(128,128,128,.2); }}
 th {{ font-size: .78rem; text-transform: uppercase; letter-spacing: .04em; opacity: .7; }}
 td.n, th.n {{ text-align: right; }}
 .pos {{ color: #1a7f37; }} .neg {{ color: #c0392b; }}
 input {{ width: 7rem; padding: .2rem .4rem; }}
 .note {{ border-left: 3px solid #c89000; padding: .6rem .9rem; margin: 0 0 2rem;
          background: rgba(200,144,0,.07); font-size: .9rem; }}
 h2 {{ font-size: 1rem; text-transform: uppercase; letter-spacing: .05em;
       opacity: .75; margin: 2rem 0 .25rem; }}
</style></head><body>
<h1>Cyprus Article 20E &mdash; tax year {summary.year}</h1>
<div class="sub">{stamp} &middot; built {built} &middot; figures in EUR</div>

<div class="cards">
 <div class="card"><span>Net gain</span><b>{to_cents(summary.net_gain)}</b></div>
 <div class="card"><span>Tax at 8%</span><b>{to_cents(summary.tax_due)}</b></div>
 <div class="card"><span>Income (separate)</span><b>{to_cents(income_total)}</b></div>
 <div class="card flag"><span>Harvest headroom</span><b id="headroom">{to_cents(headroom)}</b></div>
 {lost_card}
</div>

<div class="note">
<b>Harvesting beyond the headroom is wasted.</b> In Cyprus a crypto loss offsets only
crypto disposal gains of the <i>same</i> tax year. Unused losses expire on 31 December
&mdash; they do not <b>carry forward</b>, carry back, or offset other income. Realising
more than {to_cents(headroom)} of losses this year reduces your tax by nothing, and the
maximum this year's harvesting can save you is {to_cents(summary.tax_due)}.
Realising a loss also means giving up the position.
</div>

<h2>Open positions</h2>
<p class="sub">Type a current price to see unrealised profit and loss. Nothing is
fetched; the page makes no network requests.</p>
<table><thead><tr>
<th>Asset</th><th class="n">Quantity</th><th class="n">Cost (EUR)</th><th class="n">Lots</th>
<th>Price (EUR)</th><th class="n">Value</th><th class="n">Unrealised</th>
</tr></thead><tbody>
{_rows(positions)}
</tbody><tfoot><tr><th>Total</th><th></th>
<th class="n">{to_cents(sum((p['cost'] for _, p in positions), ZERO))}</th>
<th class="n">{sum(p['lots'] for _, p in positions)}</th><th></th>
<th class="n" id="totval">-</th><th class="n" id="totpl">-</th></tr></tfoot></table>

<h2>Disposals in {summary.year}</h2>
<table><thead><tr><th>Date</th><th>Asset</th><th class="n">Quantity</th>
<th class="n">Proceeds</th><th class="n">Cost</th><th class="n">Gain</th><th>Scope</th>
</tr></thead><tbody>
{_disposal_rows(result, summary.year)}
</tbody></table>

<h2>Income &mdash; taxed separately, not at 8%</h2>
<table><thead><tr><th>Category</th><th class="n">EUR</th></tr></thead>
<tbody>{income_rows}</tbody></table>

<h2>Needs attention</h2>
<table><thead><tr><th>Exception</th><th class="n">Rows</th></tr></thead>
<tbody>{exc_rows}</tbody></table>
<p class="sub">Rows awaiting your judgement: {len(classified.needs_review)}.
This page is a working view, not tax advice.</p>

<script>
(function () {{
  function recalc() {{
    var totVal = 0, totPl = 0, any = false;
    document.querySelectorAll('input[data-price-for]').forEach(function (el) {{
      var row = el.closest('tr');
      var price = parseFloat(el.value);
      var qty = parseFloat(el.dataset.qty), cost = parseFloat(el.dataset.cost);
      var valCell = row.querySelector('.val'), plCell = row.querySelector('.pl');
      if (!isFinite(price)) {{ valCell.textContent = '-'; plCell.textContent = '-';
                               plCell.className = 'n pl'; return; }}
      any = true;
      var value = price * qty, pl = value - cost;
      totVal += value; totPl += pl;
      valCell.textContent = value.toFixed(2);
      plCell.textContent = pl.toFixed(2);
      plCell.className = 'n pl ' + (pl < 0 ? 'neg' : 'pos');
    }});
    document.getElementById('totval').textContent = any ? totVal.toFixed(2) : '-';
    var tp = document.getElementById('totpl');
    tp.textContent = any ? totPl.toFixed(2) : '-';
    tp.className = 'n ' + (any && totPl < 0 ? 'neg' : 'pos');
  }}
  document.addEventListener('input', function (e) {{
    if (e.target.matches('input[data-price-for]')) recalc();
  }});
}})();
</script>
</body></html>
"""
    Path(path).write_text(doc, encoding="utf-8")
