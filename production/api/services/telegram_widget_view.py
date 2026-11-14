"""Public, self-contained Telegram Widget catalog (profile 1).

Choices live only in this message on this device. Checkout remains in the Mini
App; this view never sends queries, creates an order, or contains account data.
"""
import html
import zlib

from services.commerce import ROUTER_PRICES, VPN_PRICES


def _escape(value):
    return html.escape(str(value), quote=True)


def _panel(key, title, description, prices, details, visible=False):
    first_month, first_price = next(iter(prices.items()))
    options = "".join(
        '<button class="term' + (' selected' if month == first_month else '')
        + '" data-month="' + _escape(month) + '" data-price="' + _escape(price)
        + '">' + _escape(month) + ' мес.</button>'
        for month, price in prices.items()
    )
    return (
        '<section class="plan" id="plan-' + _escape(key) + '" style="display:'
        + ('block' if visible else 'none') + '"><h3>' + _escape(title)
        + '</h3><p class="description">' + _escape(description)
        + '</p><div class="terms">' + options + '</div><div class="price">'
        + '<strong class="amount">' + _escape(first_price) + ' ₽</strong>'
        + '<span class="period">за ' + _escape(first_month) + ' мес.</span></div>'
        + '<p class="details">' + _escape(details) + '</p></section>'
    )


def storefront_html():
    """Render authoritative RUB prices and enforce Telegram's UTF-8 limits."""
    panels = (
        _panel('vpn', 'VPN на ваших устройствах', 'До 5 устройств · 500 ГБ в месяц на аккаунт',
               VPN_PRICES, '+ устройство: 200 ₽/мес. · +100 ГБ: 100 ₽', visible=True)
        + _panel('max', 'Роутер 350 + VPN', 'Модель до 350 Мбит/с. Скорость VPN зависит от сети.',
                 ROUTER_PRICES['max'], 'Нужен адрес доставки. Стоимость и срок доставки уточняются до оплаты.')
        + _panel('ultra', 'Роутер 1000 + VPN', 'Модель до 1000 Мбит/с. Скорость VPN зависит от сети.',
                 ROUTER_PRICES['ultra'], 'Нужен адрес доставки. Стоимость и срок доставки уточняются до оплаты.')
    )
    document = '''<style>
*{box-sizing:border-box}body{margin:0;padding:14px;font:14px/1.4 system-ui,sans-serif;color:var(--tg-theme-text-color,#17212b);background:var(--tg-theme-bg-color,#fff)}
.header{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px}h2{margin:0;font-size:1.45em}.badge,.description,.period,.details,.footer{color:var(--tg-theme-hint-color,#677785)}.badge{font-size:.8em}
.tabs,.terms{display:flex;gap:6px}button{font:inherit;border:0;cursor:pointer;color:var(--tg-theme-text-color,#17212b);background:var(--tg-theme-secondary-bg-color,#edf1f5);border-radius:9px;padding:10px 5px;min-height:40px}
.tabs button{flex:1;font-size:.85em}.terms button{flex:1}.selected{background:var(--tg-theme-button-color,#2481cc);color:var(--tg-theme-button-text-color,#fff)}
.plan{margin-top:15px}h3{font-size:1.05em;margin:0 0 5px}.description{font-size:.9em;min-height:39px;margin:0 0 12px}.price{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 9px;margin:14px 0 8px}.amount{font-size:2.1em;line-height:1.15;white-space:nowrap}.period{font-size:.9em;white-space:nowrap}.details{font-size:.85em;margin:0;min-height:36px}.footer{font-size:.8em;margin:15px 0 0;padding-bottom:max(0px,env(safe-area-inset-bottom));padding-right:var(--tg-content-safe-area-corner-right,0px);padding-left:var(--tg-content-safe-area-corner-left,0px)}
</style><div class="header"><h2>TeaVPN</h2><span class="badge">Каталог · ₽</span></div>
<div class="tabs"><button class="selected" data-plan="vpn">VPN</button><button data-plan="max">Роутер 350</button><button data-plan="ultra">Роутер 1000</button></div>''' + panels + '''
<p class="footer">Оформление — кнопкой под сообщением. Выберите тариф ещё раз в Mini App. Оплата пока недоступна.</p>
<script>
(function(){
var selected='vpn',months={vpn:'1',max:'3',ultra:'3'};
var tabs=document.querySelectorAll('[data-plan]');
function save(){try{localStorage.setItem('teavpn-catalog',JSON.stringify({plan:selected,months:months}));}catch(e){}}
function chooseTerm(panel,month){
 var buttons=panel.querySelectorAll('[data-month]');
 for(var i=0;i<buttons.length;i++){
  var b=buttons[i],active=b.dataset.month===month;
  b.classList.toggle('selected',active);
  if(active){panel.querySelector('.amount').textContent=b.dataset.price+' ₽';panel.querySelector('.period').textContent='за '+month+' мес.';}
 }
}
function draw(){
 for(var i=0;i<tabs.length;i++){
  var key=tabs[i].dataset.plan,panel=document.getElementById('plan-'+key);
  tabs[i].classList.toggle('selected',selected===key);
  panel.style.display=selected===key?'block':'none';
  chooseTerm(panel,months[key]);
 }
}
try{
 var saved=JSON.parse(localStorage.getItem('teavpn-catalog'));
 if(saved&&['vpn','max','ultra'].indexOf(saved.plan)>=0){
  selected=saved.plan;
  for(var key in months){
   var available=key==='vpn'?['1','3']:['3','6','12'];
   if(saved.months&&available.indexOf(saved.months[key])>=0)months[key]=saved.months[key];
  }
 }
}catch(e){}
for(var i=0;i<tabs.length;i++)tabs[i].addEventListener('click',function(){selected=this.dataset.plan;draw();save();});
var plans=['vpn','max','ultra'];
for(var p=0;p<plans.length;p++)(function(key){
 var panel=document.getElementById('plan-'+key),buttons=panel.querySelectorAll('[data-month]');
 for(var i=0;i<buttons.length;i++)buttons[i].addEventListener('click',function(){months[key]=this.dataset.month;chooseTerm(panel,months[key]);save();});
})(plans[p]);
draw();
})();
</script>'''
    raw = document.encode('utf-8')
    if b'\0' in raw or len(raw) > 32768 or len(zlib.compress(raw, 9)) > 4096:
        raise ValueError('Telegram widget exceeds size limits')
    return document
