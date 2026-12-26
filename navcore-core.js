(function (root) {
  'use strict';
  function validCoordinate(lat,lng) {
    return Number.isFinite(lat)&&Number.isFinite(lng)&&lat>=-90&&lat<=90&&lng>=-180&&lng<=180;
  }
  function haversineKm(aLat,aLng,bLat,bLng) {
    if (![aLat,aLng,bLat,bLng].every(Number.isFinite)) return NaN;
    var rad=Math.PI/180,p=(bLat-aLat)*rad,q=(bLng-aLng)*rad;
    var x=Math.sin(p/2)**2+Math.cos(aLat*rad)*Math.cos(bLat*rad)*Math.sin(q/2)**2;
    return 6371*2*Math.atan2(Math.sqrt(x),Math.sqrt(Math.max(0,1-x)));
  }
  function nearestRoutePoint(lat,lng,coords,startIndex) {
    if(!validCoordinate(lat,lng)||!Array.isArray(coords)||!coords.length)return null;
    var best=null,first=Math.max(0,Number.isInteger(startIndex)?startIndex:0),rad=Math.PI/180,scale=Math.cos(lat*rad);
    function consider(index,pLat,pLng) {
      var distance=haversineKm(lat,lng,pLat,pLng);
      if(!best||distance<best.distanceKm)best={index:index,distanceKm:distance};
    }
    if(coords.length===1&&validCoordinate(coords[0][0],coords[0][1]))consider(0,coords[0][0],coords[0][1]);
    for(var i=first;i<coords.length-1;i++) {
      var a=coords[i],b=coords[i+1];
      if(!Array.isArray(a)||!Array.isArray(b)||!validCoordinate(a[0],a[1])||!validCoordinate(b[0],b[1]))continue;
      var dx=(b[1]-a[1])*scale,dy=b[0]-a[0],px=(lng-a[1])*scale,py=lat-a[0];
      var length=dx*dx+dy*dy,t=length?Math.max(0,Math.min(1,(px*dx+py*dy)/length)):0;
      consider(t<0.5?i:i+1,a[0]+t*(b[0]-a[0]),a[1]+t*(b[1]-a[1]));
    }
    if(!best&&first<coords.length&&Array.isArray(coords[first])&&validCoordinate(coords[first][0],coords[first][1]))consider(first,coords[first][0],coords[first][1]);
    return best;
  }
  function isOffRoute(lat,lng,coords,thresholdKm,startIndex) {
    var nearest=nearestRoutePoint(lat,lng,coords,startIndex);
    return nearest?nearest.distanceKm>(Number.isFinite(thresholdKm)?thresholdKm:0.05):false;
  }
  function normalizeRoutes(routes) {
    if(!Array.isArray(routes))return [];
    return routes.filter(function(route){return route&&Number.isFinite(route.distance)&&route.distance>=0&&Number.isFinite(route.duration)&&route.duration>=0&&route.geometry&&Array.isArray(route.geometry.coordinates)&&route.geometry.coordinates.length>=2;}).slice(0,3);
  }
  function routeSummary(route){return{distanceKm:route.distance/1000,durationMinutes:Math.round(route.duration/60)};}
  var api={validCoordinate:validCoordinate,haversineKm:haversineKm,nearestRoutePoint:nearestRoutePoint,isOffRoute:isOffRoute,normalizeRoutes:normalizeRoutes,routeSummary:routeSummary};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  root.NavCoreCore=api;
}(typeof window!=='undefined'?window:globalThis));
