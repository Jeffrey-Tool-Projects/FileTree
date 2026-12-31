"""Responsive and printable layout for the script-free folder comparison."""

STYLE = """
*{box-sizing:border-box}
:root{--fg:#182f43;--muted:#4d6578;--edge:#d4dfe6;--up:#ac421a;--down:#057068;--ink:#12334d}
body{margin:0;background:#f1f5f7;color:var(--fg);font:16px/1.55 system-ui,"Segoe UI",sans-serif;
 font-variant-numeric:tabular-nums}
main{max-width:1160px;margin:auto;padding:2rem 2.6rem 3rem}
h1,h2,p,ul{margin:0}
h1{font-size:clamp(1.6rem,4vw,2.35rem);line-height:1.26;letter-spacing:-.025em}
h2{font-size:1.25rem;line-height:1.35}
small,.muted,time{font-size:.86rem;color:var(--muted)}
.brand,.heading,.badge,.meta{display:flex;align-items:center;flex-wrap:wrap;gap:.6rem}
.brand{font-size:1.08rem;font-weight:700;color:var(--ink);margin-bottom:1.3rem;letter-spacing:-.02em}
.logo{display:grid;grid-template:1fr 1fr / 1.3fr 1fr;gap:2px;width:1.65rem;height:1.65rem;
 border-radius:5px;overflow:hidden}
.logo i:first-child{grid-row:span 2;background:#145883}
.logo i:nth-child(2){background:#0b9088}.logo i:last-child{background:#df772b}
.heading{justify-content:space-between;gap:.55rem 1rem}
.jump{font-size:.9rem;color:#135887;text-underline-offset:.18em;text-decoration-thickness:.08em}
.jump:hover{color:var(--ink)}.jump:focus-visible{outline:3px solid #135887;outline-offset:4px}
#changes{scroll-margin-top:1rem}.tally{font-weight:600;color:var(--ink)}
.checks{border:0;padding:0;margin:0;min-inline-size:0;min-width:0}
.checks legend,.checks input{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden;margin:0}
.checks label{display:inline-flex;align-items:baseline;justify-content:center;gap:.65rem;margin:0 .35rem .55rem 0;
 background:#fff;border:1px solid #adbfce;border-radius:8px;color:var(--ink);font-size:.9rem;
 padding:.55rem .9rem;max-width:100%;cursor:pointer;overflow-wrap:anywhere}
.checks input:first-of-type+label{margin-left:1.4rem}
.checks label b{font-variant-numeric:tabular-nums}
.checks label:hover{background:#eaf4fa}
.checks input:checked+label{background:var(--ink);color:white;border-color:var(--ink);font-weight:650}
.checks input:focus-visible+label{outline:3px solid #0e649e;outline-offset:2px}
.print-hint{font-size:.82rem;color:var(--muted);margin:.1rem 1.4rem 1rem}
#show-over:checked~.scroll tr[data-check]:not([data-check="over"]),
#show-unknown:checked~.scroll tr[data-check]:not([data-check="unknown"]),
#show-within:checked~.scroll tr[data-check]:not([data-check="within"]){display:none}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.85rem;margin:1.35rem 0 1rem}
.card,section{background:white;border:1px solid var(--edge);border-radius:14px}
.card{padding:1.15rem 1.3rem;display:flex;align-items:flex-start;flex-direction:column;overflow-wrap:anywhere}
.card b{display:block;font-size:clamp(1.45rem,3.2vw,2rem);font-weight:680;letter-spacing:-.025em;line-height:1.3;
 margin:.32rem 0 .16rem;max-width:100%}
.card bdi{margin-top:.65rem;font-size:.92rem}
.card b small{display:block;letter-spacing:0;font-weight:450;margin-top:.2rem}
.net{background:var(--ink);color:white;border-color:var(--ink)}
.net small,.net time{color:#c7dce8}.net .up{color:#ffbb86}.net .down{color:#73e1ce}
.rate{display:flex;align-items:baseline;gap:.3rem .7rem;flex-wrap:wrap;margin-top:auto;padding-top:.5rem}
.bar i{display:block;height:100%;background:currentColor;border-radius:inherit}
section{margin-top:1.4rem;overflow:hidden}
section>header{padding:1.25rem 1.4rem 1rem}
header p{margin-top:.45rem}
.note{font-size:.9rem;padding:.75rem 1.4rem;background:#f7fafb;border-top:1px solid var(--edge);color:var(--muted)}
.warn{border-left:4px solid #c65525;background:#fff0e6;color:#773717;padding:.85rem 1.1rem;font-weight:600}
.meta{list-style:none;gap:.35rem .5rem;padding:0;margin-top:.7rem;overflow-wrap:anywhere}
.meta li{border-radius:5px;background:#edf3f7;color:#334f65;padding:.26rem .6rem;font-size:.83rem}
.scroll{overflow:auto}
table{border-collapse:collapse;width:100%;font-size:.94rem}
th,td{text-align:right;vertical-align:middle;padding:.8rem .7rem;border-top:1px solid #e4ebef}
th:first-child{text-align:left;padding-left:1.4rem}
th:last-child,td:last-child{padding-right:1.4rem}
thead{background:#f7fafb;font-size:.83rem;color:var(--muted)}
tbody th{font-weight:550;min-width:11rem;max-width:24rem;overflow-wrap:anywhere}
tbody tr:hover{background:#f5fafe}
td{white-space:nowrap}td small{display:block}
bdi{overflow-wrap:anywhere;white-space:pre-wrap;unicode-bidi:isolate}
.amount{font-weight:650}
.up{color:var(--up)}.down{color:var(--down)}
.bar{height:.26rem;width:100%;min-width:5rem;margin-top:.32rem;background:#e4ebef;border-radius:5px}
.bar i{margin-left:auto;min-width:2px}
.badge{display:inline-block;font-size:.82rem;padding:.15rem .55rem;border-radius:6px;
 background:#e9eef2;color:#3c5669;font-weight:650}
.over{background:#ffebdf;color:#923600}.ok{background:#ddf5ef;color:#07635c}
.result{white-space:normal;overflow-wrap:anywhere;min-width:8rem;max-width:14rem}
.result small{margin-top:.25rem}
.empty{text-align:center;color:var(--muted);padding:1.5rem}
@media screen and (max-width:800px){
 .checks label,.checks input:first-of-type+label{margin:0 0 .7rem .95rem;max-width:calc(100% - 1.9rem);
  padding:.55rem .7rem;gap:.6rem}
 .print-hint{margin:0 1rem 1rem}
 main{padding:1rem}.grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:.6rem}
 .net{grid-column:1/-1}.card{padding:.8rem}.card b{font-size:1.35rem}.card bdi{font-size:.82rem}
 section>header,.note{padding:1rem}
 thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
 table,tbody{display:block}
 tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.7rem .4rem;
 border-top:1px solid var(--edge);padding:1rem}
 th:first-child,td:last-child,th,td{padding:0;min-width:0;max-width:none;border:0}
 tbody th{grid-column:1/-1}
 td,td:last-child{white-space:normal;overflow-wrap:anywhere;text-align:left}
 td:before{content:attr(data-label);display:block;font-weight:400;color:var(--muted);font-size:.78rem}
 .bar{min-width:0}.bar i{margin:0}
 .delta_growth tbody tr{grid-template-columns:repeat(6,minmax(0,1fr))}
 .delta_growth td{grid-column:span 2}
 .delta_growth td:nth-last-child(-n+2){grid-column:span 3}
 .result small,td small{font-size:.78rem}
 .result span:not(.badge){display:inline-block}
 .empty{grid-column:1/-1}
}
@media (forced-colors:active){
 .checks input:checked+label{border:3px double Highlight;text-decoration:underline}
 .checks input:focus-visible+label{outline-color:CanvasText}
}
@media print{
 @page{margin:11mm;size:portrait}
 html{font-size:10pt}
 body,main{background:white;padding:0;max-width:none}
 .brand{margin-bottom:.6rem}
 .grid,section{margin-top:1rem}
 .card{padding:.85rem}
 .card b{font-size:1.55rem}
 section>header,.note{padding:.6rem .85rem}
 .jump,.print-hint,.checks input,.checks input:not(:checked)+label{display:none}
 .checks legend{position:static;clip-path:none;width:auto;height:auto;float:left;padding-left:.85rem;
  font-size:.9rem;font-weight:600}
 .checks input:checked+label,.checks input:first-of-type+label{margin:0 0 .5rem .7rem;padding:0;
  border:none;background:white;color:var(--ink)}
 th,td{padding:.55rem .35rem}
 th:first-child{padding-left:.85rem}td:last-child,th:last-child{padding-right:.85rem}
 tbody th{min-width:6rem}td{white-space:normal;overflow-wrap:anywhere}
 .result{min-width:6rem}
 section,.scroll{overflow:visible}
 .net,.net small,.net .up,.net .down{background:white;color:var(--ink)}
 tr,.card,header{break-inside:avoid}header,h2{break-after:avoid}
 .bar{display:none}thead{display:table-header-group}
}
"""
