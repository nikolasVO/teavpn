import {useEffect,useState} from 'react';
import {Link,useParams} from 'react-router-dom';
import axios from 'axios';import {API} from '../App';
import {Card,CardContent} from '../components/ui/card';
export default function SuccessPage(){
 const {orderId}=useParams();const [order,setOrder]=useState(null),[error,setError]=useState('');
 useEffect(()=>{let active=true;const load=async()=>{try{const response=await axios.get(`${API}/user/orders`);if(active){setOrder(response.data.find(o=>o.id===orderId)||null);setError('');}}catch{if(active)setError('Не удалось проверить заказ. Попробуйте обновить страницу.');}};load();const timer=setInterval(load,5000);return()=>{active=false;clearInterval(timer);};},[orderId]);
 const delivered=order?.status==='delivered',paid=['paid','provisioning','completed'].includes(order?.status);
 return <main className="min-h-screen bg-background p-6 flex items-center justify-center"><Card className="w-full max-w-md"><CardContent className="p-6 space-y-6"><h1 className="text-2xl font-semibold">{delivered?'VPN-профили готовы':paid?'Оплата подтверждена':'Проверяем оплату'}</h1><p>{error || (delivered?'Доступ настроен на VPN-узлах. Ссылки доступны в разделе «Мой VPN».':paid?'Для подписки создаются профили. Подарок доступен для передачи в истории подарков.':'Возврат со страницы банка ещё не подтверждает платёж. Ждём проверку провайдера; повторно платить не нужно.')}</p>{order&&<p className="text-sm text-muted-foreground">Заказ: {order.id}<br/>Сумма: {order.amount} {order.currency}</p>}<Link className="block text-primary" to="/my-vpns">Мой VPN →</Link><Link className="block text-primary" to="/gifts/history">История подарков →</Link><Link className="block" to="/">В магазин</Link></CardContent></Card></main>;
}
