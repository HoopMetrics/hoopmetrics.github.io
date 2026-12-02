"""HoopMetrics: actualización incremental, sin dependencias externas."""
import csv, datetime as dt, io, json, re, unicodedata, urllib.request, time
from pathlib import Path
from zoneinfo import ZoneInfo
BASE='https://site.api.espn.com/apis/site/v2/sports/basketball/nba/'
HISTORY='https://raw.githubusercontent.com/piblop/nba-history-explorer/main/data/nba_games.csv'
TZ=ZoneInfo('America/Monterrey')
ALIAS={'GS':'GSW','NY':'NYK','NO':'NOP','SA':'SAS','UTAH':'UTA','WSH':'WAS','BRK':'BKN','NJN':'BKN','PHO':'PHX','CHO':'CHA','CHH':'CHA'}
def get(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'HoopMetrics/3.0'}),timeout=30) as r:return r.read().decode('utf-8-sig')
        except Exception:
            if attempt==2:raise
            time.sleep(2**attempt)
def api(path):return json.loads(get(BASE+path))
def norm(s):return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if c.isascii() and c.isalnum())
def extract(s,name):
    m=re.search(r'const '+name+r'\s*=\s*',s); obj,end=json.JSONDecoder().raw_decode(s[m.end():]);return obj
def replace(s,name,obj):
    m=re.search(r'const '+name+r'\s*=\s*',s); _,end=json.JSONDecoder().raw_decode(s[m.end():]);return s[:m.end()]+json.dumps(obj,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+s[m.end()+end:]
def code(t):return ALIAS.get(t,t)
def score(v):return int(v)
def main():
    p=Path('index.html'); s=p.read_text(encoding='utf-8'); rows=extract(s,'raw'); teams=extract(s,'teams'); venues=extract(s,'verifiedVenues'); upcoming=extract(s,'upcomingGames'); today=dt.datetime.now(TZ).date(); last=dt.date.fromisoformat(max(r[0] for r in rows)); start=max(dt.date(today.year if today.month>=10 else today.year-1,10,1),min(last-dt.timedelta(days=3), dt.date(2026,11,27))); end=today+dt.timedelta(days=7)
    if today>dt.date(2027,4,30):raise RuntimeError('Revisar temporada y alcance de temporada regular antes de continuar')
    ids={}; positions={}; names={}
    for r in rows:
        ids.setdefault(norm(r[1]),set()).add(r[2]);positions[r[2]]=r[5];names[r[2]]=r[1]
    oldcups={tuple(g[:3]):g[4] for g in upcoming}; scheduled=[]; updated=0; quarters={}
    if 'const espnQuarters=' in s:quarters=extract(s,'espnQuarters')
    # Cada día de calendario ESPN es independiente de la hora UTC.
    d=start
    while d<=end:
        ds=d.isoformat(); events=api('scoreboard?dates='+d.strftime('%Y%m%d')+'&limit=100').get('events')
        if not isinstance(events,list):raise ValueError('Respuesta sin calendario')
        for event in events:
            if event.get('season',{}).get('type') not in (None,2):continue
            c=event['competitions'][0]; comps={x['homeAway']:x for x in c['competitors']}; av,ho=comps['away'],comps['home']; a,b=code(av['team']['abbreviation']),code(ho['team']['abbreviation'])
            if a not in teams or b not in teams:print('AVISO: Equipo desconocido:', ds, a, b);continue
            status=c['status']['type']; key=(ds,a,b)
            if not status.get('completed'):
                if d>=today and status.get('state')=='pre' and status.get('name') not in ('STATUS_POSTPONED','STATUS_CANCELED'):
                    stamp=dt.datetime.fromisoformat(event['date'].replace('Z','+00:00')).astimezone(TZ)
                    scheduled.append([ds,a,b,stamp.strftime('%H:%M'),oldcups.get(key,'?')]);
                continue
            if status.get('name')!='STATUS_FINAL':continue
            # No sustituir partidos ya registrados: solo confirmar sede/parciales si coincide el marcador.
            existing=[r for r in rows if r[0]==ds and {r[3],r[4]}=={a,b}]
            scores={a:score(av['score']),b:score(ho['score'])}
            if not existing:
                detail=api('summary?event='+str(event['id'])); new=[]
                for team in detail['boxscore']['players']:
                    t=code(team['team']['abbreviation']); opp=b if t==a else a
                    if t not in scores:raise ValueError('Boxscore de equipo inesperado')
                    for group in team['statistics']:
                        labels=group['labels']; required=['MIN','PTS','REB','AST','3PT','STL','BLK','PF']
                        if not all(k in labels for k in required):continue
                        for player in group['athletes']:
                            if player.get('didNotPlay') or not player.get('stats'):continue
                            athlete=player['athlete']; name=athlete['displayName']; matches=ids.get(norm(name),set())
                            if len(matches)>1:raise ValueError('Identidad ambigua: '+name)
                            pid=next(iter(matches)) if matches else -int(athlete['id']); ids.setdefault(norm(name),set()).add(pid)
                                                        x = dict(zip(labels, player['stats']))
                            mins = str(x.get('MIN', '')).strip()

                            if mins in ('--', '-', '—', '', 'None'):
                                print('AVISO: minutos no disponibles', name)
                                continue

                            try:
                                minute = float(mins.split(':')[0]) + float(mins.split(':')[1])/60 if ':' in mins else float(mins)
                            except (ValueError, IndexError):
                                print('AVISO: minutos invalidos', name, mins)
                                continue
                            pos=positions.get(pid,athlete.get('position',{}).get('abbreviation','—'))
                            new.append([ds,names.get(pid,name),pid,t,opp,pos,round(minute,2),*[int(x[k]) for k in ['PTS','REB','AST']],int(x['3PT'].split('-')[0]),*[int(x[k]) for k in ['STL','BLK','PF']]])
                if len({r[2] for r in new}) != len(new) or any(sum(r[7] for r in new if r[3] == t) != scores[t] for t in (a,b)) or any(sum(r[3] == t for r in new) < 5 for t in (a,b)):
                    print('AVISO:', key, 'Jugadores:', len(new), 'IDs unicos:', len({r[2] for r in new}), 'Marcador ESPN:', scores, 'Puntos extraidos:', {t:sum(r[7] for r in new if r[3]==t) for t in (a,b)})
                    continue                
                rows.extend(new);existing=new;updated+=1
            if any(sum(r[7] for r in existing if r[3]==t)!=scores[t] for t in (a,b)):
                print('Aviso: marcador histórico diferente',key);continue
            for t,o,side,comp in [(a,b,'Visita',av),(b,a,'Local',ho)]:
                venues[f'{ds}|{t}|{o}']=side
                vals=[int(x['value']) for x in comp.get('linescores',[])]
                if len(vals)>=4 and sum(vals)==scores[t]:quarters[f'{ds}|{t}|{o}']=vals
        d+=dt.timedelta(days=1)
    # Conservar calendario confirmado si ESPN no devuelve algún día futuro.
    keys={tuple(g[:3]) for g in scheduled};scheduled.extend(g for g in upcoming if g[0]>today.isoformat() and tuple(g[:3]) not in keys and g[0]>(end.isoformat()))
    if not scheduled:raise RuntimeError('Calendario futuro vacío; conservar publicación anterior')
    # Historial centralizado, con respaldo de la versión anterior si la fuente falla.
    history=[]
    try:
        for r in csv.DictReader(io.StringIO(get(HISTORY))):
            date=r['date'];a,b=code(r['away']),code(r['home']);ap,bp=int(float(r['away_pts'])),int(float(r['home_pts']))
            if '2016-10-01'<=date<today.isoformat() and a in teams and b in teams and a!=b and ap>0 and bp>0 and ap!=bp:history.append(dict(date=date,away=a,home=b,awayPts=ap,homePts=bp,source='NBA History Explorer'))
        if len(history)<10000:raise ValueError('Historial incompleto')
    except Exception as e:
        print('Aviso historial:',e);history=extract(s,'sharedHistory') if 'const sharedHistory=' in s else []
    for k,obj in [('raw',sorted(rows,key=lambda r:r[0],reverse=True)),('verifiedVenues',venues),('upcomingGames',sorted(scheduled))]:s=replace(s,k,obj)
    for k,obj in [('sharedHistory',history),('espnQuarters',quarters)]:
        if 'const '+k+'=' in s:s=replace(s,k,obj)
        else:s=s.replace('const raw=',f'const {k}='+json.dumps(obj,ensure_ascii=False,separators=(',',':'))+';\nconst raw=',1)
    if 'const sharedHistory=' in s and '...sharedHistory' not in s:
        s=s.replace('...sofaHistory,...boxHistory,...importedHistory','...sofaHistory,...boxHistory,...sharedHistory,...importedHistory')
        s=s.replace('const map=new Map(base.map(g=>[g.date,g]));','const map=new Map();')
        s=s.replace('return [...map.values()].sort((a,b)=>b.date.localeCompare(a.date)).slice(0,10)}','for(const g of base)map.set(g.date,g);return [...map.values()].sort((a,b)=>b.date.localeCompare(a.date)).slice(0,10)}',1)
        s=s.replace('return importedHistory.length.toLocaleString','return Math.max(importedHistory.length,sharedHistory.length).toLocaleString')
        s=s.replace("'2026-11-27').length", "'9999-12-31').length")
        s=s.replace('const c=item[4],','const unknownCup=item[4]===\'?\',c=unknownCup?\'\':item[4],')
        s=s.replace("'Liga · Temporada regular'","(unknownCup?'Competición sin confirmar':'Liga · Temporada regular')")
        s=s.replace('const type=c=>c?', 'const type=c=>c===\'?\'?\'<span class="competition">Sin confirmar</span>\':c?')
        s=s.replace("${c?'cup':'regular'}\">${(t?", "${c==='?'?'unknown':c?'cup':'regular'}\">${(t?")
        s=s.replace('Calendario consultado el 26/11/26: 27/11–01/12.','Calendario ESPN; competición sin confirmar cuando no existe etiqueta verificada.')
        s=s.replace('hasta el 25/11/26','hasta la fecha indicada en el encabezado')
        s=s.replace('Cobertura histórica parcial.','Cobertura según historial disponible.')
        s=s.replace('https://cdn.nba.com/headshots/nba/latest/260x190/${r.id}.png','${r.id<0?`https://a.espncdn.com/i/headshots/nba/players/full/${-r.id}.png`:`https://cdn.nba.com/headshots/nba/latest/260x190/${r.id}.png`}')
    latest=max(r[0] for r in rows);s=re.sub(r'V(?:2\.23|3\.0) · Temporada 2026–27 · hasta [^<]+',f'V3.0 · Datos hasta {latest} · revisión {today}',s,count=1)
    # Mostrar parciales almacenados sin una nueva consulta del visitante.
    if 'const cachedA=espnQuarters' not in s:
        s=s.replace("const resp=await fetch('https://site.api.espn.com", "const cachedA=espnQuarters[date+'|'+t+'|'+opp],cachedB=espnQuarters[date+'|'+opp+'|'+t];const resp=cachedA&&cachedB?{ok:true,json:async()=>({events:[{competitions:[{status:{type:{completed:true}},competitors:[{team:{abbreviation:t},score:scoreA,linescores:cachedA.map(value=>({value}))},{team:{abbreviation:opp},score:scoreB,linescores:cachedB.map(value=>({value}))}]}]}]})}:await fetch('https://site.api.espn.com",1)
    p.write_text(s,encoding='utf-8');print(f'Partidos nuevos: {updated}; registros: {len(rows)}; calendario: {len(scheduled)}; historial: {len(history)}; datos hasta: {latest}')
if __name__=='__main__':main()
