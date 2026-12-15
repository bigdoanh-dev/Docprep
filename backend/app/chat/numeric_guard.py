"""Conservative literal quantity guard. SI conversions use exact Decimal, never float/OCR repair.

This rejects detectable numeric mutations; it is not a proof of clinical applicability.
Ambiguous typography is not guessed and must not be promoted by a semantic model.
"""
from dataclasses import dataclass
from decimal import Decimal,InvalidOperation
import re,unicodedata

VERSION='numeric-guard-v1'

MASS={'g':Decimal(1),'kg':Decimal(1000),'mg':Decimal('.001'),'mcg':Decimal('.000001'),
      'µg':Decimal('.000001'),'μg':Decimal('.000001'),'ug':Decimal('.000001'),'ng':Decimal('.000000001')}
VOLUME={'L':Decimal(1),'l':Decimal(1),'mL':Decimal('.001'),'ml':Decimal('.001')}
UNITS=[*MASS,*VOLUME,'mmHg','mmol/L','mol/L','mmol','mol','cm','mm','m','%','°C','IU','UI','U','mEq','mEq/L','mIU',
       'giờ','ngày','tuần','tháng','năm','tuổi','lần','người','ca','điểm']
UNIT='(?:'+'|'.join(re.escape(u) for u in sorted(UNITS,key=len,reverse=True))+r')(?:\s*/\s*(?:kg|g|ngày|ngay|day|giờ|min|phút|L|l|mL|ml))*(?![\w/])'
NUMBER=r'[+-]?\d+(?:[.,]\d+)*'
OP=r'(?:>=|<=|≥|≤|>|<|=|lớn hơn hoặc bằng|nhỏ hơn hoặc bằng|không nhỏ hơn|không lớn hơn|không dưới|không trên|ít nhất|tối thiểu|tối đa|không quá|lớn hơn|nhỏ hơn|trên|dưới)'
EXPR=re.compile(r'(?<![\w.,])(?P<op>'+OP+r')?\s*(?:từ\s+)?(?P<a>'+NUMBER+r')(?:\s*(?:–|—|-|đến)\s*(?P<b>'+NUMBER+r'))?\s*(?P<unit>'+UNIT+r')?(?!\w|[.,]\d)',re.I)
OCR=re.compile(r'(?<!\w)[OlI]\s*[.,]\s*\d|\d[.,][OlI]|\d[OlI](?=\s*(?:mg|mcg|g|kg|ml|mmHg))|(?<!\w)[lIO]\s*(?:mg|mcg|g|kg)\b')
RATIO=re.compile(r'(?i)t[ỷỉ] lệ|t[ỷỉ] số|dạng (?:thập phân|tỷ lệ)|proportion|fraction')

@dataclass(frozen=True)
class Quantity:
    values:tuple
    dimension:str
    operator:str
    raw:str
    uncertain:bool=False


def decimal(raw):
    if ',' in raw and '.' in raw:
        if not re.fullmatch(r'\d{1,3}(?:\.\d{3})+,\d+',raw):raise ValueError('ambiguous_numeric_format')
        return Decimal(raw.replace('.','').replace(',','.'))
    sep=',' if ',' in raw else '.' if '.' in raw else None
    if sep:
        pieces=raw.split(sep)
        if len(pieces)>2:
            if sep=='.' and re.fullmatch(r'\d{1,3}(?:\.\d{3}){2,}',raw):return Decimal(raw.replace('.',''))
            raise ValueError('ambiguous_numeric_format')
        if len(pieces[1])==3 and pieces[0]!='0':raise ValueError('ambiguous_numeric_format')
        raw=raw.replace(',','.')
    return Decimal(raw)


def canonical_unit(unit,ratio=False):
    if not unit:return ('ratio' if ratio else 'scalar'),Decimal(1)
    parts=re.sub(r'\s+','',unit).split('/');base=parts[0];den='/'.join({'ngày':'day','ngay':'day','giờ':'hour','phút':'min'}.get(p,p) for p in parts[1:])
    if base in MASS:dim,factor='mass_g',MASS[base]
    elif base in VOLUME:dim,factor='volume_L',VOLUME[base]
    elif base=='%':dim,factor='ratio',Decimal('.01')
    else:dim,factor='literal_unit:'+base,Decimal(1)
    return dim+('/'+den if den else ''),factor


def quantities(text):
    text=unicodedata.normalize('NFC',text)
    text=re.sub(r'(?<!\w)−(?=\d)','-',text)
    result=[]
    for m in EXPR.finditer(text):
        a=m.group('a');b=m.group('b');unit=m.group('unit') or '';op=(m.group('op') or '=').casefold()
        normalized={'>=':'>=','≥':'>=','lớn hơn hoặc bằng':'>=','ít nhất':'>=','tối thiểu':'>=',
                    'không nhỏ hơn':'>=','không dưới':'>=','không lớn hơn':'<=','không trên':'<=','<=':'<=','≤':'<=','nhỏ hơn hoặc bằng':'<=','không quá':'<=','tối đa':'<=',
                    'lớn hơn':'>','trên':'>','nhỏ hơn':'<','dưới':'<','>':'>','<':'<','=':'='}[op]
        # Unit case is significant (mg is not automatically Mg). Regex ignores case for operators,
        # but an unrecognized spelling cannot silently be canonicalized.
        uncertain=bool(unit and unit.split('/')[0].strip() not in UNITS)
        try:
            values=(decimal(a),)+( (decimal(b),) if b else ())
            dim,factor=canonical_unit(unit,bool(RATIO.search(text)));values=tuple(v*factor for v in values)
            if b and (normalized!='=' or values[0]>values[1]):uncertain=True
        except (ValueError,InvalidOperation):values=(a,)+( (b,) if b else ());dim='unknown';uncertain=True
        result.append(Quantity(values,dim,'range' if b else normalized,m.group().strip(),uncertain))
    return result


def unknown_syntax(text):
    matches=list(EXPR.finditer(text))
    for n in re.finditer(r'(?<!\w)'+NUMBER+r'(?:[A-Za-zµμ]+)',text):
        if not any(m.start()<=n.start() and m.end()>=n.end() for m in matches):return True
    for m in matches:
        if not m.group('unit'):
            following=re.match(r'\s*([A-Za-zµμ]+)(?!\w)',text[m.end():])
            if following and following.group(1) not in {'and','or','in','is','was','were','are','for','of','to','at','la','va','den','tu'}:return True
    return bool(re.search(r'±|\d\s*−\s*\d|(?<!\w)\d+(?:[.,]\d+)?[eE][+-]?\d+',text)) or bool(re.search(r'\d[.,](?='+UNIT+r')',text))


def check(claim,sources):
    cs=quantities(claim)
    if OCR.search(claim):return False,'numeric_ocr_uncertain'
    if unknown_syntax(claim):return False,'numeric_unsupported_syntax_or_unit'
    if not cs:return True,None
    if any(q.uncertain for q in cs):return False,'numeric_format_or_unit_uncertain'
    available=[]
    for source in sources:
        if not OCR.search(source) and not unknown_syntax(source):available.extend(q for q in quantities(source) if not q.uncertain)
    for q in cs:
        if not any((q.values,q.dimension,q.operator)==(s.values,s.dimension,s.operator) for s in available):
            return False,'numeric_value_operator_range_or_unit_mismatch'
    return True,None
