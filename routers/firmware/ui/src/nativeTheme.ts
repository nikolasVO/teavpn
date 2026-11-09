// Appearance only. Native LuCI owns routing, session controls, RPC and forms.
export const nativeTheme = `
:root { color-scheme:dark; --tea-bg:#050807; --tea-surface:#0b100d; --tea-raised:#111a14; --tea-text:#e8ece8; --tea-muted:#919b94; --tea-border:#35453b; --tea-accent:#9fb98b; --tea-blue:#b0c99d; --tea-on-accent:#10200c; --tea-danger:#e2a69c; }
:root[data-tea-theme=light] { color-scheme:light; --tea-bg:#f3f5ef; --tea-surface:#fafcf6; --tea-raised:#e6ecdf; --tea-text:#19271d; --tea-muted:#5d6d61; --tea-border:#b5c2af; --tea-blue:#46643a; --tea-on-accent:#19271d; --tea-danger:#a14338; }
html,body { background:var(--tea-surface)!important; color:var(--tea-text); font-family:ui-monospace,"SFMono-Regular",Menlo,Monaco,Consolas,"Liberation Mono",monospace; font-size:14px; min-height:0!important; height:auto!important; }
body { margin:0; padding:0 0 22px; }
*,*::before,*::after { box-sizing:border-box; }
a,a:hover { color:var(--tea-blue); }
header { background:var(--tea-bg)!important; border:0!important; border-bottom:1px solid var(--tea-border)!important; box-shadow:none!important; padding:12px 20px!important; min-height:50px; }
header .brand { display:none!important; }
header .fill { background:var(--tea-bg)!important; background-image:none!important; box-shadow:none!important; }
header .container { width:100%; max-width:none; margin:0; padding-left:0; padding-right:0; background:transparent!important; }
header .nav { margin-left:0!important; }
header .nav>li>a { font-size:13px; color:var(--tea-muted); text-shadow:none!important; border-radius:4px; }
header .nav>li.active>a,header .nav>li>a:hover { color:var(--tea-blue); background:var(--tea-raised); box-shadow:none; }
header .dropdown-menu { background:var(--tea-surface); border:1px solid var(--tea-border); border-radius:5px; box-shadow:0 8px 26px #0003; }
header .dropdown-menu a { font-size:13px; color:var(--tea-text); }
#maincontent.container,body>.container { width:100%; max-width:none; margin:0; padding:22px 24px; }
#maincontent h2 { color:var(--tea-text); font-size:22px; font-weight:500; line-height:1.5; margin:4px 0 20px; letter-spacing:-.03em; }
h3,h4,.cbi-section>legend { color:var(--tea-text); font-weight:500; }
h3,.cbi-section>legend { font-size:16px; }
#tabmenu { margin-bottom:22px; }
.tabs,.cbi-tabmenu { border-color:var(--tea-border); }
.tabs>li>a,.cbi-tabmenu>li>a { color:var(--tea-muted); font-size:13px; text-shadow:none; }
.tabs>li.active>a,.cbi-tabmenu>li.cbi-tab>a { color:var(--tea-blue); background:var(--tea-surface); border-color:var(--tea-border); }
.cbi-section,.cbi-section-node { background:var(--tea-surface); border-radius:5px; box-shadow:none; }
.cbi-section,.cbi-section-table { border-color:var(--tea-border); }
.cbi-section-descr,.cbi-value-description { color:var(--tea-muted); font-size:12px; line-height:1.8; }
.cbi-value-title { color:var(--tea-muted); font-weight:400; font-size:13px; }
input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]),select,textarea { min-height:44px; border:1px solid var(--tea-border); border-radius:4px; background:var(--tea-bg); color:var(--tea-text); font-family:inherit; box-shadow:none; }
input:focus-visible,select:focus-visible,textarea:focus-visible,button:focus-visible,a:focus-visible { outline:2px solid var(--tea-blue); outline-offset:3px; }
input[type=checkbox],input[type=radio] { accent-color:var(--tea-accent); }
button,.btn,.cbi-button { font-family:inherit; border-radius:4px; min-height:40px; color:var(--tea-text); background:var(--tea-bg); border:1px solid var(--tea-border); text-shadow:none; box-shadow:none; }
.cbi-button-apply,.cbi-button-save,.cbi-button-positive,.btn-primary { color:var(--tea-on-accent); border-color:var(--tea-accent); background:var(--tea-accent); }
.cbi-button-negative,.cbi-button-remove,.btn-danger { color:var(--tea-danger); background:var(--tea-bg); border-color:var(--tea-danger); }
.table .tr,table tr { border-color:var(--tea-border); }
.table .th,table th { background:var(--tea-bg); color:var(--tea-muted); font-size:12px; font-weight:400; }
.table .td,table td { font-size:13px; color:var(--tea-text); }
.cbi-page-actions { border-color:var(--tea-border); padding-top:20px; }
#modal_overlay .modal,.modal { background:var(--tea-surface); color:var(--tea-text); border:1px solid var(--tea-border); border-radius:6px; }
#maincontent>footer,body>footer,body>.container>footer { color:var(--tea-muted); border-color:var(--tea-border); font-size:11px; }
@media(max-width:800px) { #maincontent.container,body>.container { padding:18px 14px; } header { padding:9px 12px!important; } #maincontent h2 { font-size:20px; } input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]),select,textarea { font-size:16px; } header .nav>li>a,.table .td,table td { font-size:12px; } }
@media(prefers-reduced-motion:reduce) { *,*::before,*::after { animation:none!important; transition:none!important; } }
`;
