'use strict';
var SHELL_CACHE='navcore-shell-v1', TILE_CACHE='navcore-tiles-v1', ASSET_CACHE='navcore-assets-v1';
var MAX_TILES=300, SHELL=['./navcore.html','./navcore-core.js'];
// Only cache self-hosted tiles by default. Add a remote host only after its licence
// explicitly permits client-side offline caching and this navigation use-case.
var TILE_HOSTS=[];
var SETTINGS_URL=new URL('/__navcore_tile_cache_enabled__',self.location.origin).href;
self.addEventListener('install',function(event){event.waitUntil(caches.open(SHELL_CACHE).then(function(c){return c.addAll(SHELL);}).then(function(){return self.skipWaiting();}));});
self.addEventListener('activate',function(event){event.waitUntil(caches.keys().then(function(keys){return Promise.all(keys.filter(function(k){return ![SHELL_CACHE,TILE_CACHE,ASSET_CACHE].includes(k);}).map(function(k){return caches.delete(k);}));}).then(function(){return self.clients.claim();}));});
self.addEventListener('message',function(event){var d=event.data||{};
 if(d.type==='SET_TILE_CACHE')event.waitUntil(caches.open(SHELL_CACHE).then(function(c){return c.put(SETTINGS_URL,new Response(d.enabled?'1':'0'));}));
 if(d.type==='CLEAR_TILE_CACHE')event.waitUntil(caches.delete(TILE_CACHE).then(function(){return caches.open(TILE_CACHE);}).then(function(c){return c.keys().then(function(keys){return Promise.all(keys.map(function(k){return c.delete(k);}));});}).then(function(){if(event.source)event.source.postMessage({type:'TILE_CACHE_CLEARED'});}));
});
function isTile(u){return u.protocol==='https:'&&TILE_HOSTS.some(function(h){return u.hostname===h||u.hostname.endsWith('.'+h);})&&/\/(\d+)\/(\d+)\/(\d+)(?:@2x)?(?:\.(?:png|jpg|jpeg))?$/i.test(u.pathname);}
function tileCachingEnabled(){return caches.open(SHELL_CACHE).then(function(c){return c.match(SETTINGS_URL).then(function(r){return r?r.text().then(function(v){return v==='1';}):false;});});}
function cacheTile(req,cached){return fetch(req).then(function(res){if(res.ok||res.type==='opaque')caches.open(TILE_CACHE).then(function(c){c.put(req,res.clone()).then(function(){c.keys().then(function(keys){if(keys.length>MAX_TILES)return Promise.all(keys.slice(0,keys.length-MAX_TILES).map(function(k){return c.delete(k);}));});});}).catch(function(){});return res;}).catch(function(){if(cached)return cached;throw new Error('Map tile unavailable offline');});}
self.addEventListener('fetch',function(event){var req=event.request;if(req.method!=='GET')return;var u=new URL(req.url);
 if(u.origin===self.location.origin){
  if(isTile(u)){event.respondWith(tileCachingEnabled().then(function(enabled){if(!enabled)return fetch(req);return caches.open(TILE_CACHE).then(function(c){return c.match(req).then(function(cached){return cacheTile(req,cached);});});}));return;}
  if(req.mode==='navigate')event.respondWith(fetch(req).then(function(res){if(res.ok)caches.open(SHELL_CACHE).then(function(c){c.put('./navcore.html',res.clone());});return res;}).catch(function(){return caches.match('./navcore.html');}));
  else if(u.pathname.endsWith('/navcore-core.js'))event.respondWith(caches.match(req).then(function(c){return c||fetch(req);}));
  return;
 }
 if(isTile(u)){event.respondWith(tileCachingEnabled().then(function(enabled){if(!enabled)return fetch(req);return caches.open(TILE_CACHE).then(function(c){return c.match(req).then(function(cached){return cacheTile(req,cached);});});}));return;}
 if(['unpkg.com','fonts.googleapis.com','fonts.gstatic.com'].includes(u.hostname))event.respondWith(caches.open(ASSET_CACHE).then(function(c){return c.match(req).then(function(cached){return cached||fetch(req).then(function(res){if(res.ok)c.put(req,res.clone());return res;});});}));
});
