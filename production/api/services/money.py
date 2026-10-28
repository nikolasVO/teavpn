"""Money is stored in minor units. Exchange rates must come from central banks."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import datetime, timezone
import xml.etree.ElementTree as ET
import httpx
from fastapi import HTTPException
_CACHE = None


def decimal(value):
    try:
        result=Decimal(str(value))
        if not result.is_finite(): raise ValueError()
        return result
    except (InvalidOperation,ValueError,TypeError): raise HTTPException(400,'Invalid monetary amount')


def minor(value):
    return int((decimal(value)*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def convert(amount_minor, source, target, rates):
    if source not in ('USD','KZT','RUB') or target not in ('USD','KZT','RUB'):raise HTTPException(400,'Unsupported currency')
    value=Decimal(amount_minor)/decimal(rates[source])*decimal(rates[target])
    return int(value.quantize(Decimal('1'),rounding=ROUND_HALF_UP))


async def central_bank_rates():
    global _CACHE
    now=datetime.now(timezone.utc)
    if _CACHE and (now-_CACHE[0]).total_seconds()<3600:return _CACHE[1]
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            n=await client.get('https://nationalbank.kz/rss/get_rates.cfm',params={'fdate':now.strftime('%d.%m.%Y')});n.raise_for_status()
            c=await client.get('https://www.cbr.ru/scripts/XML_daily.asp');c.raise_for_status()
        nroot=ET.fromstring(n.content);croot=ET.fromstring(c.content)
        kzt=next(decimal(x.findtext('description').replace(',','.'))/decimal(x.findtext('quant') or '1') for x in nroot.findall('.//item') if x.findtext('title')=='USD')
        rub=next(decimal(x.findtext('Value').replace(',','.'))/decimal(x.findtext('Nominal')) for x in croot.findall('.//Valute') if x.findtext('CharCode')=='USD')
        # Reject stale publisher data, including silently cached holiday/weekend responses older than a week.
        cdate=datetime.strptime(croot.attrib['Date'],'%d.%m.%Y').replace(tzinfo=timezone.utc)
        if not 0 <= (now-cdate).total_seconds() <= 8*86400 or not 1<kzt<10000 or not 1<rub<10000:raise ValueError('Invalid rates')
        rates={'USD':'1','KZT':str(kzt),'RUB':str(rub),'source_date':croot.attrib['Date'],'fetched_at':now.isoformat()}
        _CACHE=(now,rates);return rates
    except Exception:raise HTTPException(503,'Exchange rates are temporarily unavailable; payment has not been created')


async def quote(amount,currency):
    amount_minor=minor(amount)
    if amount_minor<0:raise HTTPException(400,'Negative price')
    rates=await central_bank_rates()
    usd=convert(amount_minor,currency,'USD',rates)
    rub=convert(amount_minor,currency,'RUB',rates)
    # Retain the existing explicit 5% provider conversion markup, frozen in the quote.
    rub=int((Decimal(rub)*Decimal('1.05')).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
    return {'amount_minor':amount_minor,'currency':currency,'wallet_minor':usd,'wallet_currency':'USD','provider_minor':rub,'provider_currency':'RUB','conversion_markup_percent':5,'rates':rates,'created_at':datetime.now(timezone.utc).isoformat()}
