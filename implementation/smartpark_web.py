"""SmartPark QA local WebGIS. Run with Python 3.11 and Flask + psycopg[binary]."""
from getpass import getpass
from math import isfinite
import psycopg
from psycopg.rows import dict_row
from flask import Flask, jsonify, request, Response

app = Flask(__name__)
DB = dict(host="localhost", port=5432, dbname="smartpark_qa", user="postgres")

def db():
    return psycopg.connect(**DB, row_factory=dict_row, connect_timeout=5)

def features(rows):
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": r["geometry"],
         "properties": {k:v for k,v in r.items() if k != "geometry"}}
        for r in rows if r["geometry"] is not None]}

@app.get("/api/regions")
def regions():
    with db() as c:
        rows=c.execute("""SELECT region_id, COALESCE(
        NULLIF(to_jsonb(r)->>'region_name',''),NULLIF(to_jsonb(r)->>'name',''),
        'Region ' || region_id) AS name
        FROM public.regions r ORDER BY region_id""").fetchall()
    return jsonify(rows)

@app.get("/api/map")
def map_data():
    region=request.args.get("region",1,type=int)
    with db() as c:
        buildings=c.execute("""SELECT fid AS building_id,
            COALESCE(NULLIF(to_jsonb(b)->>'name:tr',''),NULLIF(to_jsonb(b)->>'name',''),
            'Building ' || fid) AS name,
            ST_AsGeoJSON(ST_Transform(geom,4326))::json AS geometry
            FROM public.buildings b WHERE region_id=%s AND geom IS NOT NULL""",(region,)).fetchall()
        lots=c.execute("""SELECT lot_id,lot_name,access,
            ST_AsGeoJSON(ST_Transform(geom,4326))::json AS geometry
            FROM public.parking_lots WHERE region_id=%s AND geom IS NOT NULL""",(region,)).fetchall()
        spaces=c.execute("""SELECT s.space_id,s.lot_id,s.status,s.space_type,s.aisle_verified,
            ST_AsGeoJSON(ST_Transform(s.geom,4326))::json AS geometry
            FROM public.parking_spaces_live s JOIN public.parking_lots l USING(lot_id)
            WHERE l.region_id=%s AND s.geom IS NOT NULL""",(region,)).fetchall()
        start=c.execute("""SELECT ST_AsGeoJSON(ST_Transform(
            ST_SetSRID(ST_MakePoint(476900,4413100),32636),4326))::json AS geom""").fetchone()["geom"] if region==1 else None
    return jsonify(buildings=features(buildings), lots=features(lots), spaces=features(spaces), sample_start=start)

@app.get("/api/state")
def state():
    region=request.args.get("region",1,type=int)
    building=request.args.get("building",type=int)
    lon=request.args.get("lon",type=float); lat=request.args.get("lat",type=float)
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        states=c.execute("""SELECT s.space_id,s.status FROM public.parking_spaces_live s
            JOIN public.parking_lots l USING(lot_id) WHERE l.region_id=%s""",(region,)).fetchall()
        recommendations=[]
        if building is not None and lon is not None and lat is not None:
            if not (isfinite(lon) and isfinite(lat) and -180<=lon<=180 and -90<=lat<=90):
                return jsonify(error="Invalid coordinates"),400
            valid=c.execute("SELECT EXISTS(SELECT 1 FROM public.buildings WHERE fid=%s AND region_id=%s) AS ok",(building,region)).fetchone()["ok"]
            if valid:
                recommendations=c.execute("""SELECT * FROM public.recommend_parking(
                    %s,ST_SetSRID(ST_MakePoint(%s,%s),4326))
                    ORDER BY recommendation_score DESC,lot_id LIMIT 5""",(building,lon,lat)).fetchall()
    return jsonify(states=states,recommendations=recommendations)

@app.errorhandler(psycopg.Error)
def db_error(exc):
    app.logger.warning("Database query failed: %s",type(exc).__name__)
    return jsonify(error="Veritabanına ulaşılamadı veya sorgu başarısız oldu."),503

HTML = r"""<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SmartPark QA</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
:root{--ink:#1b2c31;--muted:#64757a;--line:#dce4df;--paper:#f7f9f5;--green:#19744e;--red:#b74848}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,'Segoe UI',sans-serif;color:var(--ink);background:var(--paper)}
header{height:70px;display:flex;align-items:center;justify-content:space-between;padding:0 28px;background:#102c29;color:white;gap:12px}
.brand{display:flex;align-items:center;gap:13px;font-size:20px;font-weight:750;letter-spacing:-.5px}.mark{display:grid;place-items:center;background:#d5f5c5;color:#102c29;border-radius:9px;width:36px;height:36px;font-weight:900}.connection{font-size:12px;color:#c1d6c7}.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#e6b55b;margin-right:8px}.dot.on{background:#8be5a7}
main{display:grid;grid-template-columns:360px 1fr;height:calc(100dvh - 70px)}aside{padding:23px;overflow:auto;background:#fff;border-right:1px solid var(--line)}h1{font-size:26px;line-height:1.1;letter-spacing:-.9px;margin:0 0 9px}p{font-size:13px;color:var(--muted);line-height:1.5;margin:0 0 15px}
label{display:block;font-size:12px;font-weight:700;margin:15px 0 6px}select,button{font:inherit;width:100%;border-radius:8px;padding:11px 12px;border:1px solid var(--line);background:#fff;color:var(--ink)}button{cursor:pointer;font-weight:650;font-size:13px}button.primary{background:var(--green);color:white;border-color:var(--green);margin-top:8px}button.picking{outline:2px solid #86bc9c}.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin:20px 0 22px}.metric{border:1px solid var(--line);border-radius:9px;padding:11px 9px;min-width:0}.metric small{display:block;color:var(--muted);font-size:11px}.metric strong{font-size:22px;letter-spacing:-.6px}.green{color:var(--green)}.red{color:var(--red)}
.sectiontitle{font-size:14px;font-weight:750;margin-bottom:10px;display:flex;align-items:center;justify-content:space-between}.rank{padding:12px;border:1px solid var(--line);border-radius:10px;margin:8px 0;background:#fff;cursor:pointer}.rank:first-child{border-color:#66a686;background:#f1f8ed}.rank:focus{outline:2px solid var(--green)}.ranktop{display:flex;justify-content:space-between;gap:8px;font-size:14px;font-weight:720}.score{color:var(--green);white-space:nowrap}.rankdetails{font-size:12px;color:var(--muted);margin-top:6px;line-height:1.5}.bar{height:5px;background:#e4eae6;border-radius:9px;margin-top:9px;overflow:hidden}.bar span{display:block;height:100%;background:#4a9470}.note{font-size:11px;color:#77837d;line-height:1.5;margin-top:18px}
#map{width:100%;height:100%;background:#eaeee6}.mapwrap{position:relative;min-width:0;min-height:0}.legend{position:absolute;bottom:28px;right:16px;z-index:500;background:white;border:1px solid var(--line);padding:11px 14px;border-radius:10px;font-size:12px;box-shadow:0 2px 12px #16352a1a;line-height:1.9}.sw{width:10px;height:10px;display:inline-block;border-radius:2px;margin-right:7px}.hint{position:absolute;top:12px;left:50%;transform:translateX(-50%);z-index:500;background:#102c29;color:white;padding:8px 14px;font-size:12px;border-radius:7px;display:none;white-space:nowrap}
@media(max-width:700px){header{padding:0 14px;height:58px}.brand{font-size:17px}main{height:auto;display:flex;flex-direction:column}.mapwrap{height:57vh;order:-1}aside{padding:18px;border:0}.legend{bottom:22px;right:8px}h1{font-size:24px}}
</style></head><body>
<header><div class="brand"><span class="mark">P</span> SmartPark QA</div><div class="connection"><span id="dot" class="dot"></span><span id="conn">Bağlanıyor…</span></div></header>
<main><aside><h1>Otopark önerisi</h1><p>Hedef binanı seç, güncel doluluk verisine göre en uygun otoparkı bul.</p>
<label for="region">Pilot bölge</label><select id="region"></select>
<label for="building">Hedef bina</label><select id="building"><option value="">Haritadan veya listeden seç</option></select>
<label>Araç konumu</label><button id="gps" type="button">Konumumu kullan</button><button id="pick" style="margin-top:6px" type="button">Haritadan konum seç</button><p id="geoStatus" role="status" style="margin:6px 0 0;font-size:11px"></p><button class="primary" id="recommend" type="button">Otoparkları öner</button>
<div class="metrics"><div class="metric"><small>Toplam</small><strong id="total">—</strong></div><div class="metric"><small>Boş</small><strong id="available" class="green">—</strong></div><div class="metric"><small>Dolu</small><strong id="occupied" class="red">—</strong></div></div>
<div class="sectiontitle">Önerilen otoparklar</div><div id="ranks"><p>Önerileri görüntülemek için hedef bina ve araç konumu seç.</p></div>
<div class="note">Doluluk ve park çizgileri simülasyon verisidir. Mesafeler kuş uçuşu hesaplanır; sonuçlar rezervasyon veya doğrulanmış araç rotası değildir. Açık erişim ve 6 m iç koridor geometrisi kontrol edilen yerler önerilir. Yol tarifi Google Maps üzerinde açılır; otopark merkezi yaklaşık hedef noktasıdır.</div>
</aside><div class="mapwrap"><div id="map"></div><div id="hint" class="hint">Araç konumunu seçmek için haritaya tıkla</div>
<div class="legend"><div><span class="sw" style="background:#22c55e"></span>Boş park yeri</div><div><span class="sw" style="background:#ef4444"></span>Dolu park yeri</div><div><span class="sw" style="background:#8d9aab"></span>Diğer durum</div><div><span class="sw" style="background:#edaf49"></span>Hedef bina</div></div></div></main>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const $=id=>document.getElementById(id), region=$('region'), building=$('building');
let map, buildings, lots, spaces, origin, target, originKind='sample', picking=false, busy=false, timer, generation=0;
const spaceLayers=new Map(), lotLayers=new Map(), buildingLayers=new Map();
const styleStatus=status=>({color:'#f6f9f4',weight:.7,fillOpacity:.87,fillColor:status==='Available'?'#22c55e':status==='Occupied'?'#ef4444':'#8d9aab'});
const fmt=n=>Number(n).toLocaleString('tr-TR',{maximumFractionDigits:1});
async function get(url){const r=await fetch(url,{cache:'no-store'}); if(!r.ok)throw Error('Bağlantı veya sorgu hatası');return r.json();}
function status(ok,msg){$('dot').classList.toggle('on',ok);$('conn').textContent=msg;}
function setOrigin(ll,kind='manual'){originKind=kind;if(origin)origin.setLatLng(ll);else origin=L.circleMarker(ll,{radius:8,color:'#fff',weight:3,fillColor:'#2158c6',fillOpacity:1}).addTo(map);$('pick').textContent=kind==='sample'?'Örnek araç konumu • değiştir':'Araç konumu seçildi • değiştir';$('geoStatus').textContent=kind==='gps'?'Cihaz konumu alındı.':kind==='sample'?'Öneriler için örnek konum. Gerçek konumunu seçebilirsin.':'Haritadan konum seçildi.';}
function navigateLot(id){
 const lot=lotLayers.get(Number(id));if(!lot)return;
 const dest=lot.getBounds().getCenter();
 const q=new URLSearchParams({api:'1',destination:dest.lat+','+dest.lng,travelmode:'driving',dir_action:'navigate'});
 if(origin && originKind!=='sample'){const start=origin.getLatLng();q.set('origin',start.lat+','+start.lng);}
 window.open('https://www.google.com/maps/dir/?'+q.toString(),'_blank','noopener,noreferrer');
}
function useGps(){
 if(!navigator.geolocation){$('geoStatus').textContent='Bu cihaz konum erişimini desteklemiyor. Haritadan seçebilirsin.';return;}
 $('gps').disabled=true;$('geoStatus').textContent='Konum alınıyor…';
 const gen=generation;
 navigator.geolocation.getCurrentPosition(pos=>{
  $('gps').disabled=false;if(gen!==generation)return;
  setOrigin(L.latLng(pos.coords.latitude,pos.coords.longitude),'gps');endPick();
  refresh();
 },()=>{$('gps').disabled=false;$('geoStatus').textContent='Konum alınamadı. İzin ver veya haritadan konum seç.';},{enableHighAccuracy:true,timeout:12000,maximumAge:15000});
}
function selectBuilding(id){building.value=String(id); if(target)target.setStyle({fillColor:'#647b83',weight:1});target=buildingLayers.get(Number(id));if(target)target.setStyle({fillColor:'#edaf49',weight:2});}
function renderRanks(items){const root=$('ranks');root.replaceChildren();if(!items.length){const p=document.createElement('p');p.textContent=building.value&&origin?'Uygun ve boş otopark bulunamadı.':'Önerileri görüntülemek için hedef bina ve araç konumu seç.';root.append(p);return;}
items.forEach((x,i)=>{const card=document.createElement('div');card.className='rank';card.tabIndex=0;card.setAttribute('role','button');const top=document.createElement('div');top.className='ranktop';const name=document.createElement('span');name.textContent=(i+1)+'. '+x.lot_name;const score=document.createElement('span');score.className='score';score.textContent=fmt(x.recommendation_score)+' / 100';top.append(name,score);
const info=document.createElement('div');info.className='rankdetails';info.textContent=x.available_spaces+'/'+x.capacity+' boş · Hedefe '+fmt(x.walk_distance_m)+' m · Araca '+fmt(x.drive_distance_m)+' m';const bar=document.createElement('div');bar.className='bar';const span=document.createElement('span');span.style.width=Math.max(0,Math.min(100,Number(x.recommendation_score)))+'%';bar.append(span);const nav=document.createElement('button');nav.type='button';nav.textContent='Yol tarifi al ↗';nav.style.marginTop='10px';nav.onclick=e=>{e.stopPropagation();navigateLot(x.lot_id);};card.append(top,info,bar,nav);const focus=()=>{const l=lotLayers.get(Number(x.lot_id));if(l){map.fitBounds(l.getBounds().pad(.65),{maxZoom:19});l.openPopup();}};card.onclick=focus;card.onkeydown=e=>{if(e.target===card&&(e.key==='Enter'||e.key===' ')){e.preventDefault();focus();}};root.append(card);});}
async function loadMap(){const gen=++generation;clearTimeout(timer);busy=false;status(false,'Harita yükleniyor…');if(buildings)map.removeLayer(buildings);if(lots)map.removeLayer(lots);if(spaces)map.removeLayer(spaces);if(origin)map.removeLayer(origin);origin=null;target=null;spaceLayers.clear();lotLayers.clear();buildingLayers.clear();
building.replaceChildren(new Option('Haritadan veya listeden seç',''));$('pick').textContent='Haritadan konum seç';const d=await get('/api/map?region='+encodeURIComponent(region.value));if(gen!==generation)return;
lots=L.geoJSON(d.lots,{style:{color:'#5e7665',weight:1,fillColor:'#b7cbbb',fillOpacity:.37},onEachFeature:(f,l)=>{lotLayers.set(f.properties.lot_id,l);const el=document.createElement('div');const name=document.createElement('div');name.textContent=f.properties.lot_name+' · '+(f.properties.access||'erişim bilinmiyor');const go=document.createElement('button');go.type='button';go.style.marginTop='8px';go.textContent='Yol tarifi al ↗';go.onclick=e=>{e.stopPropagation();navigateLot(f.properties.lot_id);};el.append(name,go);l.bindPopup(el);}}).addTo(map);
buildings=L.geoJSON(d.buildings,{style:{color:'#4b5c62',weight:1,fillColor:'#647b83',fillOpacity:.55},onEachFeature:(f,l)=>{buildingLayers.set(f.properties.building_id,l);l.on('click',e=>{if(picking){setOrigin(e.latlng);endPick();}else{selectBuilding(f.properties.building_id);}refresh();});}}).addTo(map);
spaces=L.geoJSON(d.spaces,{style:f=>styleStatus(f.properties.status),onEachFeature:(f,l)=>{spaceLayers.set(f.properties.space_id,l);l.on('click',e=>{if(picking){setOrigin(e.latlng);endPick();refresh();return;}const el=document.createElement('span');el.textContent='Park '+f.properties.space_id+' · '+(l.feature.properties.status==='Available'?'Boş':l.feature.properties.status==='Occupied'?'Dolu':'Bilinmiyor');l.bindPopup(el).openPopup();});}}).addTo(map);
d.buildings.features.sort((a,b)=>a.properties.name.localeCompare(b.properties.name,'tr')).forEach(f=>building.add(new Option(f.properties.name,f.properties.building_id)));
const bounds=lots.getBounds();if(bounds.isValid())map.fitBounds(bounds.pad(.1));if(d.sample_start)setOrigin(L.latLng(d.sample_start.coordinates[1],d.sample_start.coordinates[0]),'sample');renderRanks([]);await refresh();}
function endPick(){picking=false;$('pick').classList.remove('picking');$('hint').style.display='none';}
async function refresh(){if(busy||!region.value)return;busy=true;clearTimeout(timer);const gen=generation;try{let q=new URLSearchParams({region:region.value});if(origin&&building.value){q.set('building',building.value);q.set('lon',origin.getLatLng().lng);q.set('lat',origin.getLatLng().lat);}const d=await get('/api/state?'+q);if(gen!==generation)return;let free=0,occupied=0;for(const x of d.states){if(x.status==='Available')free++;if(x.status==='Occupied')occupied++;const l=spaceLayers.get(x.space_id);if(l&&l.feature.properties.status!==x.status){l.feature.properties.status=x.status;l.setStyle(styleStatus(x.status));}}$('total').textContent=fmt(d.states.length);$('available').textContent=fmt(free);$('occupied').textContent=fmt(occupied);renderRanks(d.recommendations);status(true,'Simülasyon verisi · '+new Date().toLocaleTimeString('tr-TR'));}catch(e){status(false,'Bağlantı hatası · tekrar deneniyor');}finally{if(gen===generation){busy=false;timer=setTimeout(refresh,3000);}}}
(async()=>{try{map=L.map('map',{preferCanvas:true}).setView([39.87,32.73],15);L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap contributors'}).addTo(map);map.on('click',e=>{if(picking){setOrigin(e.latlng);endPick();refresh();}});$('gps').onclick=useGps;$('pick').onclick=()=>{picking=!picking;$('pick').classList.toggle('picking',picking);$('hint').style.display=picking?'block':'none';};building.onchange=()=>{selectBuilding(building.value);refresh();};$('recommend').onclick=()=>refresh();region.onchange=()=>loadMap().catch(()=>status(false,'Harita yüklenemedi'));const rs=await get('/api/regions');rs.forEach(x=>region.add(new Option(x.name,x.region_id)));if(rs.some(x=>x.region_id===1))region.value='1';if(rs.length)await loadMap();else status(false,'Bölge bulunamadı');}catch(e){status(false,'Harita veya bağlantı yüklenemedi');console.error(e);}})();
</script></body></html>"""

@app.get("/")
def index():
    return Response(HTML, mimetype="text/html")

if __name__ == "__main__":
    DB["password"] = getpass("PostgreSQL sifresi: ")
    try:
        with db() as c:
            c.execute("SELECT 1")
    except psycopg.Error:
        raise SystemExit("PostgreSQL baglantisi basarisiz. Sifreyi ve sunucuyu kontrol et.")
    print("SmartPark QA: http://127.0.0.1:8766/")
    app.run(host="127.0.0.1",port=8766,debug=False,threaded=True)
