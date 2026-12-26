'use strict';
var SHELL_CACHE = 'navcore-shell-v1';
var TILE_CACHE = 'navcore-tiles-v1';
var ASSET_CACHE = 'navcore-assets-v1';
var MAX_TILES = 300;
var SHELL = ['./', './navcore.html', './navcore-core.js'];
var TILE_HOSTS = ['basemaps.cartocdn.com','tile.openstreetmap.org','opentopomap.org','server.arcgisonline.com'];
var SETTINGS_URL = new URL('/__navcore_tile_cache_enabled__', self.location.origin).href;

self.addEventListener('install', function (event) {
  event.waitUntil(caches.open(SHELL_CACHE).then(function (cache) { return cache.addAll(SHELL); }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener('activate', function (event) {
  event.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (key) {
      return ![SHELL_CACHE,TILE_CACHE,ASSET_CACHE].includes(key);
    }).map(function (key) { return caches.delete(key); }));
  }).then(function () { return self.clients.claim(); }));
});
self.addEventListener('message', function (event) {
  var data = event.data || {};
  if (data.type === 'SET_TILE_CACHE') {
    event.waitUntil(caches.open(SHELL_CACHE).then(function (cache) {
      return cache.put(SETTINGS_URL, new Response(data.enabled ? '1' : '0'));
    }));
  }
  if (data.type === 'CLEAR_TILE_CACHE') {
    event.waitUntil(caches.delete(TILE_CACHE).then(function () {
      return caches.open(TILE_CACHE);
    }).then(function (cache) { return cache.keys(); }).then(function (keys) {
      return Promise.all(keys.map(function (key) { return caches.delete(key); }));
    }).then(function () {
      if (event.source) event.source.postMessage({ type:'TILE_CACHE_CLEARED' });
    }));
  }
});
function isTile(url) {
  return url.protocol === 'https:' && TILE_HOSTS.some(function (host) {
    return url.hostname === host || url.hostname.endsWith('.' + host);
  }) && /\/(\d+)\/(\d+)\/(\d+)(\.png|\.jpg|\.jpeg)?(?:\?|$)/i.test(url.pathname + url.search);
}
function tileCachingEnabled() {
  return caches.open(SHELL_CACHE).then(function (cache) {
    return cache.match(SETTINGS_URL).then(function (response) { return !!response && response.text().then(function (v) { return v === '1'; }); });
  });
}
function cacheTile(request, cached) {
  return fetch(request).then(function (response) {
    if (response.ok || response.type === 'opaque') {
      caches.open(TILE_CACHE).then(function (cache) {
        cache.put(request, response.clone()).then(function () {
          cache.keys().then(function (keys) {
            if (keys.length > MAX_TILES) return Promise.all(keys.slice(0, keys.length-MAX_TILES).map(function (key) { return cache.delete(key); }));
          });
        });
      }).catch(function () {});
    }
    return response;
  }).catch(function () {
    if (cached) return cached;
    throw new Error('Map tile unavailable offline');
  });
}
self.addEventListener('fetch', function (event) {
  var request = event.request;
  if (request.method !== 'GET') return;
  var url = new URL(request.url);
  if (url.origin === self.location.origin) {
    if (request.mode === 'navigate') {
      event.respondWith(fetch(request).then(function (response) {
        var copy = response.clone();
        caches.open(SHELL_CACHE).then(function (cache) { cache.put('./navcore.html', copy); });
        return response;
      }).catch(function () { return caches.match('./navcore.html'); }));
    } else if (url.pathname.endsWith('/navcore-core.js')) {
      event.respondWith(caches.match(request).then(function (cached) { return cached || fetch(request); }));
    }
    return;
  }
  if (isTile(url)) {
    event.respondWith(tileCachingEnabled().then(function (enabled) {
      if (!enabled) return fetch(request);
      return caches.open(TILE_CACHE).then(function (cache) {
        return cache.match(request).then(function (cached) { return cacheTile(request,cached); });
      });
    }));
    return;
  }
  if (url.hostname === 'unpkg.com' || url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    event.respondWith(caches.open(ASSET_CACHE).then(function (cache) {
      return cache.match(request).then(function (cached) {
        var network = fetch(request).then(function (response) {
          if (response.ok) cache.put(request,response.clone());
          return response;
        });
        return cached || network;
      });
    }));
  }
});
