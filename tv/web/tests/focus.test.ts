import { test } from 'node:test';
import assert from 'node:assert/strict';
import { nextFocus, remoteKey } from '../src/focus';
import { detectPlatform } from '../src/platform';
const boxes=[{id:'a',x:0,y:0,width:100,height:50},{id:'b',x:120,y:0,width:100,height:50},{id:'c',x:0,y:70,width:100,height:50},{id:'d',x:120,y:70,width:100,height:50}];
test('D-pad chooses row and column neighbors and holds at edges',()=>{
  assert.equal(nextFocus(boxes,'a','right'),'b');assert.equal(nextFocus(boxes,'a','down'),'c');
  assert.equal(nextFocus(boxes,'d','up'),'b');assert.equal(nextFocus(boxes,'d','left'),'c');
  assert.equal(nextFocus(boxes,'a','left'),'a');assert.equal(nextFocus([], 'a','right'),null);
  assert.equal(nextFocus(boxes,'missing','up'),'a');
});
test('alignment wins over a closer diagonal control',()=>{
  assert.equal(nextFocus([boxes[0]!,{id:'diagonal',x:25,y:60,width:30,height:30},{id:'aligned',x:300,y:0,width:50,height:50}],'a','right'),'aligned');
});
test('Samsung, LG and keyboard Back events are handled, platform Home and Exit remain native',()=>{
  for(const code of [461,10009]) assert.equal(remoteKey('',code),'back');
  assert.equal(remoteKey('Escape',27),'back');assert.equal(remoteKey('',37),'left');
  assert.equal(remoteKey('Enter',13),'ok');assert.equal(remoteKey('Exit',10182),null);
  assert.equal(remoteKey('Home',36),null);
});
test('platform detection is a hint, not a device support assertion',()=>{
  assert.equal(detectPlatform('Mozilla Tizen 6.0'),'tizen');assert.equal(detectPlatform('Web0S SmartTV'),'webos');
  assert.equal(detectPlatform('Android 9 AFTMM'),'android');assert.equal(detectPlatform('unknown projector'),'browser');
  assert.equal(detectPlatform('LG NetCast SmartTV'),'browser');
});
