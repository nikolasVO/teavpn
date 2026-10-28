import {useState} from 'react';
import {useLocation,useParams} from 'react-router-dom';
import axios from 'axios';
import {toast} from 'sonner';
import {Shield} from 'lucide-react';
import {Button} from '../components/ui/button';
import {Input} from '../components/ui/input';
import {Card,CardContent,CardHeader,CardTitle,CardDescription} from '../components/ui/card';
import {API} from '../App';

export default function InvitationScreen({onSuccess}){
 const params=useParams(),location=useLocation();
 const invitation=location.pathname.startsWith('/join/') ? params.code || '' : '';
 const [register,setRegister]=useState(Boolean(invitation)),[email,setEmail]=useState(''),[password,setPassword]=useState(''),[name,setName]=useState(''),[code,setCode]=useState(invitation),[busy,setBusy]=useState(false);
 const submit=async(event)=>{
  event.preventDefault();setBusy(true);
  try{
   const tg=window.Telegram?.WebApp;
   const payload=register ? {email,password,name,invitation_code:code,init_data:tg?.initData || null} : {email,password};
   const result=await axios.post(`${API}/auth/${register?'register-invite':'login-email'}`,payload);
   localStorage.setItem('vpn_token',result.data.token);localStorage.setItem('vpn_user',JSON.stringify(result.data.user));
   axios.defaults.headers.common.Authorization=`Bearer ${result.data.token}`;
   onSuccess(result.data);
  }catch(error){toast.error(error.response?.data?.detail || 'Не удалось войти. Попробуйте ещё раз.');}
  finally{setBusy(false);}
 };
 return <div className="min-h-screen bg-background flex items-center justify-center p-4"><Card className="w-full max-w-md border-primary/20"><CardHeader className="text-center space-y-2"><Shield className="w-8 h-8 text-primary mx-auto"/><CardTitle>TEA CLUB</CardTitle><CardDescription>{register?'Регистрация по приглашению':'Вход в личный кабинет'}</CardDescription></CardHeader><CardContent><form onSubmit={submit} className="space-y-4">
 {register && <><label className="block text-sm">Код приглашения<Input value={code} onChange={e=>setCode(e.target.value)} required autoComplete="off" maxLength={64}/></label><label className="block text-sm">Имя<Input value={name} onChange={e=>setName(e.target.value)} required minLength={2} maxLength={100} autoComplete="name"/></label></>}
 <label className="block text-sm">Email<Input type="email" value={email} onChange={e=>setEmail(e.target.value)} required autoComplete="email"/></label>
 <label className="block text-sm">Пароль<Input type="password" value={password} onChange={e=>setPassword(e.target.value)} required minLength={register?8:1} autoComplete={register?'new-password':'current-password'}/></label>
 <Button className="w-full" disabled={busy}>{busy?'Подождите…':register?'Создать аккаунт':'Войти'}</Button>
 <Button type="button" variant="ghost" className="w-full" onClick={()=>setRegister(!register)}>{register?'Уже есть аккаунт — войти':'У меня есть приглашение'}</Button>
 <p className="text-xs text-muted-foreground">VPN-профили появятся после подтверждения оплаты или активации приглашения. <a href="/downloads/">Скачать приложения</a></p>
 </form></CardContent></Card></div>;
}
