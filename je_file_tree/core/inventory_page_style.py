"""Responsive and print styles for the portable engineering inventory."""

STYLE = """
:root {
  color-scheme: light;
  --ink:#102e43; --muted:#456073; --teal:#00746c; --line:#ccdae1; --pale:#f0f6f8;
  font:16px/1.5 system-ui,'Segoe UI','Microsoft JhengHei','Yu Gothic',sans-serif;
  font-variant-numeric:tabular-nums; background:#edf3f5; color:var(--ink);
}
* {box-sizing:border-box}
body,p,h1,h2,dl,dd {margin:0}
main {width:min(100%,64rem); margin:auto; padding:2.5rem 2rem 1.5rem; overflow-wrap:anywhere}
header {padding:.25rem .15rem 1.3rem}
.mast,footer {display:flex; align-items:center; justify-content:space-between; gap:1em}
.brand {display:flex; align-items:center; gap:.7em; font-size:1.2rem; letter-spacing:-.04em}
.brand::before {content:''; width:.3em; height:.9em; margin-right:.9em; transform:skew(-18deg);
  background:var(--teal); box-shadow:.45em -.2em #128e87,.9em .13em #244c7f}
.complete,.warning {font-size:.85rem; padding:.25em .75em; border:1px solid; border-radius:1em}
.complete {color:#00665d; background:#e2f5ef}
.warning,aside {color:#804410; background:#fff4d9}
aside {padding:1rem; margin-top:1rem; border-left:4px solid #aa5d15}
aside p {color:inherit; font-weight:600}
aside dl {margin:.5em 0 0; font-size:.92rem}
aside dt {color:#804410}
.partial {color:#93460d}
h1 {font-size:clamp(1.7rem,4vw,2.45rem); margin:.8rem 0 .2rem; line-height:1.25; letter-spacing:-.025em}
p,caption,footer,dt {font-size:.94rem; color:var(--muted)}
section {padding:1.55rem 1.7rem; background:white; border:1px solid var(--line); border-radius:.8em}
section+section {margin-top:1rem}
h2 {font-size:1.4rem; margin:0 0 .2rem; line-height:1.3; letter-spacing:-.01em}
.overview {background:var(--ink); border-color:var(--ink); color:white}
.overview p,.overview small,.overview dt {color:#daebef}
.overview p {border-top:1px solid #547586; padding-top:.85rem; margin-top:1.1rem}
dl {display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:1.1rem}
dt {font-weight:600}
dd {font-size:1.2rem; line-height:1.25; font-weight:680; margin-top:.3rem}
.size {display:block}
small {display:block; color:var(--muted); font-size:.79rem; margin-top:.18em; font-weight:450; line-height:1.3}
strong {font-weight:680}
.overview strong {font-size:1.75rem}
.overview dl>div:first-child strong {color:#7aebd8}
.summary {margin-top:1.1rem}
.bar,.meter {display:flex; background:#dde7eb; border-radius:.3rem; overflow:hidden}
.bar {height:1.12rem; margin:1.3rem 0 .75rem}
i {display:inline-block}
.generated {background:#007c70}
.git {background:#bb6617}
.other {background:#42669e}
dt i {width:.72em; height:.72em; margin-right:.45em; border-radius:.12em}
.legend dd {display:flex; gap:.15rem .65rem; flex-wrap:wrap; align-items:baseline}
.share {font-size:.9rem; color:var(--muted); font-weight:550}
.review {display:grid; grid-template-columns:minmax(24%,auto) 1fr; gap:1rem; align-items:center;
  padding:.95rem 1.1rem; margin-top:1.3rem; border-radius:.45rem; background:var(--pale)}
.review b {font-size:.94rem}
.review strong {color:var(--teal); font-size:1.12rem}
table {width:100%; table-layout:fixed; border-spacing:0; text-align:right; margin:0; line-height:1.35}
caption {text-align:left; padding:0 0 1rem; line-height:1.5}
tr>:first-child {text-align:left; padding-left:0; width:30%}
tr>:nth-child(2) {width:16%}
tr>:last-child {padding-right:0}
td,th {padding:.85rem .5rem; border-bottom:1px solid var(--line)}
thead th {color:var(--muted); font-size:.9rem; vertical-align:bottom; padding:.5rem}
.meter {height:.42rem; margin-top:.4rem; width:87%}
.meter i {background:var(--teal)}
.field {display:none}
.total>* {border:0; padding-bottom:.1rem; font-weight:700}
footer {margin:.95rem .15rem 0; font-size:.86rem}
@media screen and (max-width:48rem) {
  main {padding:1.35rem 1rem}
  section {padding:1.25rem}
  .overview strong {font-size:1.35rem}
  dl {gap:.8rem}
  td,th {padding:.75em .3em}
}
@media screen and (max-width:38rem) {
  main {padding:1.25rem .65rem}
  header {padding-inline:.45rem}
  section {padding:1rem}
  dl,.review {grid-template-columns:minmax(0,1fr)}
  dl>div {display:flex; justify-content:space-between; align-items:baseline; gap:.6rem}
  dd {margin:0; text-align:right; font-size:1.08rem; flex-shrink:0; max-width:60%}
  .legend dd {flex-direction:column; align-items:flex-end}
  .overview dl>div+div {padding-top:.6rem; border-top:1px solid #466679}
  .overview p {margin-top:.8rem}
  .review {gap:.6rem}
  .review>div:first-child {display:flex; flex-wrap:wrap; justify-content:space-between; gap:.25rem .75rem}
  .review>div:first-child .size {text-align:right}
  table,caption,tbody {display:block}
  thead {position:absolute; height:1px; width:1px; clip-path:inset(50%); overflow:hidden}
  tbody tr {display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:.45rem .65rem;
    border-top:1px solid var(--line); padding:.85rem 0; font-size:.94rem}
  tbody tr>:first-child,tbody tr>:nth-child(2) {width:auto}
  td,th,.total>* {padding:0; border:0}
  td:nth-child(3) {text-align:left}
  .field {display:block; color:var(--muted); font-weight:500; font-size:.8rem; margin-bottom:.15rem}
  td:nth-child(2) .field {display:inline; margin-right:.45rem}
  table small {font-size:.74rem}
  .meter {width:100%}
  .total {padding-bottom:0; color:var(--teal)}
}
@page {margin:11mm}
@media print {
  :root {font-size:9.5pt; background:white}
  * {print-color-adjust:exact; -webkit-print-color-adjust:exact}
  main {padding:0}
  header {padding:0 0 .55rem}
  aside {padding:.35rem .6rem; margin-top:.4rem}
  aside dl {margin-top:.15rem}
  aside dl>div {display:flex; align-items:baseline; gap:.45rem}
  h1 {font-size:1.7rem; margin:.25rem 0}
  h2 {font-size:1.25rem; break-after:avoid}
  section {border-radius:0; padding:.6rem .9rem}
  section+section {margin-top:.5rem}
  .overview {color:var(--ink); background:white; border-color:var(--line)}
  .overview p,.overview dt,.overview small {color:var(--muted)}
  .overview dl>div:first-child strong {color:var(--teal)}
  .overview strong {font-size:1.32rem}
  .overview p {border-color:var(--line); margin-top:.6rem; padding-top:.45rem}
  dd {font-size:1rem}
  .summary,.review {margin-top:.7rem}
  .review {padding:.45rem .7rem}
  .bar {height:.75rem; margin:.7rem 0 .45rem}
  .meter {height:.33rem; margin-top:.14em}
  tr,header,.overview,.summary,.review,.legend,section:nth-of-type(2) {break-inside:avoid}
  caption {padding-bottom:.3rem; break-after:avoid}
  tbody tr:nth-last-child(2) {break-after:avoid}
  td,th,thead th {padding:.29rem .4rem}
  footer {margin-top:.6rem}
}
"""
