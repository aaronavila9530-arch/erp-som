"""Build an operation-specific attendance workbook without modifying payroll."""
import re
import unicodedata
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter


def key(text):
    return ' '.join(unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode().lower().split())


def read_plan(raw, teams=None):
    with ZipFile(BytesIO(raw)) as z:
        if sum(f.file_size for f in z.infolist()) > 40_000_000:
            raise ValueError('Planilla demasiado grande')
    book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    sheet = book['Planilla'] if 'Planilla' in book else book.active
    if (sheet.max_row or 0) > 5000:
        raise ValueError('Máximo 5000 filas')
    found = False
    for i, row in enumerate(sheet.iter_rows(max_col=14, values_only=True), 1):
        if not found:
            if 'Personal' in row and 'Ingreso' in row and 'Tipo' in row:
                offset = row.index('Personal')
                compact = row[offset+1:offset+4] == ('Puesto','Ingreso','Salida')
                team_col = row.index('Equipo') if 'Equipo' in row else None
                found = True
            continue
        if compact:
            name,post,start,end,kind = row[offset:offset+5]
            area = None
        else:
            name, area, post, start, end, kind = row[offset:offset+6]
        if not any((name,area,post,start,end,kind)) or key(name).startswith(('total de horas','cada persona se cuenta')):
            continue
        if not name or not post or kind not in ('Principal','Doble') or not all(isinstance(x, datetime) for x in (start,end)):
            raise ValueError(f'Revise la fila {i} de Planilla')
        if teams is not None and team_col is not None and row[team_col] in ('MSL','Magally'):
            if teams.setdefault(key(name),row[team_col])!=row[team_col]:
                raise ValueError(f'Equipos distintos para {name}')
        yield str(name).strip(), str(post), start, end, kind, f'Fila {i}: {row[offset+9] or ""}'
    if not found:
        raise ValueError('Se requiere el formato Planilla cronológica con Personal, Puesto, Ingreso, Salida y Tipo')


STAMP = re.compile(r'(?m)^\[?(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?)\s*([ap]\.?\s*m\.?)?\]?\s*(?:- )?([^:\n]{1,80}):\s*', re.I)
SPAN = re.compile(r'\b([01]?\d|2[0-3])(?::([0-5]\d))?\s*(?:am|pm)?\s*(?:a(?:\s*las)?|hasta(?: las)?|-)\s*([01]?\d|2[0-3])(?::([0-5]\d))?\s*(?:am|pm)?\b',re.I)


def chats(files, first, last):
    seen = set()
    for filename, raw in files:
        text = re.sub('[\u200e\u200f\ufeff]', '', raw.decode('utf-8-sig')).replace('\u202f',' ').replace('\xa0',' ')
        marks = list(STAMP.finditer(text))
        if not marks:
            raise ValueError('No se reconoció el chat: '+filename)
        for i, m in enumerate(marks):
            date, time, am, sender = m.groups()
            day = datetime.strptime(date, '%d/%m/%Y' if len(date.split('/')[-1])==4 else '%d/%m/%y')
            hour, minute, second = (list(map(int,time.split(':')))+[0])[:3]
            if am:
                hour = hour%12 + (12 if am.lower().startswith('p') else 0)
            stamp = day.replace(hour=hour,minute=minute,second=second)
            body = text[m.end():marks[i+1].start() if i+1<len(marks) else None].strip()
            token = (filename,stamp,key(sender),key(body))
            if not first <= stamp.date() <= last or token in seen:
                continue
            seen.add(token)
            if not re.search(r'entrada|ingreso|salida|salgo|puesto|bodega|turno|filtro|digit|relevo|paro|reinic|descarga|\bb\s*\d|escotilla|tolva|finaliza|entreg[ao]|sin camiones|acaba de llegar',key(body)):
                continue
            yield filename, stamp, sender, body


POST = re.compile(r'^(?:b(?:odega)?\s*#?\s*\d+|filtro\s*\d+|digitaci[oó]n)$',re.I)


def roster(body, sender):
    lines=[line.strip(' :\t') for line in body.splitlines() if line.strip()]
    spans=list(SPAN.finditer(body))
    if not spans:
        return
    if len(spans)==1 and re.search(r'\b(quedo|entro|entrada|ingreso)\b',key(body)):
        posts=re.findall(r'\b(?:filtro\s*\d*|bodega\s*#?\s*\d+|b\d+|digita\w*)',body,re.I)
        if len(posts)==1 and not any('turno' in key(line) for line in lines):
            # A signed notice can also appear in the coordinator's roster.
            # Only prefer a full name between the post and its stated hours.
            signature=body.split(posts[0],1)[1].split(spans[0].group(),1)[0]
            signature=re.sub(r'\s+', ' ', signature).strip(' :,.')
            signature=re.sub(r'\s+de(?: las)?$', '', signature, flags=re.I)
            signed=re.fullmatch(r'[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?: [A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){1,3}',signature)
            yield signature if signed else sender,posts[0],spans[0]
        return
    # Accept only explicit pairs of post and name with a shared shift or individual hours.
    shared=spans[0] if len(spans)==1 and 'turno' in key(lines[0]+' '+' '.join(lines[1:3])) else None
    for i,post in enumerate(lines[:-1]):
        if not POST.fullmatch(post):
            continue
        name=lines[i+1]
        if not re.fullmatch(r'[^\W\d_]+(?:[ -][^\W\d_]+){1,4}',name) or POST.fullmatch(name):
            continue
        match=shared or (SPAN.search(lines[i+2]) if i+2<len(lines) else None)
        if match:
            yield name,post,match


def collective(body):
    """Extract named assignments, never substitute the coordinator as worker."""
    lines=[' '.join(s.split()) for s in body.splitlines() if s.strip()]
    text=key(body)
    if '?' in body or SPAN.search(body) or not re.search(
            r'\b(?:ya en puesto|quedan en puestos?|quedamos en puesto|b\d+|bodegas)\b',text):
        return []
    members=[]
    for i,line in enumerate(lines):
        post=''
        pair=re.fullmatch(r'(\d+|filtro|digitando)\s*:\s*(.+)',line,re.I)
        if pair:
            prefix,line=pair.groups()
            post='B'+prefix if prefix.isdigit() else 'Filtro 1' if key(prefix)=='filtro' else 'Digitación'
        elif 'ya en puesto' not in text and 'quedan en puesto' not in text:
            j=i+1 if 'quedamos en puesto' in text else i-1
            near=key(lines[j]) if 0<=j<len(lines) else ''
            if re.fullmatch(r'b\d+',near):
                post=near.upper()
            elif near=='primer filtro':
                post='Filtro 1'
            elif 'bodegas' in text:
                line=re.sub(r'\s+bodegas$','',line,flags=re.I)
                numbers=[]
                for item in lines[i+1:]:
                    if not item.isdigit():
                        break
                    numbers.append('B'+item)
                if not numbers:
                    continue
                post='/'.join(numbers)
            else:
                continue
        line=unicodedata.normalize('NFKC',line)
        if (re.fullmatch(r'[a-z]+(?: [a-z]+){1,3}',key(line))
                and not re.search(r'\b(buenos|buenas|puesto|puestos|filtro|turno|bodega|entrada|salida|gracias|equipo|compa[n]+eros)\b',key(line))):
            members.append((line.title(),post))
    return members if len(members)>=2 else []


def infer(notes, first, last, internal, issues):
    from collections import defaultdict
    labels={key(n):n.strip() for n in internal.splitlines() if n.strip()}
    aliases={}
    assignments={}
    posts={}
    activity=defaultdict(list)
    events=[]
    result={}
    close=None
    lists=[]
    def hold(text):
        m=re.search(r'\bb(?:odega)?\s*(?:numero|#)?\s*0*(\d+)\b',key(text))
        return 'B'+m[1] if m else ''

    def signed(body):
        # Strip attendance vocabulary, not arbitrary words from free-form discussion.
        text=SPAN.sub(' ',key(body)).split('que dios')[0]
        text=re.sub(r'buen(?:os|as)? (?:dias?|tardes|noches)|bodega\s*(?:numero|#)?\s*\d+|filtro\s*\d*|<[^>]+>', ' ', text)
        text=re.sub(r'\b(?:quedo|en|de|las|a|puesto|turno|entrada|ingreso|entrando|entro|mi|digit\w*|draft|survey|y|salida|salgo)\b|\d+', ' ',text)
        words=re.findall('[a-z]+',text)
        for known in labels:
            if ' '+known+' ' in ' '+' '.join(words)+' ':
                return labels[known]
        if 2<=len(words)<=4 and all(len(x)>1 for x in words):
            return ' '.join(words).title()
        return ''

    for file,stamp,sender,body in notes:
        text=key(body)
        area=hold(file)
        source=f'{file} {stamp:%d/%m %H:%M:%S}: {body}'
        if area and re.search(r'\bparo\b|reinic|sin camiones|acaba de llegar',text):
            activity[stamp.date(),area,sender].append((stamp,source))
        lines=[x.strip() for x in body.splitlines() if x.strip()]
        if not area and (members:=collective(body)):
            lists.append((stamp,members,source))
            continue
        if not area and not SPAN.search(body) and len(lines)>3:
            reverse='quedamos en puesto' in text
            for idx,line in enumerate(lines):
                if not POST.fullmatch(line) or not hold(line):
                    continue
                j=idx-1 if reverse else idx+1
                if 0<=j<len(lines) and re.fullmatch(r'[a-z]+(?: [a-z]+){1,3}',key(lines[j])):
                    assignments[stamp.date(),hold(line)]=(lines[j].title(),stamp,source)
            if reverse:
                continue
        span=list(SPAN.finditer(body))
        post='Digitación' if 'digit' in text else 'Filtro 1' if 'filtro' in text else area or hold(body)
        leaving=re.search(r'\b(salida|salgo|entrego|entrega)\b',text)
        entering=re.search(r'\b(entrada|ingreso|entro|entrando|quedo|en puesto)\b|^\d{4} en filtro',text)
        if 'finaliza descarga' in text:
            if area:
                events.append((stamp,sender,area,'fin',source))
            elif (clock:=re.search(r'\b(\d{1,2}):(\d\d) finaliza descarga',text)):
                close=stamp.replace(hour=int(clock[1]),minute=int(clock[2]),second=0)
        if '?' in body or re.search(r'grua|maquina|camion|paro |suspende',text):
            continue
        if re.search(r'ya en puesto',text) and not post:
            for n in body.splitlines()[1:]:
                if re.fullmatch(r'[a-z]+(?: [a-z]+){1,3}',key(n)):
                    events.append((stamp,'@'+key(n),'Bodega','inicio',source))
            continue
        if not post and leaving and re.match(r'^salida ',text):
            post=posts.get(sender)
        if not post and entering and 'puesto' in text:
            post=posts.get(sender)
        if not post or len(span)>1 or not (entering or leaving):
            continue
        posts[sender]=post
        if not leaving and (n:=signed(body)):
            aliases.setdefault(sender,n)
        elif not leaving and area and (stamp.date(),area) in assignments:
            candidate,when,_=assignments[stamp.date(),area]
            if abs(when-stamp)<timedelta(minutes=30):
                aliases.setdefault(sender,candidate)
        if span:
            continue
        clock=re.search(r'(?<!\d)([01]\d|2[0-3]):?([0-5]\d)(?!\d)',text)
        if clock and not area and 'consecutivo' not in text:
            stamp=stamp.replace(hour=int(clock[1]),minute=int(clock[2]),second=0)
        events.append((stamp,sender,post,'salida' if leaving else 'inicio',source))

    def person(sender):
        if sender.startswith('@'):
            short=sender[1:]
            matches={n for n in aliases.values() if key(n)==short or key(n).startswith(short+' ')}
            return next(iter(matches)) if len(matches)==1 else short.title()
        return aliases.get(sender,sender)

    def add(name,post,start,end,source):
        if not first<=start.date()<=end.date()<=last or not timedelta(0)<end-start<=timedelta(hours=18):
            issues.append(f'Revisar intervalo de {name}: {start} a {end}')
            return
        ident=(key(name),start,end)
        if ident in result:
            previous=result[ident][1]
            if key(previous)!=key(post):
                issues.append(f'{name} {start}: avisos de {previous} y {post}. Una sola jornada.')
            return
        result[ident]=(name,post,start,end,'Principal',source)

    for file,stamp,sender,body in notes:
        source=f'{file} {stamp:%d/%m %H:%M:%S}: {body}'
        spans=list(SPAN.finditer(body))
        if len(spans)==1 and re.search(r'\b(?:quedo|en puesto|entrada|entro|ingreso)\b',key(body)):
            post=hold(file) or ('Filtro 1' if 'filtro' in key(body) else 'Digitación' if 'digit' in key(body) else hold(body) or posts.get(sender))
            items=[(person(sender),post,spans[0])] if post else []
        else:
            items=roster(body,sender)
        for name,post,span in items:
            h,m,k,l=[int(t or 0) for t in span.groups()]
            start=stamp.replace(hour=h,minute=m,second=0)
            end=stamp.replace(hour=k,minute=l,second=0)
            if end<start:
                end+=timedelta(days=1)
            if start-stamp>timedelta(hours=12) and start.date()!=end.date():
                start-=timedelta(days=1)
                end-=timedelta(days=1)
            add(name,hold(post) or post,start,end,source)

    by_name=defaultdict(list)
    for stamp,sender,post,action,source in sorted(events):
        by_name[key(person(sender))].append((stamp,post,action,source,person(sender)))
    for (day,post),(name,when,source) in assignments.items():
        if not any(key(n)==key(name) and a<=when<b for n,p,a,b,_,_ in result.values()):
            reports=[(dt,ref) for (d,p,s),values in activity.items()
                     if (day,post)==(d,p) and key(name).split()[0] in key(s).split()
                     for dt,ref in values if when<dt<when+timedelta(hours=12)]
            if reports:
                dt,ref=max(reports)
                add(name,post,when,dt,'Tramo mínimo estimado por actividad: '+source+' / '+ref)
                issues.append(f'{name} {post}: último aviso {dt}, sin hora de relevo.')
    for (day,post,sender),reports in activity.items():
        ident=key(person(sender))
        for stamp,p,action,source,display in by_name.get(ident,[])[:]:
            if action!='salida' or stamp.date()!=day or p!=post:
                continue
            if any(n==ident and a<stamp<=b+timedelta(minutes=30) for n,a,b in result):
                continue
            prev=[(t,r) for t,r in reports if t<stamp and stamp-t<timedelta(hours=12)]
            if prev and not any(t<stamp and stamp-t<timedelta(hours=16) and act=='inicio' for t,_,act,_,_ in by_name[ident]):
                dt,ref=min(prev)
                by_name[ident].append((dt,p,'inicio','Primer aviso de actividad, ingreso sin confirmar: '+ref,display))
                by_name[ident].sort()
                issues.append(f'{display} {p}: falta ingreso antes de {dt}.')
    def cut(dt,post):
        hours=(8,20) if post=='Digitación' else (6,18)
        for h in hours:
            limit=dt.replace(hour=h,minute=0,second=0)
            if abs(dt-limit)<=timedelta(minutes=30):
                return limit
        return dt
    for name,marks in by_name.items():
        for i,(stamp,post,action,source,display) in enumerate(marks):
            if action!='inicio':
                continue
            start=cut(stamp,post)
            if any(n==name and a<=start<b for n,a,b in result):
                continue
            exits=[]
            for dt,p,act,ref,_ in marks[i+1:]:
                if dt-stamp>timedelta(hours=16):
                    break
                if act=='inicio':
                    if dt-stamp>timedelta(minutes=30):
                        break
                    continue
                if p==post or (p.startswith('B') and post.startswith('B')):
                    exits.append((dt,act,ref))
                    if act=='salida':
                        break
            if exits:
                dt,act,ref=exits[-1]
                end=dt if act=='fin' else cut(dt,post)
                if post=='Filtro 1' and act=='salida':
                    changes=[cut(t,p) for t,s,p,k,_ in events if p==post and k=='inicio' and key(person(s))!=name and start<t<=dt and dt-t<timedelta(hours=1)]
                    if changes:
                        end=min(changes)
            elif post=='Filtro 1' and any(key(n)!=name and p==post and start<a<=start+timedelta(hours=12)
                                            for n,p,a,b,_,_ in result.values()):
                end=min(a for n,p,a,b,_,_ in result.values() if key(n)!=name and p==post and a>start)
                ref='Relevo estimado según el siguiente turno declarado'
            elif post=='Filtro 1' and any(k=='inicio' and p==post and key(person(s))!=name and start<t<=start+timedelta(hours=13)
                                          for t,s,p,k,_ in events):
                end=min(cut(t,p) for t,s,p,k,_ in events if k=='inicio' and p==post and key(person(s))!=name and t>start)
                ref='Relevo estimado según el siguiente ingreso'
            elif close and start<close<=start+timedelta(hours=12) and post=='Digitación':
                end,ref=close,'Cierre general, sin salida individual'
            else:
                issues.append(f'Sin salida individual: {display} {post} {stamp}')
                continue
            add(display,post,start,end,'Estimación por avisos: '+source+' / '+ref)
    # Combine a roll call and its later breakdown only when several names agree.
    batches=[]
    for stamp,members,source in lists:
        names={tuple(key(n).split()[:2]) for n,_ in members}
        for when,people,refs in reversed(batches):
            if stamp-when<=timedelta(minutes=90) and len(names & people.keys())>=2:
                break
        else:
            people,refs={},[]
            batches.append((stamp,people,refs))
        refs.append((stamp,source))
        for name,post in members:
            ident=tuple(key(name).split()[:2])
            if ident in people:
                old,previous=people[ident]
                if previous and post and previous!=post:
                    issues.append(f'{name} {stamp}: {previous} y {post}, revisar doble puesto.')
                    post=previous+'/'+post
                name=old
                post=post or previous
            people[ident]=(name,post)
    for when,people,refs in batches:
        start=cut(when,'Bodega')
        for repeated,_ in refs[1:]:
            if repeated.minute==0 and repeated-when<=timedelta(minutes=1):
                start=repeated
        boundary=start.replace(hour=6,minute=0,second=0)
        while boundary<=start:
            boundary+=timedelta(hours=12)
        relief=any(abs(t-boundary)<=timedelta(minutes=30) for t,_,_ in batches) or any(
            p.startswith('B') and a==boundary for _,p,a,*_ in result.values())
        end=close if close and start<close<=boundary else boundary if relief else None
        for ident,(name,post) in people.items():
            variants={n for n,_,_,_,_,_ in result.values() if key(n).startswith(key(name)+' ')}
            if len(variants)==1:
                name=variants.pop()
            post=post or 'Bodega'
            active=[(n,p) for n,p,a,b,_,_ in result.values() if a<(end or boundary) and start<b]
            if any(key(n)==key(name) for n,p in active):
                continue
            if not end or post=='Digitación' or any(p==post and post!='Bodega' for n,p in active):
                issues.append(f'Lista colectiva {when}: verificar {name} ({post}), sin sumar.')
                continue
            issues.append(f'Estimación colectiva: {name}, {post}, {start} a {end}. Validar relevo.')
            add(name,post,start,end,'Estimación colectiva por relevo o cierre: '+' / '.join(r for _,r in refs))
    return sorted(result.values(),key=lambda row:row[2])


def build(label, files, first, last, internal, rate=3000, *, preview=False, edited=None):
    plans = [raw for name,raw in files if name.lower().endswith('.xlsx')]
    if len(plans)>1 or last<first or (last-first).days>92:
        raise ValueError('Seleccione una sola planilla y un período de hasta 93 días')
    notes = sorted(chats([(n,r) for n,r in files if n.lower().endswith('.txt')], first,last),key=lambda x:x[1])
    saved_teams={}
    entries = list(read_plan(plans[0],saved_teams)) if plans else []
    if not entries and not notes and edited is None:
        raise ValueError('No se encontraron jornadas ni avisos en el período')
    if len(notes)>5000:
        raise ValueError('Reduzca el período de los chats')
    staff={key(x) for x in internal.splitlines() if x.strip()}
    for person,team in saved_teams.items():
        (staff.add if team=='MSL' else staff.discard)(person)
    people={}
    blocks={}
    issues=[]
    if not plans and notes:
        entries=infer(notes,first,last,internal,issues)
        issues.append('Se estiman relevos a las 06/18 y digitación 08/20 si el aviso está a 30 minutos o menos. Revisar con los avisos originales.')
    for filename,_ in files:
        if filename.startswith('PARCIAL - '):
            issues.append('Historial posiblemente incompleto: '+filename)
    if preview:
        return dict(rows=[[n,p,a.isoformat(timespec='seconds'),b.isoformat(timespec='seconds'),k,
                           'MSL' if key(n) in staff else 'Magally'] for n,p,a,b,k,_ in entries],issues=issues)
    if edited is not None:
        if not 1<=len(edited)<=5000:
            raise ValueError('Revise la cantidad de jornadas')
        entries=[]
        teams={}
        for i,(n,p,a,b,k,t) in enumerate(edited,1):
            n,p=n.strip(),p.strip()
            if not key(n) or not p or k not in ('Principal','Doble') or t not in ('MSL','Magally'):
                raise ValueError(f'Revise la fila {i}')
            if teams.setdefault(key(n),t)!=t:
                raise ValueError('Equipos distintos para '+n)
            dates=[datetime.fromisoformat(v) for v in (a,b)]
            if any(d.tzinfo or d.microsecond for d in dates):
                raise ValueError('Use horas locales con precisión de segundos')
            entries.append((n,p,*dates,k,f'Tabla revisada · fila {i} · {t}'))
        staff={n for n,t in teams.items() if t=='MSL'}
    book=Workbook()
    book.remove(book.active)
    def tab(title,headers,widths):
        sh=book.create_sheet(title)
        sh.append([title,label])
        sh.merge_cells(start_row=1,start_column=2,end_row=1,end_column=len(headers))
        sh.append(headers)
        sh.freeze_panes='C3'
        sh.sheet_view.showGridLines=False
        for j,width in enumerate(widths,1):
            sh.column_dimensions[get_column_letter(j)].width=width
        return sh
    bill=tab('Factura',['Línea','Código','Detalle del producto','Cant. (h)','Unidad','Precio USD','Monto USD','Descuento','Total USD'],[12,14,66,16,16,16,17,15,17])
    summary=tab('Personal',['Nombre','Equipo','Horas','Costo CRC','Horas dobles sin cobro'],[32,20,20,22,26])
    detail=tab('Planilla',['Personal','Puesto','Ingreso','Salida','Tipo','Horas','Origen / criterio','Equipo'],[32,24,24,24,16,16,84,16])
    check=tab('Control',['Estado','Observación'],[26,105])
    evidence=tab('Avisos',['Archivo','Hora del aviso','Remitente','Mensaje para revisión'],[39,24,28,90])
    for note in notes:
        evidence.append(note)
    if plans:
        # Carry operational context as values, never as executable source formulas.
        source_book = load_workbook(BytesIO(plans[0]), read_only=True, data_only=True, keep_links=False)
        for title in ('Bodegas','Paros','Secuencia','Relevos'):
            if title not in source_book:
                continue
            source_sheet = source_book[title]
            if (source_sheet.max_row or 0)>5000 or (source_sheet.max_column or 0)>24:
                raise ValueError('Anexo demasiado grande: '+title)
            annex = book.create_sheet(title)
            annex.append([title, label])
            annex.merge_cells(start_row=1,start_column=2,end_row=1,end_column=6)
            annex.append(['Referencia','Valores de origen. No se suman como jornadas.'])
            annex.merge_cells(start_row=2,start_column=2,end_row=2,end_column=6)
            for line in source_sheet.iter_rows(min_row=5, min_col=2):
                if not any(x.value is not None for x in line):
                    continue
                annex.append([x.value for x in line])
                for j,item in enumerate(line,1):
                    if isinstance(item.value,timedelta):
                        annex.cell(annex.max_row,j).number_format='[h]:mm:ss'
                    letter=get_column_letter(j)
                    annex.column_dimensions[letter].width=max(22,annex.column_dimensions[letter].width,min(75,len(str(item.value))+2))
        source_book.close()
    if not plans and notes:
        issues.append('Solo chat: propuestas individuales y colectivas. Verificar identidades, relevos y horas en Avisos. No facturar sin planilla validada.')
    if not staff:
        issues.append('Sin personal interno indicado. Verifique la tarifa en colones.')
    for name,post,start,end,kind,source in sorted(entries,key=lambda r:r[2]):
        if not first<=start.date()<=end.date()<=last or not 0< (end-start).total_seconds() <= 86400:
            raise ValueError(f'Fechas fuera del período o duración inválida: {name} {start}')
        person=key(name)
        spans=people.setdefault(person,[])
        if kind=='Principal' and any(start<b and end>a for a,b in spans):
            raise ValueError('Turnos principales superpuestos: '+name)
        detail.append([name,post,start,end,kind,(end-start).total_seconds()/86400,source,'MSL' if person in staff else 'Magally'])
        if kind=='Doble':
            continue
        spans.append((start,end))
        while start<end:
            anchor=start.replace(hour=6,minute=0,second=0,microsecond=0)
            if start<anchor:
                anchor-=timedelta(hours=12)
            elif start.hour>=18:
                anchor+=timedelta(hours=12)
            stop=min(end,anchor+timedelta(hours=12))
            blocks.setdefault(anchor,[]).append((start,stop,person))
            start=stop
    total=0
    for name,post,start,end,kind,source in entries:
        if kind=='Doble' and not any(a<=start and end<=b for a,b in people[key(name)]):
            raise ValueError('Cobertura doble sin jornada principal: '+name)
    for person,spans in sorted(people.items()):
        seconds=sum(int((b-a).total_seconds()) for a,b in spans)
        total+=seconds
        doubles=sum((e-s).total_seconds() for n,p,s,e,k,_ in entries if key(n)==person and k=='Doble')
        idx=summary.max_row+1
        summary.append([next(n for n,*_ in entries if key(n)==person),'MSL' if person in staff else 'Magally',seconds/86400,None,doubles/86400])
        summary[f'D{idx}']=f'=IF(B{idx}="MSL",0,ROUND(C{idx}*24*{rate},2))'
    if people:
        j=summary.max_row
        summary.append(['Total',len(people),total/86400,None,None])
        summary[f'E{j+1}']=f'=SUM(E3:E{j})'
        summary[f'D{j+1}']=f'=SUM(D3:D{j})'
    billed=0
    for i,(anchor,segments) in enumerate(sorted(blocks.items()),1):
        start=min(x[0] for x in segments)
        end=max(x[1] for x in segments)
        count=len({x[2] for x in segments})
        seconds=sum(int((b-a).total_seconds()) for a,b,_ in segments)
        billed+=seconds
        desc=f'{start:%d/%m/%Y}   {count} personas de {start:%H:%M:%S} a {end:%H:%M:%S}'
        if seconds!=count*(end-start).total_seconds():
            desc+=' (relevos)'
        r=i+2
        bill.append([i,None,desc,seconds/3600,'hora-persona',15,None,0,None])
        bill[f'G{r}']=f'=D{r}*F{r}'
        bill[f'I{r}']=f'=G{r}-H{r}'
    if total!=billed:
        raise ValueError('No concuerdan los turnos y las jornadas')
    if blocks:
        r=bill.max_row+1
        bill.append(['Total',None,f'{len(people)} personas distintas en la operación'])
        for col in 'DGHI':
            bill[f'{col}{r}']=f'=ROUND(SUM({col}3:{col}{r-1}),{8 if col=="D" else 2})'
        for col in 'DGHI':
            bill[f'{col}{r}'].font=Font(bold=True)
        bill.append(['Borrador',None,'Cortes 06:00 y 18:00. Incluye relevos y fracciones. No duplica puestos simultáneos.'])
    for area in ('filtro','digit'):
        ranges=sorted((s,e) for _,p,s,e,k,_ in entries if k=='Principal' and area in key(p))
        if not ranges:
            issues.append('Sin registros de '+area)
        else:
            if not plans and ranges[-1][1]<max(row[3] for row in entries):
                issues.append(f'{area}: sin cobertura documentada desde {ranges[-1][1]} hasta el fin de las jornadas.')
            for (_,e),(s,_) in zip(ranges,ranges[1:]):
                if e!=s:
                    issues.append(f'{area}: revisar relevo {e} / {s}')
    check.append(['Operación',label])
    check.append(['Período',f'{first} a {last}'])
    check.append(['Criterio','La planilla prevalece sobre los chats. Avisos no genera pagos adicionales. Revisar los cambios de bodega.'])
    check.append(['Tarifa interna',f'CRC {rate} por hora externa. MSL sin costo interno. Ambos equipos se incluyen en USD.'])
    check.append(['Importe USD',float((Decimal(total)/240).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))])
    for issue in issues:
        check.append(['Revisar',issue])
    for sh in book:
        for row in sh:
            for cell in row:
                if cell.data_type=='f' and not (sh==bill and cell.column in (4,7,8,9) or sh==summary and cell.column in (4,5)):
                    cell.data_type='s'
                if cell.row<3:
                    cell.fill=PatternFill('solid',fgColor='155D58')
                    cell.font=Font(color='FFFFFF',bold=True)
                elif cell.row%2==0:
                    cell.fill=PatternFill('solid',fgColor='EAF4F1')
                if isinstance(cell.value,datetime):
                    cell.number_format='dd/mm/yyyy hh:mm:ss'
                elif sh==summary and cell.column in (3,5) or sh==detail and cell.column==6:
                    cell.number_format='[h]:mm:ss'
                elif sh==bill and cell.column==4:
                    cell.number_format='0.000000'
                elif sh==bill and cell.column>=6 or sh==summary and cell.column==4:
                    cell.number_format='#,##0.00'
                cell.alignment=Alignment(wrap_text=True,vertical='center')
            sh.row_dimensions[row[0].row].height=30 if sh in (bill,summary) else 60
        sh.sheet_properties.pageSetUpPr.fitToPage=True
        sh.page_setup.orientation='landscape'
        sh.page_setup.fitToWidth=1
        sh.page_setup.fitToHeight=0
        sh.print_title_rows='1:2'
    buf=BytesIO()
    book.save(buf)
    buf.seek(0)
    return buf
