import { test, expect } from '@playwright/test';
import { nextFocus, type Box } from '../../src/focus';
test('remote-only launch, consent, cancel, locations, settings and exit',async({page})=>{
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('/');await expect(page.locator('[data-focus="enter"]')).toBeFocused();
  await page.keyboard.press('Enter');await expect(page.locator('[data-focus="power"]')).toBeFocused();
  await expect(page.locator('nav button')).toHaveText(['VPN','Роутер','Настройки']);
  await page.keyboard.press('Enter');await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByRole('button',{name:'Отмена',exact:true})).toBeFocused();
  await page.keyboard.press('ArrowRight');await page.keyboard.press('Enter');
  await expect(page.getByRole('status')).toHaveText('Запускаем сценарий…');
  await page.keyboard.press('Enter');await page.waitForTimeout(1400);
  await expect(page.getByRole('status')).toHaveText('Демо остановлено');
  await page.keyboard.press('ArrowUp');await expect(page.locator('[data-focus="home-location"]')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('[data-focus="server-auto"]')).toBeFocused();
  await page.keyboard.press('ArrowRight');await page.keyboard.press('ArrowRight');await page.keyboard.press('Enter');
  await expect(page.locator('.location-button')).toContainText('Германия');
  await page.keyboard.press('Escape');await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight)).toBe(true);
  await page.screenshot({path:'../docs/screenshots/tv-home.png'});
  expect(errors).toEqual([]);
});
test('access gate, failure and offline states are explicit; settings survive reload',async({page})=>{
  await page.goto('/');await page.getByRole('button',{name:/Открыть локальную/}).click();
  await page.getByRole('button',{name:'Настройки',exact:true}).click();
  await page.getByRole('switch',{name:/Светлая тема/}).click();
  await page.getByRole('button',{name:/Тестовые состояния/}).click();
  await page.getByRole('button',{name:'Истёк',exact:true}).click();
  await page.getByRole('button',{name:/На главный экран/}).click();
  await page.getByRole('button',{name:'Запустить демо',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Тестовые состояния'})).toBeVisible();
  await page.getByRole('button',{name:'Активен',exact:true}).click();
  await page.getByRole('button',{name:'Ошибка подключения',exact:true}).click();
  await page.getByRole('button',{name:/На главный экран/}).click();
  await page.getByRole('button',{name:'Запустить демо',exact:true}).click();
  await page.getByRole('button',{name:'Понятно, запустить демо'}).click();
  await expect(page.getByRole('status')).toHaveText('Ошибка в тестовом сценарии');
  await page.reload();await page.getByRole('button',{name:/Открыть локальную/}).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme','light');
  await expect(page.getByRole('status')).toHaveText('Демо остановлено');
  await page.getByRole('button',{name:'Роутер',exact:true}).click();
  await page.getByRole('button',{name:'LG webOS',exact:true}).click();
  await expect(page.locator('.guide-card')).toContainText('не создаёт VPN-туннель');
  await page.setViewportSize({width:1280,height:720});
  await page.screenshot({path:'../docs/screenshots/tv-router-light-720p.png'});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth && document.documentElement.scrollHeight<=innerHeight)).toBe(true);
});
test('modal keeps keyboard focus and every page control is reachable by D-pad',async({page})=>{
  await page.goto('/');
  await page.keyboard.press('Enter');
  await page.keyboard.press('Enter');
  await expect(page.locator('[data-focus="cancel"]')).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(page.locator('[data-focus="confirm"]')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('[data-focus="cancel"]')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('[data-focus="confirm"]')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('[data-focus="cancel"]')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(page.locator('[data-focus="power"]')).toBeFocused();
  await expect(page.getByRole('status')).toHaveText('Демо остановлено');
  for(const width of [1920,1280]) {
    await page.setViewportSize({width,height:width===1920?1080:720});
    for(const route of ['home','servers','help','settings','scenarios']) {
      if(route==='scenarios') await page.locator('[data-focus="demo-settings"]').click();
      else if(route==='servers') { await page.locator('[data-focus="nav-home"]').click(); await page.locator('[data-focus="home-location"]').click(); }
      else await page.locator(`[data-focus="nav-${route}"]`).click();
      const boxes:Box[]=await page.locator('button[data-focus]').evaluateAll(nodes=>nodes.map(node=>{
        const rect=node.getBoundingClientRect();
        return{id:(node as HTMLElement).dataset.focus!,x:rect.x,y:rect.y,width:rect.width,height:rect.height};
      }).filter(box=>box.width>0 && box.height>0));
      const start=await page.evaluate(()=>(document.activeElement as HTMLElement).dataset.focus!);
      const reachable=new Set<string>([start]);
      const queue=[start];
      while(queue.length) {
        const current=queue.shift()!;
        for(const direction of ['left','right','up','down'] as const) {
          const next=nextFocus(boxes,current,direction);
          if(next && !reachable.has(next)) {reachable.add(next);queue.push(next);}
        }
      }
      expect(boxes.filter(box=>!reachable.has(box.id)).map(box=>box.id),`Unreachable controls: ${route}, ${width}px`).toEqual([]);
    }
  }
});
test('guide platform selection never changes the real TV exit integration',async({browser})=>{
  const context=await browser.newContext({userAgent:'Mozilla/5.0 Tizen 6.0 SmartTV',viewport:{width:1920,height:1080}});
  const page=await context.newPage();
  await page.addInitScript(()=>{
    const state=window as unknown as {tizen:unknown;exits:number};
    state.exits=0;
    state.tizen={application:{getCurrentApplication:()=>({exit:()=>{state.exits++;}})}};
  });
  await page.goto('http://127.0.0.1:4174/');
  await page.keyboard.press('Enter');
  await page.locator('[data-focus="nav-help"]').click();
  await page.locator('[data-focus="platform-webos"]').click();
  await page.keyboard.press('Escape');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.locator('[data-focus="confirm"]').click();
  expect(await page.evaluate(()=>(window as unknown as {exits:number}).exits)).toBe(1);
  await expect(page.locator('[data-focus="enter"]')).toBeFocused();
  await context.close();
});
