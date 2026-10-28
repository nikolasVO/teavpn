import {useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import axios from 'axios';
import {toast} from 'sonner';
import {Shield,ArrowLeft,Copy,Download} from 'lucide-react';
import {Button} from '../components/ui/button';
import {Card,CardContent} from '../components/ui/card';
import {useAuth,API} from '../App';
export default function MyVPNsPage(){
 const {logout}=useAuth();const [profiles,setProfiles]=useState([]),[certs,setCerts]=useState([]),[loading,setLoading]=useState(true);
 const load=async()=>{try{const [p,c]=await Promise.all([axios.get(`${API}/user/vpn-access`),axios.get(`${API}/user/certificates`)]);setProfiles(p.data);setCerts(c.data);}catch(e){toast.error(e.response?.data?.detail || 'Не удалось загрузить профили');}finally{setLoading(false);}};
 useEffect(()=>{load();const t=setInterval(load,15000);return()=>clearInterval(t);},[]);
 const renew=async(c)=>{try{await axios.post(`${API}/certificates/${c.id}/auto-renew`,null,{params:{enabled:!c.auto_renew}});toast.success(c.auto_renew?'Автопродление выключено':'Автопродление с баланса USD включено для всех устройств подписки');await load();}catch(e){toast.error(e.response?.data?.detail || 'Не удалось изменить автопродление');}};
 return <main className="min-h-screen bg-background p-4"><div className="max-w-md mx-auto space-y-6"><header className="flex items-center justify-between"><Link to="/" aria-label="Магазин"><ArrowLeft/></Link><h1 className="text-2xl font-semibold">Мой VPN</h1><Button variant="ghost" onClick={logout}>Выйти</Button></header><p className="text-sm text-muted-foreground">Подписка появится после подтверждения оплаты и настройки всех узлов. Ссылки содержат доступ к VPN — сохраняйте их в секрете.</p>
 {loading?<p>Загрузка…</p>:profiles.length===0?<Card><CardContent className="p-6 space-y-4"><Shield className="text-primary"/><p>Активных профилей пока нет.</p><Link to="/">Оформить подписку</Link></CardContent></Card>:profiles.map(p=>{const c=certs.find(c=>c.id===p.id);return <Card key={p.id}><CardContent className="p-6 space-y-4"><h2 className="text-xl font-semibold">{p.name}</h2><p>{p.status==='active'?'Готов к подключению':'Доступ пока недоступен'}</p><p className="text-sm text-muted-foreground">До {p.expires_at?new Date(p.expires_at).toLocaleString('ru-RU'):'без ограничения'}. Использовано {(p.traffic_used_bytes/1073741824).toFixed(2)} ГБ{p.traffic_limit_gb?` из ${p.traffic_limit_gb}`:''}.</p>{p.subscription_url&&<><Button className="w-full" onClick={async()=>{try{await navigator.clipboard.writeText(p.subscription_url);toast.success('Ссылка скопирована');}catch{toast.error('Буфер обмена недоступен');}}}><Copy className="w-4 h-4 mr-2"/>Скопировать подписку</Button><a className="block text-primary" href={p.config_url} download="teavpn.json"><Download className="inline w-4 h-4 mr-2"/>Скачать конфигурацию JSON</a></>}{c&&p.status==='active'&&<Button variant="outline" className="w-full" onClick={()=>renew(c)}>{c.auto_renew?'Выключить':'Включить'} продление с баланса USD</Button>}</CardContent></Card>})}
 {certs.some(c=>c.status==='expired')&&<p className="text-sm text-muted-foreground">В истории есть истёкшие профили. Они не предоставляют доступ к текущей VPN-сети.</p>}
 <Link className="block text-primary" to="/instructions">Как подключиться</Link><a className="block text-primary" href="/downloads/">Приложения TEA VPN</a><p className="text-xs text-muted-foreground">Автопродление оплачивает весь набор устройств подписки один раз с баланса USD. При недостатке средств списание не выполняется.</p></div></main>;
}
